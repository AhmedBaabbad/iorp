# AGENTS.md — rules for every agent and contributor

The team: Ahmed (decides and merges), ChatGPT (reviews direction), Claude Code (implements), Codex (independent PR review). Each task names its executing agent.

## Workflow
- **One branch per task**, created from `main` and named after the task (e.g. `arch-ai/002-baseline-refresh`).
- **One executing agent per branch.** Others review; they do not push to it.
- **No commit, push, PR or merge before the owner approves** the presented results. Only the owner merges.
- Stop and report when the task needs a wider scope; do not widen it yourself.
- Report in Arabic: first what was done and the results (verified / assumption / recommendation kept apart), then the next steps.

## Work states
Every task moves through **Implemented → Reviewed → Approved → Merged**. No state implies the next one.
- **Implemented:** the executing agent finished the work and pushed it to its branch.
- **Reviewed:** the named reviewers finished their reviews and every requested change is resolved.
- **Approved:** the owner approved it.
- **Merged:** the owner merged it into `main`. Deployment is recorded separately in [sprint-status.md](docs/roadmap/sprint-status.md).

Status documents use these words, not "done", until the task is Merged.

## Review Closure Criteria
- Every review note (blocking or not) is listed in the PR description with its state:
  - **Addressed**, with the commit and the file and line; or
  - **Deferred**, with the written reason.
- A note that is missing from that list counts as open.
- When no blocking note is left open, the reviewer approves without a new review round. Deferred non-blocking notes do not block approval.
- The review is posted on the PR as a comment that states the decision (Approve / Request changes) and the commit that was reviewed. GitHub does not allow a formal approval from the PR author's own account.
- Evidence in the PR description matches what the test actually runs, word for word. Anything checked by hand is stated as manual.

## Technology methodology
- **Technology & Architecture Brief, before implementation,** whenever a task adds a new dependency, a new architectural pattern or an external service. It covers:
  - the technology (Arabic and English) and its category;
  - its layer, L0–L12;
  - the problem it solves;
  - the alternatives, including a deterministic solution or adding nothing;
  - the rationale, where it sits, and its dependencies;
  - its license and pinned version;
  - the trade-offs and the evaluation.

  Otherwise one line is enough: «لا تقنية جديدة».
- **Technology & Implementation Walkthrough, in every PR description,** written for a reader who has not seen the code. It covers:
  - a file map split into Backend, Frontend, Tests and Docs, giving each file as new or changed, with its role in one line;
  - the concepts and patterns used;
  - the libraries and their versions, with new ones marked clearly;
  - the main functions and classes, by file path and line number;
  - the direction of dependencies and the data flow;
  - the tests that prove each part;
  - the lessons learned.

  Code is referenced by file path and line number, never pasted.

## Architecture (see [ARCHITECTURE_BASELINE](docs/architecture/ARCHITECTURE_BASELINE.md))
- A module never imports another module's models or services. Cross-module reads go through `backend/app/core/interfaces/*` (Protocol + `register_*` in `main.py`), with a boundary test.
- The organization always comes from `TenantContext` on the server, never from the request. Every new tenant route gets an authorization test and an isolation test with two organizations.
- User-facing text is bilingual AR/EN through the locale files.
- Substantial decisions get an ADR in `docs/adr/`.

## Documentation
- **Do not add report files to the repository root.** A task report goes in the PR description. Lasting evidence goes under `docs/` (dated folders in `docs/audits/` or `docs/verification/`).
- Update the existing living document before creating a new one. Archive by moving, with a pointer. Never delete evidence.
- Never commit secrets, real customer data or server details. The repository is public.

## Sources of truth
| Topic | File |
|-------|------|
| Status, deployments, roadmap | [docs/roadmap/sprint-status.md](docs/roadmap/sprint-status.md) |
| Current architecture | [docs/architecture/ARCHITECTURE_BASELINE.md](docs/architecture/ARCHITECTURE_BASELINE.md) |
| Risks and technical debt | [docs/architecture/RISK_REGISTER.md](docs/architecture/RISK_REGISTER.md) |
| Decisions | [docs/adr/](docs/adr/) |
| AI work | [docs/ai/README.md](docs/ai/README.md), [AI_READINESS](docs/ai/AI_READINESS.md) |
| Operations | [docs/operations/](docs/operations/) |
