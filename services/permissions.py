from config import EVENT_DIRECTOR_ROLE, EVENT_STAFF_ROLE

PUBLIC = {'noel-announcements','emergency-broadcast'}
INVESTIGATOR = {'evidence-board','investigation-room','puzzle-terminal','survivors-lounge','interrogation-room'}
PROGRESSION = {'archive-01','archive-02','final-terminal'}
STAFF = {'staff-manual','noel-control-room','staff-evidence-log','npc-operations','incident-management'}
ROLES = [EVENT_DIRECTOR_ROLE, EVENT_STAFF_ROLE, 'SURVIVOR','INVESTIGATOR','ARCHIVE ACCESS','CLOCKKEEPER','NOEL WITNESS']
CHANNELS = ['noel-announcements','emergency-broadcast','evidence-board','investigation-room','puzzle-terminal','survivors-lounge','interrogation-room','archive-01','archive-02','final-terminal','staff-manual','noel-control-room','staff-evidence-log','npc-operations','incident-management']

def is_staff(member):
    if member.guild_permissions.administrator: return True
    names={r.name for r in member.roles}
    return EVENT_DIRECTOR_ROLE in names or EVENT_STAFF_ROLE in names

def is_director(member):
    return member.guild_permissions.administrator or EVENT_DIRECTOR_ROLE in {r.name for r in member.roles}

def bot_permissions_ok(guild):
    me=guild.me
    return me.guild_permissions.manage_channels and me.guild_permissions.manage_roles and me.guild_permissions.manage_messages and me.guild_permissions.pin_messages and me.guild_permissions.send_messages and me.guild_permissions.view_channel

ARCHIVE_ROLES = {'archive-01': ('ARCHIVE ACCESS',), 'archive-02': ('ARCHIVE ACCESS',),
                 'final-terminal': ('CLOCKKEEPER', 'NOEL WITNESS')}


def desired_overwrites(db, name):
    """Pure permission plan for one event channel: {target: {permission: bool}}.

    Targets are '@everyone', '@bot' or a role name. Used by setup AND by archive unlocks,
    so re-running setup can never undo an unlock or lock the bot out.
    """
    talk = {'view_channel': True, 'send_messages': True}
    plan = {
        '@everyone': {'view_channel': name in PUBLIC, 'send_messages': False},
        '@bot': {'view_channel': True, 'send_messages': True, 'manage_channels': True, 'manage_messages': True, 'pin_messages': True,
                 'read_message_history': True, 'attach_files': True, 'embed_links': True},
        EVENT_DIRECTOR_ROLE: dict(talk), EVENT_STAFF_ROLE: dict(talk),
    }
    locked = bool(db.setting('finale_lock', False))
    if name in INVESTIGATOR:
        for role in ('SURVIVOR', 'INVESTIGATOR'):
            plan[role] = {'view_channel': True, 'send_messages': not locked}
    if name in PROGRESSION:
        is_open = bool(db.setting('stage_open:' + name, False))
        for role in ('SURVIVOR', 'INVESTIGATOR', 'ARCHIVE ACCESS', 'CLOCKKEEPER', 'NOEL WITNESS'):
            allowed = is_open and role in ARCHIVE_ROLES[name]
            plan[role] = {'view_channel': allowed, 'send_messages': allowed and not locked}
    return plan
