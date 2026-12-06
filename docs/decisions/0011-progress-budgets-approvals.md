# 0011: Live progress over SSE from the database; budgets and approvals

**Status:** Accepted (Phase 2). `GET /runs/{id}/events` (gateway), `config/budgets.yaml`.

**Context.**
- Runs take from 20 seconds to several minutes, and students should see each step as it happens.
- A run that keeps calling the model can spend the free-tier quota for everyone.

**Decision.**
- **Progress:** the orchestrator writes each step change to `run_events` in Postgres. The gateway
  streams them as Server-Sent Events: it polls the table every 0.5 s while the run is live and
  closes two polls after the run ends. The UI falls back to polling `GET /runs/{id}` if the stream
  drops. EventSource cannot send headers, so the token goes in `?access_token=`.
- **Budgets:** each run kind has a token and step budget (validate 40k tokens, discover 160k).
  M5 refuses model calls past the budget.
- **Approvals:** before a step that would take the run past 80 % of its budget, the orchestrator
  pauses in `WAITING_FOR_APPROVAL` with the estimated cost. The student approves or declines; a
  decline ends the run with what it has.

**Why.**
- SSE from the database needs no message broker and survives gateway restarts and several
  gateway replicas: every replica reads the same table.
- Budgets in a ConfigMap can be tuned without a rebuild.

**Cost.**
- Polling adds small, steady database load (indexed by run_id and seq).
- Progress lags by up to 0.5 s.

**AI use.** Drafted with AI; decision ours.
