# Sync and webhooks

## Webhook receiver (`app/api/routes/webhooks.py`)

`POST /webhooks/github`, always answers `202` quickly (or errors before any
work). Order of checks matters — signature verification happens **before**
anything else can schedule work:

1. **Idempotency** — the `X-GitHub-Delivery` id is remembered in an in-memory
   set; duplicate deliveries answer "duplicate ignored". (Limitation: lost on
   restart; GitHub retries still converge because syncs are idempotent.)
2. **Fan-out lookup** — every `repositories` row matching the payload's
   `full_name` *with a webhook secret* is a candidate. Multiple users may
   connect the same repo.
3. **HMAC verification** — each candidate's secret verifies
   `sha256=...` over the raw body in constant time. One valid match
   authorizes the delivery; all-invalid answers `401` and nothing runs.
4. **Event/ref filter** — only `push` on a connected default branch proceeds.
5. **Per-repo rules**, for each verified connection:
   - *Rule 5 (same-head skip)*: `after == indexed_commit_sha` -> counted as
     already indexed, nothing scheduled.
   - *Min-interval gate*: if enabled (`sync_min_interval_seconds > 0`) and the
     last snapshot started too recently, the repo is queued with a delay equal
     to the remaining cooldown.
   - *Coalescing*: a repo already `queued`/`syncing` swallows the event —
     it will pick up the newest head when it next runs.
   - Otherwise: state -> `queued` and a debounced task is scheduled.

## Debounce scheduler (`services/sync/scheduler.py`)

Push bursts collapse into one sync. Each event cancels the repository's
pending timer and starts a new one at `sync_debounce_seconds` (default 90).
Only the last event's head survives — but since `_run_index` fetches the real
head itself, even that does not matter much; debounce exists to avoid doing
work N times for N rapid pushes.

```
push A ----+     cancel      push B ----+     cancel     90s quiet ->
           |---(30s)--------|          |--(20s)----|            one sync enqueued
```

## Fair queue across repositories (`services/sync/queue.py`)

Enqueued work does not spawn unbounded tasks. A global `SyncQueue` with
`sync_worker_count` workers (default 2) pulls from a FIFO pending deque that
holds at most one entry per repository:

- **Bounded concurrency** — at most N syncs run at once, however many repos
  or pushes arrive together.
- **Fairness** — pending entries are unique per repo, so a repository pushing
  twenty times in a minute occupies one slot, not twenty; other repositories'
  syncs interleave instead of starving behind it.
- **Mid-sync arrivals are deferred, not dropped** (spec 7.3): a push landing
  while its repo is mid-sync is remembered and re-enqueued when the running
  pass finishes, so the follow-up diffs against the then-current indexed
  commit.

All trigger paths go through the queue: initial connect, manual re-sync,
and debounced webhooks.

## Sync lifecycle

| State transition | Who |
|---|---|
| queued -> syncing | worker picks the repo; indexer acquires per-repo lock |
| syncing -> idle | docs generation finished (`_finish_sync`) |
| syncing -> paused | post-sync cost gate found the monthly ceiling breached |
| any -> failed | `_mark_failed` on unexpected error |

A paused repository stays fully readable; its pause reason is exposed on the
repo detail API and rendered as an amber badge in the UI. The next billing
period clears the pause automatically on the next trigger, and a manual
`?force=true` repair bypasses it.

## Trigger sources

- `POST /repositories` — initial connect (`initial`).
- `POST /repositories/{id}/sync?force=true` — manual re-sync (`manual`; force
  bypasses the same-head skip and forces doc regeneration).
- Webhook pushes (`webhook`).
- Startup reaper -> stranded repos return to idle and get picked up by the
  next natural trigger.

## Diff resolution (`services/sync/diff.py`)

Given `(base_sha=indexed_commit_sha, head_sha)`:

- GitHub compare API returns files with status added/modified/deleted/removed;
  renames are treated as delete-plus-add (content-hash reuse makes moved code
  cheap regardless).
- More than `compare_api_file_cap` (300) changed files, or the API reports
  truncation, or the base commit is unreachable (force-push) ->
  `DiffUnavailable` / truncated flag -> **full repair rebuild**. The repo
  stays readable throughout; readers keep seeing the old snapshot until the
  new one activates.

## Failure modes and degradation (spec section 14)

| Failure | Behaviour | User-visible |
|---|---|---|
| Invalid webhook signature | 401, no work scheduled | No |
| Base commit unreachable | Full repair rebuild | Yes — "rebuilding index" |
| Embedding API down / quota | Chunks store null vectors, lexical-only | Yes — search may be incomplete |
| Chat model down | Docs serve normally, chat errors explicitly | Yes |
| Section regeneration fails | Previous content serves, section flagged stale/failed | Yes — "may be out of date" |
| Sync worker crashes mid-run | Snapshot stays building, startup reaper fails it | Yes — retry on next trigger |
| Repository deleted upstream | Tarball/compare fetches fail, existing docs remain readable | Yes |
| Same-head push | Skipped entirely | No |
| Monthly cost ceiling breached | Repo transitions to `paused` with visible reason; next period auto-clears | Yes — amber badge + reason |

The governing principle: degrade to **stale-but-correct**, never to
fresh-but-wrong.

## Setting up live webhooks

1. Expose the backend publicly (e.g. `cloudflared tunnel --url http://localhost:8000`).
2. GitHub repo -> Settings -> Webhooks -> Add:
   - Payload URL: `<public-url>/webhooks/github`
   - Content type: `application/json`
   - Secret: the repo's `webhook_secret` from `GET /repositories/{id}`
   - Events: just the push event
3. Push something. Watch the repo go queued -> syncing -> idle.

Until a public URL exists, the Re-sync button performs the same cascade
manually.
