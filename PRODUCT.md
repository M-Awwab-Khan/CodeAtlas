# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary: individual developers evaluating CodeAtlas on their own repositories — technically fluent, allergic to marketing fluff, convinced by mechanism and working demos.
Secondary: engineering leads adopting for a team — convinced by cost control, trust guarantees, and honest degradation behavior.
Confirmed split: developer-first hook with team/cost escalation further down the page.

## Product Purpose

CodeAtlas ingests a source repository and maintains two derived artifacts kept continuously consistent with the default branch: a chapter-organised documentation corpus with verified citations into real source locations, and a hybrid (semantic + lexical) retrieval index addressable by symbol and file. Updates are diff-driven and incremental, not full re-analyses. Success means documentation a new engineer can trust without spot-checking it against the code.

## Positioning

Two mechanisms a neighboring product could not truthfully copy together:

1. **Incremental correctness** — chunks carry stable logical identity (`chunk_key`) plus content hashes (`content_hash`), so embedding cost is bounded by changed content, never repository size or commit frequency. A whitespace-only reformat across hundreds of files triggers zero embedding calls.
2. **Citation verification as a hard gate** — every citation emitted by any generator or chat answer must resolve to a real line range in a real file at a specific commit before storage; invalid citations are stripped, never shipped (spec I-16).

Spec's own words on defensibility: "a documentation set that provably tracks the default branch commit-by-commit is the thing that is hard to copy."

## Operating Context

- Source: GitHub App installations (preferred) or archive uploads.
- Stack reality: Vite/React frontend, FastAPI backend, Neon Postgres with pgvector, Gemini embedding/chat models.
- The visitor may read the full normative spec at `docs/CodeAtlas_Spec_v2.md`; performance numbers there (e.g. p95 retrieval < 400 ms, small-commit sync < 60 s) are **acceptance targets**, not shipped results — copy must present them as engineered targets, never as measured achievements.

## Capabilities and Constraints

- Product status: pre-launch scaffold; no live app, no real users, no benchmarks yet.
- Confirmed conversion goal: **join waitlist** (email capture) — honest for pre-launch.
- Proof material: synthetic demos authored at full fidelity from the spec's contracts (chat transcripts, citation cards, sync cascade visuals) are approved, but anything synthetic must be recognizable as product UI, not passed off as real customer data.
- Fabrication boundary: no invented customers, testimonials, pricing, logos, or benchmark results. Ever.
- Chat transport is WebSocket streaming with discrete citation frames; confidence labels (grounded / partial / ungrounded) are assigned mechanically, not by the model.

## Brand Commitments

- Name: **CodeAtlas** (camelCase, single word).
- Visual direction confirmed 2026-08-22 after the user rejected an archival/atlas aesthetic ("colors, visuals, fonts, language all weird"): light professional register — white/slate ground, emerald-600 single accent, Inter Variable typography, JetBrains Mono only for code and data, plain product-first copy with no metaphor vocabulary. Dark costume worlds and serif display faces are rejected directions.

## Evidence on Hand

- Normative technical specification: `docs/CodeAtlas_Spec_v2.md` — rich source of true product facts, invariants, stage names, frame formats, and failure-mode philosophy usable as page content.
- Working scaffold: `frontend/`, `backend/`, root `README.md`.
- Absences future work must not paper over: no customer logos, no testimonials, no screenshots of the real app, no live demo environment.

## Product Principles

1. **Stale-but-correct beats fresh-but-wrong.** Degradation serves last-good versions with visible staleness stamps, never confident prose about deleted code.
2. **Citations are earned, then checked.** Generation abstains when context is insufficient; verification strips what fails.
3. **Cost tracks change, not size.** The reuse counter (`chunks_reused` beside `chunks_embedded`) is a product decision that makes incrementality visible.
4. **Honesty is a surface feature.** Sync states, confidence labels, and commit stamps are shown to users, not hidden in logs.

## Accessibility & Inclusion

No product-specific requirement established beyond standard WCAG-minded practice: keyboard-visible focus, reduced-motion respected, contrast sufficient on dark ground.
