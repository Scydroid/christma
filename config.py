from __future__ import annotations
import os
from pathlib import Path
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
TOKEN = os.getenv('DISCORD_TOKEN', '')
GUILD_ID = int(os.getenv('GUILD_ID', '0') or 0)
EVENT_DIRECTOR_ROLE = os.getenv('EVENT_DIRECTOR_ROLE', 'EVENT DIRECTOR')
EVENT_STAFF_ROLE = os.getenv('EVENT_STAFF_ROLE', 'EVENT STAFF')
TIMEZONE = ZoneInfo('Asia/Kolkata')
DATABASE_PATH = Path(os.getenv('DATABASE_PATH', str(ROOT / 'data' / 'noel.sqlite3')))
BACKUP_DIR = Path(os.getenv('BACKUP_DIR', str(ROOT / 'backups')))
LOG_DIR = Path(os.getenv('LOG_DIR', str(ROOT / 'logs')))
TEST_MODE = os.getenv('TEST_MODE', 'true').lower() == 'true'
LIVE_MODE = os.getenv('LIVE_MODE', 'false').lower() == 'true'
ANSWER_COOLDOWN_SECONDS = int(os.getenv('ANSWER_COOLDOWN_SECONDS', '5'))
MAX_TEAM_SIZE = int(os.getenv('MAX_TEAM_SIZE', '6'))
ALLOW_VOTE_CHANGES = os.getenv('ALLOW_VOTE_CHANGES', 'false').lower() == 'true'
VOTE_TOTALS_HIDDEN = os.getenv('VOTE_TOTALS_HIDDEN', 'true').lower() == 'true'
EXCLUDED_VOTE_USER_IDS = {x.strip() for x in os.getenv('EXCLUDED_VOTE_USER_IDS', '').split(',') if x.strip()}

for p in (DATABASE_PATH.parent, BACKUP_DIR, LOG_DIR):
    p.mkdir(parents=True, exist_ok=True)

# Unsolved missions never count as solved; later story beats may open after this grace period.
AUTO_CONTINUE_HOURS = int(os.getenv('AUTO_CONTINUE_HOURS', '12'))

# One virtual event-day in minutes. Default 1440 = 24 hours; lower values accelerate rehearsals.
EVENT_DAY_MINUTES = int(os.getenv('EVENT_DAY_MINUTES', '1440'))

# 'operational' ends at the six-day boundary; 'original_2359' ends at 23:59 on virtual Day 6.
FINALE_TIMING = os.getenv('FINALE_TIMING', 'operational').strip().lower()

# A scheduled story post later than this was missed (offline/broken). It is held for staff, never auto-posted.
MISSED_GRACE_SECONDS = int(os.getenv('MISSED_GRACE_SECONDS', '1800'))
# What the bot does if the vote window closes with no votes and no override: A, B, or HOLD (wait for the Director).
NO_VOTE_ENDING = os.getenv('NO_VOTE_ENDING', 'A').strip().upper()
