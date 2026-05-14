# Scraping Cooldown Baseline

Observed-safe cooldown notes for YouTube transcript scraping bans.

## AI Advantage Session Baseline

- Session ID: `f880371d-b611-4c8a-9518-5b38fd911074`
- Channel: `https://www.youtube.com/@aiadvantage`
- Scope: `25` videos
- Result: successful completion after two request-block incidents

### Timeline

- First block detected: `2026-04-21T18:53:56.286394+00:00`
- First suggested cooldown: `7200s` (`2h`)
- First resume attempt: `2026-04-22T17:00:54.740245+00:00`
- Re-blocked on resume: `2026-04-22T17:00:56.440646+00:00`
- Second suggested cooldown: `28800s` (`8h`)
- Successful resume started: `2026-04-23T19:24:42.909741+00:00`
- Successful resume finished: `2026-04-23T19:24:48.557799+00:00`

### Baseline

- `2h` cooldown was not enough.
- Observed-safe cooldown after the second block: `95032s` = `26h 23m 52s`.
- This is an upper bound based on the first successful retry we actually made, not the exact moment YouTube removed the block.
- Practical baseline for this IP/channel pattern: start from `24h+` cooldown when a resumed run gets blocked again after `22/25` completed videos.

