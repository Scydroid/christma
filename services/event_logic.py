from services.content import MISSIONS, load
from datetime import datetime
from services import clock
from config import TIMEZONE, AUTO_CONTINUE_HOURS, EVENT_DAY_MINUTES

def prerequisite_ready(db, mission_id, now=None):
    """Allow a timed continuation without ever recording a false completion."""
    if db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1', (mission_id,)):
        return True
    opened = db.setting('started:' + mission_id)
    if not opened:
        return False
    try:
        start = datetime.fromisoformat(opened)
        if start.tzinfo is None:
            start = start.replace(tzinfo=TIMEZONE)
        now = now or clock.now()
        grace_seconds = AUTO_CONTINUE_HOURS * 3600 * (EVENT_DAY_MINUTES / 1440)
        if (now - start).total_seconds() >= grace_seconds:
            db.set_setting('auto_continue:' + mission_id, True)
            return True
    except (TypeError, ValueError):
        return False
    return False

def grace_elapsed(db, mission_id, now=None):
    """True once the anti-stall window has passed since a mission opened, solved or not."""
    opened = db.setting('started:' + mission_id)
    if not opened:
        return False
    start = datetime.fromisoformat(opened)
    if start.tzinfo is None:
        start = start.replace(tzinfo=TIMEZONE)
    return ((now or clock.now()) - start).total_seconds() >= AUTO_CONTINUE_HOURS * 3600 * (EVENT_DAY_MINUTES / 1440)

def mission_available(db, mission_id):
    m = MISSIONS.get(mission_id)
    if not m:
        return False
    state = db.one('SELECT day,status FROM event_state WHERE id=1')
    if not state or state['status'] != 'active' or state['day'] < m['day']:
        return False
    if m.get('requires_staff_approval') and not db.setting('mission_approved:' + mission_id, False):
        return False
    if db.setting('prerequisite_override:' + mission_id, False):
        return True
    return all(prerequisite_ready(db, p) for p in m.get('prerequisites', []))

def unlock_day(db, day):
    # Never reopen a paused or finished event, and never move back to an earlier chapter.
    if db.one('SELECT status FROM event_state WHERE id=1')['status'] in ('paused','completed'): return
    db.execute("UPDATE event_state SET day=MAX(day,?),status='active' WHERE id=1",(day,))
    for mid,m in MISSIONS.items():
        if m['day']==day and not m.get('prerequisites'):
            db.execute("INSERT OR IGNORE INTO missions(mission_id,status) VALUES(?, 'active')",(mid,))
            if db.setting('started:'+mid) is None: db.set_setting('started:'+mid,clock.stamp())
    update_unlocks(db)

def update_unlocks(db):
    for mid,m in MISSIONS.items():
        if db.setting('prerequisite_override:'+mid,False) or all(prerequisite_ready(db,p) for p in m.get('prerequisites',[])):
            state=db.one('SELECT day,status FROM event_state WHERE id=1')
            if state and state['status']=='active' and state['day']>=m['day'] and (not m.get('requires_staff_approval') or db.setting('mission_approved:'+mid,False)):
                db.execute("INSERT INTO missions(mission_id,status) VALUES(?, 'active') ON CONFLICT(mission_id) DO UPDATE SET status=CASE WHEN missions.status='completed' THEN 'completed' ELSE 'active' END",(mid,))
                if db.setting('started:'+mid) is None: db.set_setting('started:'+mid,clock.stamp())

def award_completion_bonuses(db, user_id, team_id=None):
    """Award the canon three-day completion bonus once after all core missions are done."""
    required = {
        1: {'d1_photo', 'd1_bells', 'd1_resident', 'd1_noel', 'd1_memory'},
        2: {'d2_house', 'd2_open', 'd2_caroler', 'd2_clock', 'd2_anna'},
        3: {'d3_name', 'd3_sentence'},
    }
    uid = str(user_id)
    completed = {r['mission_id'] for r in db.all('SELECT mission_id FROM completions WHERE user_id=?', (uid,))}
    if set.union(*required.values()).issubset(completed):
        db.add_score(user_id=uid, points=150, reason='Completed all three story days', source_key=f'complete-three-days:user:{uid}')
    if team_id:
        rows = db.all('SELECT DISTINCT mission_id FROM completions WHERE team_id=?', (team_id,))
        team_completed = {r['mission_id'] for r in rows}
        if set.union(*required.values()).issubset(team_completed):
            db.add_score(team_id=team_id, points=150, reason='Team completed all three story days', source_key=f'complete-three-days:team:{team_id}')


def ending_text(branch):
    """Exact script text (see tools/extract_canon.py)."""
    return '\n\n'.join(load('endings.json')['A' if branch == 'A' else 'B'])

ANNOUNCEMENT_PREREQUISITES = {
    'D1_BELLS': ('d1_photo',),
    'D1_RESIDENT': ('d1_bells',),
    'D1_ARCHIVE': ('d1_resident',),
    'D1_FINCH': ('d1_noel',),
    'D2_OPEN': ('d1_memory',),
    'STAGE_4_OPEN': ('d1_memory',),
    'STAGE_5_OPEN': ('d2_open',),
    'STAGE_6_OPEN': ('d2_anna',),
    'D2_HOUSE': ('d1_memory',),
    'D2_FRAGMENTS': ('d2_house',),
    'D2_RECORDING': ('d2_open',),
    'D2_CLOCK': ('d2_open',),
    'D2_END': ('d2_anna',),
    'D3_OPEN': ('d2_anna',),
    'D3_NAME': ('d2_anna',),
    'D3_SENTENCE': ('d3_name',),
    'D3_WREN': ('d3_sentence',),
    'D3_VOTE': ('d3_sentence',),
}

def announcement_ready(db, announcement_id):
    # Story broadcasts are not rewards. Never hide instructions because players are stuck.
    return True
