from datetime import datetime
from zoneinfo import ZoneInfo
from config import TIMEZONE

def parse_local(value): return datetime.fromisoformat(value).replace(tzinfo=TIMEZONE)

def due(now=None):
    now=now or datetime.now(TIMEZONE)
    return now


def recovery_required(last_seen, now=None, threshold_seconds=90):
    """True when scheduler downtime is long enough to require staff review."""
    if not last_seen:
        return False
    now = now or datetime.now(TIMEZONE)
    previous = datetime.fromisoformat(last_seen)
    if previous.tzinfo is None:
        previous = previous.replace(tzinfo=TIMEZONE)
    return (now - previous).total_seconds() > threshold_seconds
