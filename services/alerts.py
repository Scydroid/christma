"""Staff alerts: stored first, then delivered to a private staff channel (retried until sent)."""
import logging

import discord

from services import clock
from services.guild import find_channel

STAFF_CHANNELS = ('noel-control-room', 'incident-management')


def raise_alert(db, key, message):
    """Record a problem once. A resolved problem that happens again is re-opened and re-sent."""
    db.execute(
        'INSERT INTO alerts(key,message,created_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET '
        'message=excluded.message,created_at=excluded.created_at,sent_at=NULL,resolved=0 WHERE alerts.resolved=1',
        (key, message[:1800], clock.stamp()))
    logging.warning('NOEL alert %s: %s', key, message)


def resolve(db, key):
    db.execute('UPDATE alerts SET resolved=1 WHERE key=?', (key,))


def open_alerts(db, limit=15):
    return db.all('SELECT * FROM alerts WHERE resolved=0 ORDER BY id DESC LIMIT ?', (limit,))


async def flush(bot):
    for row in bot.db.all('SELECT * FROM alerts WHERE sent_at IS NULL AND resolved=0 ORDER BY id LIMIT 10'):
        for name in STAFF_CHANNELS:
            channel = find_channel(bot, name)
            if channel is None:
                continue
            try:
                await channel.send(f"⚠️ **NOEL STAFF ALERT** `{row['key']}`\n{row['message']}",
                                   allowed_mentions=discord.AllowedMentions.none())
            except Exception:  # alerting must never take the scheduler down
                logging.exception('Could not deliver staff alert to #%s', name)
                continue
            bot.db.execute('UPDATE alerts SET sent_at=? WHERE id=?', (clock.stamp(), row['id']))
            break
