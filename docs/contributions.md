# Contribution table

Must match the git history (`git shortlog -sne`, PRs authored and reviewed on GitHub). Signed by both members.

`git shortlog` lists each member under two names, because the GitHub web interface and the local
`git config` used different names. They are the same two people:

| Member | Names in `git shortlog` | Commits on `main` |
|---|---|---|
| Rafay (Member B) | `Rafay`, `Rafayimrann` | 9 (7 + 2 merge commits made on GitHub) |
| Usman (Member A) | `usmancodesprojects`, `Muhammad Usman` | 4 (3 + 1 merge commit made on GitHub) |

| Area | Member A: Usman, roll no. [fill in] | Member B: Rafay, roll no. [fill in] |
|---|---|---|
| Modules owned (`docs/PLAN.md`) | contracts, M11 verdict engine, M3 orchestrator, M9 validators, M12 critic, M8 ideation, M10 scorer and M10t fine-tuning | M14 platform (CI/CD, k3d, Jenkins), M5 tool layer, M4 scouts, M6i/M6 knowledge base, M7 analyst, M1 gateway and UI |
| Shared | M2 storage, M13 AgenticOps, evaluation sets, this report | M2 storage, M13 AgenticOps, evaluation sets, this report |
| Commits (conventional) | `feat(verdict)`, `feat: agents, verdict, orchestration, fine-tuned scorer and AgenticOps`, `docs: update status line (A)` | `chore: initial repository skeleton`, `feat(platform)`, `feat: platform, search, tools, gateway and UI`, `style: format conftest.py`, two `ci:` Trivy fixes, merge of `main` |
| Pull requests (from GitHub) | #1 `phase1-skeleton`: merged by Usman. #4 `phase2-3-platform`: merged by Usman | #4 `phase2-3-platform`: authored by Rafay. #2 `docs/status-a`: opened from Rafay's branch |
| Reviews given | [fill in: who approved #1, #2, #4] | [fill in] |
| Approximate hours | [fill in] | [fill in] |
| Signature | | |

How the work was split inside the labelled set and the hand check: labels and the 60-example hand
check were drafted with AI assistance and then read by both members, Rafay for rows 1 to 30 of
`jobs/finetune/data/hand_check.csv` and Usman for rows 31 to 60 (see `docs/ai-usage-log.md`).
