import discord
from discord import app_commands
from services.permissions import CHANNELS,ROLES,is_director,bot_permissions_ok,desired_overwrites
from services.guild import build_overwrites

class SetupConfirm(discord.ui.View):
    def __init__(self,cog,author_id): super().__init__(timeout=120); self.cog=cog; self.author_id=author_id
    @discord.ui.button(label='Confirm server setup',style=discord.ButtonStyle.danger)
    async def confirm(self,interaction:discord.Interaction,button:discord.ui.Button):
        if interaction.user.id!=self.author_id or not is_director(interaction.user):
            return await interaction.response.send_message('Only the Event Director who opened this preview can confirm.',ephemeral=True)
        if self.cog.bot.test_mode or not self.cog.bot.live_mode:
            return await interaction.response.send_message('Live setup is disabled. Set TEST_MODE=false and LIVE_MODE=true in .env, restart, then preview again.',ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        result=await self.cog.create_server(interaction.guild)
        await interaction.followup.send(result,ephemeral=True); self.stop()
    @discord.ui.button(label='Cancel',style=discord.ButtonStyle.secondary)
    async def cancel(self,interaction:discord.Interaction,button:discord.ui.Button):
        await interaction.response.edit_message(content='Setup cancelled. No server changes were made.',view=None); self.stop()

class SetupCog:
    def __init__(self,bot): self.bot=bot
    async def create_server(self,guild):
        if not bot_permissions_ok(guild): return 'Missing bot permissions. Grant Manage Channels, Manage Roles, View Channels and Send Messages.'
        db=self.bot.db; created=[]; existing=[]; failed=[]
        category=discord.utils.get(guild.categories,name='THE NOEL EVE')
        if category: existing.append('Category THE NOEL EVE')
        else: category=await guild.create_category('THE NOEL EVE',reason='NOEL Protocol event setup'); created.append('Category THE NOEL EVE')
        roles={}
        for name in ROLES:
            role=discord.utils.get(guild.roles,name=name)
            if role: existing.append('Role '+name)
            else: role=await guild.create_role(name=name,mentionable=False,reason='NOEL Protocol event setup'); created.append('Role '+name)
            roles[name]=role; db.execute('INSERT OR REPLACE INTO resources VALUES(?,?,?)',('role',name,str(role.id)))
        for name in CHANNELS:
            # Reuse only a same-named channel already inside the NOEL category.
            channel=discord.utils.get(category.text_channels,name=name)
            wanted=build_overwrites(guild,desired_overwrites(db,name),roles)
            try:
                if channel:
                    existing.append('Channel #'+name)
                    merged=dict(channel.overwrites); merged.update(wanted)  # keep unrelated overwrites
                    await channel.edit(overwrites=merged,reason='NOEL event permission reconciliation')
                else:
                    channel=await guild.create_text_channel(name,category=category,overwrites=wanted,reason='NOEL Protocol event setup')
                    created.append('Channel #'+name)
            except discord.HTTPException as error:
                failed.append(f'#{name}: {error}')
                continue
            db.execute('INSERT OR REPLACE INTO resources VALUES(?,?,?)',('channel',name,str(channel.id)))
        db.execute('INSERT OR REPLACE INTO resources VALUES(?,?,?)',('category','THE NOEL EVE',str(category.id)))
        return '**Setup complete.**\nCreated: '+(', '.join(created) or 'Nothing new')+'\nAlready existed: '+(', '.join(existing) or 'None')+('\nFAILED: '+'; '.join(failed) if failed else '')
