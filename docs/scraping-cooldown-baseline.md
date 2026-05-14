# Scraping Cooldown Notes

YouTube transcript requests can be rate-limited or temporarily blocked. The app treats this as a normal operational risk and stores enough session state to show clear retry guidance in the UI.

## Public Guidance

- Keep initial runs small when testing a new channel.
- Prefer the `recent videos` mode before trying large date windows.
- If YouTube blocks transcript requests, wait before resuming.
- If a resumed run is blocked again quickly, use a much longer cooldown before the next attempt.
- Treat cooldown recommendations as practical heuristics, not guarantees.

## Why This Exists

The backend records block events in local runtime files so a developer can inspect retry behavior during local testing. Those runtime files are ignored by Git and should not be committed to the public repository.
