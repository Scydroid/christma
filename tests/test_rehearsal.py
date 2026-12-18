"""Offline six-day rehearsal: the real bot and cogs against tests/fake_discord.py on a virtual clock.

It runs in a subprocess so the stand-in 'discord' module and test settings never leak into other tests.
It does NOT prove behaviour on real Discord.
"""
import asyncio
import inspect
import os
import subprocess
import sys
import tempfile
import traceback
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RehearsalTest(unittest.TestCase):
    def test_six_day_rehearsal(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(
                os.environ, DATABASE_PATH=f'{tmp}/boot.sqlite3', BACKUP_DIR=f'{tmp}/backups', LOG_DIR=f'{tmp}/logs',
                TEST_MODE='false', LIVE_MODE='true', GUILD_ID='0', EVENT_DAY_MINUTES='1440',
                FINALE_TIMING='operational', AUTO_CONTINUE_HOURS='12', MISSED_GRACE_SECONDS='300', NO_VOTE_ENDING='HOLD',
                ANSWER_COOLDOWN_SECONDS='5', MAX_TEAM_SIZE='6', ALLOW_VOTE_CHANGES='false',
                VOTE_TOTALS_HIDDEN='true', EXCLUDED_VOTE_USER_IDS='', EVENT_DIRECTOR_ROLE='EVENT DIRECTOR',
                EVENT_STAFF_ROLE='EVENT STAFF', PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
            result = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--run', tmp], env=env,
                                    cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=900)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr[-8000:])


