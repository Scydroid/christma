"""Single source of 'now', so rehearsals and tests can drive a virtual clock."""
from datetime import datetime

from config import TIMEZONE


def now():
    return datetime.now(TIMEZONE)


def stamp():
    return now().isoformat()
