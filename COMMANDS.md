# NOEL Protocol commands (v0.4.0)

Generated from the code. `name?` marks an optional parameter. Staff commands need the Event Staff or Event Director role; commands marked Director are Director-only.


## missions

| Command | Parameters | Who | What it does |
|---|---|---|---|
| `/answer` | `mission_id` `answer` | Everyone | Submit an answer to an active NOEL mission |
| `/hint` | `mission_id` | Everyone | Request the next available hint for a mission |
| `/hint_preview` | `mission_id` | Staff | Staff: preview all three hints for a mission |
| `/hint_release` | `mission_id` `level` | Staff | Staff: manually publish one hint level for an active mission |
| `/hint_reset` | `mission_id` `reason` | Staff | Staff: reset hint usage and auto-release markers for a mission |
| `/leaderboard` |  | Everyone | Show the NOEL investigator leaderboard |
| `/profile` |  | Everyone | Show your NOEL event progress and score |

## hunt

| Command | Parameters | Who | What it does |
|---|---|---|---|
| `/hunt_discover` | `clue_id` | Everyone | Record discovery of a released clue by its evidence ID |
| `/hunt_preview` | `clue_id` | Staff | Staff: preview a clue without publishing it |
| `/hunt_release` | `clue_id` `confirm?` `asset?` | Staff | Staff: preview and release a configured clue |
| `/hunt_status` |  | Everyone | Show your released clue discoveries without revealing sealed clues |
| `/hunt_submit` | `codeword` | Everyone | Submit a combined treasure-hunt codeword |

## npc

| Command | Parameters | Who | What it does |
|---|---|---|---|
| `/npc_branch` | `npc` `branch` `channel_name?` | Staff | Staff: publish one canon-approved NPC dialogue branch |
| `/npc_mode` | `npc` `mode` | Staff | Staff: switch NPC between manual and automated operation |
| `/npc_pause` | `npc` `paused?` | Staff | Staff: pause an NPC |
| `/npc_speak` | `npc` `message` `channel_name?` | Staff | Staff: post an in-character NPC message |
| `/npc_transcript` | `npc` | Staff | Staff: show recent dialogue history for an NPC |
| `/npc_unlock` | `npc` `branch` | Staff | Staff: unlock one approved dialogue branch for an NPC |
| `/talk anna` | `topic?` | Everyone | Speak with Anna Voss |
| `/talk caroler` | `topic?` | Everyone | Speak with the Caroler |
| `/talk elias` | `topic?` | Everyone | Speak with Elias Voss |
| `/talk finch` | `topic?` | Everyone | Speak with Mr. Finch |
| `/talk mara` | `topic?` | Everyone | Speak with Mara Vale |
| `/talk wren` | `topic?` | Everyone | Speak with Dr. Silas Wren |

## teams

| Command | Parameters | Who | What it does |
|---|---|---|---|
| `/team create` | `name` | Everyone | Create an investigator team |
| `/team info` |  | Everyone | Show your team roster and score |
| `/team invite` | `user` | Everyone | Invite another investigator to your current team |
| `/team join` | `team_id` | Everyone | Join a team using its numeric ID |
| `/team leaderboard` |  | Everyone | Show team scores |
| `/team leave` |  | Everyone | Leave your current team |

## finale

| Command | Parameters | Who | What it does |
|---|---|---|---|
| `/finalize` | `tie_breaker?` | Staff | Director: execute the finale (only needed for ties, no votes or a missed run) |
| `/override_status` |  | Staff | Staff: inspect final override state |
| `/vote` | `choice` | Everyone | Cast your Christmas decision vote |
| `/vote_status` |  | Everyone | Show current Christmas decision totals |

## event_tools

