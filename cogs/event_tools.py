import json
from datetime import datetime
import discord
from discord import app_commands
from discord.ext import commands
from services.permissions import is_staff,is_director,CHANNELS,ROLES,bot_permissions_ok
from services.content import ANNOUNCEMENTS,MISSIONS,CLUES
from services.event_logic import unlock_day,update_unlocks,mission_available
from services.event_clock import event_started_at, elapsed, current_story_day, due_at
from services.guild import find_channel, find_role
from services import alerts,delivery,finale,story
from config import BACKUP_DIR,TEST_MODE,LIVE_MODE,EVENT_DAY_MINUTES,FINALE_TIMING,TIMEZONE
from cogs.setup import SetupCog,SetupConfirm

PLACE_ROLES=('MASTER DETECTIVE','ARCHIVE KEEPER','BELLWETHER SURVIVOR')
WELCOME=("# 🎄 THE NOEL PROTOCOL IS NOW ACTIVE\n\nWelcome, investigators. The event clock has started. The story unfolds across six event-days. "
         "NOEL will release briefings, missions, evidence, archives, hints and character transmissions automatically.\n\n"
         "**Your first move:** press **Enrol as Investigator** below, then read the pinned **Player Handbook**. "
         "You can use `/event handbook` at any time to read it privately.")
ENROL_TEXT=("## 🕯️ ENROLMENT · JOIN THE INVESTIGATION\nPress **Enrol as Investigator**. NOEL assigns you to a balanced investigation unit, "
            "grants your participant roles and introduces you in #survivors-lounge. You can enrol only once.")

