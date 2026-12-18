import discord
from discord import app_commands
from discord.ext import commands
from config import MAX_TEAM_SIZE

class TeamCog(commands.Cog):
    def __init__(self,bot): self.bot=bot
    team=app_commands.Group(name='team',description='NOEL investigator teams')
    @team.command(name='create',description='Create an investigator team')
    async def create(self,interaction:discord.Interaction,name:str):
        if self.bot.db.one('SELECT team_id FROM team_members WHERE user_id=?',(str(interaction.user.id),)): return await interaction.response.send_message('Leave your current team first.',ephemeral=True)
        try:
            cur=self.bot.db.execute('INSERT INTO teams(name,owner_id,created_at) VALUES(?,?,?)',(name[:40],str(interaction.user.id),interaction.created_at.isoformat()))
            tid=cur.lastrowid; self.bot.db.execute('INSERT INTO team_members VALUES(?,?,?)',(tid,str(interaction.user.id),interaction.created_at.isoformat()))
        except Exception: return await interaction.response.send_message('That team name is already in use.',ephemeral=True)
        await interaction.response.send_message(f'Team **{name}** created. Team ID: `{tid}`.',ephemeral=True)
    @team.command(name='invite',description='Invite another investigator to your current team')
    async def invite(self,interaction:discord.Interaction,user:discord.Member):
        row=self.bot.db.one('SELECT team_id FROM team_members WHERE user_id=?',(str(interaction.user.id),))
        if not row: return await interaction.response.send_message('Create or join a team before inviting someone.',ephemeral=True)
        if user.bot: return await interaction.response.send_message('Bots cannot join investigator teams.',ephemeral=True)
        if self.bot.db.one('SELECT 1 FROM team_members WHERE user_id=?',(str(user.id),)): return await interaction.response.send_message('That investigator already belongs to a team.',ephemeral=True)
        tid=row['team_id']; count=self.bot.db.one('SELECT COUNT(*) n FROM team_members WHERE team_id=?',(tid,))['n']
        if count>=MAX_TEAM_SIZE: return await interaction.response.send_message('Your team is full.',ephemeral=True)
        self.bot.db.execute('INSERT OR REPLACE INTO team_invites VALUES(?,?,?,?)',(tid,str(user.id),str(interaction.user.id),interaction.created_at.isoformat()))
        team=self.bot.db.one('SELECT name FROM teams WHERE id=?',(tid,))
        await interaction.response.send_message(f'{user.mention}, you have been invited to **{team["name"]}**. Accept by running `/team join team_id:{tid}`.',allowed_mentions=discord.AllowedMentions(users=[user]))
    @team.command(name='join',description='Join a team using its numeric ID')
    async def join(self,interaction:discord.Interaction,team_id:int):
        if self.bot.db.one('SELECT 1 FROM team_members WHERE user_id=?',(str(interaction.user.id),)): return await interaction.response.send_message('You already belong to a team.',ephemeral=True)
        team=self.bot.db.one('SELECT * FROM teams WHERE id=?',(team_id,))
        if not team: return await interaction.response.send_message('Team not found.',ephemeral=True)
        if not self.bot.db.one('SELECT 1 FROM team_invites WHERE team_id=? AND user_id=?',(team_id,str(interaction.user.id))):
            return await interaction.response.send_message('You need an invitation from a member of that team first.',ephemeral=True)
        count=self.bot.db.one('SELECT COUNT(*) n FROM team_members WHERE team_id=?',(team_id,))['n']
        if count>=MAX_TEAM_SIZE: return await interaction.response.send_message('That team is full.',ephemeral=True)
        self.bot.db.execute('INSERT INTO team_members VALUES(?,?,?)',(team_id,str(interaction.user.id),interaction.created_at.isoformat()))
        self.bot.db.execute('DELETE FROM team_invites WHERE team_id=? AND user_id=?',(team_id,str(interaction.user.id)))
        await interaction.response.send_message(f'You joined **{team["name"]}**.',ephemeral=True)
    @team.command(name='leave',description='Leave your current team')
    async def leave(self,interaction:discord.Interaction):
        self.bot.db.execute('DELETE FROM team_members WHERE user_id=?',(str(interaction.user.id),)); await interaction.response.send_message('You left your team.',ephemeral=True)
    @team.command(name='info',description='Show your team roster and score')
    async def info(self,interaction:discord.Interaction):
        row=self.bot.db.one('SELECT team_id FROM team_members WHERE user_id=?',(str(interaction.user.id),))
        if not row: return await interaction.response.send_message('You are not in a team.',ephemeral=True)
        team=self.bot.db.one('SELECT * FROM teams WHERE id=?',(row['team_id'],)); members=self.bot.db.all('SELECT user_id FROM team_members WHERE team_id=?',(row['team_id'],))
        names=[(interaction.guild.get_member(int(x['user_id'])).display_name if interaction.guild.get_member(int(x['user_id'])) else x['user_id']) for x in members]
        await interaction.response.send_message(f"**{team['name']}** · {len(names)}/{MAX_TEAM_SIZE}\n"+'\n'.join(names)+f"\nTeam score: {self.bot.db.team_score(team['id'])}",ephemeral=True)
    @team.command(name='leaderboard',description='Show team scores')
    async def leaderboard(self,interaction:discord.Interaction):
        rows=self.bot.db.team_ranking(10)
        hidden=self.bot.db.setting('leaderboard_hidden',False)
        await interaction.response.send_message('\n'.join(f"{i}. **{r['name']}** · {r['score']} pts" for i,r in enumerate(rows,1)) or 'No teams yet.',ephemeral=hidden)
async def setup(bot): await bot.add_cog(TeamCog(bot))