def run(tmp):
    sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
    import fake_discord as fake
    fake.install()
    import logging
    import bot as bot_module
    import services.clock
    from cogs.registration import EnrolView
    from services import delivery, story
    from services.content import ANNOUNCEMENTS, CLUES, MISSIONS, load
    from services.database import Database
    from services.permissions import CHANNELS

    logging.getLogger().handlers = [h for h in logging.getLogger().handlers if isinstance(h, logging.FileHandler)]
    STORY = load('story.json')['posts']
    ENDINGS = load('endings.json')
    START = datetime(2026, 12, 19, 18, 0, tzinfo=services.clock.TIMEZONE)
    NOW = [START]
    services.clock.now = lambda: NOW[0]
    CORE = [m for m in MISSIONS if m != 'd3_override']

    def at(days=0, hours=0, minutes=0):
        return START + timedelta(days=days, hours=hours, minutes=minutes)

    class World:
        def __init__(self, name):
            self.path = Path(tmp) / f'{name}.sqlite3'

        async def create(self, players=8, setup=True, start=True):
            NOW[0] = START
            self.guild = fake.Guild()
            self.director = self.guild.add_member('Director', administrator=True)
            self.players = [self.guild.add_member(f'Player{n}') for n in range(players)]
            await self.boot()
            if setup:
                await self.setup_server()
            if start:
                await self.call('EventTools', 'start_event', self.director)
                await self.tick()
                view = EnrolView(self.bot)
                clicks = [self.ix(p) for p in self.players]
                await asyncio.gather(*(view.enrol(click, None) for click in clicks))
                assert all('Enrolment confirmed' in c.text for c in clicks), [c.text for c in clicks]
            return self

        async def boot(self):
            self.bot = bot_module.NoelBot()
            self.bot.db.close()
            self.bot.db = Database(self.path)
            self.bot.test_mode, self.bot.live_mode, self.bot.guilds = False, True, [self.guild]
            await self.bot.setup_hook()
            await self.bot.cogs['SchedulerCog'].on_ready()

        async def restart(self):
            self.bot.db.close()
            await self.boot()

        async def setup_server(self):
            preview = await self.call('EventTools', 'setup_preview', self.director)
            view = preview.replies[-1][1]['view']
            click = self.ix(self.director)
            await view.confirm(click, None)
            assert 'Setup complete' in click.text and 'FAILED' not in click.text, click.text

        @property
        def db(self):
            return self.bot.db

        def channel(self, name):
            return fake.utils_get(self.guild.text_channels, name=name)

        def ix(self, user, channel=None):
            return fake.Interaction(user, self.channel(channel) if channel else None, NOW[0].astimezone(timezone.utc))

        async def call(self, cog, method, actor, /, *args, channel=None, **kwargs):
            interaction = self.ix(actor, channel)
            await getattr(self.bot.cogs[cog], method)(interaction, *args, **kwargs)
            NOW[0] += timedelta(seconds=10)
            return interaction

        async def tick(self):
            await self.bot.cogs['SchedulerCog'].tick()

        async def until(self, target, step=240, agent=None):
            while NOW[0] < target:
                NOW[0] = min(NOW[0] + timedelta(seconds=step), target)
                await self.tick()
                if agent:
                    await agent(self)

        def posts(self, fragment, channel=None):
            channels = [self.channel(channel)] if channel else self.guild.text_channels
            return [m for c in channels for m in c.messages if fragment in m.content]

        def everything_public(self):
            return [m for c in self.guild.text_channels if c.name not in
                    ('staff-manual', 'noel-control-room', 'incident-management', 'staff-evidence-log', 'npc-operations') for m in c.messages]

        def status(self, announcement):
            row = self.db.one('SELECT status FROM announcements WHERE announcement_id=?', (announcement,))
            return row['status'] if row else None

        def alert_keys(self):
            return [r['key'] for r in self.db.all('SELECT key FROM alerts')]

        def done(self, mission):
            return story.completed(self.db, mission)

        def team_of(self, member):
            return self.db.one('SELECT team_id FROM team_members WHERE user_id=?', (str(member.id),))['team_id']

        def pair(self):
            first = self.players[0]
            second = next(p for p in self.players[1:] if self.team_of(p) == self.team_of(first))
            return first, second

    def solver(skip=(), delay=20):
        """Two team-mates play: record released evidence, then solve each posted mission after `delay` minutes."""
        async def agent(world):
            from services.event_logic import mission_available
            db, (first, second) = world.db, world.pair()
            for clue in CLUES:
                cid = clue['clue_id']
                if not story.clue_released(db, cid):
                    continue
                for member in (first, second):
                    if db.one('SELECT 1 FROM discoveries WHERE clue_id=? AND user_id=?', (cid, str(member.id))):
                        continue
                    assert world.channel(clue['channel']).allows(member, 'view_channel'), f'{cid} is not visible'
                    reply = await world.call('HuntCog', 'discover', member, cid, channel=clue['channel'])
                    assert 'recorded' in reply.text, (cid, reply.text)
            for mid, mission in MISSIONS.items():
                if mid in skip or world.done(mid) or not mission_available(db, mid):
                    continue
                if not delivery.group_sent(db, 'MISSION_POST_' + mid):
                    continue
                if NOW[0] < datetime.fromisoformat(db.setting('started:' + mid)) + timedelta(minutes=delay):
                    continue
                if mid == 'd3_override' and not db.one('SELECT 1 FROM discoveries WHERE clue_id=? AND user_id=?',
                                                       ('D3_ORNAMENTS', str(first.id))):
                    continue
                channel = world.channel(mission['channel'])
                assert channel.allows(first, 'view_channel') and channel.allows(first, 'send_messages'), \
                    f'{mid}: solver cannot use #{mission["channel"]}'
                answers = ['MEMORY', 'ANNA'] if mid == 'd2_anna' else [mission['accepted'][0]]
                for answer in answers:
                    reply = await world.call('MissionCog', 'answer', first, mid, answer, channel=mission['channel'])
                assert world.done(mid), (mid, reply.text)
        return agent

    async def cast(world, choices):
        from services.event_clock import vote_window
        opens, _ = vote_window(world.db)
        await world.until(opens + timedelta(minutes=2), agent=None)
        for member, choice in zip(world.players, choices):
            reply = await world.call('FinaleCog', 'vote', member, choice)
            assert 'recorded' in reply.text, reply.text

    def ending_posts(world, branch):
        return world.posts(ENDINGS[branch][0][:60], 'noel-announcements')

    def assert_clean(world):
        bad = [k for k in world.alert_keys() if k.startswith(('command:', 'scheduler', 'progression'))]
        assert not bad, bad
        assert all(len(m.content) <= 2000 for c in world.guild.text_channels for m in c.messages)

    # ------------------------------------------------------------------ scenarios
    async def full_story():
        w = await World('full').create(setup=False, start=False)
        w.bot.test_mode = True
        reply = await w.call('EventTools', 'start_event', w.director)
        await w.tick()
        assert 'Dry-run' in reply.text and not w.guild.text_channels
        w.bot.test_mode = False
        await w.setup_server()
        await w.setup_server()
        assert sorted(c.name for c in w.guild.text_channels) == sorted(CHANNELS), 'setup must not duplicate channels'
        outsider = w.players[0]
        assert w.channel('noel-announcements').allows(outsider, 'view_channel')
        assert not w.channel('noel-announcements').allows(outsider, 'send_messages')
        assert not w.channel('noel-control-room').allows(outsider, 'view_channel')
        assert all(c.allows(w.guild.me, 'send_messages') for c in w.guild.text_channels)

        await w.call('EventTools', 'start_event', w.director)
        again = await w.call('EventTools', 'start_event', w.director)
        assert 'already' in again.text
        await w.tick()
        pages = story.handbook_sections()
        assert all(len(p) <= 2000 for p in pages)
        pinned = [m for m in w.channel('noel-announcements').messages if m.pinned]
        assert len(pinned) == len(pages) and pinned[0].content.startswith('# 📜'), len(pinned)
        assert len([m for m in w.channel('noel-announcements').messages if m.view]) == 1
        for secret in ('REMEMBER ANNA', 'KCOLC', 'THE LAST', 'ELIAS VOSS', 'ECHO-47'):
            assert secret not in '\n'.join(pages).upper(), secret

        view = EnrolView(w.bot)
        clicks = [w.ix(p) for p in w.players]
        await asyncio.gather(*(view.enrol(c, None) for c in clicks), view.enrol(w.ix(w.players[0]), None))
        sizes = sorted(r['n'] for r in w.db.all('SELECT COUNT(*) n FROM participants GROUP BY team_id'))
        assert sizes == [2, 6], sizes
        assert all({'SURVIVOR', 'INVESTIGATOR'} <= {r.name for r in p.roles} for p in w.players)
        first, second = w.pair()
        for name in ('archive-01', 'archive-02', 'final-terminal'):
            assert not w.channel(name).allows(first, 'view_channel'), name
        assert not w.posts('**EVIDENCE ID:'), 'no clue before its scheduled moment'

        agent = solver(skip=('d3_override',), delay=50)
        # A refused image post is alerted, retried and posted exactly once.
        await w.until(at(minutes=16), agent=agent)
        w.channel('evidence-board').errors.append(fake.HTTPException('503 Service Unavailable'))
        w.channel('evidence-board').errors.append(fake.HTTPException('503 Service Unavailable'))
        await w.until(at(hours=2), agent=agent)
        assert any(k.startswith('delivery:') for k in w.alert_keys())
        assert w.posts('NOEL STAFF ALERT', 'noel-control-room')
        left = [tuple(r) for r in w.db.all("SELECT key,channel,status,attempts,last_error FROM deliveries WHERE status!='sent'")]
        assert not left, left
        assert w.posts('PROGRESSIVE HINT 3/3'), 'hint ladder'

        await w.until(at(days=1), agent=agent)
        await w.restart()
        count = len(w.everything_public())
        await w.tick()
        assert len(w.everything_public()) == count, 'a restart must not repost'

        # Pause for 30 hours: nothing posts, nothing is lost.
        await w.until(at(days=2, hours=1), agent=agent)
        await w.call('EventTools', 'pause', w.director)
        frozen = len(w.everything_public())
        await w.until(NOW[0] + timedelta(hours=30), step=3600)
        assert len(w.everything_public()) == frozen
        await w.call('EventTools', 'resume', w.director)
        shift = timedelta(hours=30)

        # An unknown send outcome is never resent without staff.
        from services.event_clock import due_at
        recording = next(a for a in ANNOUNCEMENTS if a['id'] == 'D2_RECORDING')
        await w.until(due_at(w.db, recording) - timedelta(seconds=30), agent=agent)
        w.channel('emergency-broadcast').errors.append(TimeoutError('no response'))
        await w.until(NOW[0] + timedelta(minutes=30), agent=agent)
        row = w.db.one("SELECT status FROM deliveries WHERE key='ANN_D2_RECORDING'")
        assert row['status'] == 'review_required' and not w.posts('A LITTLE CHRISTMAS REMINDER'), dict(row)
        await w.call('EventTools', 'retry', w.director, 'ANN_D2_RECORDING', 'retry')
        await w.tick()
        assert len(w.posts('A LITTLE CHRISTMAS REMINDER')) == 1 and w.status('D2_RECORDING') == 'sent'

        await w.until(at(days=5) + shift, agent=agent)
        assert all(w.done(m) for m in CORE), [m for m in CORE if not w.done(m)]
        names = {r.name for r in first.roles}
        assert {'ARCHIVE ACCESS', 'CLOCKKEEPER', 'NOEL WITNESS'} <= names, names
        assert {'ARCHIVE ACCESS', 'CLOCKKEEPER'} <= {r.name for r in second.roles}, 'team-mates unlock too'
        for name in ('archive-01', 'archive-02', 'final-terminal'):
            assert w.channel(name).allows(first, 'view_channel'), name
        released = {r['clue_id']: r['released_at'] for r in w.db.all('SELECT * FROM clues WHERE released=1')}
        solved = {r['mission_id']: r['created_at'] for r in w.db.all('SELECT * FROM completions')}
        for clue in CLUES:
            cid = clue['clue_id']
            if cid == 'POST_CREDIT':
                continue
            assert len(w.posts(f'EVIDENCE ID: {cid}**', clue['channel'])) == 1, cid
            assert len(w.posts(f'EVIDENCE ID: {cid}**')) == 1, cid
            if clue.get('gate'):
                assert datetime.fromisoformat(released[cid]) >= datetime.fromisoformat(solved[clue['gate']]), cid
        images = sorted(m.file.filename for m in w.channel('evidence-board').messages if m.file)
        assert images == ['bellwether_47_photo.png', 'bellwether_47_remember_anna_overlay.png',
                          'noel_house_illustration.png'], images
        assert w.channel('investigation-room').topic == 'BELLWETHER / 47 / 12 / 25'
        joined = '\n'.join(m.content for m in w.everything_public())
        for post in STORY:
            assert len(w.posts(post['text'].split('\n')[0] + '\n' if '\n' in post['text'] else post['text'])) >= 1, post['id']
            assert delivery.group_sent(w.db, 'STORY_' + post['id']), post['id']
        assert len(w.posts('RECOVERED KEY: DAY I IDENTIFIER: ECHO-47', 'emergency-broadcast')) == 1
        assert 'You have found the first memory.' in joined

        await cast(w, ['B', 'B', 'A'])
        change = await w.call('FinaleCog', 'vote', w.players[0], 'A')
        assert 'disabled' in change.text
        sealed = await w.call('FinaleCog', 'vote_status', w.players[0])
        assert 'sealed' in sealed.text
        early = await w.call('FinaleCog', 'finalize', w.director, 'A')
        assert 'scheduled' in early.text and not ending_posts(w, 'A')
        await w.until(at(days=6) + shift - timedelta(minutes=1))
        assert not w.db.setting('finale_branch')
        await w.until(at(days=6, minutes=2) + shift)
        assert w.db.setting('finale_branch') == 'B' and len(ending_posts(w, 'B')) == 1 and not ending_posts(w, 'A')
        closing = ENDINGS['B'][1][:40]
        order = [m.content for m in w.channel('noel-announcements').messages]
        assert next(i for i, c in enumerate(order) if ENDINGS['B'][0][:60] in c) < \
            next(i for i, c in enumerate(order) if closing in c)
        assert not w.channel('evidence-board').allows(first, 'send_messages'), 'ending B locks channels'
        gift = w.posts('A thank-you from the NOEL team', 'noel-announcements')
        assert len(gift) == 1 and gift[0].file and gift[0].file.filename == 'christmas_tree.gif', 'reward GIF posts once, after the ending'
        assert w.channel('noel-announcements').messages.index(gift[0]) > w.channel('noel-announcements').messages.index(w.posts(ENDINGS['B'][1][:40], 'noel-announcements')[0])
        late = await w.call('MissionCog', 'answer', first, 'd3_override', 'REMEMBER ANNA', channel='final-terminal')
        assert 'ended' in late.text
        await w.restart()
        await w.until(at(days=6, minutes=10) + shift)
        assert len(ending_posts(w, 'B')) == 1
        twice = await w.call('FinaleCog', 'finalize', w.director, 'A')
        assert 'already' in twice.text
        await w.call('EventTools', 'unlock_channels', w.director)
        assert w.channel('evidence-board').allows(first, 'send_messages')
        await w.until(at(days=6, hours=6, minutes=20) + shift)
        assert len(w.posts('THE TWELFTH BELL WAS NEVER BUILT', 'emergency-broadcast')) >= 1
        assert w.status('POST_CREDIT') == 'sent' and story.clue_released(w.db, 'POST_CREDIT')
        assert all(w.status(a['id']) == 'sent' for a in ANNOUNCEMENTS), \
            {a['id']: w.status(a['id']) for a in ANNOUNCEMENTS if w.status(a['id']) != 'sent'}
        for a in ANNOUNCEMENTS:
            if a['id'] not in ('D3_FINALE', 'D3_VOTE'):
                assert len(w.posts(a['content'].split('\n')[0] + a['content'][len(a['content'].split('\n')[0]):][:80])) == 1, a['id']

        # Scores: individual and team ledgers stay separate.
        team = w.team_of(first)
        ledger = w.db.one('SELECT SUM(points) n FROM scores WHERE team_id=? AND user_id IS NULL', (team,))['n']
        assert w.db.team_score(team) == ledger and w.db.team_ranking(1)[0]['score'] == ledger

        # Winners: a role failure is reported, repaired on re-run, and the standings post once.
        blocked = fake.Role('MASTER DETECTIVE', 500)
        w.guild.roles.append(blocked)
        await w.call('EventTools', 'award', w.director, second, 'Best Team Player', 'carried the whole unit')
        result = await w.call('EventTools', 'publish_winners', w.director)
        assert 'failed' in result.text and 'award_roles' in w.alert_keys(), result.text
        blocked.position = 50
        result = await w.call('EventTools', 'publish_winners', w.director)
        assert 'All award roles assigned' in result.text, result.text
        assert 'MASTER DETECTIVE' in {r.name for r in first.roles}
        assert 'BEST TEAM PLAYER' in {r.name for r in second.roles}
        assert len(w.posts('FINAL RECOGNITION')) == 1
        assert_clean(w)

    async def override_beats_vote():
        w = await World('override').create()
        await w.until(at(days=5, hours=19), agent=solver(delay=5))
        assert w.done('d3_override'), 'override reachable in normal play'
        await cast(w, ['B', 'B', 'B'])
        await w.until(at(days=6) - timedelta(seconds=30))
        NOW[0] = at(days=6)
        await asyncio.gather(w.tick(), w.call('FinaleCog', 'finalize', w.director, 'B'))
        await w.tick()
        assert w.db.setting('finale_branch') == 'A'
        assert len(ending_posts(w, 'A')) == 1 and not ending_posts(w, 'B')
        assert w.channel('evidence-board').allows(w.players[0], 'send_messages')
        assert_clean(w)

    async def total_stall_and_no_votes():
        w = await World('stall').create(players=3)
        await w.until(at(days=5, hours=12))
        assert not w.db.all('SELECT 1 FROM completions')
        for player in w.players:
            assert w.channel('final-terminal').allows(player, 'view_channel'), 'nobody left at a dead end'
            assert not w.channel('archive-01').allows(player, 'view_channel')
        await w.until(at(days=6, hours=2))
        assert not w.db.setting('finale_branch') and not ending_posts(w, 'A') and not ending_posts(w, 'B')
        assert w.status('D3_FINALE') == 'awaiting_tiebreak' and 'finale_blocked' in w.alert_keys()
        reply = await w.call('FinaleCog', 'finalize', w.director)
        assert 'no votes' in reply.text
        denied = await w.call('FinaleCog', 'finalize', w.players[0], 'A')
        assert 'Director only' in denied.text
        await w.call('FinaleCog', 'finalize', w.director, 'B')
        assert len(ending_posts(w, 'B')) == 1
        assert_clean(w)

    async def tie():
        w = await World('tie').create(players=4)
        await w.until(at(days=5, hours=19))
        await cast(w, ['A', 'B', 'B', 'A'])
        await w.until(at(days=6, minutes=2))
        assert w.db.setting('finale_branch') == 'A' and 'finale_tie' in w.alert_keys()
        assert len(ending_posts(w, 'A')) == 1
        assert_clean(w)

    async def finale_waits_for_open_vote():
        w = await World('window').create(players=2)
        await w.until(at(days=5, hours=19))
        await w.call('EventTools', 'reschedule', w.director, 'D3_VOTE', '2026-12-25T17:55', 'late community vote')
        await w.until(at(days=5, hours=23, minutes=56))
        await w.call('FinaleCog', 'vote', w.players[0], 'B')
        await w.until(at(days=6, minutes=5))
        assert not w.db.setting('finale_branch') and w.status('D3_FINALE') == 'awaiting_vote'
        await w.until(at(days=6, minutes=20))
        assert w.db.setting('finale_branch') == 'B'
        assert_clean(w)

    async def offline_recovery():
        w = await World('offline').create(players=3)
        await w.until(at(hours=1))
        NOW[0] = at(days=2, hours=12)
        await w.restart()
        await w.tick()
        await w.tick()
        assert w.status('STAGE_2_OPEN') == 'missed' and not w.posts('STAGE II')
        assert 'missed:STAGE_2_OPEN' in w.alert_keys()
        assert w.db.one('SELECT day FROM event_state WHERE id=1')['day'] == 2, 'chapters still advance'
        early = await w.call('EventTools', 'publish', w.director, 'STAGE_6_OPEN')
        assert 'future chapter' in early.text and not w.posts('STAGE VI ·')
        await w.call('EventTools', 'publish', w.director, 'STAGE_2_OPEN')
        await w.call('EventTools', 'publish', w.director, 'STAGE_2_OPEN')
        assert len(w.posts('STAGE II ·')) == 1, 'manual publish exactly once'
        await w.call('EventTools', 'resolve_announcement', w.director, 'D1_BELLS', 'skipped', 'no longer relevant')
        await w.tick()
        assert w.status('D1_BELLS') == 'skipped'
        NOW[0] = at(days=7)
        await w.restart()
        for _ in range(3):
            await w.tick()
        assert not w.db.setting('finale_branch') and w.status('D3_FINALE') == 'missed'
        await w.call('FinaleCog', 'finalize', w.director, 'A')
        assert len(ending_posts(w, 'A')) == 1
        assert_clean(w)

    async def failures_and_controls():
        w = await World('failures').create(players=3)
        board = w.channel('noel-announcements')
        board.errors.extend(fake.Forbidden('Missing Permissions') for _ in range(delivery.MAX_ATTEMPTS))
        await w.until(at(minutes=22), step=60)
        tries = w.db.one("SELECT attempts,status FROM deliveries WHERE key='ANN_D1_PHOTO'")
        assert tuple(tries) == (2, 'failed'), tuple(tries)  # retries back off instead of hammering Discord
        await w.until(at(hours=1), step=60)
        row = w.db.one("SELECT key,status FROM deliveries WHERE status='dead'")
        assert row, ([tuple(r) for r in w.db.all('SELECT key,channel,status,attempts FROM deliveries')], len(board.errors))
        await w.call('EventTools', 'retry', w.director, row['key'], 'retry')
        await w.tick()
        assert w.db.one('SELECT status FROM deliveries WHERE key=?', (row['key'],))['status'] == 'sent'
        # Mid-send crash.
        w.db.execute("UPDATE deliveries SET status='sending' WHERE key=?", (row['key'],))
        await w.restart()
        assert w.db.one('SELECT status FROM deliveries WHERE key=?', (row['key'],))['status'] == 'review_required'
        await w.call('EventTools', 'retry', w.director, row['key'], 'sent')
        # Pin failure.
        board.pin_error = True
        await w.call('EventTools', 'handbook', w.director)
        assert any(k.startswith('pin:') for k in w.alert_keys())
        # A crashing tick is reported and the next one still works.
        scheduler = w.bot.cogs['SchedulerCog']
        original = scheduler.tick

        async def broken():
            raise RuntimeError('boom')
        scheduler.tick = broken
        await scheduler.loop()
        assert 'scheduler_error' in w.alert_keys() and w.posts('boom', 'noel-control-room')
        scheduler.tick = original
        await scheduler.loop()
        assert w.db.setting('scheduler_failures') == 0
        # Paused NPC: transmission held, then released.
        await w.call('NPCCog', 'pause', w.director, 'Mara Vale', True)
        w.db.execute("INSERT INTO completions(mission_id,user_id,created_at) VALUES('d2_anna','1','x')")
        await w.tick()
        assert 'npc_held:d2_anna' in w.alert_keys() and not delivery.exists(w.db, 'STORY_d2_anna')
        await w.call('NPCCog', 'pause', w.director, 'Mara Vale', False)
        await w.tick()
        assert delivery.group_sent(w.db, 'STORY_d2_anna')
        # Wrong Caroler accusation returns the script's answer.
        w.db.execute("UPDATE event_state SET day=2 WHERE id=1")
        w.db.set_setting('prerequisite_override:d2_caroler', True)
        reply = await w.call('MissionCog', 'answer', w.players[0], 'd2_caroler', 'Dr Wren', channel='interrogation-room')
        assert ENDINGS['caroler_wrong'][:40] in reply.text, reply.text
        # Command failures reach staff.
        interaction = w.ix(w.players[0])
        await w.bot.on_command_failure(interaction, ValueError('broken command'))
        assert 'alerted' in interaction.text and any(k.startswith('command:') for k in w.alert_keys())

    PUBLIC_COMMANDS = {
        'MissionCog': {'answer', 'hint', 'leaderboard', 'profile'}, 'HuntCog': {'status', 'discover', 'submit'},
        'TeamCog': {'create', 'invite', 'join', 'leave', 'info', 'leaderboard'},
        'NPCCog': {'mara', 'elias', 'finch', 'caroler', 'wren', 'anna'}, 'FinaleCog': {'vote', 'vote_status'},
        'EventTools': {'event_time', 'start_here', 'progress', 'recap', 'rules', 'help', 'read_handbook', 'report'},
    }

    def commands_of(world):
        for cog_name, cog in world.bot.cogs.items():
            for method, func in vars(type(cog)).items():
                if hasattr(func, 'command_options'):
                    yield cog_name, method, func

    def arguments(world, func):
        values = {
            'user': world.players[1], 'points': 5, 'reason': 'a sufficiently long reason', 'mission_id': 'd1_photo',
            'level': 1, 'announcement_id': 'D1_BELLS', 'day': 1, 'approved': True, 'enabled': False, 'hidden': True,
            'key': 'nothing', 'action': 'skipped', 'role_name': 'SURVIVOR', 'channel_name': 'archive-01',
            'local_datetime': '2026-12-20T20:00', 'award_name': 'Best Theorist', 'clue_id': 'D1_PHOTO_NAMES',
            'npc': 'Mara Vale', 'mode': 'automated', 'branch': 'opening', 'message': 'A staff line.', 'paused': False,
            'details': 'something is broken', 'codeword': 'open', 'answer': 'wrong', 'choice': 'A', 'topic': 'opening',
            'name': 'Unit X', 'team_id': 1,
        }
        parameters = list(inspect.signature(func).parameters.values())[2:]
        return {p.name: values[p.name] for p in parameters if p.name in values or p.default is p.empty}

    async def invoke(world, cog, method, user, kwargs):
        if method in ('speak_branch', 'speak'):
            kwargs = dict(kwargs, channel_name='emergency-broadcast')
        return await world.call(cog, method, user, **kwargs)

    def snapshot(world):
        posts = sum(len(c.messages) for c in world.guild.text_channels)
        roles = sorted((m.id, tuple(sorted(r.name for r in m.roles))) for m in world.guild.members.values())
        perms = sorted((c.name, str(sorted((t.name if hasattr(t, 'name') else t.display_name, str(o.permissions))
                                           for t, o in c.overwrites.items()))) for c in world.guild.text_channels)
        return posts, roles, perms, len(world.guild.roles)

    def dump(world):
        return [line for line in world.db.conn.iterdump()]

    async def permissions_and_smoke():
        w = await World('commands').create(players=3)
        await w.until(at(hours=2))
        participant = w.players[0]
        before_db, before_guild = dump(w), snapshot(w)
        staff_only = [(c, m, f) for c, m, f in commands_of(w) if m not in PUBLIC_COMMANDS.get(c, set())]
        assert len(staff_only) > 40, len(staff_only)
        for cog, method, func in staff_only:
            reply = await invoke(w, cog, method, participant, arguments(w, func))
            text = reply.text.lower()
            assert 'only' in text or 'access required' in text, (cog, method, reply.text)
            assert not any(a in reply.text for a in ('KCOLC', 'REMEMBER ANNA')), (cog, method)
        assert dump(w) == before_db and snapshot(w) == before_guild, 'a participant changed something'
        failures = []
        for user in (participant, w.director):
            for cog, method, func in commands_of(w):
                if user is w.director or method in PUBLIC_COMMANDS.get(cog, set()):
                    NOW[0] += timedelta(seconds=30)
                    try:
                        reply = await invoke(w, cog, method, user, arguments(w, func))
                        assert reply.replies, 'no reply'
                    except Exception:
                        failures.append(f'{cog}.{method}: {traceback.format_exc(limit=-2)}')
        assert not failures, '\n'.join(failures)

    async def dry_run_changes_nothing():
        w = await World('dry').create(players=3)
        await w.until(at(hours=1))
        w.bot.test_mode = True
        newcomer = w.guild.add_member('Late')
        before = snapshot(w)
        for cog, method, func in commands_of(w):
            if method in PUBLIC_COMMANDS.get(cog, set()) and method != 'start_here':
                continue
            NOW[0] += timedelta(seconds=30)
            await invoke(w, cog, method, w.director, arguments(w, func))
        click = w.ix(newcomer)
        await EnrolView(w.bot).enrol(click, None)
        await w.until(at(days=1))
        after = snapshot(w)
        assert after[0] == before[0], [m.content[:80] for c in w.guild.text_channels for m in c.messages][-8:]
        assert after[1:] == before[1:], [(a, b) for x, y in zip(before[1:3], after[1:3]) for a, b in zip(x, y) if a != b] + [before[3], after[3]]

    scenarios = [full_story, override_beats_vote, total_stall_and_no_votes, tie, finale_waits_for_open_vote,
                 offline_recovery, failures_and_controls, permissions_and_smoke, dry_run_changes_nothing]

    async def main():
        failed = 0
        for scenario in scenarios:
            try:
                await scenario()
                print('PASS', scenario.__name__, flush=True)
            except Exception:
                failed += 1
                print('FAIL', scenario.__name__, flush=True)
                print(traceback.format_exc(limit=-8), flush=True)
        return failed

    return asyncio.run(main())


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--run':
        sys.exit(1 if run(sys.argv[2]) else 0)
    unittest.main()
