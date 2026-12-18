"""A small in-memory stand-in for discord.py, used only by the offline rehearsal.

It enforces the limits that matter here (2000-character messages, one initial interaction reply, role hierarchy,
send failures) but it is NOT Discord. Passing against it does not replace a rehearsal on a real test server.
Call install() before importing any project module that imports discord.
"""
import asyncio
import importlib
import itertools
import sys
import types
from pathlib import Path

_ids = itertools.count(1000)


class HTTPException(Exception):
    pass


class Forbidden(HTTPException):
    pass


class NotFound(HTTPException):
    pass


class AllowedMentions:
    def __init__(self, **options):
        self.options = options

    @classmethod
    def none(cls):
        return cls()


class PermissionOverwrite:
    def __init__(self, **permissions):
        self.permissions = permissions


class File:
    def __init__(self, path, filename=None):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(path)
        self.filename = filename or self.path.name


class Embed:
    def __init__(self, title='', description='', color=None):
        self.title, self.description, self.fields = title, description, []

    def add_field(self, name, value, inline=True):
        self.fields.append((name, value))

    def set_footer(self, text=''):
        self.footer = text


class Color:
    @staticmethod
    def dark_teal():
        return 0


class ButtonStyle:
    success, danger, secondary = 'success', 'danger', 'secondary'


class Intents:
    @classmethod
    def default(cls):
        return cls()


class Object:
    def __init__(self, id):
        self.id = id


class Attachment:
    pass


class View:
    def __init__(self, timeout=180):
        self.timeout = timeout

    def stop(self):
        pass


class Button:
    pass


def button(**_):
    return lambda func: func


def utils_get(iterable, **attrs):
    return next((x for x in iterable if all(getattr(x, k, None) == v for k, v in attrs.items())), None)


class Role:
    def __init__(self, name, position):
        self.id, self.name, self.position = next(_ids), name, position

    def __ge__(self, other):
        return self.position >= other.position


class Permissions:
    def __init__(self, value, administrator=False):
        self.administrator = administrator
        self._value = value

    def __getattr__(self, name):
        return self._value


class Member:
    def __init__(self, guild, name, bot=False, administrator=False):
        self.guild, self.id, self.display_name, self.bot = guild, next(_ids), name, bot
        self.roles = [guild.default_role]
        self.guild_permissions = Permissions(bot, administrator)

    @property
    def mention(self):
        return f'<@{self.id}>'

    @property
    def top_role(self):
        return max(self.roles, key=lambda r: r.position)

    def _check(self, role):
        if self.guild.me and role.position >= self.guild.me.top_role.position:
            raise Forbidden('Missing Permissions (role hierarchy)')

    async def add_roles(self, *roles, reason=None):
        await asyncio.sleep(0)
        for role in roles:
            self._check(role)
        self.roles += [r for r in roles if r not in self.roles]

    async def remove_roles(self, *roles, reason=None):
        for role in roles:
            self._check(role)
            if role in self.roles:
                self.roles.remove(role)


class Message:
    def __init__(self, channel, content, file=None, view=None, embed=None):
        self.id, self.channel, self.content = next(_ids), channel, content or ''
        self.file, self.view, self.embed, self.pinned = file, view, embed, False

    async def pin(self, reason=None):
        if self.channel.pin_error:
            raise Forbidden('Missing Permissions (pin)')
        self.pinned = True


class TextChannel:
    def __init__(self, guild, name, category=None, overwrites=None):
        self.guild, self.id, self.name, self.category = guild, next(_ids), name, category
        self.overwrites, self.messages, self.topic = dict(overwrites or {}), [], None
        self.errors, self.pin_error = [], False

    async def send(self, content=None, *, file=None, view=None, embed=None, allowed_mentions=None):
        await asyncio.sleep(0)
        if self.errors:
            raise self.errors.pop(0)
        if content and len(content) > 2000:
            raise HTTPException('400 Invalid Form Body: content over 2000 characters')
        message = Message(self, content, file, view, embed)
        self.messages.append(message)
        return message

    async def edit(self, topic=None, overwrites=None, reason=None):
        if topic is not None:
            self.topic = topic
        if overwrites is not None:
            self.overwrites = dict(overwrites)

    async def set_permissions(self, target, overwrite=None, reason=None):
        self.overwrites[target] = overwrite

    def permissions_for(self, member):
        return Permissions(True)

    def allows(self, member, permission):
        """Discord's resolution order: @everyone overwrite, then role denies, then role allows."""
        if member.guild_permissions.administrator:
            return True
        everyone = self.overwrites.get(self.guild.default_role)
        value = everyone.permissions.get(permission, True) if everyone else True
        found = [o.permissions[permission] for target, o in self.overwrites.items()
                 if target is not self.guild.default_role and permission in o.permissions
                 and (target is member or target in member.roles)]
        return any(found) if found else value


class Category:
    def __init__(self, guild, name):
        self.guild, self.id, self.name = guild, next(_ids), name

    @property
    def text_channels(self):
        return [c for c in self.guild.text_channels if c.category is self]


