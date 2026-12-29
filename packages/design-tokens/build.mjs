import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
const here = dirname(fileURLToPath(import.meta.url));
const tokens = JSON.parse(readFileSync(join(here, "tokens.json"), "utf8"));
const c = tokens.color, r = tokens.radius, m = tokens.motion;
const css = `/* Generated from tokens.json - do not edit */
:root{
--surface-base:${c.surface.base.value};--surface-raised:${c.surface.raised.value};--surface-sunken:${c.surface.sunken.value};
--ink-primary:${c.ink.primary.value};--ink-secondary:${c.ink.secondary.value};--ink-disabled:${c.ink.disabled.value};
--line-default:${c.line.default.value};--accent-primary:${c.accent.primary.value};--accent-primary-hover:${c.accent.primaryHover.value};
--accent-copper:${c.accent.copper.value};--accent-copper-ink:${c.accent.copperInk.value};
--status-verified:${c.status.verified.value};--status-disputed:${c.status.disputed.value};--status-contradicted:${c.status.contradicted.value};--status-missing:${c.status.missing.value};
--focus-ring:${c.focus.ring.value};--radius-control:${r.control.value};--radius-card:${r.card.value};--radius-feature:${r.feature.value};
--font-serif:${tokens.font.family.serif.value};--font-sans:${tokens.font.family.sans.value};--font-mono:${tokens.font.family.mono.value};
}
`;
mkdirSync(join(here, "dist"), { recursive: true });
writeFileSync(join(here, "dist/tokens.css"), css);
writeFileSync(join(here, "dist/tokens.json"), JSON.stringify(tokens, null, 2));
console.log("tokens built");
