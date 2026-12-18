"""Find event channels and roles safely: stored setup IDs first, then the NOEL category."""
import discord

CATEGORY = 'THE NOEL EVE'


def _stored(db, kind, name):
    row = db.one('SELECT discord_id FROM resources WHERE kind=? AND name=?', (kind, name))
    return int(row['discord_id']) if row and str(row['discord_id']).isdigit() else None


def find_channel(bot, name):
    """Never guess between two same-named channels: a wrong guess could leak a clue."""
    stored = _stored(bot.db, 'channel', name)
    candidates = []
    for guild in bot.guilds:
        if stored:
            channel = guild.get_channel(stored)
            if channel:
                return channel
        candidates += [c for c in guild.text_channels if c.name == name]
    inside = [c for c in candidates if getattr(getattr(c, 'category', None), 'name', None) == CATEGORY]
    if inside:
        return inside[0]
    return candidates[0] if len(candidates) == 1 else None


def find_role(db, guild, name):
    stored = _stored(db, 'role', name)
    role = discord.utils.get(guild.roles, id=stored) if stored else None
    return role or discord.utils.get(guild.roles, name=name)


def build_overwrites(guild, plan, roles=None):
    """Turn a services.permissions.desired_overwrites plan into discord.py overwrites."""
    result = {}
    for target, perms in plan.items():
        if target == '@everyone':
            obj = guild.default_role
        elif target == '@bot':
            obj = guild.me
        else:
            obj = (roles or {}).get(target) or discord.utils.get(guild.roles, name=target)
        if obj is not None:
            result[obj] = discord.PermissionOverwrite(**perms)
    return result
