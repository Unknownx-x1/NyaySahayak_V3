# UX Architecture — Phase −1
NyaySahayak 2.0 · Information architecture, navigation, and key flows

## 1. Product model

Everything is **case-centric**. A Case is the container; documents, intelligence, research, and simulations exist only inside a case (research sources may be shared, but their *use* is always case-scoped). Users think in matters, not in features — so navigation is organised by case workflow, not by technology.

**Personas:** Litigation counsel (primary), junior associate/researcher, chamber admin (organisation & permissions), and a read-only reviewer/client viewer.

## 2. Sitemap

```
Public site
├── /                      Hero, product story (9 modules as chapters), trust, CTA
├── /product               Module deep-dives
├── /pricing               (placeholder until Phase 10)
└── /login · /signup

Workspace (authenticated, org-scoped)
├── /cases                 Case list, search, create
└── /cases/[caseId]
    ├── overview           Case summary, parties, readiness, recent activity
    ├── documents          Upload, processing status, split-screen viewer
    ├── intelligence       Entities, facts, events, claims (review queues)
    ├── graph              Master Case Graph (canvas + list view)
    ├── evidence           Evidence table, claim mapping
    ├── timeline           Chronology of events with provenance
    ├── research           Indian Legal Research Engine workspace
    ├── citations          Six-Layer Citation Lab + reports
    ├── arena              Multi-Agent Courtroom Arena (simulations)
    └── reports            Case Preparation Reports (generate, export)
├── /settings              Profile, organisation, members, permissions
└── /audit                 Audit log (admin)
```

## 3. Workspace shell

```
┌──────────────────────────────────────────────────────────────┐
│ Top bar: ⎇ org switcher · case title · ⌘K search · user    │
├──────┬───────────────────────────────────────────────────────┤
│ Side │  Content pane(s)                                      │
│ nav  │  Documents: [list | viewer | extractions] (3-pane)    │
│      │  Graph:     [canvas | inspector]                      │
│      │  Default:   single scrolling pane                     │
├──────┴───────────────────────────────────────────────────────┤
│ Status strip: running jobs · disclaimers · save state        │
└──────────────────────────────────────────────────────────────┘
```

- Sidebar: collapsible to icon rail (persists per user). Items carry index numbers (`01 Overview … 10 Reports`) per the dossier motif. Active item: blue text + copper folio tick.
- Top bar: organisation switcher (tenant isolation made visible), global ⌘K command palette (search cases, documents, entities, authorities), user menu.
- Status strip: background job progress (OCR, extraction, graph builds) with cancel/retry; never modal.
- Breakpoints: ≥1280 full shell · 1024–1279 rail nav · <1024 single pane + bottom pane-switcher.

## 4. Key flows (happy path + failure path each)

1. **Onboard & first case** — signup → create organisation → create case (title, jurisdiction, court, parties) → land on Overview empty state guiding to upload. *Failure:* duplicate case number warning, permission-denied state.
2. **Ingest → intelligence** — upload documents → processing queue (OCR/classify) → review extracted entities/facts in Intelligence (accept/edit/reject; allegation vs fact labelling mandatory) → graph updates. *Failure:* per-page OCR failure surfaced with retry, never silent.
3. **Ask the case (RAG)** — question in Documents/Intelligence → answer with `FolioRef` citations → click citation → viewer opens at exact page. *Rule:* an answer without a source is labelled **Inference** by the UI itself.
4. **Map evidence** — link evidence items to claims → gaps (claims with no evidence) flagged `Missing` → timeline auto-builds from events. *Failure:* conflicting dates raise a contradiction banner, not a silent merge.
5. **Research → verify** — Research finds authorities → save to case → Citation Lab runs six-layer checks → report with per-layer verdicts and source links. *Rule:* unverifiable citations display as **Unverified**, never hidden.
6. **Prepare & rehearse** — generate Case Preparation Report from graph/evidence/research → run Arena simulation (clearly labelled *Simulation — not a judicial outcome*) → export report pack with full provenance appendix.

## 5. Trust & provenance UX rules (non-negotiable)

1. Every extracted fact, graph edge, and AI conclusion shows its `ProvenanceChip`; no chip = labelled **Inference**.
2. Allegation / documentary fact / disputed / inference / missing are distinct `StatusBadge`s everywhere — list, graph, timeline, report.
3. Citations resolve to original sources; judgment treatment (binding/persuasive, overruled, amended) shown before the quote.
4. Arena and AI assessments always carry the `DisclaimerBar`.
5. Review is a first-class verb: nothing extracted is "final" until a human accepts it; review status is visible in every table.

## 6. Navigation & wayfinding rules

- Breadcrumb: `Organisation / Case / Module` — case context never lost.
- Deep-linking: every document page, graph node, evidence item, and citation has a stable URL (needed for reports and audit).
- Empty states teach the workflow ("Upload the plaint to begin extraction"), they never say "No data".

## 7. Phase mapping

| UX surface | Built in |
|---|---|
| Shell, auth, case list/overview | Phase 1 |
| Documents 3-pane + viewer | Phase 2–3 |
| Intelligence review queues | Phase 3 |
| RAG ask-the-case | Phase 4 |
| Graph canvas + list | Phase 5 |
| Evidence table + timeline | Phase 6 |
| Research workspace | Phase 7 |
| Citation Lab reports | Phase 8 |
| Arena | Phase 9 |
| Reports + marketing site polish | Phase 10 (`/`, `/product` scaffold earlier, Phase 0) |
