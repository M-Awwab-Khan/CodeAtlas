# CodeAtlas — Technical Specification

**Version:** 2.0
**Status:** Draft for implementation
**Supersedes:** CodeAtlas Implementation Plan v1

---

## 0. How to read this document

This is a specification, not a tutorial. It defines **contracts, invariants, and acceptance criteria** — what each component must guarantee, not the line-by-line code that achieves it. Implementers (human or agent) are free to choose internal structure as long as the stated contracts hold.

Normative keywords: **MUST**, **MUST NOT**, **SHOULD**, **MAY** carry RFC-2119 meaning.

Every section that defines behaviour ends with **Invariants** (things that must always be true) and, where testable, **Acceptance criteria**.

---

## 1. Scope and goals

### 1.1 Product statement

CodeAtlas ingests a source repository and maintains two derived artifacts that stay continuously consistent with the repository's default branch:

1. **A documentation corpus** — human-readable, chapter-organised markdown with verified citations into real source locations.
2. **A retrieval index** — semantically and lexically searchable chunks of source code, addressable by symbol and file.

Both artifacts are **derived state**. The repository is the single source of truth. Any inconsistency between the artifacts and the repository is a defect, and the system MUST be able to detect and repair it without full reprocessing.

### 1.2 What changed from v1

Version 1 treated analysis as a one-shot batch: clone, chunk, embed, generate, done. This specification treats the repository as a **continuously changing input** and the derived artifacts as **incrementally maintained projections** of it. That single change propagates into the data model, the job system, and the doc-generation contract.

| Area | v1 | v2 |
|---|---|---|
| Chunk identity | Row inserted per analysis run | Content-addressed, stable across commits |
| Doc sections | Opaque markdown blobs | Tracked provenance to source chunks |
| Update model | Full re-analysis | Diff-driven cascade |
| Lexical search | In-process BM25 over all chunks | Postgres `tsvector` + RRF in SQL |
| Citations | Trusted from LLM output | Verified against source, hard gate |
| Symbol awareness | Import graph only | Symbol definition/reference graph |
| Cost model | Unbounded per run | Bounded per commit, hash-gated |

### 1.3 Non-goals for v1.0 of this spec

The following are explicitly out of scope and MUST NOT be built until the core is stable:

- Multi-repository cross-linking
- Diagram generation (architecture visuals)
- Pull-request review or change-impact narratives
- Voice or video walkthroughs
- Real-time collaborative annotation
- Support for languages without a tree-sitter grammar

---

## 2. System context

### 2.1 External dependencies

| Dependency | Role | Failure mode if unavailable |
|---|---|---|
| GitHub API | Repository access, webhook delivery | Degraded: cached content still served, sync pauses |
| Gemini Embedding | Vector generation | Degraded: retrieval serves stale vectors, new chunks queue |
| Gemini chat model | Doc generation, chat answers | Hard: chat unavailable, docs serve last-good version |
| Supabase Postgres + pgvector | All persistent state | Hard: system unavailable |
| Object storage | Commit snapshots | Degraded: sync requires re-clone |

### 2.2 Trust boundaries

- Webhook payloads arrive from an untrusted network and MUST be authenticated before any work is scheduled.
- Repository content is untrusted input. It is parsed, never executed. The parser MUST NOT evaluate, import, or run any repository code.
- LLM output is untrusted with respect to factual claims about the repository. Citations MUST be verified (§9).

---

## 3. Domain model

### 3.1 Core entities

**Repository** — a tracked remote or uploaded codebase. Owns a current `indexed_commit_sha` representing the commit its derived artifacts reflect.

**Snapshot** — an immutable record of one processed commit. Records what changed relative to its predecessor and what work resulted.

**Chunk** — the atomic unit of retrieval. A semantically bounded region of one file at one commit, carrying a content hash and a stable logical identity.

**Symbol** — a named, addressable code entity (function, class, method, exported constant) with a definition site and zero or more reference sites.

**Section** — one unit of generated documentation. Belongs to a chapter, carries markdown content, a staleness state, and provenance links to the chunks it was derived from.

**Citation** — a verified reference from a section or a chat answer to a specific file and line range at a specific commit.

### 3.2 Chunk identity — the central design decision

A chunk has two distinct identifiers, and conflating them is the primary correctness hazard in this system.

**Logical identity** (`chunk_key`) — stable across commits. Answers "is this the same thing as before?"

```
chunk_key = sha256(repo_id ‖ file_path ‖ symbol_path ‖ chunk_type)
```

where `symbol_path` is the dotted path to the definition (`AuthService.verifyToken`), or the ordinal index of the region within the file when the chunk is not a named definition.

**Content identity** (`content_hash`) — changes whenever the code changes.

```
content_hash = sha256(normalised_chunk_text)
```

Normalisation MUST strip trailing whitespace per line and normalise line endings to `\n`. It MUST NOT strip comments, reorder anything, or alter semantics — a comment change is a real change and should invalidate documentation.

