"""Domain services.

Planned modules (see docs/CodeAtlas_Spec_v2.md):

- ingestion: file selection and walking (§5)
- chunking: tree-sitter parsing, chunk boundaries, embed text construction (§6)
- sync: incremental cascade — diff, reconcile, embed, staleness, regenerate (§7)
- generation: LangGraph doc-generation state machine (§8)
- citations: citation verification gate (§9)
- retrieval: hybrid dense + lexical search with RRF fusion and graph expansion (§10)
- chat: grounded streaming answers over WebSocket (§11)
"""
