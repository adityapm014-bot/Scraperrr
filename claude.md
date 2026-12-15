# Project Map & State Tracking (`claude.md`)

This file tracks the project map and active state, serving as the companion index to the canonical Project Constitution in [`gemini.md`](./gemini.md).

---

## Current State
- **Protocol / Phase:** Phase 3 & Phase 4 Local Build Complete → Ready for User Live Network Check & Visual Review (Phase 5 Deferred)
- **Verification Status:**
  - `node --check web/app.js` & `tests/test_scraperrr.py`: **6/6 passing** (offline fixtures & live localhost HTTP integration).
  - `tools/link_check.py`: Blocked by sandbox network restriction / unsandboxed permission denial — run locally on networked host.
  - Chrome DevTools visual check: Could not connect (`DevToolsActivePort` missing).

---

## Target File Structure Map
```text
├── claude.md               # Project Map & State Tracking
├── gemini.md               # Project Constitution (Law: Schemas, Rules, Invariants, Maintenance Log)
├── task_plan.md            # Phases, goals, and checklists
├── findings.md             # Research, discoveries, constraints
├── progress.md             # Execution log, errors, tests, results
├── .env                    # Secrets (Future Supabase / Reddit keys — Phase 2/5)
├── architecture/           # Layer 1: Technical SOPs (Phase 3)
├── tools/                  # Layer 3: Deterministic Python scripts (Phase 2/3 — locked until Blueprint approval)
├── data/                   # Local Website Source-of-Truth persistence (SQLite; Supabase-ready)
├── web/                    # Interactive Dashboard UI (Phase 4)
└── .tmp/                   # Ephemeral intermediate scrape artifacts and logs
```

---

## Constitution Summary (Canonical Source: `gemini.md`)
- **Initial Sources:** Ben's Bites & The AI Rundown (online scraping; Reddit deferred/optional).
- **Persistence:** Local website datastore first (preserving saved + brought-forward articles across refreshes); Supabase migration later.
- **24h Cadence:** Show newly discovered articles from the last 24 hours; quiet no-op if nothing new arrives.
- **Architectural Invariants:** 3-Layer A.N.T. separation, Golden Rule (SOP before code), Self-Annealing repair loop.
