# Six-real-world-day / three-bot-day event plan

The event lasts exactly **six real-world days (144 hours)**. The game presents **three story days**, with each in-bot day lasting **48 real-world hours**. It is not a six-bot-day event.

## Fixed story clock (IST)

| In-bot day | Opens | Closes | Canon chapter |
|---|---|---|---|
| Day 1 | Dec 19, 2026 18:00 | Dec 21, 2026 18:00 | The Silent Night |
| Day 2 | Dec 21, 2026 18:00 | Dec 23, 2026 18:00 | The Twelfth Chime |
| Day 3 | Dec 23, 2026 18:00 | Dec 25, 2026 18:00 | The Last Christmas |

The Christmas finale is Dec 25, 2026 at 18:00 IST. Optional post-credit transmission is Dec 26 at 00:05 IST and is outside the event window.

## Automation behaviour

- The schedule is stored centrally in `data/announcements.json` and interpreted in `Asia/Kolkata`.
- Story-day opens are D1_OPEN, D2_OPEN and D3_OPEN. Other `STAGE_*` entries are story beats, not additional game days.
- Missions unlock immediately when their prerequisites are completed, but the next bot-day still follows the fixed 48-hour clock.
- Public hint releases are scheduled at 15, 30 and 45 minutes after each mission unlock. Private `/hint` requests retain their own short three-level ladder.
- Clue fragments are released automatically only after the Event Director approves their clue IDs with `/noel evidence approve_clue`. Required story gates and day gates still apply.
- Image-based clues remain manual and require a staff-supplied attachment. The bot does not fabricate the 47-person photograph, house illustration or ornament overlay.
- NPC responses are deterministic. Mission-triggered lines can post automatically when the corresponding NPC is in automated mode. Staff can switch to manual, pause, unlock an approved branch, and inspect transcripts.
- Scheduler state is persisted in SQLite. A message marked `sending` during an unexpected crash is moved to `review_required` on startup to avoid duplicate story posts. Staff must inspect Discord before resolving it.
- A gated announcement waits for up to 12 hours. If its prerequisite remains unresolved, a neutral signal-degraded fallback is posted; no puzzle is marked solved. Staff can use the audited prerequisite override after reviewing the situation.
- If the bot is offline for more than 12 hours past an announcement, it records the item as missed and notifies staff instead of dumping old content in bulk.

## Stage distribution

### Bot Day 1 · The Silent Night
The photograph, twelve-bell cipher, Resident 47, Project NOEL archive, and Mr. Finch's memory riddle. The opening and all missions remain in the first 48-hour window.

### Bot Day 2 · The Twelfth Chime
The house-with-no-windows extraction, four distributed OPEN fragments, Elias/Caroler testimony, counter-sequence, and Anna memory fragments. The Caroler remains a distinct NOEL operative, not Dr. Wren.

### Bot Day 3 · The Last Christmas
North Wing / Anna identity, four final sentence fragments, Wren interrogation, community vote, photograph override and one-time ending.

## Approval-only items

1. The source says the missing name has six letters, while the canonical answer key says ANNA (four letters). The clue is preserved verbatim and the mission remains Director-approval gated.
2. The source describes, but does not supply, the 47-person photograph, snowy house artwork and twelve-ornament overlay. These require Event Director-approved assets.
3. The source does not specify exact channel locations for the Anna and final sentence fragments. Proposed locations are documented in `IMPLEMENTATION_STATUS.md` and require approval before release.
4. The source's operational schedule differs from the user-requested six-real-world-day duration. This build uses the user's current timing: three bot-days × 48 real-world hours, Dec 19–25, with finale Dec 25 at 18:00 IST.
