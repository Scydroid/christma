"""The finale: one decision path shared by the scheduler and /finalize. It can only run once."""
from config import NO_VOTE_ENDING, ROOT

GIFT_FILE = 'assets/christmas_tree.gif'
GIFT_TEXT = '\U0001F384 **A thank-you from the NOEL team** \u2014 for everyone who stayed with the investigation to the very end. Merry Christmas.'
from services import alerts, clock, delivery
from services.content import load
from services.event_clock import vote_window

ENDINGS = load('endings.json')
TITLES = {'A': 'THE ARCHIVE REMEMBERS', 'B': 'THE PERFECT CHRISTMAS'}


def tally(db):
    counts = {r['choice']: r['n'] for r in db.all('SELECT choice,COUNT(*) n FROM votes GROUP BY choice')}
    return counts.get('A', 0), counts.get('B', 0)


def executed(db):
    return bool(db.setting('finale_branch')) or bool(db.one('SELECT finale_executed FROM event_state WHERE id=1')[0])


def evaluate(db, tie_breaker='', now=None):
    """Return (branch, None) when the finale may run, else (None, reason_code)."""
    now = now or clock.now()
    state = db.one('SELECT * FROM event_state WHERE id=1')
    if executed(db):
        return None, 'already_executed'
    if state['status'] == 'paused':
        return None, 'paused'
    if state['status'] != 'active':
        return None, 'not_active'
    if state['day'] != 3:
        return None, 'chapter_3_not_open'
    _, vote_end = vote_window(db)
    if vote_end is None:
        return None, 'no_clock'
    if state['override_found']:
        return 'A', None
    if now < vote_end:
        return None, 'vote_open'
    a, b = tally(db)
    choice = tie_breaker.upper()
    if a == b:
        if choice in ('A', 'B'):
            return choice, None
        if a == 0:
            if NO_VOTE_ENDING in ('A', 'B'):
                alerts.raise_alert(db, 'finale_no_votes', f'Nobody voted: NO_VOTE_ENDING chose {NO_VOTE_ENDING}.')
                return NO_VOTE_ENDING, None
            return None, 'no_votes'
        alerts.raise_alert(db, 'finale_tie', f'Finale tie {a}-{b}: the tie policy selected A · Restore the Archive.')
        return 'A', None
    return ('A' if a > b else 'B'), None


def execute(db, branch, actor):
    """Claim the ending atomically, record it, and queue the exact script text."""
    if not db.claim('finale_branch', branch):
        return False
    db.execute("UPDATE event_state SET finale_executed=1,status='completed',branch=? WHERE id=1", (branch,))
    db.set_setting('recap_unlocked:3', True)
    if branch == 'B':
        db.set_setting('finale_lock', True)
    # One group: the closing lines can never post ahead of the scene.
    parts = list(ENDINGS[branch])
    reward = GIFT_FILE if (ROOT / GIFT_FILE).is_file() else None
    if reward:
        parts.append(GIFT_TEXT)  # bonus after the story, never part of it
    delivery.queue(db, 'FINALE', 'noel-announcements', parts, last_asset=reward)
    db.execute(
        "INSERT INTO announcements(announcement_id,scheduled_at,channel_name,content,status,sent_at) VALUES('D3_FINALE',?,?,?,'sent',?) "
        "ON CONFLICT(announcement_id) DO UPDATE SET status='sent',content=excluded.content",
        (clock.stamp(), 'noel-announcements', TITLES[branch], clock.stamp()))
    alerts.resolve(db, 'finale_blocked')
    db.audit(actor, 'finalize', branch, 'Finale executed once')
    return True
