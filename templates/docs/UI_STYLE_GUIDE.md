<!-- Template Version: 3.0.0 -->
<!-- Seeding:
  explorer_focus: architecture, tech-stack
  required_sections:
    - "Contract Status"
    - "Sources of Truth"
    - "Rules"
  skip_if: no-frontend
-->
# UI_STYLE_GUIDE.md — UI Contract

> **TEMPLATE_INTENT:** The project's UI contract: where the design tokens and components live, and the checkable rules every UI change follows. Agents read it before building UI, and the UI reviewers check specs and code against it. It records *how UI is built here*, not visual taste.

> Last updated: YYYY-MM-DD
> Updated by: [Human/Claude]

<!-- SEEDING NOTES (delete once seeded):
- Fill this from the code, not from preference. Point at real files.
- If the project already has a token file and a component folder, record them
  and set Contract Status to `established`.
- If it doesn't (a new project, or UI built ad hoc), leave the status at
  `foundation`, fill in what does exist, and list what's missing under
  Contract Status. Reviewers treat a `foundation` contract as advisory.
- Keep the default rules unless the project clearly does something else; edit
  a rule rather than deleting it silently, and say why.
- Mark a project rule (blocking) only if a test or lint already enforces it.
-->

## Contract Status

**Status:** `foundation` <!-- foundation | established -->

- **`foundation`:** there is no single source of truth for tokens and components yet. UI reviewers report contract problems as warnings, not blockers, and the next UI epic should start by creating the missing pieces below.
- **`established`:** the sources below exist and are the only place UI values and components come from. Violations of rules UI-01 to UI-12, and of project rules marked **(blocking)**, are blocking when the fix is to use a token, component or variant that already exists.

**Missing before this can be `established`:** [FILL: e.g. "no token file yet", "buttons are hand-styled in 6 places", or "nothing"]

---

## Sources of Truth

If a value or component isn't in one of these, it doesn't exist yet: add it to the source (and to this file) before using it.

