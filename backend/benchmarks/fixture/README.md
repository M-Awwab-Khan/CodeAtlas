# Bench Fixture

A tiny synthetic application used by the retrieval benchmark harness
(`tests/test_benchmark_recall.py`). It contains deliberately interlinked
modules — authentication, payments, search, text utilities — so that hybrid
retrieval, symbol-graph expansion, and incremental sync all have real
structure to work against.

Modules:
- `auth/service.py` — password hashing, login, refresh tokens
- `auth/models.py` — user dataclass and store
- `payments/charge.py` — card charges with idempotency keys and refunds
- `payments/invoice.py` — invoice generation from settled charges
- `search/indexer.py` — TF-IDF inverted index
- `utils/text.py` — slugify / truncate helpers
- `main.py` — entry point wiring everything together
