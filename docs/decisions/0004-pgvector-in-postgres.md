# 0004: Vector store inside Postgres (pgvector), M2 as storage, not a service

**Status:** Accepted (Phase 1).

**Context.** The guide draws Postgres and a vector store, and lists M2 under storage
(StatefulSets) rather than Deployments (Guide §9.1).

**Options.** (1) A separate vector database (Qdrant, Weaviate). (2) pgvector in the same Postgres.

**Decision.** pgvector in the same Postgres instance (`pgvector/pgvector:0.8.1-pg16`), HNSW index
with cosine distance, 384 dimensions (bge-small-en-v1.5). M2 is Postgres + Redis + the migrations in
`libs/db` (Alembic); the layered backend code (routes → services → repositories) lives in the gateway.

**Why.** One fewer stateful service to run, back up and secure; Phase 2 hybrid search can join
keyword search (tsvector) and vector search in one SQL query; cards and chunks stay in one
transaction, so ingestion is atomic and idempotent.

**Cost.** Vector search shares CPU with application queries. At our scale (thousands of cards) that
is fine; at millions we would split it out.

**AI use.** Drafted with AI; checked by us.
