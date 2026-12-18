# NOEL bot test runbook · updated virtual clock

## 1. Local checks
```powershell
python -m compileall -q .
python -m unittest discover -s tests -v
```
This includes an offline six-day rehearsal on a simulated Discord. It does not replace the real test-guild run below.

## 2. Prepare a separate test guild
- Use a separate Discord test guild and preferably a separate bot application/token.
- Set `TEST_MODE=false` and `LIVE_MODE=true` for a real Discord rehearsal in that test guild.
- Set `EVENT_DAY_MINUTES=60` so the six virtual days complete in six elapsed hours.
- Set `AUTO_CONTINUE_HOURS=1` for a one-hour virtual mission continuation window (or keep 12 for a slower test).
- Set a separate `DATABASE_PATH` for the test event.
- The bot needs Send Messages, View Channels, Manage Messages, **Pin Messages**, Manage Roles, Manage Channels, Embed Links, Read Message History and Attach Files. Run `/noel preview`, then `/noel setup` with its confirmation, in the test guild.

## 2b. Checks that only a real server can answer
- Slash commands sync and every cog loads under real discord.py (>= 2.6).
- Enrolment button works after a bot restart; roles and channel visibility are right for a fresh account.
- Handbook and enrolment panel are pinned (needs Pin Messages).
- Try `/noel ops alerts` and `/noel ops deliveries` after deliberately removing the bot's Send Messages on one channel.

## 3. Start and inspect
1. Start the bot and verify slash commands sync.
2. Run `/noel health` and check SQLite integrity.
3. Run `/noel start_event` once as Event Director. This starts the persistent virtual clock, approves the configured clue placements and enables the optional post-credit.
4. Confirm the opening briefing appears in #noel-announcements.
5. Confirm the D1_PHOTO mission prompt explains the task and the photograph appears at its scheduled offset in #evidence-board.
6. Use `/event start_here`, `/event help`, `/event progress` and `/noel time` to inspect participant guidance and clock state.

## 4. Puzzle and progression checks
1. Complete `d1_photo`, `d1_bells`, `d1_resident`, `d1_noel`, `d1_memory`.
2. Verify Archive 01 and the Day 1 NPC transmissions appear.
3. Verify Day 2 opens automatically at the 48-hour virtual offset (two virtual days).
4. Verify the house image appears in #evidence-board and the four OPEN fragments are distributed across their configured channels.
5. Confirm `/hunt_discover clue_id` registers evidence without requiring a message link.
6. Complete the cooperative OPEN mission with the required distinct team discoverers.
7. Complete the Anna mission using `MEMORY` first and `ANNA` second. Confirm MEMORY alone does not mark the mission complete or award points.
8. Confirm the final-sentence fragments appear after D3_NAME, and the ornament overlay appears only after D3_SENTENCE.
9. Verify progressive public hints and private `/hint` responses.
10. Leave one mission unsolved and verify a timed continuation opens later story content without inserting a completion or awarding points.

## 5. Finale and awards
1. Confirm the vote opens and closes using the virtual clock.
2. Test A/B voting and the automatic tie policy (A · Restore the Archive).
3. Confirm the finale posts automatically once at the configured virtual offset.
4. Confirm the optional post-credit appears after the finale.
5. Record a special award, run `/noel recognition publish_winners`, and verify podium/award roles are created and assigned if the bot's role hierarchy allows it.
6. Restart the bot and verify the event clock, announcement ledger, clues, discoveries, scores, votes and awards persist.

## 6. Production
- Set `EVENT_DAY_MINUTES=1440` for six elapsed 24-hour virtual days.
- Set `FINALE_TIMING=operational` for the six-day boundary, or `original_2359` for 23:59 on virtual Day 6.
- Back up the database before starting a fresh live event.
- Do not run `/noel start_event` twice; it is intentionally one-shot for each database.