class Guild:
    def __init__(self):
        self.id, self.text_channels, self.categories, self.members = next(_ids), [], [], {}
        self.me = None
        self.default_role = Role('@everyone', 0)
        bot_role = Role('NOEL BOT', 100)
        self.roles = [self.default_role, bot_role]
        self.me = self.add_member('NOEL', bot=True)
        self.me.roles.append(bot_role)
        self._position = 0

    def add_member(self, name, **options):
        member = Member(self, name, **options)
        self.members[member.id] = member
        return member

    def get_member(self, ident):
        return self.members.get(ident)

    async def fetch_member(self, ident):
        if ident not in self.members:
            raise NotFound('Unknown Member')
        return self.members[ident]

    def get_channel(self, ident):
        return utils_get(self.text_channels, id=ident)

    async def create_role(self, name, mentionable=False, reason=None):
        await asyncio.sleep(0)
        self._position += 1
        role = Role(name, self._position)
        self.roles.append(role)
        return role

    async def create_category(self, name, reason=None):
        category = Category(self, name)
        self.categories.append(category)
        return category

    async def create_text_channel(self, name, category=None, overwrites=None, reason=None):
        channel = TextChannel(self, name, category, overwrites)
        self.text_channels.append(channel)
        return channel


class _Response:
    def __init__(self, interaction):
        self.interaction, self.done = interaction, False

    def is_done(self):
        return self.done

    def _claim(self):
        if self.done:
            raise HTTPException('Interaction has already been acknowledged')
        self.done = True

    async def defer(self, ephemeral=False, thinking=False):
        self._claim()

    async def send_message(self, content=None, **options):
        self._claim()
        self.interaction._reply(content, options)

    async def edit_message(self, content=None, **options):
        self._claim()
        self.interaction._reply(content, options)


class _Followup:
    def __init__(self, interaction):
        self.interaction = interaction

    async def send(self, content=None, **options):
        if not self.interaction.response.done:
            raise HTTPException('Unknown Webhook: followup before the interaction was acknowledged')
        self.interaction._reply(content, options)


class Interaction:
    def __init__(self, user, channel, created_at):
        self.user, self.channel, self.created_at = user, channel, created_at
        self.guild, self.command, self.replies = user.guild, None, []
        self.response, self.followup = _Response(self), _Followup(self)

    def _reply(self, content, options):
        if content and len(content) > 2000:
            raise HTTPException('400 Invalid Form Body: reply over 2000 characters')
        self.replies.append((content or '', options))

    @property
    def text(self):
        return '\n'.join(content for content, _ in self.replies)


def command(**options):
    def wrap(func):
        func.command_options = options
        return func
    return wrap


class Group:
    def __init__(self, **options):
        self.options = options

    def command(self, **options):
        return command(**options)


class Choice:
    def __init__(self, name, value):
        self.name, self.value = name, value


class Range:
    def __class_getitem__(cls, item):
        return item[0]


def choices(**_):
    return lambda func: func


class Cog:
    @staticmethod
    def listener(name=None):
        return lambda func: func


class _Tree:
    on_error = None

    def copy_global_to(self, guild):
        pass

    async def sync(self, guild=None):
        return []


class Bot:
    def __init__(self, command_prefix='!', intents=None):
        self.guilds, self.cogs, self.views, self.tree = [], {}, [], _Tree()

    async def load_extension(self, name):
        await importlib.import_module(name).setup(self)

    async def add_cog(self, cog):
        self.cogs[type(cog).__name__] = cog

    def add_view(self, view):
        self.views.append(view)

    async def wait_until_ready(self):
        pass


class _Loop:
    """tasks.loop replacement: the rehearsal calls ticks itself, so start() does nothing."""
    def __init__(self, func):
        self.func = func

    def before_loop(self, func):
        return func

    def __get__(self, instance, owner):
        if instance is None:
            return self
        func = self.func

        class Bound:
            def start(self):
                pass

            def cancel(self):
                pass

            async def __call__(self):
                await func(instance)
        return Bound()


def loop(**_):
    return _Loop


def install():
    def module(name, **members):
        created = types.ModuleType(name)
        created.__dict__.update(members)
        sys.modules[name] = created
        return created

    app = module('discord.app_commands', command=command, Group=Group, Choice=Choice, Range=Range,
                 choices=choices, describe=choices)
    ui = module('discord.ui', View=View, Button=Button, button=button)
    utils = module('discord.utils', get=utils_get)
    cogs = module('discord.ext.commands', Cog=Cog, Bot=Bot)
    tasks = module('discord.ext.tasks', loop=loop)
    ext = module('discord.ext', commands=cogs, tasks=tasks)
    exported = (HTTPException, Forbidden, NotFound, AllowedMentions, PermissionOverwrite, File, Embed, Color,
                ButtonStyle, Intents, Object, Attachment, Role, Member, Message, TextChannel, Guild, Interaction)
    module('discord', app_commands=app, ui=ui, utils=utils, ext=ext, **{x.__name__: x for x in exported})
