from __future__ import annotations
import logging, discord
from discord.ext import commands
from config import TOKEN, GUILD_ID, TEST_MODE, LIVE_MODE, LOG_DIR, ROOT
from services.database import Database
from services import alerts

logging.basicConfig(level=logging.INFO, handlers=[logging.FileHandler(LOG_DIR/'bot.log',encoding='utf-8'),logging.StreamHandler()], format='%(asctime)s %(levelname)s %(name)s: %(message)s')

class NoelBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = False
        super().__init__(command_prefix='!', intents=intents)
        self.db=Database(); self.test_mode=TEST_MODE; self.live_mode=LIVE_MODE; self.root_path=ROOT
    async def on_command_failure(self, interaction, error):
        logging.error('Command failed', exc_info=error)
        name = interaction.command.name if interaction.command else 'unknown'
        original = getattr(error, 'original', error)
        alerts.raise_alert(self.db, 'command:' + name, f'`/{name}` failed: {type(original).__name__}: {original}')
        text = 'Something went wrong. Event staff have been alerted.'
        try:
            if interaction.response.is_done(): await interaction.followup.send(text, ephemeral=True)
            else: await interaction.response.send_message(text, ephemeral=True)
        except discord.HTTPException:
            logging.exception('Could not tell the user about a failed command')
        await alerts.flush(self)
    async def setup_hook(self):
        self.tree.on_error = self.on_command_failure
        for ext in ('cogs.missions','cogs.hunt','cogs.registration','cogs.teams','cogs.npc','cogs.finale','cogs.event_tools','cogs.scheduler'):
            await self.load_extension(ext)
        if GUILD_ID:
            guild=discord.Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            try: await self.tree.sync(guild=guild)
            except discord.Forbidden: logging.exception('Slash-command sync was denied. Check bot invite scope and application/server access.')
        else:
            try: await self.tree.sync()
            except discord.Forbidden: logging.exception('Global slash-command sync was denied.')
    async def on_ready(self):
        logging.info('Logged in as %s | test=%s live=%s | SQLite integrity=ok',self.user,self.test_mode,self.live_mode)
        # Persistent clue views are registered by the hunt cog.

if __name__=='__main__':
    if not TOKEN or TOKEN=='YOUR_BOT_TOKEN_HERE': raise SystemExit('DISCORD_TOKEN is missing. Copy .env.example to .env and add your real bot token.')
    NoelBot().run(TOKEN, log_handler=None)
