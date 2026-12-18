# Implementation Status · NOEL Protocol (build 0.4.0)

## Implemented and covered by offline tests (36 tests, incl. a six-day rehearsal on a simulated Discord)
- Six-day virtual clock, pause/resume, restart recovery; every release relative to `/noel start_event`.
- Player Handbook auto-published and pinned; Staff Manual generated (`docs/STAFF_MANUAL.md`).
- Retryable, duplicate-safe delivery queue for announcements, missions, clues, hints, NPC transmissions, finale and winners; late releases held for staff; stored staff alerts; scheduler errors logged and alerted.
- Clues released in their intended channels with images at the right moments; archives unlock after prerequisites; anti-stall opens the final terminal after the grace window.
- Finale: vote, Director override, atomic one-time execution of exactly one ending, tie handling, no run while the vote is open or with zero votes; scores, leaderboards, award roles.
- Verbatim story text (`data/story.json`, `data/endings.json`) extracted from the script.

## Not verified
- **Nothing has been run against real Discord.** discord.py was not installable here; the rehearsal uses `tests/fake_discord.py`. Do a full test-server rehearsal (`EVENT_DAY_MINUTES=60`) first.
- Bot permissions: Pin Messages is required in addition to Manage Messages (Discord change, 23 Feb 2026). discord.py >= 2.6 is required for that permission name.

## Not automated
- Verified-theory points, spam penalties and special awards are staff-adjudicated.
- Open script contradictions and flagged design choices are listed in `docs/STAFF_MANUAL.md` section 17; none were silently resolved.
