# Final frontend audit — NyaySahayak 2.0

Date: 2026-12-30. Method: four parallel read-only audits (30 routes, 2 shared
components, 10 lib clients) with every frontend↔backend claim checked against
the routers in `apps/api/app/api/v1`. No browser was available in this
environment, so interaction is verified statically (handlers, endpoints,
payloads, states), not by click-through.

## Headline

- Blockers: 0. No dead controls, no mock data, no fake success states, no
  wrong endpoints/methods/payloads. All in-app links resolve.
- Issues fixed in this pass: 17. Remaining deferred: 0 blockers, the rest are
  documented nits.
- Design tokens: evidence/timeline/graph clean; auth/shell/research had
  hardcoded Tailwind colors — fixed where touched.

## Findings by area (all fixed unless noted)

### Auth, landing, dashboard, cases, org, profile

- `cases/new`: org-fetch failure showed a bare heading; pre-fetch flash of
  "Create an organization first". Fixed with null-initial state and a visible
  error branch.
- `profile`: initial-load failure rendered heading only. Fixed.
- `forgot-password`: transport errors swallowed into the anti-enumeration
  success message. Fixed: transport errors now surface; the unknown-email
  success copy is unchanged.
- `reset-password`: no busy flag, duplicate submits. Fixed.
- `cases/[id]` overview: `description` rendered from a field the overview
  serializer omitted (dead UI). Fixed server-side (`reports.py` overview now
  includes `description`). Per-action busy states added; un-archive exposed
  via the existing `PATCH status` capability; server disclaimer rendered.
- `dashboard`: one `Promise.all` failure discarded the working half. Fixed
  with `allSettled`.
- `organization`: invite submittable before a selection existed. Fixed.
- `CaseNav`: dead ternary collapsed. `shell.tsx` input background moved to a
  surface token. Landing copy updated (no phase references).

### Case workspace (documents, intelligence, ask, graph)

- `intelligence/[kind]`: "Correct" always 422'd for Legal References
  (hyphenated slug vs underscored backend key) and opened an empty form for
  Document Types. Fixed: backend normalizes the kind key; the button hides
  when there is nothing correctable; note state no longer leaks between
  actions.
- `intelligence`: Extract stayed clickable on unprocessed documents toward a
  deterministic 409. Fixed: button gates on processing status.
- `graph`: type/relationship filters applied only to the fetched 200-node
  window without saying so. Fixed: filters are sent to the backend (which
  supports them); the window note states the cap. Review now offers
  `needs_clarification` and `correct`, matching `GraphReviewIn`.
- `chat`: questions under 3 chars passed the client toward a certain 422.
  Fixed with a client-side guard. Clipboard failures now report.
- Document preview: iframe/image failures were invisible. Fixed with an
  `onError` fallback message.

### Evidence, timeline, research

- `evidence`, `timeline`: totals displayed while items beyond the first
  page (20/50) were unreachable — no pager. Fixed: real pagination driven by
  server totals; contradiction/conflict slices got show-all toggles.
- Evidence review now offers `needs_clarification` (backend-supported).
- Timeline dead code removed (no-op assignment, null render).
- `research` home: no initial loading state; grounded-answer failure swallowed
  to null (corpus hits with no answer, indistinguishable from "no answer").
  Fixed: loading state plus a visible answer-error branch.
- `cases/[id]/research`: history fetched unscoped then filtered client-side.
  Fixed: `listReports({ case_id })` via the supported query param.

### Citation Lab, arena, reports

- `citations` home: manual form submitted ten empty strings. Fixed with an
  empty-form guard.
- `citations/[id]`: load failure stuck on "Loading check…" forever. Fixed:
  error branch renders. Added a back-to-case link when the check is
  case-linked.
- Case citations, arena landing, reports threads: fetch failures rendered as
  false-empty ("No … yet"). Fixed: errors render as errors; loading states
  added.
- Arena session: findings/sources went stale after Start/Resume until a
  manual reload. Fixed: reloaded with the run refresh; report section keeps
  its manual load with an explanatory placeholder.
- Reports: opening an empty thread silently kept another thread's config.
  Fixed: config resets.

## Cross-module navigation (verified)

Fact → document page (`?page=`), claim → evidence, evidence → document,
timeline event → document, graph node → document, chat citation → document,
judgment → paragraphs, citation check → case, arena finding → citation/claim/
evidence, report → case overview. All targets exist; no invented destinations.

## Remaining nits (intentionally deferred)

- No 403/denied view: authz failures surface as error text, and `Shell`
  redirects on 401. A dedicated access-denied page is future work.
- `fileUrl` downloads/previews bypass the JSON client's 401-refresh; cookie
  auth still applies, and preview failures now show a message.
- Native `prompt`/`confirm` for chat rename/delete; pagination totals on
  small research panels; untruncated judgment relation edges (backend exposes
  no navigable id).
- Responsive/accessibility: layouts use the existing responsive shell;
  `aria-current`, roles, and focus states preserved. No device lab here, so
  mobile/tablet is implemented-but-not-visually-verified.
