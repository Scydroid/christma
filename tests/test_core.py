import importlib.util, os, tempfile, unittest
from unittest import mock
from pathlib import Path
from services.answer_validation import validate
from services.database import Database
from services.content import MISSIONS,CLUES,ANNOUNCEMENTS,load
from services.permissions import desired_overwrites
from services.scheduler import parse_local,recovery_required
from services.event_logic import ending_text,announcement_ready,mission_available,unlock_day,award_completion_bonuses
from services.cooperation import collection_complete

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Database(Path(self.tmp.name)/'test.sqlite3')
    def tearDown(self): self.db.close(); self.tmp.cleanup()
    def test_answer_normalization(self):
        self.assertTrue(validate('  The   Last! ',['THE LAST']))
        self.assertTrue(validate('KCOLC',['KCOLC']))
        self.assertFalse(validate('CLOCK',['KCOLC']))
    def test_score_source_is_idempotent(self):
        self.assertTrue(self.db.add_score(user_id='1',points=100,reason='test',source_key='once'))
        self.assertFalse(self.db.add_score(user_id='1',points=100,reason='test',source_key='once'))
        self.assertEqual(self.db.user_score('1'),100)
    def test_persistent_event_state(self):
        self.db.execute("UPDATE event_state SET day=3,status='active' WHERE id=1")
        row=self.db.one('SELECT day,status FROM event_state WHERE id=1')
        self.assertEqual((row['day'],row['status']),(3,'active'))
    def test_config_has_canon_answers(self):
        expected={'d1_bells':'THE LAST','d1_noel':'NOEL','d2_open':'OPEN','d2_clock':'KCOLC','d2_anna':'ANNA','d3_override':'REMEMBER ANNA'}
        for mid,answer in expected.items(): self.assertIn(answer,MISSIONS[mid]['accepted'])
    def test_clue_locations_are_event_channels(self):
        channels={'evidence-board','investigation-room','survivors-lounge','interrogation-room','emergency-broadcast'}
        for clue in CLUES: self.assertIn(clue['channel'],channels)
    def test_schedule_uses_ist_naive_local_times(self):
        dt=parse_local('2026-12-25T23:59:00')
        self.assertEqual(dt.utcoffset().total_seconds(),19800)
        self.assertEqual(len(ANNOUNCEMENTS),24)
    def test_three_bot_days_span_six_real_days(self):
        by_id={a['id']:parse_local(a['at']) for a in ANNOUNCEMENTS}
        opens=['D1_OPEN','D2_OPEN','D3_OPEN']
        for left,right in zip(opens,opens[1:]):
            self.assertEqual((by_id[right]-by_id[left]).total_seconds(),48*3600)
        self.assertEqual((by_id['D3_FINALE']-by_id['D1_OPEN']).total_seconds(),144*3600)
        self.assertEqual(by_id['D3_FINALE'].isoformat(), '2026-12-25T18:00:00+05:30')
        self.assertEqual({m['day'] for m in MISSIONS.values()}, {1,2,3})

    def test_story_announcement_prerequisite_gates(self):
        self.db.execute("UPDATE event_state SET day=3,status='active' WHERE id=1")
        self.assertTrue(announcement_ready(self.db,'D2_OPEN'))
        self.db.execute("INSERT INTO completions(mission_id,user_id,created_at) VALUES('d1_memory','1','now')")
        self.assertTrue(announcement_ready(self.db,'D2_OPEN'))
        self.assertTrue(announcement_ready(self.db,'D2_FRAGMENTS'))
        self.db.execute("INSERT INTO completions(mission_id,user_id,created_at) VALUES('d2_house','1','now')")
        self.db.execute("UPDATE event_state SET day=2,status='active' WHERE id=1")
        self.assertFalse(mission_available(self.db,'d2_open'))
        self.db.set_setting('mission_approved:d2_open',True)
        self.assertTrue(announcement_ready(self.db,'D2_FRAGMENTS'))
        self.assertTrue(mission_available(self.db,'d2_open'))

    def test_cooperative_fragment_quorum(self):
        self.db.execute("INSERT INTO teams(name,owner_id,created_at) VALUES('Bellwatch','1','now')")
        tid=self.db.one("SELECT id FROM teams WHERE name='Bellwatch'")['id']
        self.db.execute("INSERT INTO team_members VALUES(?,?,?)",(tid,'1','now'))
        self.db.execute("INSERT INTO team_members VALUES(?,?,?)",(tid,'2','now'))
        ids=['D2_FRAGMENT_O','D2_FRAGMENT_P','D2_FRAGMENT_E','D2_FRAGMENT_N']
        for cid in ids[:2]: self.db.execute('INSERT INTO discoveries VALUES(?,?,?)',(cid,'1','now'))
        for cid in ids[2:]: self.db.execute('INSERT INTO discoveries VALUES(?,?,?)',(cid,'2','now'))
        ok,reason=collection_complete(self.db,MISSIONS['d2_open'],'1')
        self.assertTrue(ok,reason)


    def test_all_missions_map_to_three_story_days(self):
        self.assertEqual({m['day'] for m in MISSIONS.values()}, {1,2,3})
        self.assertTrue(all(m.get('auto_hint_minutes') == [15,30,45] for m in MISSIONS.values()))

    def test_d3_sentence_requires_all_four_released_fragments(self):
        mission=MISSIONS['d3_sentence']
        self.assertEqual(set(mission['required_clues']), {'D3_SENTENCE_1','D3_SENTENCE_2','D3_SENTENCE_3','D3_SENTENCE_4'})
        for clue_id in mission['required_clues']:
            self.db.execute('INSERT INTO discoveries VALUES(?,?,?)',(clue_id,'1','now'))
        ok,reason=collection_complete(self.db,mission,'1')
        self.assertTrue(ok,reason)

    def test_prerequisite_override_does_not_create_completion(self):
        self.db.execute("UPDATE event_state SET day=2,status='active' WHERE id=1")
        self.assertFalse(mission_available(self.db,'d2_house'))
        self.db.set_setting('prerequisite_override:d2_house',True)
        self.assertTrue(mission_available(self.db,'d2_house'))
        self.assertIsNone(self.db.one('SELECT 1 FROM completions WHERE mission_id=? LIMIT 1',('d2_house',)))

    def test_three_day_completion_bonus_is_idempotent(self):
        required=('d1_photo','d1_bells','d1_resident','d1_noel','d1_memory','d2_house','d2_open','d2_caroler','d2_clock','d2_anna','d3_name','d3_sentence')
        for mid in required:
            self.db.execute('INSERT INTO completions(mission_id,user_id,team_id,created_at) VALUES(?,?,NULL,?)',(mid,'42','now'))
        award_completion_bonuses(self.db,'42')
        award_completion_bonuses(self.db,'42')
        self.assertEqual(self.db.user_score('42'),150)


    def test_scheduler_detects_restart_gap(self):
        from datetime import timedelta
        now=parse_local('2026-12-19T20:00')
        self.assertTrue(recovery_required((now-timedelta(minutes=5)).isoformat(),now))
        self.assertFalse(recovery_required((now-timedelta(seconds=30)).isoformat(),now))
        self.assertFalse(recovery_required(None,now))

    def test_vote_upsert_keeps_one_vote_per_user(self):
        self.db.execute("INSERT INTO votes(user_id,choice,created_at) VALUES('9','A','now')")
        self.db.execute("INSERT INTO votes(user_id,choice,created_at) VALUES('9','B','later') ON CONFLICT(user_id) DO UPDATE SET choice=excluded.choice,created_at=excluded.created_at")
        self.assertEqual(self.db.one("SELECT COUNT(*) n FROM votes WHERE user_id='9'")['n'],1)
        self.assertEqual(self.db.one("SELECT choice FROM votes WHERE user_id='9'")['choice'],'B')

    def test_awards_table_persists(self):
        self.db.execute("INSERT INTO awards(user_id,award,reason,actor_id,created_at) VALUES('7','Best Theorist','Evidence-backed theory','1','now')")
        self.assertEqual(self.db.one("SELECT award FROM awards WHERE user_id='7'")['award'],'Best Theorist')

    def test_day_two_and_day_three_announcement_gates(self):
        self.assertTrue(announcement_ready(self.db,'D2_OPEN'))
        self.db.execute("INSERT INTO completions(mission_id,user_id,created_at) VALUES('d1_memory','1','now')")
        self.assertTrue(announcement_ready(self.db,'D2_OPEN'))
        self.assertTrue(announcement_ready(self.db,'D3_OPEN'))
        self.db.execute("INSERT INTO completions(mission_id,user_id,created_at) VALUES('d2_anna','1','now')")
        self.assertTrue(announcement_ready(self.db,'D3_OPEN'))

    def test_database_reopen_keeps_state(self):
        path=Path(self.tmp.name)/'test.sqlite3'
        self.db.set_setting('recovery_test',{'day':3,'score':900})
        self.db.close()
        reopened=Database(path)
        self.assertEqual(reopened.setting('recovery_test'),{'day':3,'score':900})
        reopened.close()

    def test_endings_are_distinct(self):
        self.assertIn('Bellwether appears on the map again',ending_text('A'))
        self.assertIn('Nobody remembers Anna',ending_text('B'))
        self.assertNotEqual(ending_text('A'),ending_text('B'))


    def test_story_broadcasts_are_never_hidden_by_unsolved_prerequisites(self):
        self.assertTrue(announcement_ready(self.db,'D2_OPEN'))
        self.assertTrue(announcement_ready(self.db,'D3_OPEN'))

    def test_timed_continuation_does_not_create_completion(self):
        from datetime import timedelta
        from services.event_logic import prerequisite_ready
        self.db.set_setting('started:d1_photo',(parse_local('2026-12-19T18:00')-timedelta(hours=13)).isoformat())
        self.assertTrue(prerequisite_ready(self.db,'d1_photo',parse_local('2026-12-20T07:00')))
        self.assertTrue(self.db.setting('auto_continue:d1_photo',False))
        self.assertIsNone(self.db.one("SELECT 1 FROM completions WHERE mission_id='d1_photo' LIMIT 1"))

    def test_anna_puzzle_is_two_stage_and_canonical(self):
        from services.content import MISSIONS
        stages=MISSIONS['d2_anna']['stages']
        self.assertEqual([x['answer'] for x in stages],['MEMORY','ANNA'])
        self.assertEqual(MISSIONS['d2_anna']['accepted'],['ANNA'])

    def test_required_assets_exist(self):
        from config import ROOT
        for name in ('bellwether_47_photo.png','bellwether_47_remember_anna_overlay.png','noel_house_illustration.png'):
            self.assertTrue((ROOT/'assets'/name).exists(),name)

    def test_event_clock_offsets_are_relative_to_start(self):
        from services.event_clock import due_at
        self.db.set_setting('event_started_at','2027-01-02T09:00:00+05:30')
        finale=next(a for a in ANNOUNCEMENTS if a['id']=='D3_FINALE')
        self.assertEqual(due_at(self.db,finale).isoformat(),'2027-01-08T09:00:00+05:30')


    def test_event_clock_supports_virtual_day_speed(self):
        from services.event_clock import offset_for
        finale=next(a for a in ANNOUNCEMENTS if a['id']=='D3_FINALE')
        # Default clock is six 24-hour virtual days = 144 elapsed hours.
        self.assertEqual(offset_for(finale).total_seconds(), 144*3600)


    def test_original_2359_finale_option_is_supported(self):
        import services.event_clock as clock
        from datetime import timedelta
        finale=next(a for a in ANNOUNCEMENTS if a['id']=='D3_FINALE')
        original=clock.FINALE_TIMING
        try:
            clock.FINALE_TIMING='original_2359'
            self.assertEqual(clock.offset_for(finale),timedelta(minutes=6*1440-1))
        finally:
            clock.FINALE_TIMING=original