**The rule that follows from this:** embedding cost is a function of `content_hash` changes, not of commit frequency. A commit that reformats 400 files without changing normalised content triggers zero embedding calls.

### 3.3 Invariants

- **I-1.** For any repository, at most one `snapshot` MUST have status `active`. That snapshot's commit SHA is the repository's `indexed_commit_sha`.
- **I-2.** Every `chunk` row MUST reference the snapshot in which it first appeared and, if superseded, the snapshot in which it was retired. Chunks are never hard-deleted during normal operation.
- **I-3.** Every `section` MUST have at least one provenance edge to a chunk, or be explicitly marked `provenance: synthetic` (used only for the top-level repository summary).
- **I-4.** No `section` may be served to a user while its state is `regenerating` — the previous version is served instead.
- **I-5.** Every citation stored in a section MUST resolve to a real line range in a real file at the section's `generated_at_commit`.

---

## 4. Data model

Schema is normative. Column types are Postgres. Indexes listed are required, not suggestions.

### 4.1 Repositories and snapshots

```sql
create table repositories (
  id                  uuid primary key default gen_random_uuid(),
  owner_user_id       uuid not null references users(id) on delete cascade,
  provider            text not null default 'github',   -- github | upload
  full_name           text,                              -- "org/repo"
  default_branch      text not null default 'main',
  installation_id     bigint,                            -- GitHub App installation
  webhook_secret      text,                              -- per-repo HMAC secret
  indexed_commit_sha  text,                              -- nullable until first index
  sync_state          text not null default 'idle',      -- idle|queued|syncing|failed|paused
  sync_error          text,
  visibility          text not null default 'private',
  created_at          timestamptz not null default now(),
  unique (owner_user_id, provider, full_name)
);

create table snapshots (
  id                  uuid primary key default gen_random_uuid(),
  repo_id             uuid not null references repositories(id) on delete cascade,
  commit_sha          text not null,
  parent_snapshot_id  uuid references snapshots(id),
  status              text not null default 'building',  -- building|active|superseded|failed
  trigger             text not null,                     -- initial|push|manual|repair
  files_added         int not null default 0,
  files_modified      int not null default 0,
  files_deleted       int not null default 0,
  chunks_embedded     int not null default 0,
  chunks_reused       int not null default 0,
  sections_regenerated int not null default 0,
  started_at          timestamptz not null default now(),
  completed_at        timestamptz,
  unique (repo_id, commit_sha)
);

create unique index one_active_snapshot_per_repo
  on snapshots (repo_id) where status = 'active';
```

That partial unique index enforces **I-1** at the database level. It is not optional.

### 4.2 Chunks

```sql
create table chunks (
  id                  uuid primary key default gen_random_uuid(),
  repo_id             uuid not null references repositories(id) on delete cascade,
  chunk_key           text not null,          -- logical identity, §3.2
  content_hash        text not null,          -- content identity, §3.2
  file_path           text not null,
  language            text not null,
  chunk_type          text not null,          -- function|class|method|module|config|doc
  symbol_path         text,                   -- "AuthService.verifyToken"
  start_line          int not null,
  end_line            int not null,
  content             text not null,
  embed_text          text not null,          -- enriched text actually sent to embedder
  embedding           vector(768),            -- null while pending
  fts                 tsvector generated always as (
                        to_tsvector('english', coalesce(symbol_path,'') || ' ' || content)
                      ) stored,
  first_seen_snapshot uuid not null references snapshots(id),
  last_seen_snapshot  uuid not null references snapshots(id),
  retired_at_snapshot uuid references snapshots(id),
  created_at          timestamptz not null default now()
);

create index chunks_active_lookup
  on chunks (repo_id, chunk_key) where retired_at_snapshot is null;

create index chunks_content_hash
  on chunks (repo_id, content_hash);

create index chunks_hnsw
  on chunks using hnsw (embedding vector_cosine_ops)
  with (m = 16, ef_construction = 64);

create index chunks_fts on chunks using gin (fts);

create index chunks_file on chunks (repo_id, file_path)
  where retired_at_snapshot is null;
```

The `chunks_content_hash` index is what makes the reuse path fast: before embedding, the sync worker asks "does a row with this `content_hash` already exist for this repo?" and if so copies the vector rather than calling the API.

### 4.3 Symbol graph

```sql
create table symbols (
  id            uuid primary key default gen_random_uuid(),
  repo_id       uuid not null references repositories(id) on delete cascade,
  name          text not null,
  symbol_path   text not null,
  kind          text not null,        -- function|class|method|constant|type
  file_path     text not null,
  start_line    int not null,
  end_line      int not null,
  is_exported   boolean not null default false,
  defining_chunk_id uuid references chunks(id),
  snapshot_id   uuid not null references snapshots(id)
);

create table symbol_references (
  id              uuid primary key default gen_random_uuid(),
  repo_id         uuid not null references repositories(id) on delete cascade,
  symbol_id       uuid not null references symbols(id) on delete cascade,
  referencing_file text not null,
  referencing_chunk_id uuid references chunks(id),
  line            int not null,
  snapshot_id     uuid not null references snapshots(id)
);

create index symbols_lookup on symbols (repo_id, name);
create index symbol_refs_by_symbol on symbol_references (symbol_id);
```

