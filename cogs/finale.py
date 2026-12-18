import discord
from discord import app_commands
from discord.ext import commands
from services.permissions import is_staff,is_director
from services.event_clock import vote_window, finale_due_at
from services import clock,delivery,finale,story
from config import ALLOW_VOTE_CHANGES, EXCLUDED_VOTE_USER_IDS

class FinaleCog(commands.Cog):
    def __init__(self,bot): self.bot=bot
    @app_commands.command(name='vote',description='Cast your Christmas decision vote')
    @app_commands.choices(choice=[app_commands.Choice(name='A · Restore the Archive',value='A'),app_commands.Choice(name='B · Complete Synchronization',value='B')])
    async def vote(self,interaction:discord.Interaction,choice:str):
        db=self.bot.db; choice=choice.upper()
        async def reply(text): await interaction.response.send_message(text,ephemeral=True)
        if choice not in ('A','B'): return await reply('Choose A or B.')
        state=db.one('SELECT day,status FROM event_state WHERE id=1')
        if finale.executed(db) or state['status']=='completed': return await reply('The decision has already been made.')
        if state['status']=='paused': return await reply('The event is paused. Voting resumes when the event does.')
        vote_start,vote_end=vote_window(db)
        if vote_start is None: return await reply('The event clock has not started yet.')
        now=clock.now()
        if not self.bot.test_mode and now<vote_start: return await reply(f'The community vote opens <t:{int(vote_start.timestamp())}:f>.')
        if not self.bot.test_mode and now>vote_end: return await reply('The community vote has closed.')
        if state['day']!=3: return await reply('The Christmas decision is not open yet.')
        if interaction.user.bot or str(interaction.user.id) in EXCLUDED_VOTE_USER_IDS: return await reply('This account is not eligible to vote.')
        changes=db.setting('allow_vote_changes',ALLOW_VOTE_CHANGES)
        existing=db.one('SELECT choice FROM votes WHERE user_id=?',(str(interaction.user.id),))
        if existing and existing['choice']!=choice and not changes: return await reply('Your vote is already recorded. Vote changes are currently disabled.')
        db.execute('INSERT INTO votes(user_id,choice,created_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET choice=excluded.choice,created_at=excluded.created_at',(str(interaction.user.id),choice,now.isoformat()))
        await reply(f'Your vote for **{choice}** has been recorded.'+(' You may change it until the vote closes.' if changes else ''))
    @app_commands.command(name='vote_status',description='Show current Christmas decision totals')
    async def vote_status(self,interaction:discord.Interaction):
        from config import VOTE_TOTALS_HIDDEN
        if self.bot.db.setting('vote_totals_hidden',VOTE_TOTALS_HIDDEN) and not is_staff(interaction.user):
            return await interaction.response.send_message('Vote totals are sealed until the finale. Your vote remains recorded.',ephemeral=True)
        rows=self.bot.db.all('SELECT choice,COUNT(*) n FROM votes GROUP BY choice'); counts={r['choice']:r['n'] for r in rows}
        await interaction.response.send_message(f"A · Restore the Archive: {counts.get('A',0)}\nB · Perfect Christmas: {counts.get('B',0)}",ephemeral=True)
    @app_commands.command(name='finalize',description='Director: execute the finale (only needed for ties, no votes or a missed run)')
    async def finalize(self,interaction:discord.Interaction,tie_breaker:str=''):
        if not is_director(interaction.user): return await interaction.response.send_message('Event Director only. The finale is irreversible.',ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        async def reply(text): await interaction.followup.send(text,ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await reply('Dry-run: the finale cannot be executed unless TEST_MODE=false and LIVE_MODE=true.')
        db=self.bot.db; now=clock.now(); finale_at=finale_due_at(db)
        if finale_at is None: return await reply('The event clock has not started.')
        if finale.executed(db): return await reply('The finale has already been executed. It cannot run twice.')
        if now<finale_at: return await reply(f'The finale is scheduled for <t:{int(finale_at.timestamp())}:f>.')
        branch,reason=finale.evaluate(db,tie_breaker,now)
        if not branch:
            messages={'no_votes':'There are no votes and no override. Choose with `/finalize tie_breaker:A` or `B`.',
                      'vote_open':'The vote window is still open.','paused':'Resume the event first.',
                      'not_active':'The event is not active.','chapter_3_not_open':'Chapter 3 must be active before the finale can execute.'}
            return await reply(messages.get(reason,f'The finale cannot run: {reason}.'))
        if not finale.execute(db,branch,interaction.user.id): return await reply('The finale has already been executed. It cannot run twice.')
        await story.pump(self.bot)
        posted=delivery.group_sent(db,'FINALE')
        await reply(f'Finale executed: **{finale.TITLES[branch]}**.'+('' if posted else ' The post has not gone through yet; it will be retried. Check `/noel ops alerts`.'))
    @app_commands.command(name='override_status',description='Staff: inspect final override state')
    async def override_status(self,interaction:discord.Interaction):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        state=self.bot.db.one('SELECT override_found,finale_executed FROM event_state WHERE id=1')
        await interaction.response.send_message(f"Override discovered: {bool(state['override_found'])}\nFinale executed: {bool(state['finale_executed'])}",ephemeral=True)
async def setup(bot): await bot.add_cog(FinaleCog(bot))
