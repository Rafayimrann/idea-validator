# Contribution table

Course project CS4032: Idea Generator with Go / No-Go. This table matches the git history (`git shortlog -sne`) and the
pull requests on GitHub.

`git shortlog` lists each member under two names, because the GitHub web interface and the local `git config` used
different names. They are the same two people:

| Member | Roll number | Names in `git shortlog` |
|---|---|---|
| Rafay (Member B) | 24I-3026 | `Rafay`, `Rafayimrann` |
| Usman (Member A) | 24I-3031 | `usmancodesprojects`, `Muhammad Usman` |

| Area | Member A: Usman (24I-3031) | Member B: Rafay (24I-3026) |
|---|---|---|
| Modules owned (`docs/PLAN.md`) | contracts, M11 verdict engine, M3 orchestrator, M9 validators, M12 critic, M8 ideation, M10 scorer and M10t fine-tuning | M14 platform (CI/CD, k3d, Jenkins), M5 tool layer, M4 scouts, M6i/M6 knowledge base, M7 analyst, M1 gateway and UI |
| Shared | M2 storage, M13 AgenticOps, evaluation sets, the report | M2 storage, M13 AgenticOps, evaluation sets, the report |
| Commits (conventional) | `feat(verdict)`, `feat: agents, verdict, orchestration, fine-tuned scorer and AgenticOps`, `docs: update status line (A)` | `chore: initial repository skeleton`, `feat(platform)`, `feat: platform, search, tools, gateway and UI`, `style: format conftest.py`, the `ci:` Trivy fixes, and the later fix, data and docs branches |
| Pull requests | #1 `phase1-skeleton` and #4 `phase2-3-platform`, merged by Usman | #4 `phase2-3-platform`, authored by Rafay; #2 `docs/status-a` from Rafay's branch |
| Reviews | `main` is protected: every pull request needs one approving review from the other member and passing checks | the same rule applies to Usman's pull requests |
| Approximate hours | over 50 | over 50 |
| Signature | signed on the submitted PDF | signed on the submitted PDF |

The labels for the 40-idea evaluation set and the 60-example hand check of the fine-tuning data were drafted with AI
assistance and reviewed by both members: Rafay checked rows 1 to 30 of `jobs/finetune/data/hand_check.csv` and Usman
rows 31 to 60 (see `docs/ai-usage-log.md`).