Reference resolution is **best-effort and explicitly approximate**. Implementations resolve references by name matching within the repo, scoped by import statements where the language makes that tractable. The system MUST NOT present symbol edges as authoritative call graphs in user-facing copy — they are retrieval hints, and the spec treats them as such.

### 4.4 Documentation

```sql
create table doc_chapters (
  id            uuid primary key default gen_random_uuid(),
  repo_id       uuid not null references repositories(id) on delete cascade,
  slug          text not null,
  title         text not null,
  kind          text not null,     -- overview|structure|feature|file_reference|onboarding
  ordering      int not null,
  unique (repo_id, slug)
);

create table doc_sections (
  id                   uuid primary key default gen_random_uuid(),
  repo_id              uuid not null references repositories(id) on delete cascade,
  chapter_id           uuid not null references doc_chapters(id) on delete cascade,
  slug                 text not null,
  title                text not null,
  content_md           text not null,
  state                text not null default 'fresh',   -- fresh|stale|regenerating|failed
  generated_at_commit  text not null,
  generator            text not null,                   -- agent name
  input_digest         text not null,                   -- hash of provenance set, §7.4
  ordering             int not null,
  updated_at           timestamptz not null default now(),
  unique (repo_id, chapter_id, slug)
);

create table section_provenance (
  section_id    uuid not null references doc_sections(id) on delete cascade,
  chunk_key     text not null,
  weight        real not null default 1.0,   -- retrieval score at generation time
  primary key (section_id, chunk_key)
);

create index provenance_by_chunk on section_provenance (chunk_key);

create table citations (
  id             uuid primary key default gen_random_uuid(),
  section_id     uuid references doc_sections(id) on delete cascade,
  message_id     uuid references chat_messages(id) on delete cascade,
  file_path      text not null,
  start_line     int not null,
  end_line       int not null,
  commit_sha     text not null,
  verified       boolean not null,
  check (section_id is not null or message_id is not null)
);
```

`section_provenance` keyed on `chunk_key` rather than `chunk.id` is deliberate: it survives re-chunking. When a function's body changes, its `chunk_key` is unchanged and the provenance edge still points at the right logical thing.

`input_digest` is the hash of the sorted set of `(chunk_key, content_hash)` pairs used to generate the section. This makes "does this section need regeneration?" a pure comparison with no LLM involvement.

### 4.5 Chat

```sql
create table chat_sessions (
  id          uuid primary key default gen_random_uuid(),
  repo_id     uuid not null references repositories(id) on delete cascade,
  user_id     uuid not null references users(id) on delete cascade,
  title       text,
  created_at  timestamptz not null default now()
);

create table chat_messages (
  id                uuid primary key default gen_random_uuid(),
  session_id        uuid not null references chat_sessions(id) on delete cascade,
  role              text not null,          -- user|assistant
  content           text not null,
  retrieved_chunks  uuid[],
  answered_at_commit text,
  confidence        text,                   -- grounded|partial|ungrounded
  latency_ms        int,
  created_at        timestamptz not null default now()
);
```

`answered_at_commit` lets the UI mark an old answer as potentially outdated when the repository has moved on.

---

## 5. Ingestion

### 5.1 Sources

**GitHub App installation** (preferred). The system SHOULD be installed as a GitHub App rather than using OAuth personal tokens, because App installations give per-repository scoping, automatic webhook provisioning, and short-lived tokens.

**Upload.** Archive upload creates a repository with `provider: upload`. Uploaded repositories have no sync path; they are indexed once at a synthetic commit SHA derived from the archive hash.

### 5.2 File selection

The walker MUST exclude, before any parsing:

- Any path containing a component in the vendored-directory set (`node_modules`, `vendor`, `.git`, `__pycache__`, `dist`, `build`, `.next`, `target`, `.venv`)
- Files exceeding 400 KB
- Files whose first 8 KB fail UTF-8 decoding (treated as binary)
- Minified assets, identified by extension pattern or by mean line length exceeding 300 characters
- Lockfiles by exact name
- Paths matching entries in a repository-level `.codeatlasignore` if present

The walker SHOULD additionally respect `.gitignore` semantics, since ignored files present in a working tree are almost never worth documenting.

### 5.3 Invariants

- **I-6.** File selection MUST be deterministic. The same tree yields the same file set on every run. No time-based, random, or ordering-dependent exclusion.
- **I-7.** Selection MUST complete without reading full file contents into memory for files exceeding the size limit.

---

## 6. Parsing and chunking

### 6.1 Parser contract

For a given `(file_path, language, bytes)` the parser returns an ordered list of regions, where each region carries: type, symbol path, byte range, line range, and whether the region is exported.

