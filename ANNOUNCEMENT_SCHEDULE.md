# NOEL Protocol · Elapsed Event Schedule

All times are relative to the Director's `/noel start_event` action. The old calendar timestamps in `data/announcements.json` are used only to preserve ordering and relative spacing; the scheduler converts them to virtual offsets using `EVENT_DAY_MINUTES`.

Default: one virtual day = 1440 elapsed minutes. Six virtual days = 144 elapsed hours. The three story chapters are two virtual days each. For a one-hour-per-day rehearsal, set `EVENT_DAY_MINUTES=60` before starting a fresh test event.

| Virtual offset | Release | Channel |
|---:|---|---|
| +00:00 | D1_OPEN | #noel-announcements |
| +00:20 | D1_PHOTO | #noel-announcements |
| +24:00 | STAGE_2_OPEN | #noel-announcements |
| +24:30 | D1_BELLS | #noel-announcements |
| +28:00 | D1_RESIDENT | #noel-announcements |
| +32:00 | D1_ARCHIVE | #noel-announcements |
| +40:00 | D1_FINCH | #emergency-broadcast |
| +48:00 | D2_OPEN | #noel-announcements |
| +56:00 | D2_HOUSE | #noel-announcements |
| +66:00 | D2_FRAGMENTS | #noel-announcements |
| +74:00 | D2_RECORDING | #emergency-broadcast |
| +80:00 | D2_CLOCK | #noel-announcements |
| +95:00 | D2_END | #emergency-broadcast |
| +96:00 | D3_OPEN | #noel-announcements |
| +102:30 | D3_NAME | #noel-announcements |
| +110:00 | D3_SENTENCE | #noel-announcements |
| +116:00 | D3_WREN | #emergency-broadcast |
| +120:00 | STAGE_6_OPEN | #noel-announcements |
| +140:00 | D3_VOTE | #noel-announcements |
| +143:48 | D3_COUNTDOWN | #emergency-broadcast |
| +144:00 | D3_FINALE | #noel-announcements |
| +150:05 | POST_CREDIT (optional) | #emergency-broadcast |

The scheduler is restart-safe and uses SQLite message-state records to avoid duplicate releases. If a prerequisite is still unsolved after `AUTO_CONTINUE_HOURS`, the next mission may unlock without falsely recording the earlier mission as solved. The bot always posts the next available objective and its channel/command instructions. The post-credit is enabled by `/noel start_event` and occurs after the finale. Set `FINALE_TIMING=original_2359` to use the script's 23:59 virtual Day 6 finale instead of the default six-day-boundary operational finale.
