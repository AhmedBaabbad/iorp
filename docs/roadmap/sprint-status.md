# Status & Roadmap — IORP

**The single source of truth for what is done, deployed, in progress and next.** Update it in the same PR that changes the status. Other files point here instead of restating the status.

Last updated: 2026-12-31 (AI-001 closure documentation, DOC-AI-001) · `main` at `c79a72a` (merge of #63).

Work states: **Implemented → Reviewed → Approved → Merged** ([AGENTS.md](../../AGENTS.md#work-states)). No state implies the next one. Deployment is tracked separately.

---

## Current state

| Item | State | Evidence |
|------|-------|----------|
| Production | Live since 2026-11-15. Releases go staging first, then production, as GHCR images, with a database backup before every migration | `docs/operations/`, `deploy/`, `.github/workflows/ci.yml` |
| Deployed to production | PR #51 (`866553b`) according to the owner's release log. PRs #52 and #53 are Merged; their deployment is not recorded here, so the owner confirms it. PRs #54 and #56 are documentation only and need no deployment. PR #55 (SEC-DEP-001) changes backend dependencies and is not yet deployed | Owner-reported. The repository does not record deployments |
| CI gates | Tests, route authorization, tenant isolation, MFA and sessions, backup safety, PostgreSQL migrations, dependency and secret scans, image build | `.github/workflows/ci.yml` |
| Architecture baseline | [docs/architecture/ARCHITECTURE_BASELINE.md](../architecture/ARCHITECTURE_BASELINE.md) | — |
| Risks and technical debt | [docs/architecture/RISK_REGISTER.md](../architecture/RISK_REGISTER.md) | — |

## In progress

| Track | Task | Executing agent | State |
|-------|------|-----------------|-------|
| AI | DOC-AI-001, branch `docs/ai-001-closure`: AI-001 closure in the status documents, the post-AI-001 agreements in [docs/ai/TASKS.md](../ai/TASKS.md#اتفاقات-ما-بعد-ai-001-أحمد-2026-12-2930), and the review and technology methodology rules in [AGENTS.md](../../AGENTS.md) (documentation only) | Claude Code | **Implemented**; Codex review pending |

**AI-001 (AI Production Insights) is Merged:** AI-001a in #58, AI-001b in #59, AI-001c in #62 (`2aec9c7`).
- The system evaluation with the `fake` adapter passed every threshold of the approved `fake` column ([AI_001C_EVALUATION_2026-12-29](../verification/AI_001C_EVALUATION_2026-12-29.md)).
- The model evaluation was not run.
- AI-001 جُرّبت يدويًا في بيئة أحمد المحلية بالمحوّل fake (2026-12-31): الإعدادات والتوليد والسجل تعمل. This is a manual check, not an automated E2E test.
- The provider is `fake` only. AI-001 is not deployed, and `IORP_AI_ENABLED` defaults to false.

## Next (awaiting decision)

1. **The AI data and provider policy (PDPL)**, decided through a Technology & Architecture Brief before any implementation. The brief keeps two decisions apart: where the model is hosted, and how IORP integrates with it (SDK or HTTP). It includes the allowlist of what may be sent (AI_READINESS §3). Ahmed decides. This blocks any AI call to an external provider. See [docs/ai/AI_READINESS.md](../ai/AI_READINESS.md).
2. **Then AI-PREP-05…07:** technology and cost comparison, an isolated trial, and the decision to continue. The criterion for continuing is the value added over the deterministic baseline. Tasks: [docs/ai/TASKS.md](../ai/TASKS.md); phases: [docs/ai/ROADMAP.md](../ai/ROADMAP.md).
3. **Then QA-001, the quality task** (planned, not started): Playwright in CI, the vitest timeout and the page-frame fallback, with their own acceptance criteria. The vitest timeout is diagnosed before it is changed. See [docs/ai/TASKS.md](../ai/TASKS.md).

Separate from the AI track:
- **Open security items:**
  - R-SEC-13c: the python-jose exception, reviewed by 2027-01-18.
  - R-SEC-13d: the Pillow exception, next review 2027-01-12.
  - R-SEC-11: platform permission granularity.
  - A separate CI change that removes the obsolete starlette ignores and the picomatch rule (follow-up of SEC-DEP-001).
- **Security and operations track:** R-SEC-AUD, re-verifying the remaining AUD-xx findings of the 2026-10-08 assessment.

## Deferred

| Item | Where it goes |
|------|---------------|
| Playwright runs outside CI. The current Playwright tests use a mocked API, so there is no real end-to-end test from the UI to the server | QA-001 |
| The vitest timeout in `procurement.test.tsx` | QA-001, diagnosed before any change |
| The fallback title «التجاري» in the page frame | QA-001 |
| Storing the response code in `AiUsageEvent`. The usage page derives the code from the status, and B-02 shows "—" | The real-provider integration task (agreement 2 in [docs/ai/TASKS.md](../ai/TASKS.md)) |
| The model evaluation | AI-PREP-05…07, after the data and provider policy |

## History

### After v0.1 (2026-10 → 2026-12)

Every row is **Merged** into `main`. Deployment is tracked under Current state.

| Period | Delivered | Evidence |
|--------|-----------|----------|
| 2026-10-14 → 10-15 | Foundation hardening Batches 1–4: committed baseline, platform sessions and atomic audit, platform MFA and step-up, security headers, CI | `e697270`, `38bbec7`, `176af21`, `23095a4`, `c60a451` |
| 2026-10-16 → 11-07 | GHCR publishing, encrypted offsite backups, daily restore verification, dependency patches | #1–#5 |
| 2026-11-09 → 11-15 | UI dialogs and mobile layout, HR drivers, forms, customers, users UX and offboarding, production backups | #6–#17 |
| 2026-11-18 → 11-26 | Specification ranges, i18n shared enums, decimals, directory integrity, pickers, reschedule, pagination | #18–#32 |
| 2026-11-27 → 12-03 | Unified record history, demand rework, bilingual user names, samples restructure | #33–#39 |
| 2026-12-30 | Dashboard polish: production loss-reason translation fix; AR/EN quality and shipping indicator groups; top six shipping customers by dispatched gate weight in the selected period. No schema changes. Codex executed. No review is posted on the PR | #63 (`c79a72a`) |
| 2026-12-30 | AI-001c: the generation, settings and usage routes; AR/EN rendering from local templates; three AR/EN screens (production summary, AI settings, AI usage); `ai:*` permissions for existing organizations (migration `f6a1b2r0`); the system evaluation E01–E12 × AR/EN and R01–R09 on `fake`. Codex round 1: Request changes (B-01 blocking; N-01 and N-02 notes), all addressed in `73e95ca`, then Approve on `73e95ca` (CI 9/9). Closes AI-001 | #62 (`2aec9c7`) |
| 2026-12-29 | SEC-DEP-003: the Pillow exception GHSA-rr9w-vmjp-9cg9 (R-SEC-13d) was reviewed again. No patched release exists, so the exception stays, and the next review is 2027-01-12. Codex executed, Claude Code reviewed (Approve, CI 9/9) | #61 (`66ee77d`) |
| 2026-12-23 | SEC-DEP-002: pypdf 6.21.4 → 7.2.0 (GHSA-vxwm-8m4v-3m2w); temporary Pillow exception GHSA-rr9w-vmjp-9cg9, review 2026-12-30 (R-SEC-13d). Codex executed, Claude Code reviewed (Approve, CI 9/9) | #60 (`690488f`) |
| 2026-12-22 | AI-001b: AI per organization, `ai:*` permissions, usage ledger, reserve/settle under one organization lock, per-user rate limit, migration with downgrade test, five-scenario canary; Codex round 1 B-01/B-02 fixed, N-01/N-02 deferred to AI-001c, N-03 to the first real adapter | #59 (`f9376ea`) |
| 2026-12-20 | AI-001a: the production insights contract, the `app/ai` boundaries (b13), two-organization isolation of the contract, the `fake` provider and the deterministic claim check; Codex review B-01…B-04 and N-12 closed | #58 (`ebc6ce5`) |
| 2026-12-19 | SEC-DEP-001: Starlette 0.52.1 → 1.11.1, picomatch exception closed (advisory withdrawn), python-jose exception renewed to 2027-01-18. Codex executed, Claude Code reviewed (Approve, full CI 9/9), Ahmed approved | #55 (`7d3a85b`) |
| 2026-12-19 | ARCH-AI-003 review fixes: constrained claims, hard cost cap under one lock, ledger states, per-scenario log canary, rate-limit key by user (documentation only). Codex notes N-06…N-09 closed in AI-001a | #57 (`f486399`) |
| 2026-12-19 | ARCH-AI-003 first round: AI-001 executable spec, ADR-011, evaluation plan, N-01…N-05 from PR #54 (documentation only). Codex review fixes follow in a separate PR | #56 (`af43d8b`) |
| 2026-12-18 | ARCH-AI-002: architecture baseline, risk register, AI readiness, reconstructed ADR-001…004, AGENTS.md, single sources of truth (documentation only). Approved by Ahmed after Codex approval | #54 (`0d57043`) |
| 2026-12-04 → 12-17 | Shipping restructure (destinations, batches, trips, unified UI), translation leaks, complaint closure, sales order VAT, platform dialog, production waste and total loss % by net weight | #40–#53 |

### v0.1 sprints (2026-06 → 2026-07)

| Sprint | Focus | Status | Completed |
|--------|-------|--------|-----------|
| Sprint 1 | Foundation + Commercial baseline | Done | 2026-06-08 |
| Sprint 2 | Commercial flow expansion | Done | 2026-06-10 |
| Sprint 3 | Production baseline | Done | 2026-07-02 |
| Sprint 4 | Quality & NCR backend baseline | Done | 2026-07-03 |
| Sprint 5 | Commercial + Production UI | Done | 2026-07-06 |
| Sprint 6 | Quality + NCR UI | Done | 2026-07-07 |
| Sprint 7 | CAPA UI Expansion | Done | 2026-07-07 |

Each sprint had a review sprint, completed on the same date. More detail in `sprint-1.md` … `sprint-5.md`.

#### Sprint 1 — Foundation + Commercial baseline

Delivered: JWT auth, organizations, users, roles, permissions. Customers, interactions, follow-ups. 3 customers, 1 interaction, 1 follow-up in seed data.

#### Sprint 2 — Commercial flow expansion

Delivered: Samples, sample evaluations, quotes, confirmed orders. Full commercial pipeline from lead to confirmed order.

#### Sprint 3 — Production baseline

Delivered: Work centers, shifts, production orders, production order items, shift reports, production outputs, downtime events, waste records. 8 backend entities.

#### Sprint 4 — Quality & NCR backend baseline

Delivered: QualityCheck (auto-generated inspection_code QI-YYYY-NNNN), QualityDefect (nested, no status), QualityRejection (disposition + disposition_status), NonConformanceReport (auto-generated report_number NCR-YYYY-NNNN), NonConformanceItem (line_no auto-assigned). 127+ tests pass. Closed-report item guard on backend. Quantity constraint (accepted + rejected = inspected) on backend.

#### Sprint 5 — Commercial + Production UI

Delivered: 12 frontend feature modules. Commercial UI (samples, evaluations, quotes, orders) and Production UI (work centers, shifts, orders, items, shift reports, outputs, downtime events, waste records). All pages thin (5–10 lines). Feature-oriented structure per ADR-002. Patterns documented in `docs/frontend/patterns.md`. Validated through REV5-001 to REV5-005.

#### Sprint 6 — Quality + NCR UI

Delivered: 5 frontend feature modules. Quality UI (quality-checks, quality-defects, quality-rejections) and NCR UI (ncr-reports, ncr-items).

| Task | Delivered |
|------|-----------|
| FE6-001 | Quality Checks — list / detail / create; TWO badge components (status + result); Start/Close Inspection lifecycle |
| FE6-002 | Quality Defects — nested section in QualityCheckDetail; 11-category select; critical=RED badge; status guard for closed checks |
| FE6-003 | Quality Rejections — list / detail / create; rejection_notes required; Mark as Executed lifecycle; TWO badge components (disposition + disposition_status) |
| FE6-004 | NCR Reports — list / detail / create; Open/Start Review/Close Report lifecycle; NCR Reports added to nav + dashboard |
| FE6-005 | NCR Items — nested section in NcrReportDetail; replaced FE6-004 placeholder; status guard for closed reports; line_no as #1/#2 badges |

Validated through REV6-001 to REV6-005. All 14 critical behaviors (B1–B14) confirmed. Quality/NCR design decisions documented in `docs/frontend/patterns.md` Section F (FE6-D1 to FE6-D15).

#### Sprint 7 — CAPA UI Expansion

Delivered: 3 frontend feature areas. CAPA UI now covers corrective actions, action follow-ups, and closure verification.

| Task | Delivered |
|------|-----------|
| FE7-001 | Corrective Actions UI Baseline |
| FE7-002 | Action Follow-up UI Baseline |
| FE7-003 | Closure and Verification UI Baseline |

Corrective Actions have list, create, and detail routes. Action Follow-ups and Closure Verification are nested inside Corrective Action detail and do not have standalone routes. Validated through REV7-001 to REV7-006.

Next recommended frontend direction: dashboard and cross-module summary work, role-based UX improvements, or the next approved roadmap item. Keep future work within v0.1 scope until explicitly expanded.