Grammars are loaded per language via tree-sitter. A language without an available grammar falls back to whole-file chunking with `chunk_type: module`, split on a token budget with 15% overlap.

**Parse failures MUST degrade, never abort.** A file that fails to parse is chunked whole and flagged; the sync continues. A repository is not blocked by one malformed file.

### 6.2 Chunk boundary rules

- A chunk SHOULD correspond to one named definition — a function, method, class, or exported constant.
- A class whose body exceeds the token budget MUST be split: one chunk for the class declaration with field declarations and docstring, one chunk per method. Each method chunk's `symbol_path` includes the class (`AuthService.verifyToken`).
- A chunk MUST NOT exceed 1,200 tokens of content. Oversized single definitions are split on statement boundaries with the parent signature repeated as a header in each part.
- A chunk MUST NOT be smaller than 3 lines unless it is an exported constant or type declaration.
- Leading comments and docstrings immediately preceding a definition belong to that definition's chunk.
- Imports, module docstrings, and top-level configuration belong to a single `module` chunk per file, generated even when the file also produces definition chunks.

### 6.3 Embedding text construction

The text sent to the embedder is **not** the raw code. It is:

```
repo: {full_name}
file: {file_path}
lang: {language}
kind: {chunk_type}
symbol: {symbol_path}
exports: {comma-separated exported names in this chunk}
imports: {comma-separated modules this file imports}
---
{chunk content, truncated to token budget}
```

Rationale: embedding raw code alone loses the path and naming context that carries most of the retrieval signal for questions phrased in natural language. A question about "authentication" should match a file at `src/auth/` even when the code inside never uses that word.

### 6.4 Invariants

- **I-8.** Chunking MUST be a pure function of file bytes, path, and language. Two runs over identical input produce byte-identical `chunk_key` and `content_hash` values.
- **I-9.** Chunks within a file MUST NOT overlap in line ranges, except where a single oversized definition was split, in which case the overlap is the repeated signature header only.
- **I-10.** The union of all chunk line ranges for a file need not cover the file. Uncovered regions are acceptable.

### 6.5 Acceptance criteria

- Parsing a 5,000-file repository completes in under 90 seconds on a single worker.
- Re-running chunking on an unchanged tree produces zero `content_hash` differences.
- A file with a deliberate syntax error yields exactly one fallback chunk and does not fail the run.

---

## 7. Incremental synchronisation

This is the core of v2. Everything above exists to make this section possible.

### 7.1 Trigger surface

| Trigger | Source | Behaviour |
|---|---|---|
| `push` to default branch | GitHub webhook | Enqueue sync at head commit |
| `push` to non-default branch | GitHub webhook | Ignore |
| Manual re-index | User action | Enqueue sync, `trigger: manual` |
| Repair | Scheduled or admin | Full rebuild, `trigger: repair` |
| Initial | Repository connect | Full index, `trigger: initial` |

### 7.2 Webhook receiver contract

The receiver MUST:

1. Verify the `X-Hub-Signature-256` HMAC against the repository's stored secret using a constant-time comparison. Reject with 401 on mismatch. **No work is scheduled before verification passes.**
2. Verify the delivery ID has not been processed. GitHub retries deliveries; processing MUST be idempotent on `X-GitHub-Delivery`.
3. Respond `202 Accepted` within 5 seconds. All real work is enqueued, never performed inline.
4. Ignore events for branches other than the repository's default branch.
5. Ignore events whose head commit already equals `indexed_commit_sha`.

### 7.3 Debouncing and coalescing

Pushes arrive in bursts — a developer pushing five commits in two minutes, or a merge landing a stack. Naively syncing each one wastes money and produces flapping documentation.

The scheduler MUST:

- Hold a newly enqueued sync for a **debounce window of 90 seconds**, resetting the timer on each new push to the same repository.
- **Coalesce** all pushes received during the window into a single sync targeting the newest head commit. The diff is computed from `indexed_commit_sha` to that head, not per-commit.
- Enforce **at most one in-flight sync per repository**. A push arriving mid-sync is queued and processed after the current one completes, against the then-current `indexed_commit_sha`.
- Apply a **minimum interval of 5 minutes** between completed syncs for a repository on the free tier, degrading to queued-until-eligible rather than dropping.

### 7.4 The sync cascade

Given `base_sha = repositories.indexed_commit_sha` and `head_sha` from the trigger:

**Stage 1 — Diff resolution.**
Obtain the changed-file set via the GitHub compare API where the range is small, or `git diff --name-status` on a fetched shallow clone where the range is large or the API result is truncated. Classify each path as added, modified, deleted, or renamed. A rename is treated as delete-plus-add unless the similarity index exceeds 95%, in which case chunk keys are rewritten to the new path and content hashes preserved.

If `base_sha` is unreachable from `head_sha` (force push, rebase, branch reset), the diff is undefined. The system MUST fall back to a full rebuild with `trigger: repair` rather than producing an incorrect partial update.

