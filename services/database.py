from __future__ import annotations
import sqlite3, json, shutil
from datetime import datetime, timezone
from pathlib import Path
from config import DATABASE_PATH, BACKUP_DIR

SCHEMA = '''
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS resources (kind TEXT NOT NULL, name TEXT NOT NULL, discord_id TEXT NOT NULL, PRIMARY KEY(kind,name));
CREATE TABLE IF NOT EXISTS event_state (id INTEGER PRIMARY KEY CHECK(id=1), day INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'paused', current_mission TEXT, branch TEXT, finale_executed INTEGER NOT NULL DEFAULT 0, override_found INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS missions (mission_id TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'locked', completed_at TEXT);
CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, mission_id TEXT NOT NULL, answer TEXT NOT NULL, correct INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS completions (mission_id TEXT NOT NULL, user_id TEXT NOT NULL, team_id INTEGER, created_at TEXT NOT NULL, PRIMARY KEY(mission_id,user_id));
CREATE TABLE IF NOT EXISTS scores (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, team_id INTEGER, points INTEGER NOT NULL, reason TEXT NOT NULL, source_key TEXT UNIQUE, actor_id TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS teams (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, owner_id TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS participants (user_id TEXT PRIMARY KEY, team_id INTEGER NOT NULL, joined_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS team_members (team_id INTEGER NOT NULL, user_id TEXT UNIQUE NOT NULL, joined_at TEXT NOT NULL, PRIMARY KEY(team_id,user_id));
CREATE TABLE IF NOT EXISTS team_invites (team_id INTEGER NOT NULL, user_id TEXT NOT NULL, invited_by TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(team_id,user_id));
CREATE TABLE IF NOT EXISTS clues (clue_id TEXT PRIMARY KEY, released INTEGER NOT NULL DEFAULT 0, channel_id TEXT, message_id TEXT, released_at TEXT);
CREATE TABLE IF NOT EXISTS discoveries (clue_id TEXT NOT NULL, user_id TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(clue_id,user_id));
CREATE TABLE IF NOT EXISTS hints (mission_id TEXT NOT NULL, user_id TEXT NOT NULL, level INTEGER NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(mission_id,user_id,level));
CREATE TABLE IF NOT EXISTS npc_state (npc TEXT PRIMARY KEY, mode TEXT NOT NULL DEFAULT 'manual', unlocked TEXT NOT NULL DEFAULT '[]', paused INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS npc_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, npc TEXT NOT NULL, user_id TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS votes (user_id TEXT PRIMARY KEY, choice TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS announcements (announcement_id TEXT PRIMARY KEY, scheduled_at TEXT NOT NULL, channel_name TEXT NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', message_id TEXT, sent_at TEXT);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id TEXT NOT NULL, action TEXT NOT NULL, target TEXT, reason TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, report TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open');
CREATE TABLE IF NOT EXISTS awards (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, award TEXT NOT NULL, reason TEXT NOT NULL, actor_id TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(user_id,award));
CREATE TABLE IF NOT EXISTS deliveries (key TEXT PRIMARY KEY, grp TEXT NOT NULL, channel TEXT NOT NULL, content TEXT NOT NULL, asset TEXT, pin INTEGER NOT NULL DEFAULT 0, kind TEXT NOT NULL DEFAULT 'message', status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, next_attempt_at TEXT, last_error TEXT, message_id TEXT, channel_id TEXT, settled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, sent_at TEXT);
CREATE TABLE IF NOT EXISTS alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL, sent_at TEXT, resolved INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_attempts_user_created ON attempts(user_id,created_at);
CREATE INDEX IF NOT EXISTS idx_npc_logs_user_created ON npc_logs(user_id,created_at);
'''

class Database:
    def __init__(self, path: Path = DATABASE_PATH):
        self.path = path
        self.conn = sqlite3.connect(path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('PRAGMA foreign_keys=ON')
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.execute('PRAGMA busy_timeout=30000')
        self.conn.executescript(SCHEMA)
        self.conn.execute("INSERT OR IGNORE INTO event_state(id) VALUES(1)")
        self.conn.commit()
        integrity = self.conn.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok':
            raise RuntimeError(f'SQLite integrity check failed: {integrity}')

    def execute(self, sql, params=()):
        cur = self.conn.execute(sql, params); self.conn.commit(); return cur
    def one(self, sql, params=()): return self.conn.execute(sql, params).fetchone()
    def all(self, sql, params=()): return self.conn.execute(sql, params).fetchall()
    def setting(self, key, default=None):
        row = self.one('SELECT value FROM settings WHERE key=?',(key,))
        return json.loads(row['value']) if row else default
    def set_setting(self, key, value): self.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(key,json.dumps(value)))
    def audit(self, actor, action, target='', reason=''):
        self.execute('INSERT INTO audit(actor_id,action,target,reason,created_at) VALUES(?,?,?,?,?)',(str(actor),action,str(target),reason,datetime.now(timezone.utc).isoformat()))
    def add_score(self, user_id=None, team_id=None, points=0, reason='', source_key=None, actor_id='system'):
        if source_key and self.one('SELECT id FROM scores WHERE source_key=?',(source_key,)): return False
        self.execute('INSERT INTO scores(user_id,team_id,points,reason,source_key,actor_id,created_at) VALUES(?,?,?,?,?,?,?)',(str(user_id) if user_id else None,team_id,int(points),reason,source_key,str(actor_id),datetime.now(timezone.utc).isoformat()))
        return True
    def user_score(self, user_id):
        row=self.one('SELECT COALESCE(SUM(points),0) n FROM scores WHERE user_id=?',(str(user_id),)); return row['n']
    def team_score(self, team_id):
        # Only team-ledger rows (user_id IS NULL). Individual rows also carry team_id; summing them double-counts.
        row=self.one('SELECT COALESCE(SUM(points),0) n FROM scores WHERE team_id=? AND user_id IS NULL',(team_id,)); return row['n']
    def claim(self, key, value):
        """Atomically store a setting only if absent. True means this caller won the claim."""
        return self.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(key,json.dumps(value))).rowcount==1
    def individual_ranking(self, limit=10):
        # Ties go to whoever reached the score first.
        return self.all('SELECT user_id,SUM(points) score,MAX(id) last_row FROM scores WHERE user_id IS NOT NULL GROUP BY user_id ORDER BY score DESC,last_row ASC LIMIT ?',(limit,))
    def team_ranking(self, limit=10):
        return self.all('SELECT t.id,t.name,COALESCE(SUM(s.points),0) score FROM teams t LEFT JOIN scores s ON s.team_id=t.id AND s.user_id IS NULL GROUP BY t.id ORDER BY score DESC,MAX(s.id) ASC,t.id LIMIT ?',(limit,))
    def backup(self):
        stamp=datetime.now().strftime('%Y%m%d_%H%M%S'); dest=BACKUP_DIR/f'noel_{stamp}.sqlite3'
        target=sqlite3.connect(dest); self.conn.backup(target); target.close(); return dest
    def close(self): self.conn.close()
