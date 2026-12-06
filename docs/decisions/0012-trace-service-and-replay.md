# 0012: Central trace service, and record/replay of runs

**Status:** Accepted (Phase 3). `services/trace`, `orchestrator_svc/recording.py`, `replay.py`.

**Context.**
- Phase 1 wrote one trace file per run inside each pod, so traces were lost on restart and split
  across replicas.
- M13 needs to see one run across every service, and to answer "would this run give the same
  verdict today?"

**Decision.**
- **Trace service:** every service ships its trace records in the background (batches of 50,
  3 retries, flushed at exit) to `trace` (`POST /trace`), which stores them in Postgres
  (`trace_records`). It serves `GET /runs/{id}/trace` and `/summary` (tokens and latency by agent
  and tool). With no `TRACE_URL`, files are written as before.
- **Recording:** the orchestrator wraps its dependencies so every call to another service is
  recorded with its full input and output.
- **Replay:** `python -m orchestrator_svc.replay <run_id>` re-runs the state machine with the
  recorded replies in place of the services, and reports every point where the new run asks for
  something different. `--recompute verdict` runs today's verdict engine on the recorded scores.
  Exit code 0 means identical, 1 means diverged, 2 means not replayable.

**Why.**
- Replay turns "the verdict changed" into a diff: which input, which step.
- `--recompute verdict` tests an engine or threshold change against real past runs without
  spending a single token.

**Cost.**
- Full inputs and outputs take space.
- Records hold prompts, replies and fetched text, never API keys: keys exist only in M5's outgoing
  request headers, and M5 does not trace headers.
- One more service, with 2 replicas.

**AI use.** Drafted with AI; decision ours.