**Stage 2 — Selective re-parse.**
Parse only added, modified, and renamed files. Produce the candidate chunk set for those files. Unchanged files contribute nothing.

**Stage 3 — Hash reconciliation.**
For each candidate chunk, compare against the active chunk with the same `chunk_key`:

| Condition | Action |
|---|---|
| No prior chunk with this key | Insert, mark for embedding |
| Prior exists, `content_hash` equal | Update `last_seen_snapshot` only. No embedding. |
| Prior exists, `content_hash` differs | Retire prior, insert new, mark for embedding |
| Prior exists, key absent from candidates | Retire prior (definition was removed) |
| File deleted | Retire all active chunks for that path |

Before embedding a chunk marked for embedding, check whether any chunk in the repository already carries that `content_hash`. If so, copy its vector. This catches moved code and duplicated helpers at zero API cost.

**Stage 4 — Embedding.**
Embed only chunks still lacking a vector after Stage 3. Batch at 100 texts per request with `task_type: retrieval_document`. On partial failure, embed successes are persisted and failures are retried with exponential backoff; the snapshot does not complete until all chunks have vectors or a chunk has failed 5 times, at which point it is stored with a null vector and remains reachable via lexical search only.

**Stage 5 — Symbol graph update.**
Recompute symbols for changed files. Recompute references for changed files **and** for files that referenced any symbol whose defining chunk was retired — those references may now be dangling.

**Stage 6 — Staleness resolution.**
This is the step that makes documentation self-maintaining. For each section, recompute `input_digest` from its provenance set at the new snapshot. Mark `stale` where the digest differs. Additionally mark `stale`:

- Sections in a `file_reference` chapter whose target file changed
- The repository overview section when any file was added or deleted in a top-level directory
- Sections whose provenance set has lost more than 40% of its chunks (the section is likely describing code that no longer exists)

Sections whose digest is unchanged remain `fresh` and are **not** regenerated. This is where the cost saving lives: a typical single-feature commit marks two to five sections stale out of perhaps eighty.

**Stage 7 — Selective regeneration.**
Regenerate only stale sections, in dependency order (overview last, since it may summarise other sections). Each regeneration is a fresh agent invocation with newly retrieved context (§8). Citation verification (§9) gates every output. On success the section transitions `regenerating → fresh`; on failure it transitions to `failed` and the **previous content continues to be served**.

**Stage 8 — Snapshot activation.**
Only after all stages succeed: mark the new snapshot `active`, mark the previous `superseded`, set `repositories.indexed_commit_sha = head_sha`. This transition MUST be a single transaction. Readers therefore never observe a partially-updated repository.

### 7.5 Invariants

- **I-11.** A sync MUST be idempotent. Running the same `(base_sha, head_sha)` sync twice produces identical final state.
- **I-12.** A failed sync MUST leave the previous snapshot `active` and the repository fully readable. Partial state is never activated.
- **I-13.** Embedding calls per sync MUST be bounded by the number of chunks whose `content_hash` changed, plus new chunks. Never by repository size.
- **I-14.** A section MUST NOT be regenerated when its `input_digest` is unchanged, regardless of how many commits have passed.
- **I-15.** Chunk retirement is logical. A retired chunk's row persists so that historical citations remain resolvable.

### 7.6 Acceptance criteria

- A one-line change to one function in a 5,000-file repository results in: exactly 1 chunk embedded, at most 3 sections regenerated, and a sync completing in under 60 seconds.
- A push that only reformats whitespace across 200 files results in 0 embedding calls and 0 section regenerations.
- A force-push that rewrites history triggers a full repair rebuild, and the repository remains readable throughout.
- Delivering the same webhook payload twice results in one sync.
- Killing the worker mid-sync and restarting leaves the repository readable at the previous commit, and the sync resumes or restarts cleanly.

---

## 8. Documentation generation

### 8.1 Agent topology

Doc generation is a LangGraph state machine. Its nodes:

| Node | Responsibility | Invoked |
|---|---|---|
| `plan` | Decide the chapter set from repository shape | Initial index and repair only |
| `overview` | Repository-level architecture narrative | Initial, and when marked stale |
| `structure` | Directory and module organisation | Initial, and on structural change |
| `feature` | One invocation per feature chapter | Per stale feature chapter |
| `file_ref` | One invocation per important file | Per stale file section |
| `onboarding` | Suggested reading order | After all others complete |
| `verify` | Citation validation, §9 | After every generating node |
| `commit` | Persist sections and provenance | Terminal |

Crucially, in incremental mode the graph does **not** start at `plan`. The sync worker enters the graph with a pre-computed set of stale section targets, and only the nodes owning those targets execute. The chapter plan is stable across pushes unless a repair is triggered.

### 8.2 Chapter planning

The planner receives repository shape — directory tree to depth 3, detected frameworks from manifest files, entry point candidates, top symbols by reference count — and returns a chapter list.

