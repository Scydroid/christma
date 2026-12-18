import logging
from datetime import datetime
import discord
from discord import app_commands
from discord.ext import commands
from services.content import MISSIONS
from services.answer_validation import validate
from services.event_logic import mission_available,update_unlocks,award_completion_bonuses
from config import ANSWER_COOLDOWN_SECONDS
from services.cooperation import collection_complete
from services.permissions import is_staff
from services import alerts,clock,delivery,finale,story

class MissionCog(commands.Cog):
    def __init__(self,bot): self.bot=bot; self.last_attempt={}
    @app_commands.command(name='answer',description='Submit an answer to an active NOEL mission')
    @app_commands.describe(mission_id='Mission identifier',answer='Your answer')
    async def answer(self,interaction:discord.Interaction,mission_id:str,answer:str):
        # Story posts and role grants can take longer than Discord's 3-second reply window.
        await interaction.response.defer(ephemeral=True,thinking=True)
        async def reply(text): await interaction.followup.send(text,ephemeral=True)
        db=self.bot.db; mission_id=mission_id.strip().lower(); m=MISSIONS.get(mission_id)
        if not m: return await reply('Unknown mission ID. Use `/event progress` for active missions.')
        if finale.executed(db): return await reply('The investigation has ended. No further answers are accepted.')
        if interaction.channel and interaction.channel.name!=m['channel']:
            return await reply(f'This answer belongs in #{m["channel"]}.')
        if not mission_available(db,mission_id): return await reply('That mission is not active or its prerequisites are incomplete.')
        now=interaction.created_at.timestamp(); key=interaction.user.id
        previous=db.one('SELECT created_at FROM attempts WHERE user_id=? ORDER BY id DESC LIMIT 1',(str(key),))
        if previous and (interaction.created_at-datetime.fromisoformat(previous['created_at'])).total_seconds()<ANSWER_COOLDOWN_SECONDS:
            return await reply('Please wait a few seconds before another submission.')
        if now-self.last_attempt.get(key,0)<ANSWER_COOLDOWN_SECONDS: return await reply('Please wait a few seconds before another submission.')
        self.last_attempt[key]=now
        if db.one('SELECT 1 FROM completions WHERE mission_id=? AND user_id=?',(mission_id,str(key))):
            return await reply('You have already completed this mission.')
        complete,why=collection_complete(db,m,key)
        if not complete: return await reply(why or 'Required evidence has not been recovered.')
        if mission_id=='d3_override' and not db.one('SELECT 1 FROM discoveries WHERE clue_id=? AND user_id=?',('D3_ORNAMENTS',str(key))):
            return await reply('The override is sealed. First discover the approved twelve-ornament clue in the original photograph.')
        def record(ok):
            db.execute('INSERT INTO attempts(user_id,mission_id,answer,correct,created_at) VALUES(?,?,?,?,?)',(str(key),mission_id,answer[:200],int(ok),interaction.created_at.isoformat()))
        # Two-step Anna identity puzzle: MEMORY is an intermediate answer, not a completion.
        if mission_id=='d2_anna':
            stage_key=f'mission_stage:d2_anna:{key}'
            if db.setting(stage_key,0)==0:
                ok_stage=validate(answer,['MEMORY']); record(ok_stage)
                if not ok_stage: return await reply('Not quite. The first answer is six letters and describes what was taken, not who was taken.')
                db.set_setting(stage_key,1)
                return await reply('**Stage 1 accepted: MEMORY.** The six-letter clue is resolved. Now identify whose memory it was. The canonical name is four letters. Submit `/answer d2_anna ANNA` when ready. The mission is not complete yet.')
            if not validate(answer,['ANNA']):
                record(False)
                return await reply('The memory has been recovered. Now identify its owner from the witness evidence.')
        ok=validate(answer,m['accepted']); record(ok)
        if not ok:
            if mission_id=='d2_caroler': return await reply('**THE CAROLER**\n'+finale.ENDINGS['caroler_wrong'])
            return await reply('That does not fit the evidence yet. Re-examine the clues and try again.')
        team=db.one('SELECT team_id FROM team_members WHERE user_id=?',(str(key),))
        team_id=team['team_id'] if team else None
        cur=db.execute('INSERT OR IGNORE INTO completions(mission_id,user_id,team_id,created_at) VALUES(?,?,?,?)',(mission_id,str(key),team_id,interaction.created_at.isoformat()))
        if not cur.rowcount: return await reply('You have already completed this mission.')
        db.execute("INSERT INTO missions(mission_id,status,completed_at) VALUES(?, 'completed', ?) ON CONFLICT(mission_id) DO UPDATE SET status='completed',completed_at=excluded.completed_at",(mission_id,interaction.created_at.isoformat()))
        db.execute('UPDATE event_state SET current_mission=? WHERE id=1',(mission_id,))
        db.add_score(user_id=key,team_id=team_id,points=m['points'],reason=f"Mission: {m['title']}",source_key=f'mission:{mission_id}:{key}')
        if team_id: db.add_score(team_id=team_id,points=m['points'],reason=f"Team mission credit: {m['title']}",source_key=f'team-mission:{mission_id}:{team_id}')
        if db.one('SELECT COUNT(*) n FROM completions WHERE mission_id=?',(mission_id,))['n']==1:
            db.add_score(user_id=key,points=50,reason=f"First solve bonus: {m['title']}",source_key=f'first-solve:{mission_id}')
        required=m.get('required_clues',[])
        if m.get('collection_scope')=='team' and team_id and required:
            rows=db.all('SELECT DISTINCT user_id FROM discoveries WHERE clue_id IN ('+','.join('?' for _ in required)+') AND user_id IN (SELECT user_id FROM team_members WHERE team_id=?)',(*required,team_id))
            if len({r['user_id'] for r in rows})>=int(m.get('min_distinct_discoverers',2)):
                db.add_score(team_id=team_id,points=50,reason='Cooperative teamwork bonus',source_key=f'teamwork:{mission_id}:{team_id}')
        award_completion_bonuses(db,key,team_id)
        if mission_id=='d3_override':
            db.execute('UPDATE event_state SET override_found=1 WHERE id=1')
            db.add_score(user_id=key,points=200,reason='Successful final override bonus',source_key=f'override-bonus:{key}')
        update_unlocks(db)
        await reply(f'**Accepted.** {m["title"]} is recorded. +{m["points"]} points. Your next evidence trail is opening.')
        # Archives, story transmissions and roles: queued and retried if Discord refuses.
        try:
            await story.pump(self.bot)
        except Exception as error:
            logging.exception('Story progression after %s failed',mission_id)
            alerts.raise_alert(db,'progression',f'Story progression after {mission_id} failed and will be retried: {error}')
    @app_commands.command(name='hint',description='Request the next available hint for a mission')
    async def hint(self,interaction:discord.Interaction,mission_id:str):
        m=MISSIONS.get(mission_id)
        if not m: return await interaction.response.send_message('Unknown mission.',ephemeral=True)
        if not mission_available(self.bot.db,mission_id) and not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? AND user_id=?',(mission_id,str(interaction.user.id))):
            return await interaction.response.send_message('That mission is not available yet.',ephemeral=True)
        if not self.bot.db.setting('hints_approved:'+mission_id,m.get('hints_approved',False)): return await interaction.response.send_message('Hints for this mission are awaiting Event Director review.',ephemeral=True)
        used={r['level'] for r in self.bot.db.all('SELECT level FROM hints WHERE mission_id=? AND user_id=?',(mission_id,str(interaction.user.id)))}
        started=self.bot.db.setting('started:'+mission_id)
        if not started: return await interaction.response.send_message('The hint clock has not started for this mission yet.',ephemeral=True)
        start=datetime.fromisoformat(started)
        elapsed=(clock.now()-start).total_seconds()/60
        level=next((x for x in (1,2,3) if x not in used),None)
        if level and elapsed < (15,30,45)[level-1]:
            return await interaction.response.send_message(f'Hint {level} unlocks after {(15,30,45)[level-1]} minutes from this mission opening. Keep investigating.',ephemeral=True)
        if level is None: return await interaction.response.send_message('You have used all three hints for this mission.',ephemeral=True)
        hint=m['hints'][level-1]
        self.bot.db.execute('INSERT INTO hints VALUES(?,?,?,?)',(mission_id,str(interaction.user.id),level,interaction.created_at.isoformat()))
        await interaction.response.send_message(f'**Hint {level}/3:** {hint}',ephemeral=True)
    @app_commands.command(name='hint_preview',description='Staff: preview all three hints for a mission')
    async def hint_preview(self,interaction:discord.Interaction,mission_id:str):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        mission=MISSIONS.get(mission_id)
        if not mission: return await interaction.response.send_message('Unknown mission.',ephemeral=True)
        await interaction.response.send_message(f"**{mission['title']} · Hint ladder**\n"+'\n'.join(f'{n}. {hint}' for n,hint in enumerate(mission['hints'],1)),ephemeral=True)

    @app_commands.command(name='hint_release',description='Staff: manually publish one hint level for an active mission')
    async def hint_release(self,interaction:discord.Interaction,mission_id:str,level:app_commands.Range[int,1,3]):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        mission=MISSIONS.get(mission_id)
        if not mission: return await interaction.response.send_message('Unknown mission.',ephemeral=True)
        if not mission_available(self.bot.db,mission_id): return await interaction.response.send_message('Mission is not currently active.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await interaction.response.send_message('Dry-run: no hint was posted.',ephemeral=True)
        key=f'manual_hint:{mission_id}:{level}'
        if self.bot.db.setting(key,False): return await interaction.response.send_message('That public hint was already released.',ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        post=f"MHINT_{mission_id}_{level}_{self.bot.db.setting('hint_round:'+mission_id,0)}"
        delivery.queue(self.bot.db,post,mission['channel'],f"**STAFF HINT {level}/3 · {mission['title']}**\n{mission['hints'][level-1]}")
        self.bot.db.set_setting(key,True); self.bot.db.audit(interaction.user.id,'hint_release',mission_id,f'level {level}')
        await story.pump(self.bot)
        sent=delivery.group_sent(self.bot.db,post)
        await interaction.followup.send(f'Hint {level} released in #{mission["channel"]}.' if sent else f'Hint {level} is queued but not posted. Check `/noel ops alerts`.',ephemeral=True)

    @app_commands.command(name='hint_reset',description='Staff: reset hint usage and auto-release markers for a mission')
    async def hint_reset(self,interaction:discord.Interaction,mission_id:str,reason:str):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        if mission_id not in MISSIONS or len(reason.strip())<10: return await interaction.response.send_message('Unknown mission or missing audit reason.',ephemeral=True)
        self.bot.db.execute('DELETE FROM hints WHERE mission_id=?',(mission_id,))
        for level in (1,2,3):
            self.bot.db.set_setting(f'auto_hint:{mission_id}:{level}',False)
            self.bot.db.set_setting(f'manual_hint:{mission_id}:{level}',False)
        self.bot.db.set_setting('hint_round:'+mission_id,self.bot.db.setting('hint_round:'+mission_id,0)+1)
        self.bot.db.audit(interaction.user.id,'hint_reset',mission_id,reason)
        await interaction.response.send_message(f'Hint tracking reset for `{mission_id}`. Previously posted public messages are not deleted.',ephemeral=True)

    @app_commands.command(name='leaderboard',description='Show the NOEL investigator leaderboard')
    async def leaderboard(self,interaction:discord.Interaction):
        rows=self.bot.db.individual_ranking(10)
        lines=[]
        for i,r in enumerate(rows,1):
            member=interaction.guild.get_member(int(r['user_id'])) if r['user_id'].isdigit() else None
            lines.append(f"**{i}.** {member.display_name if member else 'Investigator'} · {r['score']} pts")
        hidden=self.bot.db.setting('leaderboard_hidden',False)
        await interaction.response.send_message('\n'.join(lines) if lines else 'No scores recorded yet.',ephemeral=hidden)
    @app_commands.command(name='profile',description='Show your NOEL event progress and score')
    async def profile(self,interaction:discord.Interaction):
        done=self.bot.db.all('SELECT mission_id FROM completions WHERE user_id=?',(str(interaction.user.id),))
        await interaction.response.send_message(f'**Investigator profile**\nScore: {self.bot.db.user_score(interaction.user.id)}\nMissions completed: {len(done)}\n'+(', '.join(x['mission_id'] for x in done) or 'No completed missions yet.'),ephemeral=True)
async def setup(bot): await bot.add_cog(MissionCog(bot))
