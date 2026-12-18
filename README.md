<<<<<<< HEAD
# THE NOEL Protocol · Discord event bot

A deterministic `discord.py` bot for the Bellwether Christmas thriller. The event runs on a persistent **six-day virtual clock**, with three story chapters of two virtual days each. The Event Director starts it with `/noel start_event`; announcements are scheduled relative to that start, not fixed December calendar dates.

No LLM, paid API or external AI service is required.

## Event clock

- Default: one virtual day = 24 elapsed hours; the full event takes six elapsed days.
- `EVENT_DAY_MINUTES=60` makes one virtual day last one hour, so a complete rehearsal takes six hours.
- The clock, pause state, scheduled releases and sent-message ledger persist in SQLite across restarts.
- `/noel pause` freezes the clock; `/noel resume` continues from the same point.
- `FINALE_TIMING=operational` (default) ends at the six-day boundary. `FINALE_TIMING=original_2359` ends at 23:59 on virtual Day 6.
- The optional post-credit transmission is enabled by the start action and releases after the finale.

## Player experience

- A public opening briefing, persistent **Enrol as Investigator** button, and a pinned **Player Handbook** (`docs/PLAYER_HANDBOOK.md`, also `/event handbook`) explain the event. Enrolment automatically balances players into `NOEL UNIT 01`, `NOEL UNIT 02`, etc. (up to `MAX_TEAM_SIZE`), assigns SURVIVOR, INVESTIGATOR and unit roles, records membership in SQLite, and posts a roster introduction in #survivors-lounge. The button remains active across bot restarts.
- Each newly available mission is automatically posted in its designated channel with the exact answer command, hint command and progress command.
- `/event start_here`, `/event help`, `/event progress`, `/event recap`, `/profile` and `/noel time` explain what is open and what comes next.
- Released clues display an Evidence ID. Players register discoveries using `/hunt_discover clue_id`, without copying Discord message links.
- Cooperative missions require the configured number of distinct team members to discover fragments.
- Progressive hints are posted automatically; players can also request private hints with `/hint mission_id`.
- NPCs use deterministic authored dialogue and default to automated operation. Staff can pause them or switch them to manual mode.
- Archive documents are posted automatically when their story missions complete.

## Story and puzzle updates

- Anna's Missing Memory puzzle is two-stage: `MEMORY` → `ANNA`. `MEMORY` is an intermediate answer; only `ANNA` completes the mission.
- The Day 1 archival photograph, Day 2 snowy house illustration and Day 3 ornament overlay are included in `assets/` and are attached by the scheduler to their evidence posts at the configured release gates. The photo is posted with D1_PHOTO, the house image with D2_HOUSE, and the REMEMBERANNA overlay with the final override evidence after D3_SENTENCE. They are not all dumped into chat at event start.
- The Day 1 photo includes subtle `NAMES` marks. The twelve-ornament overlay spells `REMEMBERANNA` and remains gated until the final-sentence mission is completed.
- Anna clue locations: #interrogation-room, #survivors-lounge and #evidence-board.
- Final-sentence fragments: #evidence-board, #survivors-lounge, #interrogation-room and #emergency-broadcast.
- The Director-start action applies the prepared clue approvals and enables the authored releases.

## Player commands

- `/event start_here`, `/event help`, `/event progress`
- `/answer mission_id answer`
- `/hint mission_id`
- `/hunt_status`, `/hunt_discover clue_id`, `/hunt_submit codeword`
- `/team create|invite|join|leave|info|leaderboard` (optional player-created teams; automatic enrolment teams are assigned by the bot)
- `/talk` with a character and a configured topic
- `/vote A|B`, `/vote_status`, `/leaderboard`, `/profile`

## Staff operations

- `/noel start_event`, `/noel time`, `/noel status`, `/noel schedule`
- `/noel pause`, `/noel resume`, `/noel end`
- `/noel recognition award`, `/noel recognition list`, `/noel recognition publish_winners`
- `/noel npc status`, `/noel npc log`, `/npc_mode`, `/npc_pause`
- `/noel ops health`, `/noel ops backup`, `/noel ops export_results`, `/noel ops audit`
- `/noel calendar reschedule|cancel|resolve`

Winner publication creates podium roles and adjudicated award roles, then assigns them where Discord permissions and role hierarchy allow. It does not create channels or change channel permissions.

## Install

1. Install Python 3.11 or newer.
2. Create a Discord application and bot in the Discord Developer Portal.
3. The bot needs **Pin Messages** as well as Manage Messages (Discord split the two on 23 Feb 2026); without it posts still send but pinning fails and staff are alerted. Enable Server Members Intent if using automatic member-role assignment and member lookups. Message Content Intent is not required for the slash-command experience.
4. Invite with `bot` and `applications.commands` scopes.
5. Extract the project and open PowerShell in the project folder.
6. Create a virtual environment and install dependencies:

   ```powershell
   py -3.11 -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

7. Copy `.env.example` to `.env`, add your bot token and server ID, and keep the file private.
8. For a rehearsal, use a separate test guild/database and set `TEST_MODE=false`, `LIVE_MODE=true`, `EVENT_DAY_MINUTES=60`.
9. Start with `python bot.py`, then run `/noel start_event` as the Event Director.

The bot needs the channel and role permissions required by the features you enable. Award-role assignment requires Manage Roles and the bot's role to be above the generated award roles.

## Staff documentation and testing

- `docs/STAFF_MANUAL.md` (generated by `tools/build_staff_manual.py`): operation, answer keys, clue schedule, NPC scripts, overrides, troubleshooting, emergencies, finale operation, open review items. Keep it staff-only.
- `python -m pytest tests` runs the unit tests and an offline six-day rehearsal against `tests/fake_discord.py`. That is a simulation, not Discord: rehearse on a test server before going live.
- `MISSED_GRACE_SECONDS` (default 300): an announcement later than this is held for staff instead of posting late.

## Anti-stall behaviour

Story broadcasts are never hidden because players are stuck. Missions still require evidence and prerequisites, but after `AUTO_CONTINUE_HOURS` the next story beat may open without marking the previous mission solved or awarding its points. The bot always posts a clear next objective. A missed puzzle remains unsolved in the ledger.

## Persistence and recovery

SQLite stores event state, attempts, completions, clue releases/discoveries, individual/team scores, teams, NPC logs, votes, announcement states, awards, reports and staff audit records. WAL mode and a 30-second busy timeout are enabled. Automatic daily and manual backups are supported.

If the bot crashes during a Discord send, the announcement becomes `review_required`; staff should inspect Discord before resolving it. The scheduler avoids blindly duplicating an ambiguous message.

## Test

```powershell
python -m compileall -q .
python -m unittest discover -s tests -v
```

The local suite tests answer normalization, canon answers, virtual-clock conversion, mission gates, clue quorum, timed continuation without false completion, score idempotency, database persistence, assets and ending distinction. These checks do not replace a Discord test-guild rehearsal.

## Deliberately outside this build pass

Server category/channel creation and permission reconciliation are not changed here. The live Discord guild, Developer Portal settings, channel availability and role hierarchy must still be checked in a test server before the production event.
- **Finale reward:** after the ending, the bot posts a thank-you and the animated ASCII Christmas tree (`assets/christmas_tree.gif`, made by `tools/make_tree_gif.py`; `tools/ascii_christmas_tree.py` is the same scene as a desktop pygame program). Delete the GIF to turn the reward off.
=======
# christma
a discord bot mini game for christmas
>>>>>>> acbfbbc0884ff561db49b263c4e3eff4ee5b2a3a
