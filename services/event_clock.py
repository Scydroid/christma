from __future__ import annotations
from datetime import datetime, timedelta
from config import TIMEZONE, EVENT_DAY_MINUTES, FINALE_TIMING
from services import clock
from services.content import ANNOUNCEMENTS

BASE_ID = "D1_OPEN"

def _base_time():
    base = next(a for a in ANNOUNCEMENTS if a["id"] == BASE_ID)
    return datetime.fromisoformat(base["at"])

def offset_for(announcement):
    """Return the configured announcement offset from D1_OPEN, independent of calendar dates."""
    base = _base_time()
    stamp = datetime.fromisoformat(announcement["at"])
    raw = stamp - base
    # Convert the original schedule spacing to the bot's virtual clock.
    if announcement["id"] == "D3_FINALE" and FINALE_TIMING == "original_2359":
        return timedelta(minutes=6 * EVENT_DAY_MINUTES - 1)
    if announcement["id"] == "D3_COUNTDOWN":
        finale = next(a for a in ANNOUNCEMENTS if a["id"] == "D3_FINALE")
        finale_raw = datetime.fromisoformat(finale["at"]) - base
        finale_offset = (timedelta(minutes=6 * EVENT_DAY_MINUTES - 1)
                         if FINALE_TIMING == "original_2359"
                         else timedelta(seconds=finale_raw.total_seconds() / 86400 * EVENT_DAY_MINUTES * 60))
        return finale_offset - timedelta(minutes=12)
    return timedelta(seconds=raw.total_seconds() / 86400 * EVENT_DAY_MINUTES * 60)

def parse_started(value):
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=TIMEZONE)

def event_started_at(db):
    raw = db.setting("event_started_at")
    return parse_started(raw) if raw else None

def due_at(db, announcement):
    start = event_started_at(db)
    if not start:
        return None
    override = db.setting("schedule_override:" + announcement["id"])
    return parse_started(override) if override else start + offset_for(announcement)

def elapsed(db, now=None):
    start = event_started_at(db)
    if not start:
        return None
    paused = db.setting("event_paused_at")
    now = parse_started(paused) if paused else (now or clock.now())
    return max(timedelta(0), now - start)

def current_story_day(db, now=None):
    span = elapsed(db, now)
    if span is None:
        return 0
    chapter_seconds = 2 * EVENT_DAY_MINUTES * 60
    return min(3, int(span.total_seconds() // chapter_seconds) + 1)

def finale_due_at(db):
    item = next(a for a in ANNOUNCEMENTS if a["id"] == "D3_FINALE")
    return due_at(db, item)

def vote_window(db):
    from datetime import timedelta
    item = next(a for a in ANNOUNCEMENTS if a["id"] == "D3_VOTE")
    start = due_at(db, item)
    return (start, start + timedelta(minutes=item.get("duration_minutes", 15))) if start else (None, None)