| What | Where | Notes |
|------|-------|-------|
| Design tokens (colour, type, spacing, radius, shadow, motion, z-index) | [FILL: path, e.g. `src/styles/tokens.css`] | [FILL: format, e.g. CSS custom properties, Tailwind theme, TS object, W3C DTCG JSON] |
| Component library | [FILL: folder, e.g. `src/components/ui/`] | [FILL: e.g. built on Radix, variants via cva] |
| Component import path | [FILL: e.g. `@/components/ui`] | Import from here, never deep-import internals |
| Fonts | [FILL: where they're loaded and which tokens name them] | |
| Icons | [FILL: icon library and wrapper component] | |
| Themes / dark mode | [FILL: how themes override tokens, or "single theme"] | |

**Token tiers.** Base (primitive) tokens such as `blue-500` only feed semantic tokens. UI code uses semantic tokens named by meaning (`color-text-muted`, `surface-raised`, `status-error`), so a theme change or rebrand touches one file.

---

## Rules

Every rule is phrased so it can be checked from a spec or a diff. Reviewers cite the rule ID. In existing code, rules apply to **new and changed lines only**; legacy violations are reported as info, never blocking.

### Tokens

- **UI-01 — Semantic tokens only.** Use semantic tokens for colour, spacing, radius, typography, shadow, motion and z-index. Never write a raw value (hex, `rgb()`, `hsl()`, `oklch()`, a named CSS colour) outside the token source.
- **UI-02 — No base tokens in UI code.** Never reference a base/primitive token or a framework's default palette (`blue-500`, `bg-emerald-400`) from components or pages. Only semantic tokens may alias them.
- **UI-03 — Spacing from the scale.** Margin, padding, gap and layout offsets come from the spacing scale. Never use magic `px`/`rem` values (`0`, `1px` borders and `auto` are fine).
- **UI-04 — Type from the scale.** Font family, size, weight and line height come from type tokens. Never set a raw `font-family` or font size.
- **UI-05 — No inline styles or arbitrary values.** Never use inline `style` attributes or arbitrary utility values (`w-[37px]`, `text-[#333]`) except under an approved exception (see Exceptions). Dynamic values computed at runtime (a progress bar's width) go through a token-aware helper or a CSS variable.

### Components

- **UI-06 — Check the inventory first.** Before building a component, check the Component Inventory. If one fits, use it. Never create a second version of an existing component.
- **UI-07 — Variants, not overrides.** A visual difference is a declared variant or prop on the canonical component. Never restyle one instance with override classes.
- **UI-08 — New shared components are registered.** A new reusable component goes in the component library folder, is exported from the import path, and is added to the Component Inventory in the same change.

### States

- **UI-09 — Every state is designed.** A new or changed interactive component handles default, hover, focus-visible, active and disabled. A view that loads data handles loading, empty and error (with a way to retry) using the project's state components where they exist.

### Accessibility (WCAG 2.2 AA; web UI)

- **UI-10 — Keyboard and native semantics.** Every interactive element is reachable and operable by keyboard and uses native semantics (`<button>`, `<a href>`, `<input>`). Never make a clickable `<div>` or `<span>`.
- **UI-11 — Visible, unobscured focus.** Never remove a focus outline without a replacement that has 3:1 contrast. Sticky or fixed UI must not fully hide the focused element.
- **UI-12 — Names and labels.** Every control has an accessible name that contains its visible label; every form field has an associated `<label>`; icon-only buttons have an accessible name.
- **UI-13 — Contrast at the token level.** Text/background token pairs meet 4.5:1 (3:1 for large text); UI component boundaries and focus indicators meet 3:1. Checked when tokens are added or changed.
- **UI-14 — Target size.** Pointer targets are at least 24×24 CSS px, or spaced so a 24px circle around each doesn't overlap another.

### Layout and motion

- **UI-15 — Responsive by token.** Use breakpoint tokens for page layout and container queries for component-level responsiveness. Never hardcode media-query pixel values. Fluid type uses `clamp()` with `rem` bounds, never viewport units alone, so text still scales at 200% zoom.
- **UI-16 — Respect reduced motion.** Wrap non-essential animation in a `prefers-reduced-motion` check. (Best practice; WCAG treats this as AAA.)

### Project-specific rules

<!-- Add rules as UI-100, UI-101, ... in the same "Use X / never Y" form.
     Project rules are advisory. Mark one **(blocking)** only when a check
     already enforces it or the team has decided it must never slip. -->

[FILL: project rules, or "None"]

---

## Design Tokens

Record token **names and roles**, not values: values live in the token source, so this table can't drift from it.

| Role | Tokens | Use for |
|------|--------|---------|
| Text | [FILL: e.g. `text-primary`, `text-muted`, `text-inverse`] | |
| Surfaces | [FILL: e.g. `surface-base`, `surface-raised`, `surface-overlay`] | |
| Borders | [FILL] | |
| Brand / accent | [FILL] | |
| Status | [FILL: e.g. `status-success`, `status-warning`, `status-error`, `status-info`] | Pick by meaning, never by hue |
| Type scale | [FILL: e.g. `text-xs` … `text-3xl`, `font-sans`, `font-mono`] | |
| Spacing scale | [FILL: e.g. 4px base: `space-1` … `space-12`] | |
| Radius / shadow / motion | [FILL] | |
| Breakpoints | [FILL] | Page layout only (UI-15) |

---

## Component Inventory

Check here before building anything (UI-06). Keep it current (UI-08).

| Component | Import | Use for | Variants / key props |
|-----------|--------|---------|----------------------|
| [FILL: e.g. Button] | [FILL] | [FILL] | [FILL: e.g. `variant: primary/secondary/ghost/destructive`, `size: sm/md/lg`, `loading`] |
| [FILL: e.g. Card] | | | |
| [FILL: state components, e.g. Skeleton, EmptyState, ErrorState] | | Loading / empty / error (UI-09) | |

---

## Building a New Screen

1. **Compose from the inventory.** List the components the screen needs and find each in the Component Inventory. Anything missing becomes a new shared component (UI-08), not a one-off.
2. **Lay it out with tokens.** Spacing, type and colour from the scales (UI-01 to UI-04); breakpoints and container queries per UI-15.
3. **Design every state.** Loading, empty, error with retry, and interactive states (UI-09).
4. **Make it operable.** Keyboard path, focus, names and labels (UI-10 to UI-12).
5. **Register what's new.** Add new components and tokens to their sources and to this file in the same change.

---

## Exceptions

When a rule genuinely can't be followed (a third-party widget, a one-off canvas), mark the line:

```
// ui-allow: UI-05 — <reason>
```

Reviewers accept a marked line with a reason and flag new exceptions as warnings so they stay visible. Record standing exceptions here:

| Location | Rule | Reason |
|----------|------|--------|
| [FILL: or "None"] | | |

---

## Enforcement (recommended)

Agents and reviewers read this file, but a check that runs on every change catches drift no reviewer will. These are optional suggestions; KitTools doesn't install anything.

- **Lint for raw values:** e.g. `stylelint-declaration-strict-value` or a design-token lint plugin for CSS; a Tailwind arbitrary-value rule (`no-arbitrary-value`) for utility classes.
- **A ratchet test:** a test that scans UI source for raw values and counts violations per file against a committed baseline, where **new files must be clean and counts may only go down**. It lets an existing project adopt the rules without fixing everything at once.
- **Point failures at this file:** make each check's failure message name the rule ID, so a failing check leads straight to the rule and its reasoning.
- **Contrast check on token pairs** (UI-13) whenever tokens change.

**Recorded checks:** [FILL: commands or test files that enforce these rules, or "None yet"]

---

## Off-Limits for Agents

- Never weaken, skip or re-baseline a UI check to make it pass. A failing check means the change is wrong or the contract needs a human decision.
- Never add a token or a shared component without updating its source and this file in the same change.
- Never change an existing token's value unless the story asks for it: every screen using it changes too.

---

## Visual Check (optional)

If Playwright (or a similar browser tool) is available, a person can ask for the changed screens to be opened and checked against this contract: computed fonts, colours and spacing match tokens, states render, and focus is visible. KitTools only reminds you that the option exists. Running the app and the browser is up to the session doing the check.