class EventTools(commands.Cog):
    noel=app_commands.Group(name='noel',description='NOEL event operations')
    event=app_commands.Group(name='event',description='Participant event information')
    ops=app_commands.Group(name='ops',description='Event health and progression overrides',parent=noel)
    recognition=app_commands.Group(name='recognition',description='Awards and final recognition',parent=noel)
    evidence=app_commands.Group(name='evidence',description='Automated clue release approvals',parent=noel)
    calendar=app_commands.Group(name='calendar',description='Announcement rescheduling controls',parent=noel)
    npcops=app_commands.Group(name='npc',description='NPC operations and transcripts',parent=noel)
    def __init__(self,bot): self.bot=bot
    @noel.command(name='setup',description='Preview and configure THE NOEL EVE event category and channels')
    async def setup_preview(self,interaction:discord.Interaction):
        if not is_director(interaction.user): return await interaction.response.send_message('Event Director access required.',ephemeral=True)
        if not bot_permissions_ok(interaction.guild): return await interaction.response.send_message('Bot is missing Manage Channels, Manage Roles, Manage Messages, View Channels or Send Messages.',ephemeral=True)
        helper=SetupCog(self.bot)
        text=('**NOEL SERVER SETUP PREVIEW**\nCategory: `THE NOEL EVE`\nChannels ('+str(len(CHANNELS))+'): '+', '.join('`#'+x+'`' for x in CHANNELS)+'\nRoles: '+', '.join(ROLES)+'\n\nNo unrelated channels or roles will be changed. Existing matching resources inside the category are reconciled. Staff channels remain private.\n\nCurrent mode: `TEST_MODE='+str(self.bot.test_mode)+'`, `LIVE_MODE='+str(self.bot.live_mode)+'`.')
        await interaction.response.send_message(text,ephemeral=True,view=SetupConfirm(helper,interaction.user.id))
    @noel.command(name='preview',description='Show the NOEL server setup preview')
    async def preview(self,interaction:discord.Interaction):
        if not is_staff(interaction.user): return await interaction.response.send_message('Staff only.',ephemeral=True)
        from services.permissions import CHANNELS,ROLES
        await interaction.response.send_message('**THE NOEL EVE**\n'+', '.join('#'+x for x in CHANNELS)+'\nRoles: '+', '.join(ROLES)+'\nNo changes made.',ephemeral=True)
    @noel.command(name='status',description='Show current event state')
    async def status(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        s=self.bot.db.one('SELECT * FROM event_state WHERE id=1')
        start=event_started_at(self.bot.db)
        await i.response.send_message(f"Chapter: {s['day']}/3 · Status: {s['status']} · Mission: {s['current_mission']} · Finale: {bool(s['finale_executed'])}\nClock started: {start.isoformat() if start else 'not started'}\nTEST_MODE={TEST_MODE} LIVE_MODE={LIVE_MODE}",ephemeral=True)
    @noel.command(name='start_event',description='Director: start the self-running six-day NOEL event clock')
    async def start_event(self,i:discord.Interaction):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await i.response.send_message('Dry-run: nothing was started or posted. Set TEST_MODE=false and LIVE_MODE=true, then restart the bot.',ephemeral=True)
        if event_started_at(self.bot.db): return await i.response.send_message('The event clock has already started. Use `/noel status` to inspect it.',ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        db=self.bot.db
        missing=[x for x in CHANNELS if not find_channel(self.bot,x)]
        if missing: return await i.followup.send('Not started. Missing channels: '+', '.join('#'+x for x in missing)+'. Run `/noel setup` first.',ephemeral=True)
        if not db.claim('event_started_at',i.created_at.astimezone(TIMEZONE).isoformat()):
            return await i.followup.send('The event clock has already started.',ephemeral=True)
        db.set_setting('schedule_approved',True)
        db.set_setting('event_clock_mode','virtual_elapsed')
        db.set_setting('post_credit_enabled',True)
        db.execute("UPDATE event_state SET day=1,status='active' WHERE id=1")
        for mid in ('d2_open','d2_anna'):
            db.set_setting('mission_approved:'+mid,True)
        for clue in CLUES:
            if clue['clue_id']!='POST_CREDIT': db.set_setting('clue_auto_approved:'+clue['clue_id'],True)
        db.set_setting('hints_approved:d2_anna',True)
        delivery.queue(db,'START_WELCOME','noel-announcements',WELCOME)
        delivery.queue(db,'START_ENROL','noel-announcements',ENROL_TEXT,kind='enrol')
        story.queue_handbook(db)
        story.queue_staff_manual(db)
        unlock_day(db,1)
        db.audit(i.user.id,'start_event','six-day elapsed clock','Director started self-running event')
        await story.pump(self.bot)
        stuck=db.one("SELECT COUNT(*) n FROM deliveries WHERE status!='sent'")['n']
        await i.followup.send('**NOEL event clock started.** The welcome, enrolment button and pinned Player Handbook are posted; the scheduler runs the story from here.'+(f' {stuck} post(s) are waiting: check `/noel ops alerts`.' if stuck else ''),ephemeral=True)

    @ops.command(name='staff_manual',description='Director: post and pin a fresh edition of the staff guide in #staff-manual')
    async def staff_manual(self,i:discord.Interaction):
        if not is_director(i.user): return await i.response.send_message('Director only.',ephemeral=True)
        await i.response.defer(ephemeral=True)
        pages=story.staff_manual_sections()
        if self.bot.test_mode or not self.bot.live_mode: return await i.followup.send(f'Dry-run: the staff guide is {len(pages)} pinned message(s). Nothing posted.',ephemeral=True)
        edition=self.bot.db.setting('staff_manual_edition',0)+1
        self.bot.db.set_setting('staff_manual_edition',edition); story.queue_staff_manual(self.bot.db,edition)
        self.bot.db.audit(i.user.id,'publish_staff_manual',f'edition {edition}')
        await story.pump(self.bot)
        await i.followup.send(f'Staff guide edition {edition} queued for #staff-manual ({len(pages)} message(s)). Check `/noel ops deliveries` if it does not appear.',ephemeral=True)

    @ops.command(name='handbook',description='Director: publish and pin a fresh edition of the Player Handbook')
    async def handbook(self,i:discord.Interaction):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if self.bot.test_mode or not self.bot.live_mode: return await i.followup.send(f'Dry-run: the handbook is {len(story.handbook_sections())} pinned message(s). Nothing posted.',ephemeral=True)
        edition=self.bot.db.setting('handbook_edition',1)
        if delivery.exists(self.bot.db,f'HANDBOOK_{edition}_1'): edition+=1
        self.bot.db.set_setting('handbook_edition',edition); story.queue_handbook(self.bot.db,edition)
        self.bot.db.audit(i.user.id,'publish_handbook',f'edition {edition}')
        await story.pump(self.bot)
        await i.followup.send(f'Player Handbook edition {edition} queued and pinned in #noel-announcements. Unpin older editions by hand.',ephemeral=True)

    @ops.command(name='alerts',description='Staff: list open error alerts')
    async def alert_list(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        rows=alerts.open_alerts(self.bot.db)
        text='\n'.join(f"• `{r['key']}` {r['message'][:220]}" for r in rows) or 'No open alerts.'
        await i.response.send_message(text[:1900],ephemeral=True)

    @ops.command(name='clear_alert',description='Staff: mark an alert as handled')
    async def clear_alert(self,i:discord.Interaction,key:str):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        alerts.resolve(self.bot.db,key); self.bot.db.audit(i.user.id,'clear_alert',key)
        await i.response.send_message(f'Alert `{key}` cleared.',ephemeral=True)

    @ops.command(name='deliveries',description='Staff: list posts that have not gone through')
    async def deliveries(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        rows=self.bot.db.all("SELECT key,channel,status,attempts,last_error FROM deliveries WHERE status!='sent' ORDER BY rowid LIMIT 15")
        text='\n'.join(f"• `{r['key']}` → #{r['channel']} · {r['status']} · tries {r['attempts']} · {(r['last_error'] or '')[:80]}" for r in rows) or 'Nothing is waiting.'
        await i.response.send_message(text[:1900],ephemeral=True)

    @ops.command(name='retry',description='Staff: retry a failed post, or mark it sent after checking Discord')
    @app_commands.choices(action=[app_commands.Choice(name='retry (it is NOT in the channel)',value='retry'),app_commands.Choice(name='sent (it IS in the channel)',value='sent')])
    async def retry(self,i:discord.Interaction,key:str,action:str='retry'):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if action not in ('retry','sent') or not delivery.resolve(self.bot.db,key,action):
            return await i.followup.send('No waiting post with that key.',ephemeral=True)
        self.bot.db.audit(i.user.id,'delivery_'+action,key)
        await story.pump(self.bot)
        row=self.bot.db.one('SELECT status FROM deliveries WHERE key=?',(key,))
        await i.followup.send(f"`{key}` is now **{row['status']}**.",ephemeral=True)

    @noel.command(name='time',description='Show the current NOEL event-day and elapsed clock')
    async def event_time(self,i:discord.Interaction):
        start=event_started_at(self.bot.db)
        if not start: return await i.response.send_message('The NOEL event has not started. The Event Director can run `/noel start_event`.',ephemeral=True)
        span=elapsed(self.bot.db,i.created_at)
        day=current_story_day(self.bot.db,i.created_at)
        total=int(span.total_seconds())
        hh=total//3600; mm=(total%3600)//60
        await i.response.send_message(f'**NOEL EVENT CLOCK**\nStory chapter: **{day}/3** (each chapter is two virtual event-days)\nElapsed: **{hh}h {mm}m** of {6*EVENT_DAY_MINUTES//60} virtual hours\nStarted: `{start.isoformat()}`\nFinale timing: `{FINALE_TIMING}`.',ephemeral=True)

    @noel.command(name='start_day',description='Staff: activate a story day (1 through 3), each lasting two virtual event-days')
    async def start_day(self,i:discord.Interaction,day:app_commands.Range[int,1,3]):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        state=self.bot.db.one('SELECT day,status,finale_executed FROM event_state WHERE id=1')
        if state['finale_executed'] or state['status']=='completed': return await i.response.send_message('Event already finalized or ended.',ephemeral=True)
        if state['status']=='paused': return await i.response.send_message('Resume the event first.',ephemeral=True)
        if day>state['day']+1: return await i.response.send_message('Chapters must be activated sequentially.',ephemeral=True)
        if day<state['day']: return await i.response.send_message('The event cannot move backwards to an earlier chapter.',ephemeral=True)
        stage_gate={2:'d1_memory',3:'d2_anna'}.get(day)
        if stage_gate and not self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',(stage_gate,)):
            return await i.response.send_message(f'Stage {day} is locked until `{stage_gate}` is completed. Use the scheduled progression rather than skipping story gates.',ephemeral=True)
        unlock_day(self.bot.db,day); self.bot.db.audit(i.user.id,'start_day',day,'Director activated chapter')
        await i.response.send_message(f'Day {day} activated. Mission progression is now available.',ephemeral=True)
    @noel.command(name='pause',description='Staff: pause event progression')
    async def pause(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        if self.bot.db.one('SELECT status FROM event_state WHERE id=1')['status']!='active': return await i.response.send_message('Only an active event can be paused.',ephemeral=True)
        self.bot.db.set_setting('event_paused_at',i.created_at.astimezone(TIMEZONE).isoformat())
        self.bot.db.execute("UPDATE event_state SET status='paused' WHERE id=1"); self.bot.db.audit(i.user.id,'pause','event','')
        await i.response.send_message('Event paused. The virtual clock, hint timers and scheduled releases are frozen until `/noel resume`.',ephemeral=True)
    @noel.command(name='resume',description='Staff: resume event progression')
    async def resume(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        db=self.bot.db; paused_raw=db.setting('event_paused_at')
        if not paused_raw or db.one('SELECT status FROM event_state WHERE id=1')['status']!='paused': return await i.response.send_message('The event is not paused.',ephemeral=True)
        paused=datetime.fromisoformat(paused_raw)
        if paused.tzinfo is None: paused=paused.replace(tzinfo=TIMEZONE)
        gap=i.created_at.astimezone(TIMEZONE)-paused
        start=event_started_at(db)
        if start: db.set_setting('event_started_at',(start+gap).isoformat())
        story.shift_timers(db,gap)
        db.set_setting('event_paused_at',None)
        db.execute("UPDATE event_state SET status='active' WHERE id=1"); db.audit(i.user.id,'resume','event','')
        await i.response.send_message('Event resumed. The six-day clock continues from where it was paused.',ephemeral=True)
    @noel.command(name='schedule',description='Show the full announcement schedule')
    async def schedule(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        base=__import__('datetime').datetime.fromisoformat(next(x['at'] for x in ANNOUNCEMENTS if x['id']=='D1_OPEN'))
        def virtual_offset(a):
            raw=(__import__('datetime').datetime.fromisoformat(a['at'])-base).total_seconds()
            mins=int(raw/86400*EVENT_DAY_MINUTES)
            return f"+{mins//60}h {mins%60}m"
        await i.response.send_message('\n'.join(f"`{virtual_offset(a)}` · {a['id']} → #{a['channel']}" for a in ANNOUNCEMENTS),ephemeral=True)
    @noel.command(name='publish',description='Staff: publish a configured (or missed) announcement by ID')
    async def publish(self,i:discord.Interaction,announcement_id:str):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        a=next((x for x in ANNOUNCEMENTS if x['id']==announcement_id),None)
        if announcement_id=='D3_FINALE': return await i.response.send_message('Use `/finalize` for the finale so override/vote state is resolved safely.',ephemeral=True)
        if not a: return await i.response.send_message('Unknown announcement ID.',ephemeral=True)
        db=self.bot.db
        if a['id']=='POST_CREDIT' and not (db.setting('post_credit_enabled',False) and finale.executed(db)): return await i.response.send_message('The post-credit transmission needs Director enablement and an executed finale.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await i.response.send_message('Dry-run: live publishing is disabled. Preview only:\n'+a['content'][:1800],ephemeral=True)
        if not event_started_at(db): return await i.response.send_message('The event clock has not started.',ephemeral=True)
        row=db.one('SELECT status FROM announcements WHERE announcement_id=?',(announcement_id,))
        if row and row['status']=='sent': return await i.response.send_message('Already published. Duplicate prevented.',ephemeral=True)
        if row and row['status'] in ('queued','review_required','sending'): return await i.response.send_message('This announcement is in flight. Use `/noel ops deliveries` or `/noel calendar resolve`.',ephemeral=True)
        day=db.one('SELECT day FROM event_state WHERE id=1')['day']
        if a['day']>day and due_at(db,a)>i.created_at: return await i.response.send_message('That announcement belongs to a future chapter and is not due yet.',ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        story.queue_announcement(db,a,i.created_at)
        if a['id'] in ('D1_OPEN','D2_OPEN','D3_OPEN'): unlock_day(db,int(a['id'][1]))
        db.audit(i.user.id,'publish',announcement_id,'Manual publish'); alerts.resolve(db,'missed:'+announcement_id)
        await story.pump(self.bot)
        status=db.one('SELECT status FROM announcements WHERE announcement_id=?',(announcement_id,))['status']
        await i.followup.send(f'`{announcement_id}`: {status}.',ephemeral=True)
    @noel.command(name='postcredit',description='Director: enable or disable the optional post-credit transmission')
    async def postcredit(self,i:discord.Interaction,enabled:bool):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        self.bot.db.set_setting('post_credit_enabled',enabled); self.bot.db.audit(i.user.id,'postcredit_toggle','December 26',str(enabled))
        await i.response.send_message(f'December 26 post-credit transmission enabled: {enabled}.',ephemeral=True)
    @noel.command(name='publish_mission',description='Staff: publish a mission prompt after its prerequisites are met')
    async def publish_mission(self,i:discord.Interaction,mission_id:str):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        mission=MISSIONS.get(mission_id)
        if not mission: return await i.response.send_message('Unknown mission ID.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await i.response.send_message('Dry-run: mission prompt preview:\n'+mission['public'],ephemeral=True)
        if not all(self.bot.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',(req,)) for req in mission.get('prerequisites',[])):
            return await i.response.send_message('Mission prerequisites are not complete yet.',ephemeral=True)
        if mission['day']>self.bot.db.one('SELECT day FROM event_state WHERE id=1')['day']:
            return await i.response.send_message('This mission belongs to a future chapter.',ephemeral=True)
        if not __import__('services.event_logic',fromlist=['mission_available']).mission_available(self.bot.db,mission_id):
            return await i.response.send_message('This mission is still locked by its chapter, approval or prerequisite gates.',ephemeral=True)
        key='MISSION_POST_'+mission_id
        prior=self.bot.db.one('SELECT status FROM announcements WHERE announcement_id=?',(key,))
        if prior and prior['status']=='sent': return await i.response.send_message('Mission prompt was already published.',ephemeral=True)
        channel=discord.utils.get(i.guild.text_channels,name=mission['channel'])
        if not channel: return await i.response.send_message('Mission channel is missing.',ephemeral=True)
        delivery.queue(self.bot.db,key,mission['channel'],story.mission_prompt(mission_id))
        self.bot.db.audit(i.user.id,'publish_mission',mission_id,'Manual late mission release')
        await story.pump(self.bot)
        await i.response.send_message(f'Queued {mission_id} for #{mission["channel"]}.',ephemeral=True)
    @noel.command(name='approve_schedule',description='Director: approve automatic publication of the configured schedule')
    async def approve_schedule(self,i:discord.Interaction,approved:bool):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        self.bot.db.set_setting('schedule_approved',approved); self.bot.db.audit(i.user.id,'schedule_approval','all',str(approved)); await i.response.send_message(f'Automatic schedule approval set to {approved}. LIVE_MODE must also be enabled.',ephemeral=True)
    @noel.command(name='approve_mission',description='Director: approve a canon issue before its mission can unlock')
    async def approve_mission(self,i:discord.Interaction,mission_id:str,approved:bool):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        if mission_id not in MISSIONS: return await i.response.send_message('Unknown mission ID.',ephemeral=True)
        self.bot.db.set_setting('mission_approved:'+mission_id,approved)
        update_unlocks(self.bot.db)
        self.bot.db.audit(i.user.id,'mission_approval',mission_id,str(approved))
        await i.response.send_message(f'Mission {mission_id} approval set to {approved}.',ephemeral=True)
    @noel.command(name='approve_hints',description='Director: approve the proposed hint ladder for a mission')
    async def approve_hints(self,i:discord.Interaction,mission_id:str,approved:bool):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        if mission_id not in MISSIONS: return await i.response.send_message('Unknown mission ID.',ephemeral=True)
        MISSIONS[mission_id]['hints_approved']=approved
        self.bot.db.set_setting('hints_approved:'+mission_id,approved)
        self.bot.db.audit(i.user.id,'hint_approval',mission_id,str(approved))
        await i.response.send_message(f'Hint ladder approval for {mission_id}: {approved}.',ephemeral=True)
    @ops.command(name='backup',description='Staff: create a database backup')
    async def backup(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        p=self.bot.db.backup(); await i.response.send_message(f'Backup created: `{p.name}`',ephemeral=True)
    @ops.command(name='export_results',description='Staff: export scores and event results as JSON')
    async def export(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        data={'scores':[dict(r) for r in self.bot.db.all('SELECT user_id,team_id,SUM(points) points FROM scores GROUP BY user_id,team_id')], 'completions':[dict(r) for r in self.bot.db.all('SELECT * FROM completions')], 'votes':[dict(r) for r in self.bot.db.all('SELECT * FROM votes')], 'awards':[dict(r) for r in self.bot.db.all('SELECT * FROM awards')], 'clues':[dict(r) for r in self.bot.db.all('SELECT * FROM clues')], 'discoveries':[dict(r) for r in self.bot.db.all('SELECT * FROM discoveries')], 'npc_logs':[dict(r) for r in self.bot.db.all('SELECT * FROM npc_logs')], 'announcements':[dict(r) for r in self.bot.db.all('SELECT * FROM announcements')], 'audit':[dict(r) for r in self.bot.db.all('SELECT * FROM audit')]}
        path=BACKUP_DIR/'noel_results.json'; path.write_text(json.dumps(data,indent=2),encoding='utf-8')
        await i.response.send_message('Event results export:',file=discord.File(path),ephemeral=True)
    @ops.command(name='audit',description='Staff: show recent operations audit')
    async def audit(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        rows=self.bot.db.all('SELECT * FROM audit ORDER BY id DESC LIMIT 10')
        await i.response.send_message('\n'.join(f"#{r['id']} {r['action']} · {r['target']} · by {r['actor_id']}" for r in rows) or 'No staff actions recorded.',ephemeral=True)
    @ops.command(name='score_adjust',description='Staff: adjust a participant score with an audit reason')
    async def score_adjust(self,i:discord.Interaction,user:discord.Member,points:int,reason:str):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        if len(reason)<8: return await i.response.send_message('Provide a meaningful audit reason (at least 8 characters).',ephemeral=True)
        self.bot.db.add_score(user_id=user.id,points=points,reason='Staff adjustment: '+reason,source_key=None,actor_id=i.user.id); self.bot.db.audit(i.user.id,'score_adjust',user.id,reason)
        await i.response.send_message(f'Adjusted {user.mention} by {points} points.',ephemeral=True)
    @ops.command(name='unlock',description='Staff: unlock an archive or the final terminal')
    async def unlock(self,i:discord.Interaction,channel_name:str):
        await self._stage(i,channel_name,True)
    @ops.command(name='lock',description='Staff: lock an archive or the final terminal')
    async def lock(self,i:discord.Interaction,channel_name:str):
        await self._stage(i,channel_name,False)
    async def _stage(self,i,channel_name,is_open):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        if channel_name not in story.STAGES: return await i.response.send_message('Choose archive-01, archive-02 or final-terminal.',ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        self.bot.db.set_setting('stage_override:'+channel_name,is_open)
        self.bot.db.audit(i.user.id,'channel_unlock' if is_open else 'channel_lock',channel_name,'Staff override')
        await story.pump(self.bot)
        await i.followup.send(f"Override recorded: #{channel_name} {'open' if is_open else 'locked'}. Failures appear in `/noel ops alerts`.",ephemeral=True)
    @ops.command(name='unlock_channels',description='Director: lift the Ending B channel lock')
    async def unlock_channels(self,i:discord.Interaction):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        self.bot.db.set_setting('finale_lock',False); self.bot.db.audit(i.user.id,'lift_finale_lock','investigation channels')
        await story.pump(self.bot)
        await i.followup.send('Finale channel lock lifted.',ephemeral=True)
    @noel.command(name='grant',description='Staff: grant a progression role')
    async def grant(self,i:discord.Interaction,role_name:str,user:discord.Member):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await i.response.send_message('Dry-run: no roles were changed.',ephemeral=True)
        if role_name not in ROLES[2:]: return await i.response.send_message('Choose one of: '+', '.join(ROLES[2:])+'.',ephemeral=True)
        role=discord.utils.get(i.guild.roles,name=role_name)
        if not role: return await i.response.send_message('Role not found.',ephemeral=True)
        await user.add_roles(role,reason='NOEL staff progression override'); self.bot.db.set_setting(f'role_revoked:{role.name}:{user.id}',False); self.bot.db.audit(i.user.id,'grant_role',f'{role_name}:{user.id}','Staff override')
        await i.response.send_message(f'Granted {role_name} to {user.mention}.',ephemeral=True)
    @noel.command(name='revoke',description='Staff: revoke a progression role')
    async def revoke(self,i:discord.Interaction,role_name:str,user:discord.Member):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await i.response.send_message('Dry-run: no roles were changed.',ephemeral=True)
        if role_name not in ROLES[2:]: return await i.response.send_message('Choose one of: '+', '.join(ROLES[2:])+'.',ephemeral=True)
        role=discord.utils.get(i.guild.roles,name=role_name)
        if not role: return await i.response.send_message('Role not found.',ephemeral=True)
        await user.remove_roles(role,reason='NOEL staff progression override'); self.bot.db.set_setting(f'role_revoked:{role.name}:{user.id}',True); self.bot.db.set_setting(f'role_granted:{role.name}:{user.id}',False); self.bot.db.audit(i.user.id,'revoke_role',f'{role_name}:{user.id}','Staff override')
        await i.response.send_message(f'Revoked {role_name} from {user.mention}.',ephemeral=True)
    @noel.command(name='reset_preview',description='Staff: preview a destructive reset without executing it')
    async def reset_preview(self,i:discord.Interaction):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        await i.response.send_message('Reset is intentionally not exposed as a one-step command. A database backup is required first; this build supports manual database archival rather than an in-chat destructive reset.',ephemeral=True)
    @noel.command(name='end',description='Staff: mark the event paused/ended without deleting records')
    async def end(self,i:discord.Interaction,confirm:str=''):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        if confirm!='END EVENT': return await i.response.send_message('This permanently stops progression and the finale will not run. To confirm, run `/noel end confirm:END EVENT`.',ephemeral=True)
        self.bot.db.execute("UPDATE event_state SET status='completed' WHERE id=1"); self.bot.db.audit(i.user.id,'end_event','event','Director ended event')
        await i.response.send_message('Event marked completed. Historical data retained.',ephemeral=True)
    @ops.command(name='enrolment_panel',description='Director: publish or republish the investigator enrolment button')
    async def enrolment_panel(self,i:discord.Interaction):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await i.response.send_message('Dry-run: nothing posted.',ephemeral=True)
        if not event_started_at(self.bot.db): return await i.response.send_message('Start the event clock first with `/noel start_event`.',ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        number=self.bot.db.setting('enrol_panel_number',0)+1
        self.bot.db.set_setting('enrol_panel_number',number)
        delivery.queue(self.bot.db,f'ENROL_PANEL_{number}','noel-announcements',ENROL_TEXT,kind='enrol')
        self.bot.db.audit(i.user.id,'publish_enrolment_panel',number,'Director republished persistent enrolment view')
        await story.pump(self.bot)
        sent=delivery.group_sent(self.bot.db,f'ENROL_PANEL_{number}')
        await i.followup.send('Enrolment panel published in #noel-announcements.' if sent else 'Enrolment panel queued but not posted. Check `/noel ops alerts`.',ephemeral=True)

    @ops.command(name='health',description='Staff: run an operational health check without changing the server')
    async def health(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        db=self.bot.db; state=db.one('SELECT day,status,finale_executed FROM event_state WHERE id=1')
        pending=db.one("SELECT COUNT(*) n FROM announcements WHERE status IN ('pending','missed','review_required','awaiting_tiebreak')")['n']
        sending=db.one("SELECT COUNT(*) n FROM announcements WHERE status='sending'")['n']
        failed=db.one("SELECT COUNT(*) n FROM deliveries WHERE status!='sent'")['n']
        problems=[]
        for name in CHANNELS:
            ch=find_channel(self.bot,name)
            if not ch: problems.append(f'#{name} missing')
            else:
                perms=ch.permissions_for(i.guild.me)
                if not (perms.view_channel and perms.send_messages and perms.attach_files and perms.manage_messages and perms.pin_messages): problems.append(f'#{name} bot permissions')
        for name in ('SURVIVOR','INVESTIGATOR','ARCHIVE ACCESS','CLOCKKEEPER','NOEL WITNESS'):
            role=find_role(db,i.guild,name)
            if not role: problems.append(f'role {name} missing')
            elif role>=i.guild.me.top_role: problems.append(f'role {name} is above the bot')
        locked=[mid for mid in MISSIONS if not db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',(mid,)) and not db.setting('prerequisite_override:'+mid,False)]
        checks=[]
        checks.append(('Database', 'OK' if db.one('PRAGMA integrity_check')[0]=='ok' else 'CHECK'))
        checks.append(('Scheduler approval', 'OK' if db.setting('schedule_approved',False) else 'NOT APPROVED'))
        checks.append(('Live mode', 'ON' if self.bot.live_mode and not self.bot.test_mode else 'SAFE / DRY RUN'))
        checks.append(('Event clock', f"Bot Day {state['day']}/3 · {state['status']}"))
        checks.append(('Queue review', str(pending)))
        checks.append(('Ambiguous sends', str(sending)))
        checks.append(('Uncompleted missions', str(len(locked))))
        checks.append(('Finale', 'EXECUTED' if state['finale_executed'] else 'PENDING'))
        checks.append(('Posts waiting or failed', str(failed)))
        checks.append(('Open alerts', str(len(alerts.open_alerts(db,99)))))
        checks.append(('Scheduler heartbeat', str(db.setting('scheduler_heartbeat','never'))[:19]))
        checks.append(('Discord setup', 'OK' if not problems else '; '.join(problems)[:700]))
        await i.response.send_message('**NOEL HEALTH REPORT**\n'+'\n'.join(f'• {k}: `{v}`' for k,v in checks),ephemeral=True)

    @ops.command(name='vote_changes',description='Director: enable or disable vote changes during the voting window')
    async def vote_changes(self,i:discord.Interaction,enabled:bool):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        self.bot.db.set_setting('allow_vote_changes',enabled); self.bot.db.audit(i.user.id,'vote_changes','vote',str(enabled))
        await i.response.send_message(f'Vote changes enabled: `{enabled}`.',ephemeral=True)

    @ops.command(name='vote_visibility',description='Director: show or hide vote totals before the finale')
    async def vote_visibility(self,i:discord.Interaction,hidden:bool):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        self.bot.db.set_setting('vote_totals_hidden',hidden); self.bot.db.audit(i.user.id,'vote_visibility','vote totals',str(hidden))
        await i.response.send_message(f'Vote totals hidden: `{hidden}`.',ephemeral=True)

    @recognition.command(name='award',description='Staff: record an event award for a participant')
    async def award(self,i:discord.Interaction,user:discord.Member,award_name:str,reason:str):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        allowed={'Master Detective','Archive Keeper','Bellwether Survivor','Best Theorist','Best Team Player','Sharpest Detective','Most Dedicated Investigator','Best Roleplayer'}
        if award_name not in allowed or len(reason.strip())<12: return await i.response.send_message('Choose an award from the official list and provide a reason of at least 12 characters.',ephemeral=True)
        try:
            self.bot.db.execute('INSERT INTO awards(user_id,award,reason,actor_id,created_at) VALUES(?,?,?,?,?)',(str(user.id),award_name,reason,str(i.user.id),i.created_at.isoformat()))
        except Exception: return await i.response.send_message('That award has already been recorded for this participant.',ephemeral=True)
        self.bot.db.audit(i.user.id,'award',f'{user.id}:{award_name}',reason)
        await i.response.send_message(f'Award recorded: **{award_name}** for {user.mention}.',ephemeral=True)

    @recognition.command(name='list',description='Staff: view the adjudicated award ledger')
    async def awards(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        rows=self.bot.db.all('SELECT user_id,award,reason FROM awards ORDER BY award')
        await i.response.send_message('**NOEL AWARDS**\n'+('\n'.join(f"`{r['user_id']}` · **{r['award']}** · {r['reason']}" for r in rows) or 'No awards have been adjudicated yet.'),ephemeral=True)

    @ops.command(name='leaderboard_visibility',description='Director: choose whether participant leaderboards are public or hidden')
    async def leaderboard_visibility(self,i:discord.Interaction,hidden:bool):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        self.bot.db.set_setting('leaderboard_hidden',hidden); self.bot.db.audit(i.user.id,'leaderboard_visibility','leaderboard',str(hidden))
        await i.response.send_message(f'Leaderboard hidden mode: `{hidden}`.',ephemeral=True)

    @recognition.command(name='publish_winners',description='Director: publish final standings and assign award roles (safe to re-run)')
    async def publish_winners(self,i:discord.Interaction):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        db=self.bot.db
        if not finale.executed(db): return await i.response.send_message('Publish winners only after the finale has executed.',ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode: return await i.response.send_message('Dry-run: no standings posted and no roles assigned.',ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        # Freeze the placements on first publication so a re-run repairs roles without reshuffling.
        podium=db.setting('winners_podium')
        if podium is None:
            podium=[[r['user_id'],r['score']] for r in db.individual_ranking(3)]
            db.set_setting('winners_podium',podium)
        assignments=[(uid,PLACE_ROLES[n]) for n,(uid,_) in enumerate(podium)]
        special=db.all('SELECT user_id,award FROM awards ORDER BY award')
        assignments+=[(r['user_id'],r['award'].upper()) for r in special]
        async def member_of(uid):
            try: return i.guild.get_member(int(uid)) or await i.guild.fetch_member(int(uid))
            except (ValueError,discord.HTTPException): return None
        failures=[]
        for uid,role_name in assignments:
            member=await member_of(uid)
            if not member: failures.append(f'{role_name}: member {uid} not found'); continue
            try:
                role=discord.utils.get(i.guild.roles,name=role_name) or await i.guild.create_role(name=role_name,mentionable=False,reason='NOEL final recognition')
                if role not in member.roles: await member.add_roles(role,reason='NOEL final recognition')
            except discord.HTTPException as error:
                failures.append(f'{role_name} for {member.display_name}: {error}')
        lines=['# 🏆 THE NOEL PROTOCOL · FINAL RECOGNITION']
        for n,(uid,score) in enumerate(podium):
            member=await member_of(uid)
            lines.append(f"{('🥇','🥈','🥉')[n]} **{PLACE_ROLES[n]}** · {member.display_name if member else 'Investigator'} · {score} points")
        if special:
            lines.append('\n**Special Awards**')
            for r in special:
                member=await member_of(r['user_id'])
                lines.append(f"• {r['award']} · {member.display_name if member else 'Investigator'}")
        teams=db.team_ranking(3)
        if teams:
            lines.append('\n**Top Units**')
            lines+=[f"{n}. {t['name']} · {t['score']} points" for n,t in enumerate(teams,1)]
        delivery.queue(db,'WINNERS','noel-announcements','\n'.join(lines))
        db.audit(i.user.id,'publish_winners','final standings',f'{len(failures)} role failures')
        await story.pump(self.bot)
        if failures:
            alerts.raise_alert(db,'award_roles','Award roles not assigned: '+'; '.join(failures)[:1500]+'. Fix the role hierarchy and re-run `/noel recognition publish_winners`.')
            await alerts.flush(self.bot)
        else: alerts.resolve(db,'award_roles')
        await i.followup.send('Final standings processed.'+(' Some roles failed; fix them and re-run: '+'; '.join(failures)[:1200] if failures else ' All award roles assigned.'),ephemeral=True)

    @evidence.command(name='approve_clue',description='Director: allow or stop automatic release of a clue')
    async def approve_clue(self,i:discord.Interaction,clue_id:str,approved:bool,reason:str):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        clue=story.find_clue(clue_id)
        if not clue: return await i.response.send_message('Unknown clue ID.',ephemeral=True)
        clue_id=clue['clue_id']
        if clue.get('asset_required') and not (clue.get('asset') or self.bot.db.setting('clue_asset:'+clue_id)): return await i.response.send_message('This clue has no image configured. Use `/hunt_release` and attach one.',ephemeral=True)
        if len(reason.strip())<12: return await i.response.send_message('Provide a reason of at least 12 characters.',ephemeral=True)
        self.bot.db.set_setting('clue_auto_approved:'+clue_id,approved)
        self.bot.db.audit(i.user.id,'clue_auto_approval',clue_id,reason+' | '+str(approved))
        await i.response.send_message(f'Automatic release approval for `{clue_id}`: `{approved}`. Its story gate and chapter gate still apply.',ephemeral=True)

    @ops.command(name='approve_prerequisite',description='Director: authorize a documented fallback for one mission gate')
    async def approve_prerequisite(self,i:discord.Interaction,mission_id:str,reason:str):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        if mission_id not in MISSIONS or len(reason.strip())<12: return await i.response.send_message('Use a valid mission ID and a reason of at least 12 characters.',ephemeral=True)
        self.bot.db.set_setting('prerequisite_override:'+mission_id,True)
        update_unlocks(self.bot.db); self.bot.db.audit(i.user.id,'prerequisite_override',mission_id,reason)
        await i.response.send_message(f'Prerequisite override recorded for `{mission_id}`. No mission was marked solved. Its own approval and chapter gates still apply.',ephemeral=True)

    @calendar.command(name='reschedule',description='Director: change one announcement time (IST)')
    async def reschedule(self,i:discord.Interaction,announcement_id:str,local_datetime:str,reason:str):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        a=next((x for x in ANNOUNCEMENTS if x['id']==announcement_id),None)
        if not a or len(reason.strip())<8: return await i.response.send_message('Unknown announcement or missing audit reason.',ephemeral=True)
        try: dt=datetime.fromisoformat(local_datetime)
        except ValueError: return await i.response.send_message('Use YYYY-MM-DDTHH:MM in India Standard Time.',ephemeral=True)
        if dt.tzinfo is not None: return await i.response.send_message('Enter a local IST time without a UTC offset.',ephemeral=True)
        self.bot.db.set_setting('schedule_override:'+announcement_id,dt.isoformat())
        self.bot.db.set_setting('schedule_cancelled:'+announcement_id,False)
        self.bot.db.execute("DELETE FROM announcements WHERE announcement_id=? AND status IN ('missed','pending','awaiting_vote','awaiting_tiebreak')",(announcement_id,))
        alerts.resolve(self.bot.db,'missed:'+announcement_id)
        self.bot.db.audit(i.user.id,'reschedule',announcement_id,reason+' | '+dt.isoformat()+' IST')
        await i.response.send_message(f'`{announcement_id}` rescheduled to **{dt.isoformat()} IST**.',ephemeral=True)

    @calendar.command(name='cancel',description='Director: cancel one scheduled announcement')
    async def cancel_announcement(self,i:discord.Interaction,announcement_id:str,reason:str):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        if not any(a['id']==announcement_id for a in ANNOUNCEMENTS) or len(reason.strip())<8: return await i.response.send_message('Unknown announcement or missing audit reason.',ephemeral=True)
        self.bot.db.set_setting('schedule_cancelled:'+announcement_id,True)
        self.bot.db.audit(i.user.id,'cancel_announcement',announcement_id,reason)
        await i.response.send_message(f'`{announcement_id}` cancelled. This does not cancel its mission prerequisites or mark anything solved.',ephemeral=True)

    @calendar.command(name='resolve',description='Director: resolve a missed or ambiguous announcement after checking Discord')
    async def resolve_announcement(self,i:discord.Interaction,announcement_id:str,action:str,reason:str,message_id:str=''):
        if not is_director(i.user): return await i.response.send_message('Event Director only.',ephemeral=True)
        if action not in ('sent','skipped') or len(reason.strip())<12: return await i.response.send_message('Action must be sent or skipped, with a reason of at least 12 characters.',ephemeral=True)
        row=self.bot.db.one('SELECT status FROM announcements WHERE announcement_id=?',(announcement_id,))
        if not row or row['status'] not in ('missed','review_required','pending','fallback_sent','queued','awaiting_vote'):
            return await i.response.send_message('That announcement is not in a resolvable state.',ephemeral=True)
        if action=='sent' and not message_id.strip(): return await i.response.send_message('When marking sent, provide the Discord message ID you verified.',ephemeral=True)
        self.bot.db.execute('UPDATE announcements SET status=?,message_id=? WHERE announcement_id=?',(action,message_id.strip() or None,announcement_id))
        self.bot.db.audit(i.user.id,'resolve_announcement',announcement_id,action+' | '+reason)
        if action=='sent': delivery.resolve(self.bot.db,'ANN_'+announcement_id,'sent')
        else: self.bot.db.execute("DELETE FROM deliveries WHERE grp=? AND status!='sent'",('ANN_'+announcement_id,))
        alerts.resolve(self.bot.db,'missed:'+announcement_id)
        await i.response.send_message(f'`{announcement_id}` marked `{action}` after Director review.',ephemeral=True)

    @npcops.command(name='status',description='Staff: inspect NPC modes and pause states')
    async def npc_status(self,i:discord.Interaction):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        from services.content import NPCS
        lines=[]
        for npc in NPCS:
            r=self.bot.db.one('SELECT mode,paused FROM npc_state WHERE npc=?',(npc,))
            lines.append(f"• {npc}: `{r['mode'] if r else 'automated'}` · paused `{bool(r['paused']) if r else False}`")
        await i.response.send_message('**NPC OPERATIONS**\n'+'\n'.join(lines),ephemeral=True)

    @npcops.command(name='log',description='Staff: retrieve recent NPC interaction records')
    async def npc_log(self,i:discord.Interaction,npc:str=''):
        if not is_staff(i.user): return await i.response.send_message('Staff only.',ephemeral=True)
        from services.content import NPCS
        if npc and npc not in NPCS: return await i.response.send_message('Unknown NPC name.',ephemeral=True)
        rows=self.bot.db.all('SELECT npc,user_id,message,created_at FROM npc_logs '+('WHERE npc=? ' if npc else '')+'ORDER BY id DESC LIMIT 15',((npc,) if npc else ()))
        await i.response.send_message('**RECENT NPC LOGS**\n'+('\n'.join(f"`{r['created_at'][:16]}` · {r['npc']} · `{r['user_id']}` · {r['message']}" for r in rows) or 'No NPC interactions recorded.'),ephemeral=True)

    @event.command(name='start_here',description='Participant guide to The NOEL Protocol')
    async def start_here(self,i:discord.Interaction):
        await i.response.defer(ephemeral=True,thinking=True)
        enrolled=self.bot.db.one('SELECT 1 FROM participants WHERE user_id=?',(str(i.user.id),))
        if enrolled and self.bot.live_mode and not self.bot.test_mode:
            # Repair base roles for investigators who rejoined the server.
            for role_name in ('SURVIVOR','INVESTIGATOR'):
                role=find_role(self.bot.db,i.guild,role_name)
                if role and role not in i.user.roles: await i.user.add_roles(role,reason='NOEL event registration')
        first='' if enrolled else '**Step 1:** press **Enrol as Investigator** in #noel-announcements.\n\n'
        await i.followup.send(first+'**Welcome, Investigator.** The event runs on a self-contained six-day virtual clock. Its three story chapters each span two virtual days; the clock starts when the Director runs `/noel start_event`. Begin in #noel-announcements and read each briefing carefully. The bot posts mission prompts in their designated channels, releases approved evidence and archives, and sends progressive hints. Search public event channels for evidence and fragments. Every released clue displays an Evidence ID. Use `/hunt_discover clue_id` in the same channel to register it. Submit puzzle answers with `/answer mission_id answer`; request private hints with `/hint mission_id`. Some missions are cooperative. Never assume the first witness is telling the whole story. Full guide: `/event handbook`.',ephemeral=True)
    @event.command(name='progress',description='Show your mission progress')
    async def progress(self,i:discord.Interaction):
        current=self.bot.db.one('SELECT day FROM event_state WHERE id=1')['day']
        done={r['mission_id'] for r in self.bot.db.all('SELECT mission_id FROM completions WHERE user_id=?',(str(i.user.id),))}
        lines=[]
        for mid,m in MISSIONS.items():
            if mid in done:
                status='✅ COMPLETE'
            elif mission_available(self.bot.db,mid):
                status='🟢 OPEN'
            elif m['day']>current:
                status='🔒 UPCOMING'
            else:
                status='🕰️ WAITING FOR EVIDENCE OR AUTO-CONTINUATION'
            lines.append(f"{status} · **{m['title']}** (`{mid}`) → #{m['channel']}")
        await i.response.send_message('**YOUR INVESTIGATION**\n'+'\n'.join(lines)+f"\nScore: {self.bot.db.user_score(i.user.id)}\nUse `/answer mission_id answer` for an OPEN mission or `/hint mission_id` if stuck.",ephemeral=True)
    @event.command(name='recap',description='Show an unlocked day recap without future spoilers')
    async def recap(self,i:discord.Interaction,day:app_commands.Range[int,1,3]):
        current=self.bot.db.one('SELECT day FROM event_state WHERE id=1')['day']
        if day>current or not self.bot.db.setting('recap_unlocked:'+str(day),False): return await i.response.send_message('That chapter has not been publicly revealed yet.',ephemeral=True)
        recaps={
          1:'**Day 1 · The Silent Night**\nInvestigators received Mara Vale’s transmission and examined a photograph of 47 people from Bellwether. The number sequence pointed to THE LAST. Resident 47 was identified as Elias Voss. The NOEL acrostic opened the first archive, and Mr. Finch’s riddle recovered ECHO-47. The next lead points to a house with no windows.',
          2:'**Day 2 · The Twelfth Chime**\nThe house clue and four distributed fragments opened the second archive. Elias’s recording described the man in the red coat. The evidence identified the Caroler as the infiltrator, distinct from Dr. Silas Wren. Finch’s counter-sequence stopped the clock. Mara revealed that Anna was her sister and that she also survived.',
          3:'**Day 3 · The Last Christmas**\nThe North Wing revealed Anna Voss as the original NOEL subject. Investigators learned that Anna volunteered for the first memory transfer and that Wren altered the process. The final sentence points toward restoring memory through sharing. The community decision and the photograph override determine Bellwether’s fate.'
        }
        await i.response.send_message(recaps[day],ephemeral=True)
    @event.command(name='rules',description='Show event rules')
    async def rules(self,i:discord.Interaction):
        await i.response.send_message('Investigate fairly. Do not leak unreleased answers, impersonate staff/NPCs, harass participants, spam submissions, or exploit hidden clue mechanics. Wrong answers are not penalized. Respect staff clue-release decisions and keep the story immersive.',ephemeral=True)
    @event.command(name='help',description='Show participant commands')
    async def help(self,i:discord.Interaction):
        await i.response.send_message('Six-day virtual event clock · three story chapters × two virtual days. `/event handbook` · `/event start_here` · `/event recap` · `/event progress` · `/answer` · `/hint` · `/team create|invite|join|leave|info` · `/talk mara opening|stuck|reveal` · `/talk elias memory|sister` · `/talk finch riddle|pressure` · `/talk caroler correct_accusation|wrong_accusation` · `/talk wren motives|final` · `/talk anna finale` · `/hunt_status` · `/hunt_discover clue_id` · `/noel time` · `/vote` · `/leaderboard` · `/profile`',ephemeral=True)
    @event.command(name='handbook',description='Read the Player Handbook privately')
    async def read_handbook(self,i:discord.Interaction):
        pages=story.handbook_sections()
        await i.response.send_message(pages[0],ephemeral=True)
        for page in pages[1:]: await i.followup.send(page,ephemeral=True)
    @event.command(name='report',description='Privately report an event issue to staff')
    async def report(self,i:discord.Interaction,details:str):
        self.bot.db.execute('INSERT INTO reports(user_id,report,created_at) VALUES(?,?,?)',(str(i.user.id),details[:1500],i.created_at.isoformat()))
        channel=discord.utils.get(i.guild.text_channels,name='incident-management')
        if channel: await channel.send(f'**Participant report** from `{i.user.id}`: {details[:1500]}',allowed_mentions=discord.AllowedMentions.none())
        await i.response.send_message('Your report has been recorded for staff review.',ephemeral=True)
async def setup(bot):
    await bot.add_cog(EventTools(bot))
