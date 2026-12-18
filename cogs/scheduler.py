from __future__ import annotations

import logging
from datetime import datetime, timedelta

from discord.ext import commands, tasks

from config import MISSED_GRACE_SECONDS, TIMEZONE
from services import alerts, clock, delivery, finale, story
from services.content import ANNOUNCEMENTS, MISSIONS
from services.event_clock import current_story_day, due_at, event_started_at
from services.event_logic import mission_available, unlock_day, update_unlocks
from services.guild import find_channel, find_role

# Rows in these states are never published automatically.
HELD = ('sent', 'queued', 'sending', 'skipped', 'missed', 'fallback_sent', 'review_required', 'awaiting_tiebreak')


class SchedulerCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.loop.start()

    def cog_unload(self):
        self.loop.cancel()

    def _backup(self, now):
        db = self.bot.db
        last = db.setting('last_auto_backup')
        if last and (now - datetime.fromisoformat(last)).total_seconds() < 86400:
            return
        try:
            db.backup()
            db.set_setting('last_auto_backup', now.isoformat())
            alerts.resolve(db, 'backup')
        except Exception as error:
            logging.exception('Automatic database backup failed')
            alerts.raise_alert(db, 'backup', f'Automatic database backup failed: {error}')

    def _hints(self, now):
        """Three progressive public hints per mission, on the source script's 15/30/45-minute ladder."""
        db = self.bot.db
        for mid, mission in MISSIONS.items():
            opened = db.setting('started:' + mid)
            if not opened or story.completed(db, mid) or not mission_available(db, mid):
                continue
            if not db.setting('hints_approved:' + mid, mission.get('hints_approved', False)):
                continue
            start = datetime.fromisoformat(opened)
            if start.tzinfo is None:
                start = start.replace(tzinfo=TIMEZONE)
            last = db.setting('auto_hint_last_sent:' + mid)
            last = datetime.fromisoformat(last) if last else None
            for level, minutes in enumerate(mission.get('auto_hint_minutes', (15, 30, 45)), 1):
                key = f'auto_hint:{mid}:{level}'
                if db.setting(key, False) or now < start + timedelta(minutes=minutes):
                    continue
                if last and now < last + timedelta(minutes=15):
                    break
                suffix = db.setting('hint_round:' + mid, 0)
                delivery.queue(db, f'HINT_{mid}_{level}_{suffix}', mission['channel'],
                               f"**PROGRESSIVE HINT {level}/3 · {mission['title']}**\n{mission['hints'][level - 1]}")
                db.set_setting(key, True)
                db.set_setting('auto_hint_last_sent:' + mid, now.isoformat())
                break

    def _finale(self, item, when, status, now):
        db = self.bot.db
        branch, reason = finale.evaluate(db, now=now)
        if branch:
            finale.execute(db, branch, 'scheduler')
            return
        if reason == 'already_executed':
            return
        row_status = 'awaiting_tiebreak' if reason == 'no_votes' else 'awaiting_vote'
        if status != row_status:
            db.execute('INSERT OR REPLACE INTO announcements(announcement_id,scheduled_at,channel_name,content,status) '
                       'VALUES(?,?,?,?,?)', ('D3_FINALE', when.isoformat(), item['channel'], item['content'], row_status))
        if reason == 'no_votes':
            alerts.raise_alert(db, 'finale_blocked',
                               'The finale is due but there are no votes and no override. It will NOT run by itself. '
                               'The Director must run `/finalize tie_breaker:A` or `B`.')
        elif reason != 'vote_open':
            alerts.raise_alert(db, 'finale_blocked', f'The finale is due but blocked: {reason}.')

    def _announcements(self, now):
        db = self.bot.db
        due = []
        for item in ANNOUNCEMENTS:
            ident = item['id']
            if ident == 'POST_CREDIT' or db.setting('schedule_cancelled:' + ident, False):
                continue
            when = due_at(db, item)
            if when is not None and now >= when:
                due.append((when, item))
        for when, item in sorted(due, key=lambda pair: pair[0]):
            ident = item['id']
            row = db.one('SELECT status FROM announcements WHERE announcement_id=?', (ident,))
            status = row['status'] if row else None
            if status in HELD:
                continue
            # A finale already waiting on the vote is not "missed".
            if status != 'awaiting_vote' and (now - when).total_seconds() > MISSED_GRACE_SECONDS:
                self._missed(item, when)
                continue
            if ident == 'D3_FINALE':
                self._finale(item, when, status, now)
                continue
            story.queue_announcement(db, item, when)
            if ident in ('D1_OPEN', 'D2_OPEN', 'D3_OPEN'):
                unlock_day(db, int(ident[1]))

    def _missed(self, item, when):
        db, ident = self.bot.db, item['id']
        db.execute("INSERT OR REPLACE INTO announcements(announcement_id,scheduled_at,channel_name,content,status) "
                   "VALUES(?,?,?,?,'missed')", (ident, when.isoformat(), item['channel'], item['content']))
        command = '`/finalize`' if ident == 'D3_FINALE' else f'`/noel publish {ident}`'
        alerts.raise_alert(db, 'missed:' + ident,
                           f'`{ident}` was due {when:%d %b %H:%M} IST and was NOT posted (bot offline or failing). '
                           f'Publish it with {command}, or skip it with `/noel calendar resolve`.')

    def _post_credit(self, now):
        db = self.bot.db
        if not (finale.executed(db) and db.setting('post_credit_enabled', False)):
            return
        if db.setting('schedule_cancelled:POST_CREDIT', False):
            return
        item = next(a for a in ANNOUNCEMENTS if a['id'] == 'POST_CREDIT')
        when = due_at(db, item)
        row = db.one("SELECT status FROM announcements WHERE announcement_id='POST_CREDIT'")
        if not when or now < when or (row and row['status'] in HELD):
            return
        if (now - when).total_seconds() > MISSED_GRACE_SECONDS:
            self._missed(item, when)
        else:
            story.queue_announcement(db, item, when)

    async def tick(self):
        bot, db = self.bot, self.bot.db
        if not bot.live_mode or bot.test_mode:
            return
        now = clock.now()
        if not (db.setting('schedule_approved', False) and event_started_at(db)):
            await delivery.flush(bot)
            await alerts.flush(bot)
            return
        db.set_setting('scheduler_heartbeat', now.isoformat())
        current = db.one('SELECT day,status FROM event_state WHERE id=1')
        if current['status'] == 'paused':
            await alerts.flush(bot)
            return
        self._backup(now)
        if current['status'] != 'active':
            # After the finale (or `/noel end`): retries, the post-credit clue and staff alerts only.
            self._post_credit(now)
            await story.pump(bot)
            return
        day = current_story_day(db, now)
        if current['day'] < day <= 3:
            unlock_day(db, day)
            alerts.raise_alert(db, f'chapter:{day}', f'NOEL chapter {day} opened on the event clock.')
        self._announcements(now)
        if not finale.executed(db):
            update_unlocks(db)
            story.queue_ready_clues(db, now)
            story.queue_missions(db)
            self._hints(now)
        await story.pump(bot)

    @tasks.loop(seconds=30)
    async def loop(self):
        # One bad tick must never silently kill the scheduler.
        try:
            await self.tick()
            self.bot.db.set_setting('scheduler_failures', 0)
        except Exception as error:
            logging.exception('Scheduler tick failed')
            try:
                failures = self.bot.db.setting('scheduler_failures', 0) + 1
                self.bot.db.set_setting('scheduler_failures', failures)
                alerts.raise_alert(self.bot.db, 'scheduler_error',
                                   f'Scheduler error ({failures} in a row): `{type(error).__name__}: {error}`. '
                                   'It keeps retrying every 30 seconds. Check logs/bot.log.')
                await alerts.flush(self.bot)
            except Exception:
                logging.exception('Could not report the scheduler error')

    @loop.before_loop
    async def before(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_ready(self):
        db = self.bot.db
        # A post caught mid-send is ambiguous: staff decide, so nothing is ever duplicated.
        delivery.recover(db)
        for row in db.all("SELECT announcement_id FROM announcements WHERE status='sending'"):
            db.execute("UPDATE announcements SET status='review_required' WHERE announcement_id=?", (row['announcement_id'],))
            alerts.raise_alert(db, 'missed:' + row['announcement_id'],
                               f"`{row['announcement_id']}` may or may not have posted. Check, then `/noel calendar resolve`.")
        for row in db.all('SELECT kind,name FROM resources'):
            if row['kind'] == 'channel' and not find_channel(self.bot, row['name']):
                alerts.raise_alert(db, f"integrity:{row['name']}", f"Configured channel #{row['name']} is missing.")
            if row['kind'] == 'role' and not any(find_role(db, g, row['name']) for g in self.bot.guilds):
                alerts.raise_alert(db, f"integrity:{row['name']}", f"Configured role {row['name']} is missing.")
        await alerts.flush(self.bot)


async def setup(bot):
    await bot.add_cog(SchedulerCog(bot))
