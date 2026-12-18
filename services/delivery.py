"""Duplicate-safe, retryable delivery of every automated story post.

pending -> sending -> sent
                   -> failed  (Discord refused: retried with backoff, then 'dead')
                   -> review_required  (outcome unknown: never resent without staff)
"""
import asyncio
import logging
from datetime import datetime, timedelta

import discord

from config import ROOT
from services import alerts, clock
from services.guild import find_channel

MAX_ATTEMPTS = 5
LIMIT = 1900


def split_text(text, limit=LIMIT):
    parts, current = [], ''
    for line in text.split('\n'):
        while len(line) > limit:
            cut = line.rfind(' ', 0, limit)
            cut = cut if cut > 0 else limit
            if current:
                parts.append(current)
                current = ''
            parts.append(line[:cut])
            line = line[cut:].lstrip()
        if current and len(current) + len(line) + 1 > limit:
            parts.append(current)
            current = line
        else:
            current = f'{current}\n{line}' if current else line
    if current.strip():
        parts.append(current)
    return parts


def queue(db, key, channel, content, *, asset=None, pin=False, kind='message', last_asset=None):
    """Queue a post once. Long text, or a list of messages, becomes ordered parts sharing one group.

    A later part is never sent while an earlier part of its group is unsent.
    """
    if exists(db, key):
        return False
    blocks = content if isinstance(content, list) else [content]
    parts = [part for block in blocks for part in split_text(block)] or ['']
    for index, part in enumerate(parts):
        part_key = key if index == 0 else f'{key}#{index + 1}'
        db.execute(
            'INSERT OR IGNORE INTO deliveries(key,grp,channel,content,asset,pin,kind,created_at) VALUES(?,?,?,?,?,?,?,?)',
            (part_key, key, channel, part, asset if index == 0 else (last_asset if index == len(parts) - 1 else None), int(pin),
             kind if index == 0 else 'message', clock.stamp()))
    return True


def exists(db, key):
    return bool(db.one('SELECT 1 FROM deliveries WHERE grp=? LIMIT 1', (key,)))


def group_sent(db, group):
    rows = db.all('SELECT status FROM deliveries WHERE grp=?', (group,))
    return bool(rows) and all(r['status'] == 'sent' for r in rows)


def recover(db):
    """After a restart, anything caught mid-send is ambiguous."""
    for row in db.all("SELECT key,channel FROM deliveries WHERE status='sending'"):
        db.execute("UPDATE deliveries SET status='review_required' WHERE key=?", (row['key'],))
        alerts.raise_alert(db, 'delivery:' + row['key'],
                           f"`{row['key']}` was mid-send to #{row['channel']} when the bot stopped. Check the channel, then run "
                           f"`/noel ops retry` with action `retry` (not there) or `sent` (it is there).")


def resolve(db, key, action):
    row = db.one('SELECT status FROM deliveries WHERE key=?', (key,))
    if not row or row['status'] == 'sent':
        return False
    if action == 'sent':
        db.execute("UPDATE deliveries SET status='sent',sent_at=? WHERE key=?", (clock.stamp(), key))
    else:
        db.execute("UPDATE deliveries SET status='pending',attempts=0,next_attempt_at=NULL WHERE key=?", (key,))
    alerts.resolve(db, 'delivery:' + key)
    return True


def _fail(db, row, error):
    attempts = row['attempts'] + 1
    status = 'dead' if attempts >= MAX_ATTEMPTS else 'failed'
    retry_at = (clock.now() + timedelta(seconds=60 * attempts)).isoformat()
    db.execute('UPDATE deliveries SET status=?,attempts=?,next_attempt_at=?,last_error=? WHERE key=?',
               (status, attempts, retry_at, str(error)[:300], row['key']))
    advice = (f'Gave up after {attempts} tries. Fix the cause, then `/noel ops retry {row["key"]} retry`.'
              if status == 'dead' else 'It will be retried automatically.')
    alerts.raise_alert(db, 'delivery:' + row['key'],
                       f"Could not post `{row['key']}` to #{row['channel']}: {str(error)[:300]}. {advice}")


async def _send(bot, row, channel):
    options = {'allowed_mentions': discord.AllowedMentions.none()}
    if row['asset']:
        options['file'] = discord.File(ROOT / row['asset'])
    if row['kind'] == 'topic':
        await channel.edit(topic=row['content'].split('\n', 1)[-1], reason='NOEL topic clue')
    if row['kind'] == 'enrol':
        from cogs.registration import EnrolView
        options['view'] = EnrolView(bot)
    return await channel.send(row['content'], **options)


async def flush(bot):
    """Send everything due. Safe to call from the scheduler and from commands."""
    if not bot.live_mode or bot.test_mode:
        return
    if getattr(bot, 'delivery_lock', None) is None:
        bot.delivery_lock = asyncio.Lock()
    async with bot.delivery_lock:
        db = bot.db
        blocked = set()
        for item in db.all("SELECT key FROM deliveries WHERE status!='sent' ORDER BY rowid"):
            row = db.one('SELECT * FROM deliveries WHERE key=?', (item['key'],))
            if row['grp'] in blocked:
                continue
            due = row['status'] == 'pending' or (
                row['status'] == 'failed' and clock.now() >= datetime.fromisoformat(row['next_attempt_at']))
            if not due:
                blocked.add(row['grp'])
                continue
            channel = find_channel(bot, row['channel'])
            if channel is None:
                _fail(db, row, 'channel not found (run /noel setup or restore it)')
                blocked.add(row['grp'])
                continue
            if row['asset'] and not (ROOT / row['asset']).is_file():
                _fail(db, row, f"image file {row['asset']} is missing")
                blocked.add(row['grp'])
                continue
            claimed = db.execute(
                "UPDATE deliveries SET status='sending' WHERE key=? AND status IN ('pending','failed')", (row['key'],))
            if not claimed.rowcount:
                continue
            try:
                message = await _send(bot, row, channel)
            except discord.HTTPException as error:
                _fail(db, row, error)
                blocked.add(row['grp'])
                continue
            except Exception as error:
                logging.exception('Ambiguous delivery %s', row['key'])
                db.execute("UPDATE deliveries SET status='review_required',last_error=? WHERE key=?",
                           (str(error)[:300], row['key']))
                alerts.raise_alert(db, 'delivery:' + row['key'],
                                   f"Unknown outcome posting `{row['key']}` to #{row['channel']}. Check the channel, then "
                                   "`/noel ops retry` with `retry` or `sent`.")
                blocked.add(row['grp'])
                continue
            db.execute("UPDATE deliveries SET status='sent',message_id=?,channel_id=?,sent_at=?,last_error=NULL WHERE key=?",
                       (str(message.id), str(channel.id), clock.stamp(), row['key']))
            alerts.resolve(db, 'delivery:' + row['key'])
            if row['pin']:
                try:
                    await message.pin(reason='NOEL pinned item')
                except discord.HTTPException as error:
                    alerts.raise_alert(db, 'pin:' + row['key'],
                                       f"Posted `{row['key']}` but could not pin it in #{row['channel']}: {error}. Pin it by hand.")