| Command | Parameters | Who | What it does |
|---|---|---|---|
| `/event handbook` | `i` | Everyone | Read the Player Handbook privately |
| `/event help` | `i` | Everyone | Show participant commands |
| `/event progress` | `i` | Everyone | Show your mission progress |
| `/event recap` | `i` `day` | Everyone | Show an unlocked day recap without future spoilers |
| `/event report` | `i` `details` | Everyone | Privately report an event issue to staff |
| `/event rules` | `i` | Everyone | Show event rules |
| `/event start_here` | `i` | Everyone | Participant guide to The NOEL Protocol |
| `/noel approve_hints` | `i` `mission_id` `approved` | Staff | Director: approve the proposed hint ladder for a mission |
| `/noel approve_mission` | `i` `mission_id` `approved` | Staff | Director: approve a canon issue before its mission can unlock |
| `/noel approve_schedule` | `i` `approved` | Staff | Director: approve automatic publication of the configured schedule |
| `/noel calendar cancel` | `i` `announcement_id` `reason` | Staff | Director: cancel one scheduled announcement |
| `/noel calendar reschedule` | `i` `announcement_id` `local_datetime` `reason` | Staff | Director: change one announcement time (IST) |
| `/noel calendar resolve` | `i` `announcement_id` `action` `reason` `message_id?` | Staff | Director: resolve a missed or ambiguous announcement after checking Discord |
| `/noel end` | `i` `confirm?` | Staff | Staff: mark the event paused/ended without deleting records |
| `/noel evidence approve_clue` | `i` `clue_id` `approved` `reason` | Staff | Director: allow or stop automatic release of a clue |
| `/noel grant` | `i` `role_name` `user` | Staff | Staff: grant a progression role |
| `/noel npc log` | `i` `npc?` | Staff | Staff: retrieve recent NPC interaction records |
| `/noel npc status` | `i` | Staff | Staff: inspect NPC modes and pause states |
| `/noel ops alerts` | `i` | Staff | Staff: list open error alerts |
| `/noel ops approve_prerequisite` | `i` `mission_id` `reason` | Staff | Director: authorize a documented fallback for one mission gate |
| `/noel ops audit` | `i` | Staff | Staff: show recent operations audit |
| `/noel ops backup` | `i` | Staff | Staff: create a database backup |
| `/noel ops clear_alert` | `i` `key` | Staff | Staff: mark an alert as handled |
| `/noel ops deliveries` | `i` | Staff | Staff: list posts that have not gone through |
| `/noel ops enrolment_panel` | `i` | Staff | Director: publish or republish the investigator enrolment button |
| `/noel ops export_results` | `i` | Staff | Staff: export scores and event results as JSON |
| `/noel ops handbook` | `i` | Staff | Director: publish and pin a fresh edition of the Player Handbook |
| `/noel ops health` | `i` | Staff | Staff: run an operational health check without changing the server |
| `/noel ops leaderboard_visibility` | `i` `hidden` | Staff | Director: choose whether participant leaderboards are public or hidden |
| `/noel ops lock` | `i` `channel_name` | Staff | Staff: lock an archive or the final terminal |
| `/noel ops retry` | `i` `key` `action?` | Staff | Staff: retry a failed post, or mark it sent after checking Discord |
| `/noel ops score_adjust` | `i` `user` `points` `reason` | Staff | Staff: adjust a participant score with an audit reason |
| `/noel ops unlock` | `i` `channel_name` | Staff | Staff: unlock an archive or the final terminal |
| `/noel ops unlock_channels` | `i` | Staff | Director: lift the Ending B channel lock |
| `/noel ops vote_changes` | `i` `enabled` | Staff | Director: enable or disable vote changes during the voting window |
| `/noel ops vote_visibility` | `i` `hidden` | Staff | Director: show or hide vote totals before the finale |
| `/noel pause` | `i` | Staff | Staff: pause event progression |
| `/noel postcredit` | `i` `enabled` | Staff | Director: enable or disable the optional post-credit transmission |
| `/noel preview` |  | Everyone | Show the NOEL server setup preview |
| `/noel publish` | `i` `announcement_id` | Staff | Staff: publish a configured (or missed) announcement by ID |
| `/noel publish_mission` | `i` `mission_id` | Staff | Staff: publish a mission prompt after its prerequisites are met |
| `/noel recognition award` | `i` `user` `award_name` `reason` | Staff | Staff: record an event award for a participant |
| `/noel recognition list` | `i` | Staff | Staff: view the adjudicated award ledger |
| `/noel recognition publish_winners` | `i` | Staff | Director: publish final standings and assign award roles (safe to re-run) |
| `/noel reset_preview` | `i` | Staff | Staff: preview a destructive reset without executing it |
| `/noel resume` | `i` | Staff | Staff: resume event progression |
| `/noel revoke` | `i` `role_name` `user` | Staff | Staff: revoke a progression role |
| `/noel schedule` | `i` | Everyone | Show the full announcement schedule |
| `/noel setup` |  | Everyone | Preview and configure THE NOEL EVE event category and channels |
| `/noel start_day` | `i` `day` | Staff | Staff: activate a story day (1 through 3), each lasting two virtual event-days |
| `/noel start_event` | `i` | Staff | Director: start the self-running six-day NOEL event clock |
| `/noel status` | `i` | Everyone | Show current event state |
| `/noel time` | `i` | Everyone | Show the current NOEL event-day and elapsed clock |
| `/noel ops staff_manual` | | Staff | Director: post and pin a fresh edition of the staff guide in #staff-manual |