Constraints on the planner:

- It MUST include `overview` and `structure`.
- It MUST NOT propose a feature chapter without evidence: a directory, a set of files, or a symbol cluster that plausibly implements it. Speculative chapters produce empty documentation and erode trust.
- It MUST cap feature chapters at 10.
- Each proposed chapter carries a retrieval query and a set of anchor file paths, which become that chapter's retrieval seed.

### 8.3 File importance ranking

`file_reference` sections are generated for the top N files by a composite score:

```
importance = 0.45 · normalised_inbound_reference_count
           + 0.25 · normalised_exported_symbol_count
           + 0.20 · entry_point_bonus
           + 0.10 · normalised_churn_over_last_100_commits
```

Churn is included deliberately — a file that changes often is a file new developers will touch. N defaults to 30, capped by a per-tier budget.

### 8.4 Generation contract

Every generating node MUST:

1. Retrieve its context through the same retrieval path the chatbot uses (§10). Documentation and chat therefore cannot disagree about what the codebase contains.
2. Receive retrieved chunks with explicit `file_path`, `start_line`, `end_line` on each.
3. Emit markdown containing citations in the canonical form `[[path/to/file.ts:42-78]]`.
4. Emit an explicit statement of uncertainty where the retrieved context is insufficient, rather than inferring. The prompt MUST make abstention an acceptable, expected output.
5. Return the set of chunk keys it actually drew on, which becomes the section's provenance.

Generating nodes MUST NOT:

- Reference files absent from their retrieved context
- Describe behaviour not evidenced by retrieved code
- Produce sections longer than 900 words (readability is a stated product goal; a wall of text fails it)

### 8.5 Readability requirements

The PRD requires documentation that is easy to read. That is a testable property, and the spec treats it as one:

- Every section MUST open with a 1–2 sentence summary before any detail.
- Prose paragraphs MUST NOT exceed 5 sentences.
- Every section MUST contain at least one citation.
- Code blocks MUST be excerpts of 15 lines or fewer, with a citation to the full location.
- Headings MUST be sentence case and MUST NOT nest deeper than 3 levels.

These are enforced by a lint pass in the `verify` node, not by hoping the prompt worked.

---

## 9. Citation verification

Ungrounded citations are the single largest trust risk in this product. The PRD names it. This spec makes it a hard gate.

### 9.1 Verification procedure

For every citation `[[path:start-end]]` emitted by any generating node or the chat model:

1. Resolve `path` against the file manifest at `generated_at_commit`. Unresolvable → citation invalid.
2. Verify `start ≤ end` and `end ≤ file line count`. Out of range → invalid.
3. Verify the cited range overlaps at least one chunk that was in the generator's retrieved context. A citation to a file the generator never saw is a fabrication even when the path happens to exist. → invalid.

### 9.2 Handling invalid citations

- In **documentation**: invalid citations are stripped, and the section is re-run once with the invalid references named in the prompt as errors to correct. If the second attempt still fails verification, the section is stored with citations stripped and flagged `low_confidence`.
- In **chat**: invalid citations are stripped from the streamed answer before the final message is committed, and the answer's `confidence` is downgraded to `partial`.

### 9.3 Invariants

- **I-16.** No citation is persisted with `verified = false`.
- **I-17.** Every citation rendered in the UI links to a location that exists at the commit named alongside it.

### 9.4 Acceptance criteria

- A deliberately corrupted generator output containing a citation to a nonexistent file results in that citation being stripped, not stored.
- Citation verification adds under 50 ms per section on a warm file manifest.

---

## 10. Retrieval

### 10.1 Hybrid retrieval contract

Given a query string, a repository, and a limit `k`, the retriever returns up to `k` chunks with scores, drawn from the active snapshot only.

Retrieval proceeds in four stages:

**Stage A — Query preparation.** For a follow-up turn, the raw query is rewritten into a standalone query using conversation history. "What about refresh tokens?" becomes "How are refresh tokens handled in the authentication flow?" Rewriting MUST be skipped for the first turn.

**Stage B — Parallel candidate generation.**
- *Dense:* embed the prepared query with `task_type: retrieval_query`, retrieve top 40 by cosine distance over the HNSW index.
- *Lexical:* Postgres full-text search over the `fts` column, top 40 by `ts_rank_cd`.

Both run in a single round trip against Postgres. The v1 approach of loading all chunks into Python and running BM25 in-process is explicitly forbidden — it is O(repo size) per query and does not survive a repository of any real size.

**Stage C — Fusion.** Combine using Reciprocal Rank Fusion:

```
score(c) = Σ over lists  1 / (60 + rank(c, list))
```

RRF is chosen over score normalisation because cosine similarity and `ts_rank_cd` are not commensurable, and rank-based fusion needs no tuning per repository.

