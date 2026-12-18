"""Story automation: story posts, clue releases, archive unlocks, progression roles, handbook."""
from datetime import datetime

import discord

from config import ROOT
from services import alerts, clock, delivery
from services.content import ANNOUNCEMENTS, CLUES, MISSIONS, load
from services.event_clock import due_at, vote_window
from services.event_logic import grace_elapsed, mission_available, prerequisite_ready
from services.guild import build_overwrites, find_channel, find_role
from services.permissions import INVESTIGATOR, desired_overwrites

STORY = load('story.json')['posts']
# stage -> mission whose completion opens it
STAGES = {'archive-01': 'd1_noel', 'archive-02': 'd2_open', 'final-terminal': 'd2_anna'}
ROLE_MISSIONS = {'ARCHIVE ACCESS': ('d1_noel', 'd1_memory', 'd2_open'),
                 'CLOCKKEEPER': ('d2_anna',), 'NOEL WITNESS': ('d3_name',)}


def completed(db, mission_id):
    return bool(db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1', (mission_id,)))


def state(db):
    return db.one('SELECT * FROM event_state WHERE id=1')


# ---------- story posts ----------
def queue_story(db):
    for post in STORY:
        if not completed(db, post['mission']):
            continue
        # Do not repeat anything an earlier build already posted.
        legacy = ('story_posted:' + post['id'],) + {
            'd2_caroler': ('npc_event:caroler',), 'd2_anna': ('npc_event:mara_reveal',),
            'd3_sentence': ('npc_event:wren_final',)}.get(post['id'], ())
        if any(db.setting(key, False) for key in legacy):
            continue
        key = 'STORY_' + post['id']
        if delivery.exists(db, key):
            continue
        if post['npc']:
            npc = db.one('SELECT mode,paused FROM npc_state WHERE npc=?', (post['npc'],))
            if npc and (npc['paused'] or npc['mode'] != 'automated'):
                alerts.raise_alert(db, 'npc_held:' + post['id'],
                                   f"The {post['npc']} transmission `{post['id']}` is ready but held: the NPC is paused or manual. "
                                   f"Set it back to automated, or post it with `/npc_speak`.")
                continue
            alerts.resolve(db, 'npc_held:' + post['id'])
        delivery.queue(db, key, post['channel'], post['text'])


# ---------- mission prompts ----------
def mission_prompt(mission_id):
    mission = MISSIONS[mission_id]
    prompt = mission['public']
    if mission_id == 'd2_anna':
        prompt += '\n\n**Two stages:** submit `MEMORY` first, then `ANNA`. The first answer does not complete the mission.'
    return (f"## 🔎 NEW MISSION · {mission['title']}\n{prompt}\n\n"
            f"**How to play:** inspect the evidence, then use `/answer {mission_id} your_answer` in #{mission['channel']}. "
            f"Need a nudge? `/hint {mission_id}`. Record evidence with `/hunt_discover clue_id`. "
            "Track objectives with `/event progress`.")


def queue_missions(db):
    for mid, mission in MISSIONS.items():
        if not mission_available(db, mid):
            continue
        key = 'MISSION_POST_' + mid
        row = db.one('SELECT status FROM announcements WHERE announcement_id=?', (key,))
        if row and row['status'] in ('sent', 'skipped'):
            continue
        delivery.queue(db, key, mission['channel'], mission_prompt(mid))
        if db.setting('started:' + mid) is None:
            db.set_setting('started:' + mid, clock.stamp())


# ---------- clues ----------
def find_clue(clue_id):
    return next((c for c in CLUES if c['clue_id'] == clue_id.strip().upper()), None)


def clue_released(db, clue_id):
    row = db.one('SELECT released FROM clues WHERE clue_id=?', (clue_id,))
    return bool(row and row['released'])


def clue_blockers(db, clue, now=None):
    """Why a clue may not be released yet (empty list = ready). Used by auto AND manual release."""
    now = now or clock.now()
    cid, reasons = clue['clue_id'], []
    if cid == 'POST_CREDIT':
        return ['the post-credit clue is released by the POST_CREDIT announcement']
    if clue['day'] > state(db)['day']:
        reasons.append(f"chapter {clue['day']} has not opened")
    mission = clue.get('requires_mission_approval')
    if mission and not db.setting('mission_approved:' + mission, False):
        reasons.append(f'mission {mission} is awaiting Director approval')
    gate = clue.get('gate')
    if gate and not (prerequisite_ready(db, gate, now) or db.setting('prerequisite_override:' + gate, False)):
        reasons.append(f'mission {gate} is not complete')
    after = clue.get('release_after_announcement')
    if after:
        item = next((a for a in ANNOUNCEMENTS if a['id'] == after), None)
        when = due_at(db, item) if item else None
        if when is None or now < when:
            reasons.append(f'scheduled after {after}')
    return reasons


def queue_clue(db, clue):
    cid = clue['clue_id']
    asset = db.setting('clue_asset:' + cid) or clue.get('asset')
    return delivery.queue(db, 'CLUE_' + cid, clue['channel'], f"**EVIDENCE ID: {cid}**\n{clue['content']}",
                          asset=asset, pin=clue.get('pin', False),
                          kind='topic' if clue.get('type') == 'channel_topic' else 'message')


def queue_ready_clues(db, now=None):
    for clue in CLUES:
        cid = clue['clue_id']
        if clue_released(db, cid) or not db.setting('clue_auto_approved:' + cid, False):
            continue
        if not clue_blockers(db, clue, now):
            queue_clue(db, clue)


# ---------- settle: bookkeeping once Discord has accepted a post ----------
def settle(db):
    for row in db.all("SELECT DISTINCT grp FROM deliveries WHERE settled=0 AND status='sent'"):
        group = row['grp']
        if not delivery.group_sent(db, group):
            continue
        first = db.one('SELECT * FROM deliveries WHERE key=?', (group,))
        if group.startswith('CLUE_'):
            db.execute('INSERT OR REPLACE INTO clues(clue_id,released,channel_id,message_id,released_at) VALUES(?,1,?,?,?)',
                       (group[5:], first['channel_id'], first['message_id'], first['sent_at']))
            db.audit('scheduler', 'clue_release', group[5:], 'Posted')
        elif group.startswith('MISSION_POST_') or group.startswith('ANN_'):
            ident = group[4:] if group.startswith('ANN_') else group
            db.execute(
                'INSERT INTO announcements(announcement_id,scheduled_at,channel_name,content,status,message_id,sent_at) '
                "VALUES(?,?,?,?,'sent',?,?) ON CONFLICT(announcement_id) DO UPDATE SET status='sent',"
                'message_id=excluded.message_id,sent_at=excluded.sent_at,content=excluded.content',
                (ident, first['created_at'], first['channel'], first['content'], first['message_id'], first['sent_at']))
            if ident == 'POST_CREDIT':
                db.execute('INSERT OR REPLACE INTO clues(clue_id,released,channel_id,message_id,released_at) VALUES(?,1,?,?,?)',
                           ('POST_CREDIT', first['channel_id'], first['message_id'], first['sent_at']))
            if ident in ('D1_FINCH', 'D2_END'):
                db.set_setting('recap_unlocked:' + ('1' if ident == 'D1_FINCH' else '2'), True)
        elif group == 'STORY_d1_memory':
            db.set_setting('recap_unlocked:1', True)
        db.execute('UPDATE deliveries SET settled=1 WHERE grp=?', (group,))


def queue_announcement(db, item, scheduled_at):
    """Queue a configured announcement. {vote_close} becomes a live Discord timestamp."""
    content = item['content']
    if '{vote_close}' in content:
        _, end = vote_window(db)
        content = content.replace('{vote_close}', f'<t:{int(end.timestamp())}:t>' if end else 'the stated time')
    key = item['id']
    row = db.one('SELECT status FROM announcements WHERE announcement_id=?', (key,))
    if row and row['status'] == 'sent':
        return False
    queued = delivery.queue(db, 'ANN_' + key, item['channel'], content)
    db.execute(
        "INSERT INTO announcements(announcement_id,scheduled_at,channel_name,content,status) VALUES(?,?,?,?,'queued') "
        "ON CONFLICT(announcement_id) DO UPDATE SET status='queued',content=excluded.content",
        (key, scheduled_at.isoformat(), item['channel'], content))
    return queued


# ---------- archive unlocks and roles ----------
def stage_should_be_open(db, name):
    forced = db.setting('stage_override:' + name)
    if forced is not None:
        return forced
    mission = STAGES[name]
    if name == 'final-terminal':
        # Chapter 3 is played here, so the anti-stall continuation must also open it.
        return state(db)['day'] >= 3 and prerequisite_ready(db, mission)
    return completed(db, mission)


async def sync_stages(bot):
    if not bot.live_mode or bot.test_mode:
        return
    db = bot.db
    for name in STAGES:
        wanted = bool(stage_should_be_open(db, name))
        db.set_setting('stage_open:' + name, wanted)
        locked = bool(db.setting('finale_lock', False))
        if db.setting('stage_applied:' + name) == [wanted, locked]:
            continue
        channel = find_channel(bot, name)
        if channel is None:
            alerts.raise_alert(db, 'stage:' + name, f'Cannot unlock #{name}: channel not found.')
            continue
        plan = desired_overwrites(db, name)
        try:
            for target, overwrite in build_overwrites(channel.guild, {
                    k: v for k, v in plan.items()
                    if k in ('SURVIVOR', 'INVESTIGATOR', 'ARCHIVE ACCESS', 'CLOCKKEEPER', 'NOEL WITNESS', '@bot')}).items():
                await channel.set_permissions(target, overwrite=overwrite, reason='NOEL archive progression')
        except discord.HTTPException as error:
            alerts.raise_alert(db, 'stage:' + name, f'Cannot update permissions on #{name}: {error}. Will retry.')
            continue
        db.set_setting('stage_applied:' + name, [wanted, locked])
        db.audit('scheduler', 'stage_open' if wanted else 'stage_closed', name)
        alerts.resolve(db, 'stage:' + name)


async def sync_global_lock(bot):
    """Ending B temporarily locks the public investigation channels."""
    db = bot.db
    locked = bool(db.setting('finale_lock', False))
    if not bot.live_mode or bot.test_mode or db.setting('lock_applied', False) == locked:
        return
    ok = True
    for name in sorted(INVESTIGATOR):
        channel = find_channel(bot, name)
        if channel is None:
            continue
        try:
            plan = {k: v for k, v in desired_overwrites(db, name).items() if k in ('SURVIVOR', 'INVESTIGATOR')}
            for target, overwrite in build_overwrites(channel.guild, plan).items():
                await channel.set_permissions(target, overwrite=overwrite, reason='NOEL finale channel lock')
        except discord.HTTPException as error:
            ok = False
            alerts.raise_alert(db, 'lock:' + name, f'Could not change the lock on #{name}: {error}.')
    if ok:
        db.set_setting('lock_applied', locked)


def eligible_users(db, role_name):
    """Solvers and their unit get a role at once.

    Chapter 3 is played in #final-terminal, so once the anti-stall window on the gate mission has
    passed, every enrolled investigator receives CLOCKKEEPER and nobody is left at a dead end.
    """
    users = set()
    for mission in ROLE_MISSIONS[role_name]:
        for row in db.all('SELECT user_id,team_id FROM completions WHERE mission_id=?', (mission,)):
            users.add(row['user_id'])
            if row['team_id']:
                users |= {r['user_id'] for r in db.all('SELECT user_id FROM team_members WHERE team_id=?', (row['team_id'],))}
    if (role_name == 'CLOCKKEEPER' and state(db)['day'] >= 3 and grace_elapsed(db, STAGES['final-terminal'])
            and stage_should_be_open(db, 'final-terminal')):
        users |= {r['user_id'] for r in db.all('SELECT user_id FROM participants')}
    return users


async def sync_roles(bot, guild=None):
    if not bot.live_mode or bot.test_mode:
        return
    db = bot.db
    for guild in ([guild] if guild else bot.guilds):
        for role_name in ROLE_MISSIONS:
            role = find_role(db, guild, role_name)
            users = eligible_users(db, role_name)
            if not users:
                continue
            if role is None:
                alerts.raise_alert(db, 'role:' + role_name, f'Role {role_name} is missing; progression cannot be granted.')
                continue
            for uid in sorted(users):
                if db.setting(f'role_revoked:{role_name}:{uid}', False) or db.setting(f'role_granted:{role_name}:{uid}', False):
                    continue
                try:
                    member = guild.get_member(int(uid)) or await guild.fetch_member(int(uid))
                    if role not in member.roles:
                        await member.add_roles(role, reason='NOEL story progression')
                except discord.NotFound:
                    continue
                except discord.HTTPException as error:
                    alerts.raise_alert(db, 'role:' + role_name,
                                       f'Could not grant {role_name}: {error}. Move the bot role above it. Will retry.')
                    break
                db.set_setting(f'role_granted:{role_name}:{uid}', True)
                db.audit('scheduler', 'grant_role', f'{role_name}:{uid}', 'Story progression')


# ---------- handbook ----------
def handbook_sections():
    text = (ROOT / 'docs' / 'PLAYER_HANDBOOK.md').read_text(encoding='utf-8')
    chunks = ['## ' + c.strip() if i else c.strip() for i, c in enumerate(text.split('\n## '))]
    pages, page = [], ''
    for chunk in chunks:
        if page and len(page) + len(chunk) + 2 > delivery.LIMIT:
            pages.append(page)
            page = chunk
        else:
            page = f'{page}\n\n{chunk}' if page else chunk
    return pages + [page]


def queue_handbook(db, edition=1):
    """Publish and pin the Player Handbook once per edition."""
    for number, page in enumerate(handbook_sections(), 1):
        delivery.queue(db, f'HANDBOOK_{edition}_{number}', 'noel-announcements', page, pin=True)


# Sections left out of the Discord copy: answer keys, clue contents, NPC scripts and ending scripts stay in the file.
STAFF_FILE_ONLY = ('5.', '6.', '8.', '9.', '16.')


def staff_manual_sections():
    """The staff-only Discord edition of docs/STAFF_MANUAL.md: how the event runs, without answer keys."""
    import re
    text = (ROOT / 'docs' / 'STAFF_MANUAL.md').read_text(encoding='utf-8')
    head, *parts = text.split('\n## ')
    kept = [p for p in parts if not p.startswith(STAFF_FILE_ONLY)]
    intro = ('# \U0001F512 NOEL STAFF GUIDE\n**Staff only.** How the event runs and what to do when something goes wrong. '
             'Answer keys, clue contents, NPC scripts and ending scripts are deliberately not posted here: '
             'they are in `docs/STAFF_MANUAL.md` on the bot host. Rehearse on a test server first.')
    blocks = [intro] + ['## ' + p.strip() for p in kept]
    lines = []
    for block in blocks:
        for line in block.split('\n'):
            if line.startswith('|'):
                if re.fullmatch(r'[|\s:-]+', line):
                    continue
                line = '\u2022 ' + ' \u00b7 '.join(c.strip() for c in line.strip('|').split('|'))
            lines.append(line)
        lines.append('')
    pages, page = [], ''
    for line in lines:
        while len(line) > delivery.LIMIT:
            cut = line.rfind(' ', 0, delivery.LIMIT) or delivery.LIMIT
            line, rest = line[:cut], line[cut:].strip()
            pages, page = (pages + [page], '') if page else (pages, '')
            pages.append(line)
            line = rest
        if len(page) + len(line) + 1 > delivery.LIMIT:
            pages.append(page.strip())
            page = ''
        page += line + '\n'
    if page.strip():
        pages.append(page.strip())
    return [x for x in pages if x]


def queue_staff_manual(db, edition=1):
    """Post and pin the staff guide in the private #staff-manual channel, once per edition."""
    for number, page in enumerate(staff_manual_sections(), 1):
        delivery.queue(db, f'STAFFMANUAL_{edition}_{number}', 'staff-manual', page, pin=True)


async def pump(bot):
    """Everything that must follow any state change, in a safe order."""
    if not bot.live_mode or bot.test_mode:
        return
    db = bot.db
    await sync_stages(bot)
    queue_story(db)
    await delivery.flush(bot)
    settle(db)
    await sync_roles(bot)
    await sync_global_lock(bot)
    await alerts.flush(bot)


def shift_timers(db, delta):
    """Pausing must freeze hint and anti-stall timers as well as the event clock."""
    rows = db.all("SELECT key,value FROM settings WHERE key LIKE 'started:%' OR key LIKE 'auto_hint_last_sent:%' "
                  "OR key LIKE 'schedule_override:%'")
    for row in rows:
        value = db.setting(row['key'])
        if value:
            moved = datetime.fromisoformat(value)
            if moved.tzinfo is None:
                moved = moved.replace(tzinfo=clock.TIMEZONE)
            db.set_setting(row['key'], (moved + delta).isoformat())
