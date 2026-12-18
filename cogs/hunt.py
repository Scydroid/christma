import discord
from discord import app_commands
from discord.ext import commands
from services.content import CLUES
from services.permissions import is_staff,is_director
from services.cooperation import collection_complete
from services import delivery,story
from config import ROOT
from pathlib import Path
from services.content import MISSIONS

class HuntCog(commands.Cog):
    def __init__(self,bot):
        self.bot=bot
        for clue in CLUES:
            self.bot.db.execute('INSERT OR IGNORE INTO clues(clue_id,released) VALUES(?,0)',(clue['clue_id'],))
    def clue(self,cid): return next((c for c in CLUES if c['clue_id']==cid),None)
    @app_commands.command(name='hunt_status',description='Show your released clue discoveries without revealing sealed clues')
    async def status(self,interaction:discord.Interaction):
        released=self.bot.db.one('SELECT COUNT(*) n FROM clues WHERE released=1')['n']
        found=self.bot.db.one('SELECT COUNT(*) n FROM discoveries WHERE user_id=?',(str(interaction.user.id),))['n']
        await interaction.response.send_message(f'Released evidence items: {released}\nYour discoveries: {found}\nUse `/hunt_discover clue_id` in the channel containing a released clue.',ephemeral=True)
    @app_commands.command(name='hunt_discover',description='Record discovery of a released clue by its evidence ID')
    async def discover(self,interaction:discord.Interaction,clue_id:str):
        db=self.bot.db
        c=self.clue(clue_id.strip().upper())
        if not c:
            return await interaction.response.send_message('Unknown evidence ID. Read the bold EVIDENCE ID on the clue message.',ephemeral=True)
        row=db.one('SELECT released,channel_id FROM clues WHERE clue_id=?',(c['clue_id'],))
        if not row or not row['released']:
            return await interaction.response.send_message('That evidence has not been released yet.',ephemeral=True)
        if interaction.channel and interaction.channel.name!=c['channel']:
            return await interaction.response.send_message(f'Discover this evidence in #{c["channel"]}.',ephemeral=True)
        cur=db.execute('INSERT OR IGNORE INTO discoveries VALUES(?,?,?)',(c['clue_id'],str(interaction.user.id),interaction.created_at.isoformat()))
        if cur.rowcount:
            db.add_score(user_id=interaction.user.id,points=c['points'],reason=f"Hidden clue: {c['clue_id']}",source_key=f'clue:{c["clue_id"]}:{interaction.user.id}')
            team=db.one('SELECT team_id FROM team_members WHERE user_id=?',(str(interaction.user.id),))
            if team:
                db.add_score(team_id=team['team_id'],points=c['points'],reason=f"Team clue: {c['clue_id']}",source_key=f'clue-team:{c["clue_id"]}:{team["team_id"]}')
        await interaction.response.send_message('Evidence discovery recorded. Share the fragment with your team and continue the investigation.',ephemeral=True)
    @app_commands.command(name='hunt_submit',description='Submit a combined treasure-hunt codeword')
    async def submit(self,interaction:discord.Interaction,codeword:str):
        if codeword.strip().casefold()!='open': return await interaction.response.send_message('The fragments do not form a recognised codeword yet.',ephemeral=True)
        ok,why=collection_complete(self.bot.db,MISSIONS['d2_open'],interaction.user.id)
        if not ok: return await interaction.response.send_message(why or 'The full cooperative fragment set is incomplete.',ephemeral=True)
        await interaction.response.send_message('Fragment sequence accepted. Submit `/answer d2_open OPEN` to complete the mission.',ephemeral=True)
    @app_commands.command(name='hunt_release',description='Staff: preview and release a configured clue')
    async def release(self,interaction:discord.Interaction,clue_id:str,confirm:bool=False,asset:discord.Attachment | None=None):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        async def reply(text): await interaction.followup.send(text,ephemeral=True)
        db=self.bot.db; c=story.find_clue(clue_id)
        if not c: return await reply('Unknown clue ID.')
        cid=c['clue_id']
        if story.clue_released(db,cid) or delivery.exists(db,'CLUE_'+cid): return await reply('This clue was already released or is queued. See `/noel ops deliveries`.')
        blockers=story.clue_blockers(db,c)
        if blockers: return await reply('This clue is sealed: '+'; '.join(blockers)+'.')
        if c.get('approval_required') and not confirm:
            return await reply(f"**STAFF PREVIEW · {cid}**\nChannel: #{c['channel']}\nContent: {c['content']}\nStaff note: {c['staff_note']}\n\nThis clue requires Event Director approval. Re-run with `confirm: true` after review.")
        if c.get('approval_required') and not is_director(interaction.user): return await reply('This clue requires Event Director approval, not general staff approval.')
        if self.bot.test_mode or not self.bot.live_mode: return await reply('Dry-run only. Live clue release is disabled in configuration.')
        if asset:
            folder=ROOT/'data'/'uploads'; folder.mkdir(parents=True,exist_ok=True)
            name=cid+Path(asset.filename).suffix.lower()[:8]
            await asset.save(folder/name); db.set_setting('clue_asset:'+cid,'data/uploads/'+name)
        db.set_setting('clue_auto_approved:'+cid,True)
        story.queue_clue(db,c); db.audit(interaction.user.id,'clue_release_requested',cid,'Staff approved release')
        await story.pump(self.bot)
        await reply(f'Released {cid} in #{c["channel"]}.' if story.clue_released(db,cid) else f'{cid} is queued but not posted yet. Check `/noel ops alerts`.')
    @app_commands.command(name='hunt_preview',description='Staff: preview a clue without publishing it')
    async def preview(self,interaction:discord.Interaction,clue_id:str):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        c=self.clue(clue_id)
        if not c: return await interaction.response.send_message('Unknown clue.',ephemeral=True)
        await interaction.response.send_message(f"**{clue_id}** · Day {c['day']} · #{c['channel']}\n{c['content']}\n\n**Staff note:** {c['staff_note']}",ephemeral=True)
async def setup(bot): await bot.add_cog(HuntCog(bot))