**Stage D — Graph expansion.** For the top 5 fused results, pull in chunks that define symbols those chunks reference, and chunks that reference symbols those chunks define, capped at 10 additional chunks. This is what turns "how does login work" from a similarity lookup into a trace: the handler is retrieved by similarity, and the service and repository layers it calls arrive via the graph.

Expanded chunks enter the result set at a 0.7 score multiplier so they cannot outrank direct hits.

### 10.2 Result contract

Each returned chunk carries: `id`, `chunk_key`, `file_path`, `symbol_path`, `start_line`, `end_line`, `content`, `score`, and `retrieval_source` (`dense`, `lexical`, `both`, `graph`). The source field is required — it is the primary diagnostic when retrieval quality regresses.

### 10.3 Invariants

- **I-18.** Retrieval MUST only return chunks whose `retired_at_snapshot is null`. Retired code is never presented as current.
- **I-19.** Retrieval MUST NOT return chunks from a repository the requesting user cannot access. This MUST be enforced at the database layer via row-level security, not solely in application code.
- **I-20.** A chunk with a null embedding remains reachable via the lexical path.

### 10.4 Acceptance criteria

- p95 retrieval latency under 400 ms for a repository of 50,000 chunks.
- For a benchmark set of 30 questions with hand-labelled correct files, recall@10 of at least 0.85.
- Retrieval quality does not degrade after 100 incremental syncs versus a freshly-built index of the same commit. This is the regression test that proves incremental sync is not silently corrupting the index.

---

## 11. Chat

### 11.1 Answer contract

An answer MUST:

- Be grounded solely in retrieved context
- Cite specific locations for every claim about the code
- State plainly when the context is insufficient, naming the closest relevant file
- Carry a confidence label

Confidence is assigned mechanically, not by the model:

| Label | Condition |
|---|---|
| `grounded` | Top fused score above threshold, and ≥1 citation verified |
| `partial` | Retrieved context exists but top score is below threshold, or some citations failed verification |
| `ungrounded` | No chunk exceeded the minimum relevance floor |

An `ungrounded` answer MUST NOT be a speculative explanation. It MUST be an explicit statement that the answer was not found, plus pointers to the nearest files and relevant documentation sections.

### 11.2 Documentation cross-linking

Every answer SHOULD surface up to 3 relevant doc sections. These are found by matching the retrieved chunk keys against `section_provenance` — the sections that were generated from the same chunks are, by construction, the sections about this code. No second retrieval pass is needed.

### 11.3 Follow-up handling

Session history is retained. The last 8 turns enter the model context. Query rewriting (§10.1 Stage A) uses the last 4 turns. Retrieval is re-run on every turn — the system MUST NOT reuse the previous turn's chunks, because follow-ups routinely shift topic.

### 11.4 Freshness

Every answer records `answered_at_commit`. When a session is reopened after the repository has advanced, the UI MUST indicate that prior answers reflect an earlier commit. Answers are never silently rewritten.

### 11.5 Transport

Streaming over WebSocket. Message frames:

```
{ "type": "status",    "stage": "retrieving" | "generating" }
{ "type": "token",     "text": "..." }
{ "type": "citation",  "path": "...", "start": 42, "end": 78 }
{ "type": "sections",  "items": [{ "slug": "...", "title": "..." }] }
{ "type": "done",      "confidence": "grounded", "message_id": "...", "commit": "..." }
{ "type": "error",     "code": "...", "message": "..." }
```

Citations are emitted as discrete frames rather than left inline in the token stream, so the client can render them as interactive elements without parsing partial markdown mid-stream.

---

## 12. API surface

