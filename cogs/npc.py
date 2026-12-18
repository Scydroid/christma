import discord
from discord import app_commands
from discord.ext import commands
from services.content import NPCS
from services.permissions import is_staff

class NPCCog(commands.Cog):
    def __init__(self,bot):
        self.bot=bot
        self.last_talk={}
        for name, data in NPCS.items():
            default_mode = 'automated'
            self.bot.db.execute('INSERT OR IGNORE INTO npc_state(npc,mode,unlocked,paused) VALUES(?,?,?,0)', (name, default_mode, '[]'))
        if not self.bot.db.setting('npc_default_automation_migrated', False):
            self.bot.db.execute("UPDATE npc_state SET mode='automated' WHERE npc='The Caroler' AND mode='manual' AND NOT EXISTS (SELECT 1 FROM settings WHERE key='npc_mode_explicit:The Caroler')")
            self.bot.db.set_setting('npc_default_automation_migrated', True)
    npc=app_commands.Group(name='talk',description='Speak with a NOEL character')
    @npc.command(name='mara',description='Speak with Mara Vale')
    async def mara(self,interaction:discord.Interaction,topic:str='fallback'):
        await self.respond(interaction,'Mara Vale',topic)
    @npc.command(name='elias',description='Speak with Elias Voss')
    async def elias(self,interaction:discord.Interaction,topic:str='fallback'):
        await self.respond(interaction,'Elias Voss',topic)
    @npc.command(name='finch',description='Speak with Mr. Finch')
    async def finch(self,interaction:discord.Interaction,topic:str='fallback'):
        await self.respond(interaction,'Mr. Finch',topic)
    @npc.command(name='caroler',description='Speak with the Caroler')
    async def caroler(self,interaction:discord.Interaction,topic:str='fallback'):
        await self.respond(interaction,'The Caroler',topic)
    @npc.command(name='wren',description='Speak with Dr. Silas Wren')
    async def wren(self,interaction:discord.Interaction,topic:str='fallback'):
        await self.respond(interaction,'Dr. Silas Wren',topic)
    @npc.command(name='anna',description='Speak with Anna Voss')
    async def anna(self,interaction:discord.Interaction,topic:str='fallback'):
        await self.respond(interaction,'Anna Voss',topic)
    async def respond(self,interaction,npc,topic):
        from config import ANSWER_COOLDOWN_SECONDS
        now=interaction.created_at.timestamp(); key=(interaction.user.id,npc)
        previous=self.bot.db.one('SELECT created_at FROM npc_logs WHERE user_id=? AND npc=? ORDER BY id DESC LIMIT 1',(str(interaction.user.id),npc))
        if previous:
            from datetime import datetime
            last_at=datetime.fromisoformat(previous['created_at'])
            if (interaction.created_at-last_at).total_seconds()<max(15,ANSWER_COOLDOWN_SECONDS*3):
                return await interaction.response.send_message('The signal is quiet. Wait a little before contacting this character again.',ephemeral=True)
        if now-self.last_talk.get(key,0)<max(15,ANSWER_COOLDOWN_SECONDS*3):
            return await interaction.response.send_message('The signal is quiet. Wait a little before contacting this character again.',ephemeral=True)
        self.last_talk[key]=now
        p=NPCS[npc]; row=self.bot.db.one('SELECT mode,paused FROM npc_state WHERE npc=?',(npc,))
        if row and (row['paused'] or row['mode']=='manual'):
            return await interaction.response.send_message('This character is currently operated by event staff. Please visit #interrogation-room.',ephemeral=True)
        # Three-day canon gates: Caroler enters on Day 2; Wren and Anna are reserved for Day 3.
        state=self.bot.db.one('SELECT day,finale_executed,branch FROM event_state WHERE id=1')
        day=state['day']
        if npc in ('Dr. Silas Wren','Anna Voss') and day<3: return await interaction.response.send_message('The transmission is not available yet.',ephemeral=True)
        if npc=='The Caroler' and day<2: return await interaction.response.send_message('No response on this frequency yet.',ephemeral=True)
        if npc=='The Caroler' and not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',('d2_open',)): return await interaction.response.send_message('The Caroler has not entered the investigation yet.',ephemeral=True)
        if npc=='Mr. Finch' and day<1: return await interaction.response.send_message('The clockmaker is not answering yet.',ephemeral=True)
        if npc=='Dr. Silas Wren' and not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',('d3_sentence',)): return await interaction.response.send_message('The final transmission has not been unlocked.',ephemeral=True)
        staff_unlocked = topic in self.bot.db.setting('npc_unlocked:'+npc, [])
        if not staff_unlocked:
            if npc=='Elias Voss' and topic=='memory' and (day<2 or not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',('d2_open',))): return await interaction.response.send_message('That recording has not been recovered yet.',ephemeral=True)
            if npc=='Mr. Finch' and topic=='riddle' and not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',('d1_noel',)): return await interaction.response.send_message('Mr. Finch will not speak about the counter-sequence before the archive is found.',ephemeral=True)
            if npc=='Mara Vale' and topic=='reveal' and not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',('d2_anna',)): return await interaction.response.send_message('Mara is not ready to discuss that memory yet.',ephemeral=True)
            if npc=='Elias Voss' and topic=='sister' and not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',('d2_clock',)): return await interaction.response.send_message('That memory is still fragmented.',ephemeral=True)
            if npc=='The Caroler' and topic in ('correct_accusation','wrong_accusation') and not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',('d2_caroler',)): return await interaction.response.send_message('The evidence is not complete enough to confront the singer.',ephemeral=True)
            if npc=='Dr. Silas Wren' and topic in ('final','motives') and not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',('d3_sentence',)): return await interaction.response.send_message('The final interrogation has not been unlocked.',ephemeral=True)
        if npc=='Anna Voss' and not (state['finale_executed'] and state['branch']=='A'): return await interaction.response.send_message('No voice answers. The twelfth bell remains silent.',ephemeral=True)
        message=p['branches'].get(topic,p['fallback'])
        self.bot.db.execute('INSERT INTO npc_logs(npc,user_id,message,created_at) VALUES(?,?,?,?)',(npc,str(interaction.user.id),topic,interaction.created_at.isoformat()))
        await interaction.response.send_message(f'**{npc}:** {message}',ephemeral=True)
    @app_commands.command(name='npc_mode',description='Staff: switch NPC between manual and automated operation')
    async def mode(self,interaction:discord.Interaction,npc:str,mode:str):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        if npc not in NPCS or mode not in ('manual','automated'): return await interaction.response.send_message('Use a configured NPC name and mode manual/automated.',ephemeral=True)
        self.bot.db.execute('INSERT INTO npc_state(npc,mode) VALUES(?,?) ON CONFLICT(npc) DO UPDATE SET mode=excluded.mode',(npc,mode)); self.bot.db.set_setting('npc_mode_explicit:'+npc,True); self.bot.db.audit(interaction.user.id,'npc_mode',npc,mode)
        await interaction.response.send_message(f'{npc} is now **{mode}**.',ephemeral=True)
    @app_commands.command(name='npc_pause',description='Staff: pause an NPC')
    async def pause(self,interaction:discord.Interaction,npc:str,paused:bool=True):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        if npc not in NPCS: return await interaction.response.send_message('Unknown NPC.',ephemeral=True)
        self.bot.db.execute('INSERT INTO npc_state(npc,paused) VALUES(?,?) ON CONFLICT(npc) DO UPDATE SET paused=excluded.paused',(npc,int(paused)))
        await interaction.response.send_message(f'{npc}: paused={paused}.',ephemeral=True)
    @app_commands.command(name='npc_unlock',description='Staff: unlock one approved dialogue branch for an NPC')
    async def unlock_branch(self,interaction:discord.Interaction,npc:str,branch:str):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        if npc not in NPCS or branch not in NPCS[npc]['branches']: return await interaction.response.send_message('Unknown NPC or dialogue branch.',ephemeral=True)
        unlocked=self.bot.db.setting('npc_unlocked:'+npc,[])
        if branch not in unlocked: unlocked.append(branch)
        self.bot.db.set_setting('npc_unlocked:'+npc,unlocked)
        self.bot.db.audit(interaction.user.id,'npc_branch_unlock',npc,branch)
        await interaction.response.send_message(f'Unlocked `{branch}` for {npc}. Existing story gates still apply.',ephemeral=True)

    @app_commands.command(name='npc_branch',description='Staff: publish one canon-approved NPC dialogue branch')
    async def speak_branch(self,interaction:discord.Interaction,npc:str,branch:str,channel_name:str='emergency-broadcast'):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        if npc not in NPCS or branch not in NPCS[npc]['branches']: return await interaction.response.send_message('Unknown NPC or branch.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await interaction.response.send_message('Dry-run: nothing was posted.',ephemeral=True)
        channel=discord.utils.get(interaction.guild.text_channels,name=channel_name)
        if not channel: return await interaction.response.send_message('Target channel not found.',ephemeral=True)
        message=NPCS[npc]['branches'][branch]
        await channel.send(f'**{npc}:** {message}',allowed_mentions=discord.AllowedMentions.none())
        self.bot.db.execute('INSERT INTO npc_logs(npc,user_id,message,created_at) VALUES(?,?,?,?)',(npc,str(interaction.user.id),branch,interaction.created_at.isoformat()))
        self.bot.db.audit(interaction.user.id,'npc_branch_post',npc,branch+' -> #'+channel_name)
        await interaction.response.send_message(f'Published the approved `{branch}` branch for {npc} in #{channel_name}.',ephemeral=True)

    @app_commands.command(name='npc_transcript',description='Staff: show recent dialogue history for an NPC')
    async def transcript(self,interaction:discord.Interaction,npc:str):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        if npc not in NPCS: return await interaction.response.send_message('Unknown NPC.',ephemeral=True)
        rows=self.bot.db.all('SELECT user_id,message,created_at FROM npc_logs WHERE npc=? ORDER BY id DESC LIMIT 20',(npc,))
        body='\n'.join(f"`{r['created_at'][:16]}` · `{r['user_id']}` · {r['message']}" for r in rows) or 'No dialogue logged.'
        await interaction.response.send_message(f'**{npc} transcript**\n{body}'[:1990],ephemeral=True)

    @app_commands.command(name='npc_speak',description='Staff: post an in-character NPC message')
    async def speak(self,interaction:discord.Interaction,npc:str,message:str,channel_name:str='emergency-broadcast'):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        if npc not in NPCS: return await interaction.response.send_message('Unknown NPC.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await interaction.response.send_message('Dry-run: nothing was posted.',ephemeral=True)
        channel=discord.utils.get(interaction.guild.text_channels,name=channel_name)
        if not channel: return await interaction.response.send_message('Target channel not found.',ephemeral=True)
        await channel.send(f'**{npc}:** {message}',allowed_mentions=discord.AllowedMentions.none())
        self.bot.db.audit(interaction.user.id,'npc_speak',npc,f'#{channel_name}: {message[:300]}')
        self.bot.db.execute('INSERT INTO npc_logs(npc,user_id,message,created_at) VALUES(?,?,?,?)',(npc,str(interaction.user.id),'manual: '+message[:300],interaction.created_at.isoformat()))
        await interaction.response.send_message(f'NPC line posted to #{channel_name}.',ephemeral=True)
async def setup(bot): await bot.add_cog(NPCCog(bot))
