# Design System — Phase −1
NyaySahayak 2.0 · Tokens, components, and rules

> Stack: Tailwind CSS + shadcn/ui (customised) · Instrument Serif + Geist · Framer Motion (app) · GSAP (marketing, selective) · Lucide icons.
> Machine-readable tokens live in [`packages/design-tokens/tokens.json`](../../packages/design-tokens/tokens.json); the Tailwind preset in Phase 0 will be generated from that file so docs and code cannot drift.

## 1. Colour tokens

| Token | Value | Usage |
|---|---|---|
| `surface/base` | `#FAF8F4` | App background, page canvas |
| `surface/raised` | `#FFFFFF` | Cards, panes, document page |
| `surface/sunken` | `#F1EDE6` | Table headers, wells, code/folio chips |
| `ink/primary` | `#1C1B1A` | Headings, body |
| `ink/secondary` | `#5C574F` | Secondary text, metadata |
| `ink/disabled` | `#A39E93` | Disabled text only |
| `line/default` | `#E5E0D5` | Hairlines, borders, table rules |
| `accent/primary` | `#1D4ED8` | Actions, links, active nav, graph selection |
| `accent/primary-hover` | `#1E40AF` | Hover/pressed |
| `accent/copper` | `#B07D4F` | Provenance, stamps, citations (sparing) |
| `accent/copper-ink` | `#8A5A2B` | Copper text on light surfaces (AA) |
| `status/verified` | `#1F7A4D` | Verified citation/fact |
| `status/disputed` | `#B45309` | Disputed / needs review |
| `status/contradicted` | `#B42318` | Contradiction, failed check |
| `status/missing` | `#6B7280` | Missing information |
| `focus/ring` | `#1D4ED8` | 2px outline, 2px offset |

Semantic colours are reserved for status. Copper is the only "brand" colour allowed inside data surfaces, and only where it encodes provenance.

## 2. Typography

**Families:** `Instrument Serif` (display), `Geist` (UI/body), `Geist Mono` (folio refs, IDs, data).

| Style | Font | Size / Line-height | Use |
|---|---|---|---|
| `display/xl` | Instrument Serif | 64–72 / 1.02 | Marketing hero |
| `display/lg` | Instrument Serif | 44 / 1.05 | Marketing chapters |
| `heading/xl` | Instrument Serif | 28 / 1.15 | Report & page titles (workspace) |
| `heading/lg` | Geist 600 | 20 / 1.3 | Pane titles |
| `heading/md` | Geist 600 | 16 / 1.4 | Card/section titles |
| `body/lg` | Geist 400 | 17 / 1.6 | Document reading view |
| `body/md` | Geist 400 | 14 / 1.55 | Default UI text |
| `body/sm` | Geist 400 | 13 / 1.5 | Dense tables, metadata |
| `label` | Geist 500 | 12 / 1.4, tracking +0.04em, uppercase | Eyebrows, column heads |
| `mono` | Geist Mono 400 | 12–13 / 1.5 | `Doc 12 · p.34`, citation IDs, confidence |

Rules: serif never below 20px; uppercase labels never for sentences; tabular numerals in all data tables.

## 3. Spacing, radius, elevation

- Spacing scale (px): `4 · 8 · 12 · 16 · 24 · 32 · 48 · 64 · 96`. Workspace density uses 8/12/16; marketing breathes at 32–96.
- Radius: `6` (controls), `10` (cards/panes), `14` (marketing features), `full` (chips/dots only).
- Elevation: none by default. Raised surfaces use `line/default` borders; overlays (menus, dialogs) use one soft shadow `0 8px 30px rgb(28 27 26 / 0.08)`.
- Grid: workspace 12-col @ 1440px, gutter 24; marketing max-width 1200px, gutter 32.

## 4. Core components (shadcn/ui, customised)

Base set to build in Phase 0/1 (each with loading, error, empty, success states):

`Button` (primary blue / secondary outline / ghost / danger) · `Input`, `Textarea`, `Select`, `Combobox` · `Table` (TanStack) · `Tabs` · `Dialog`, `Sheet`, `Popover`, `Tooltip` · `Badge` (status + provenance variants) · `Progress` (job states) · `Skeleton` · `Alert` · `Card` · `Separator` · `Accordion` · `Command` (⌘K palette).

Product-specific components:

| Component | Purpose |
|---|---|
| `ProvenanceChip` | `Doc 12 · p.34` + confidence; click → opens source in viewer |
| `StatusBadge` | Allegation / Fact / Disputed / Inference / Missing — icon + text, never colour alone |
| `ConfidenceMeter` | 5-dot scale with numeric value on hover/focus |
| `ExhibitStamp` | `EX-A · VERIFIED` stamp treatment for evidence/citations |
| `FolioRef` | Mono folio reference, the atomic citation unit of the whole UI |
| `JobStatus` | Processing pipeline state with `aria-live` announcements |
| `GraphLegend` | Node/edge type legend paired with the list-view alternative |
| `DisclaimerBar` | Standing "not a substitute for legal judgment" notice in AI surfaces |

## 5. Motion tokens

| Token | Value | Use |
|---|---|---|
| `motion/fast` | 150ms ease-out | Hover, small state changes |
| `motion/base` | 250ms ease-out | Panes, drawers, tabs |
| `motion/slow` | 500ms ease-out | Marketing reveals (GSAP) |
| `motion/graph` | 400ms ease-in-out | Graph layout transitions |

Global rule: `@media (prefers-reduced-motion: reduce)` collapses all to instant/fade-only.

## 6. Iconography

Lucide only, 1.5px stroke. Sizes 16 (dense) / 20 (default) / 24 (marketing). Fixed semantic mapping — e.g. `Scale` = authorities, `FileText` = documents, `Network` = graph, `Stamp` = verification, `Gavel` reserved for Arena — documented in Phase 0 so icons never drift in meaning.

## 7. State matrix (every screen, no exceptions)

Each surface must implement: **loading** (skeleton, not spinner-only), **empty** (explains what belongs here + primary action), **error** (what failed + retry), **success**, plus **permission-denied** and **processing** (async jobs) where applicable. This matrix is an acceptance criterion for every phase from Phase 1 onward.