### 12.1 REST

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/repositories` | Connect a repository |
| `GET` | `/repositories` | List accessible repositories |
| `GET` | `/repositories/{id}` | Repository state including `sync_state`, `indexed_commit_sha` |
| `DELETE` | `/repositories/{id}` | Remove repository and derived state |
| `POST` | `/repositories/{id}/sync` | Manual sync trigger |
| `GET` | `/repositories/{id}/snapshots` | Sync history with per-run statistics |
| `GET` | `/repositories/{id}/chapters` | Chapter list with section states |
| `GET` | `/repositories/{id}/sections/{slug}` | Section content with citations |
| `GET` | `/repositories/{id}/files/{path}` | File content at indexed commit, for citation resolution |
| `GET` | `/repositories/{id}/search` | Direct retrieval, no LLM |
| `POST` | `/repositories/{id}/sessions` | Create chat session |
| `GET` | `/sessions/{id}/messages` | Session history |
| `POST` | `/webhooks/github` | Webhook receiver |
| `WS` | `/sessions/{id}/stream` | Chat streaming |

### 12.2 Sync status contract

`GET /repositories/{id}` MUST return enough for the UI to show honest progress:

```json
{
  "id": "...",
  "full_name": "org/repo",
  "sync_state": "syncing",
  "indexed_commit_sha": "a1b2c3d",
  "head_commit_sha": "e4f5g6h",
  "current_sync": {
    "stage": "regenerating_sections",
    "sections_total": 4,
    "sections_completed": 2,
    "chunks_embedded": 12,
    "chunks_reused": 480
  },
  "last_sync_at": "2026-08-21T09:14:00Z"
}
```

Surfacing `chunks_reused` alongside `chunks_embedded` is a product decision, not just telemetry: it makes the incremental behaviour visible to the user and is the clearest possible demonstration that the system is not reprocessing everything.

---

## 13. Non-functional requirements

### 13.1 Performance

| Operation | Target | Ceiling |
|---|---|---|
| Webhook ack | 200 ms | 5 s |
| Incremental sync, small commit | 45 s | 3 min |
| Full index, 5k files | 8 min | 20 min |
| Retrieval p95 | 400 ms | 1 s |
| Chat first token | 1.5 s | 4 s |
| Section fetch | 100 ms | 500 ms |

### 13.2 Cost bounds

Per incremental sync, the system MUST NOT exceed:

- Embedding calls: `ceil(changed_chunks / 100)` requests
- Doc generation calls: one per stale section, plus at most one retry per section

Per-repository monthly ceilings are enforced by tier. On exceeding a ceiling, syncs transition to `paused` with a user-visible reason. They MUST NOT silently stop.

### 13.3 Security

- Webhook signatures verified with constant-time comparison before any processing.
- Row-level security on all repository-scoped tables. Application-layer filtering alone is insufficient.
- GitHub tokens encrypted at rest with a key not stored in the database.
- Repository content is never executed. No `eval`, no dynamic import of repository code, no running of build scripts.
- Private repository content MUST NOT be sent to any third-party service other than the configured model provider, and that boundary MUST be documented for the user before connection.
- Chat and documentation outputs MUST NOT be used as training data without explicit opt-in.

### 13.4 Observability

Every sync emits a structured record: repository, commit range, trigger, per-stage timings, chunks embedded, chunks reused, sections regenerated, citation verification pass rate, terminal status.

The citation verification pass rate is the primary quality signal for the whole system. A sustained drop indicates retrieval or prompting has regressed, usually before users notice.

---

## 14. Failure modes and degradation

| Failure | Behaviour | User-visible |
|---|---|---|
| Webhook signature invalid | 401, no work scheduled | No |
| Base commit unreachable | Fall back to full repair | Yes — "rebuilding index" |
| Embedding API down | Chunks queue with null vectors, lexical retrieval continues | Yes — "search may be incomplete" |
| Chat model down | Docs served normally, chat returns explicit unavailable | Yes |
| Section regeneration fails | Previous content served, section flagged | Yes — "may be out of date" |
| Sync worker crashes mid-run | Snapshot stays `building`, never activated; reaper restarts | Yes — sync retrying |
| Repository deleted upstream | Sync pauses, existing docs remain readable | Yes |
| Cost ceiling hit | Sync pauses with reason | Yes |

The consistent principle: **degrade to stale-but-correct, never to fresh-but-wrong.** A user who reads documentation from three commits ago and knows it is from three commits ago is far better served than one who reads confidently-worded documentation that describes deleted code.

---

## 15. Implementation phasing

**Phase 1 — Static core.** Ingestion, parsing, chunking with stable identity, embedding, hybrid retrieval, chat. Full index only, no sync. The chunk identity model from §3.2 MUST be built here even though nothing uses it yet; retrofitting it later means a full data migration.

**Phase 2 — Documentation.** Agent graph, chapter planning, section generation, provenance recording, citation verification.

**Phase 3 — Incremental sync.** Webhook receiver, diff resolution, hash reconciliation, staleness resolution, selective regeneration, snapshot transactions.

**Phase 4 — Quality.** Symbol graph expansion in retrieval, query rewriting, importance ranking with churn, confidence labelling.

**Phase 5 — Scale.** Cost tiering, sync queue fairness across repositories, retrieval benchmark harness as CI gate.

Phase 3 is where the product becomes genuinely differentiated. Phases 1 and 2 produce something several tools already do; a documentation set that provably tracks the default branch commit-by-commit is the thing that is hard to copy.

---

## 16. Open questions

These require a decision before Phase 3 and are deliberately left unresolved here:

1. **Monorepo scoping.** Should a monorepo be one CodeAtlas repository or several? Per-package scoping would improve retrieval precision substantially but complicates the diff cascade across package boundaries.
2. **Section-level history.** Should previous versions of a section be retained so users can diff documentation across commits? Valuable for review workflows; roughly doubles storage.
3. **Human corrections.** The PRD mentions user feedback and corrections. If a user edits a generated section, does the next sync overwrite it? Suggested resolution: pin edited sections, mark them stale but never auto-regenerate, and surface a diff for the user to accept.
4. **Non-default branches.** Indexing feature branches is a plausible extension but multiplies storage by branch count and makes "which version am I reading" a first-class UI problem.
5. **Grammar coverage.** Which languages ship in v1? Each grammar has a real maintenance cost in query definitions and symbol extraction rules.

---

*End of specification.*
