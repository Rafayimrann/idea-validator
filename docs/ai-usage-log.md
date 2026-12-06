# AI-usage log

Rule (Description §1.3): AI tools are allowed; we are responsible for every line. Add a row for every
PR where AI wrote code or text: what we asked for, what we changed, and why.

| Date | Tool | What we asked for | What we changed | Why |
|---|---|---|---|---|
| 2026-12-02 | Claude Code | Build Phase 1 from our plan: contracts, M11 verdict engine and tests, M2 migrations, M1 gateway, M5 tool layer, scouts (HN, GitHub), ingestion, M6 vector search, rubrics v1, M9 scorers, M3 state machine, React UI, Dockerfiles, k8s manifests, CI workflow, DDR drafts | _Fill in after your review: e.g. thresholds you adjusted, code you rewrote, tests you added_ | _Why each change_ |
| 2026-12-04 | Claude Code | Build Phases 2 and 3 together: Groq provider in M5, Dev.to source and 1,882-card snapshot, hybrid search + reranker, M7 analyst, M8 ideation, M12 critic, M9 v2 with clarifying questions, M3 Discover/approvals/budgets/caches, SSE and UI U1–U10, M13 (trace service, replay, eval harness, tuning, drift, behaviour tests, Grafana), M10 scorer + fine-tuning pipeline + Colab notebook, Jenkins, NetworkPolicies, HPA, CronJobs, Trivy, DDRs 0006–0014, operations guide, report draft | _Fill in after your review_ | _Why each change_ |
| 2026-12-06 | Claude Code | Run everything on our machine (Compose and k3d) before pushing, and fix what broke: switch to gpt-oss after the Llama models were retired, prompt v3 citations, Windows event-loop and kb thread fixes, build the fine-tuning dataset, find why the served fine-tuned model scored badly (adapter merge and rope_theta in the GGUF export), run the 40-idea evaluation and tuning | _Fill in after your review_ | _Why each change_ |