class ContentTests(unittest.TestCase):
    def test_staff_guide_for_discord_has_no_answers(self):
        from tests import fake_discord
        fake_discord.install()
        from services import story, delivery
        from services.permissions import CHANNELS, STAFF
        pages = story.staff_manual_sections()
        text = '\n'.join(pages)
        self.assertTrue(pages and all(len(x) <= delivery.LIMIT for x in pages))
        for secret in ('CONFIDENTIAL', 'THE LAST', 'REMEMBERANNA', '## 5.', '## 16.'):
            self.assertNotIn(secret, text)
        self.assertIn('staff-manual', CHANNELS)
        self.assertIn('staff-manual', STAFF)

    ROOT=Path(__file__).resolve().parents[1]
    def _tool(self,name):
        spec=importlib.util.spec_from_file_location(name,self.ROOT/'tools'/f'{name}.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module
    def test_story_and_endings_are_verbatim_script_text(self):
        canon=self._tool('extract_canon')
        self.assertEqual(canon.story(),load('story.json'))
        self.assertEqual(canon.endings(),load('endings.json'))
        words=lambda text:' '.join(text.split())
        script=words((self.ROOT/'docs'/'canon'/'event_guide.txt').read_text(encoding='utf-8'))
        for text in load('endings.json')['A']+load('endings.json')['B']:
            for paragraph in text.split('\n\n'): self.assertIn(words(paragraph),script)
    def test_staff_manual_is_current(self):
        written=(self.ROOT/'docs'/'STAFF_MANUAL.md').read_text(encoding='utf-8')
        with mock.patch.dict(os.environ): self.assertEqual(self._tool('build_staff_manual').build(),written,'run tools/build_staff_manual.py')
    def test_handbook_fits_discord_and_hides_answers(self):
        text=(self.ROOT/'docs'/'PLAYER_HANDBOOK.md').read_text(encoding='utf-8')
        for section in text.split('\n## '): self.assertLess(len(section),1900)
        for secret in ('KCOLC','REMEMBER ANNA','THE LAST','ELIAS VOSS','ECHO-47','CAROLER'):
            self.assertNotIn(secret,text.upper())
    def test_images_exist_and_clues_are_gated(self):
        by_id={c['clue_id']:c for c in CLUES}
        for clue in CLUES:
            if clue.get('asset_required'): self.assertTrue((self.ROOT/clue['asset']).is_file(),clue['clue_id'])
        self.assertEqual(by_id['D3_ORNAMENTS']['gate'],'d3_sentence')

class DeliveryAndFinaleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Database(Path(self.tmp.name)/'test.sqlite3')
    def tearDown(self): self.db.close(); self.tmp.cleanup()
    def test_claim_wins_only_once(self):
        self.assertTrue(self.db.claim('finale_branch','A'))
        self.assertFalse(self.db.claim('finale_branch','B'))
        self.assertEqual(self.db.setting('finale_branch'),'A')
    def test_team_score_ignores_individual_rows(self):
        self.db.add_score(user_id='1',team_id=7,points=100,reason='solo')
        self.db.add_score(team_id=7,points=100,reason='team')
        self.assertEqual(self.db.team_score(7),100)
    def test_equal_scores_rank_first_to_reach_the_total(self):
        for user in ('2','1'): self.db.add_score(user_id=user,points=50,reason='tie')
        self.assertEqual([r['user_id'] for r in self.db.individual_ranking()],['2','1'])
    def test_unlock_day_never_reopens_or_rewinds(self):
        self.db.execute("UPDATE event_state SET day=3,status='active' WHERE id=1")
        unlock_day(self.db,1)
        self.assertEqual(self.db.one('SELECT day FROM event_state WHERE id=1')['day'],3)
        self.db.execute("UPDATE event_state SET status='completed' WHERE id=1")
        unlock_day(self.db,3)
        self.assertEqual(self.db.one('SELECT status FROM event_state WHERE id=1')['status'],'completed')
    def test_setup_plan_keeps_bot_access_and_unlocks(self):
        self.db.set_setting('stage_open:archive-01',True)
        plan=desired_overwrites(self.db,'archive-01')
        self.assertTrue(plan['@bot']['send_messages']); self.assertTrue(plan['ARCHIVE ACCESS']['view_channel'])
        self.assertFalse(desired_overwrites(self.db,'noel-announcements')['@everyone']['send_messages'])

if __name__=='__main__': unittest.main()
