# Visual Design Brief — Phase −1
NyaySahayak 2.0 · Editorial Legal Intelligence

## 1. Brand idea

**The case file, made intelligent.** Every screen should feel like a well-prepared brief: ordered, cited, and calm under scrutiny. The product's visual signature is *provenance made visible* — any claim on screen can be traced to a document, page, and source in one gesture.

## 2. Two experiences, one identity

### A. Public marketing website
- Bold editorial typography (Instrument Serif display), strong visual storytelling, memorable hero.
- Interactive product visualisation (live mini case-graph / brief extract) in the hero — real product, not stock imagery.
- Refined motion: GSAP for hero/chapter choreography, Framer Motion for component transitions.
- Clear conversion paths: one primary CTA (`Request access` / `Start a case`) repeated at hero, mid-page, footer.
- Responsive, accessible, fast. No scroll-jacking; `prefers-reduced-motion` honoured everywhere.

### B. Application workspace
- Light-first reading experience; dark mode is a later, token-driven option, not phase −1 scope.
- Professional legal-tech interface: dense but calm, structured hierarchy, collapsible navigation.
- Signature surfaces: split-screen document viewer, searchable evidence tables (TanStack Table), interactive graph (React Flow), research workspace, citation reports, courtroom simulation.

Shared DNA: same type system, palette, spacing, radius, and motion tokens. Marketing is the *expressive* end of the scale; the workspace is the *restrained* end. A user crossing from site to app must feel continuity, not a product switch.

## 3. Palette (see Design System for token values)

- **Surface:** warm off-white (`#FAF8F4` family) — paper, not plastic.
- **Ink:** deep charcoal (`#1C1B1A` family) for typography and structure.
- **Primary accent:** deep blue (`#1D4ED8` family) — actions, links, active states, graph selection.
- **Secondary accent:** muted copper (`#B07D4F` family) — provenance, stamps, citations, premium/editorial moments. Used sparingly; copper means *evidence*.
- **Semantic:** green/amber/red reserved strictly for verification and status (verified / disputed / contradicted / missing). Never decorative.

Rules: no gradients, no glassmorphism, no drop-shadow decoration. Depth comes from hairline rules, tonal steps, and typographic weight.

## 4. Typography

- **Instrument Serif** — marketing hero/display headings, workspace report titles, pull-quotes, numerals in exhibits. Selected headings only; never body text, never UI labels.
- **Geist** (Sans + Mono) — all interface typography, body, tables, and data. Geist Mono for folio refs, citation IDs, timestamps, and confidence values.
- Scale: a 1.25 modular scale; marketing display up to ~72px, workspace capped at 28px. Line-height ≥ 1.5 for reading surfaces; documents render at a dedicated reading size (17–19px).

See [Design System](03-design-system.md) for the full type ramp and tokens.

## 5. Motifs (functional, never decorative)

| Motif | Meaning | Where |
|---|---|---|
| Folio reference `Doc 12 · p.34` | Provenance of any extracted item | Facts, evidence, graph, reports |
| Exhibit stamp `EX-A · VERIFIED` | Review/verification status | Evidence, Citation Lab |
| Index numbering `01–09` | The nine modules as one system | Nav, marketing chapters, docs |
| Hairline rule + eyebrow label | Editorial sectioning | Both surfaces |
| Confidence meter (dot scale) | Extraction certainty, always paired with source | Intelligence surfaces |

## 6. Motion

- **Marketing (GSAP, selective):** hero entrance, chapter reveals, graph draw-on. Duration 400–800ms, ease-out. All skippable via reduced-motion.
- **Workspace (Framer Motion):** pane transitions, drawer/sidebar collapse, list reordering. 150–250ms. No ambient animation; a busy court-facing tool must feel still.
- **Graph:** layout transitions animate position, never bounce. Selection pulses once.

## 7. Imagery & iconography

- No stock photography of gavels/scales. Product UI, document extracts, and typographic compositions only.
- Lucide icons exclusively, 1.5px stroke, 16/20px sizes. Icons support labels; they never replace legal terminology.

## 8. Voice

Precise, evidentiary, calm. Distinguish allegation / fact / inference in copy itself. Never "AI-powered magic"; always "traceable", "cited", "reviewable". Include the standing disclaimer pattern: *AI assistance — not a substitute for professional legal judgment.*

## 9. Accessibility (mandatory, both surfaces)

- WCAG 2.2 AA: contrast ≥ 4.5:1 body text (charcoal on off-white passes at ~14:1), visible focus rings (blue, 2px offset), full keyboard navigation, skip links, labelled controls, `aria-live` for async job states.
- Touch targets ≥ 44px on marketing; workspace dense controls ≥ 32px with keyboard parity.
- Tables and graph both ship with a text alternative (list view) — no information lives only in a canvas/visualisation.

## 10. Responsive behaviour

- Marketing: fluid type, single-column stack below 768px, hero artefact becomes a tappable static sequence.
- Workspace: three-pane layouts collapse to single-pane with a pane switcher below 1024px; the document viewer and evidence table never share a cramped split below that breakpoint.
