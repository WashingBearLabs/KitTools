<!-- Template Version: 2.8.0 -->
---
feature: {{FEATURE_NAME}}
status: active
session_ready: true
depends_on: []
vision_ref:
type: feature
size:
epic:
epic_seq:
epic_final:
created: {{DATE}}
updated: {{DATE}}
---

<!--
Frontmatter fields — see `specs/SCHEMA.md` for full reference, validation rules, and examples.

Quick summary:
- feature: kebab-case name (used as feature branch suffix)
- status: active | on-hold | completed
- session_ready: true once story-quality checks pass; false blocks execution
- depends_on: [feature-names] — hard gate, empty list OK
- vision_ref: free-form reference into PRODUCT_VISION.md (optional)
- size: S | M | L | XL — controls session timeouts and model escalation (default M if omitted).
  One story can override it with a `**Size:** XL` line under its header (e.g. a long
  live-deploy story in an otherwise M spec). Size is re-read before every attempt.
- type: feature | epic-child
- epic / epic_seq / epic_final: only populated for epic-child specs
- created / updated: YYYY-MM-DD
- execution_order: [US-004, US-001, ...] — optional; overrides document order for the
  story walk when dependencies diverge from ID numbering (unlisted stories follow in
  document order). An "Execution order:" line in the body works too.
-->

# Feature Spec: {{FEATURE_TITLE}}

## Overview

{{Brief description of the feature and the problem it solves. What pain point does this address? Why are we building this now?}}

## Goals

<!--
Every goal/success criterion must be:
- Measurable — a specific metric (time, count, percentage, rate), not an adjective
- Implementation-agnostic — describes the outcome, not the tech
- Verifiable — checkable without reading the code

Good: "Recall returns relevant results in <500ms for a 10k-entry store"
Bad:  "Memory retrieval is fast"
Good: "Zero data loss across a forced restart"
Bad:  "System is robust"
-->

- {{Specific, measurable objective 1}}
- {{Specific, measurable objective 2}}
- {{Specific, measurable objective 3}}

## User Stories

<!--
SESSION-FIT GUIDELINES:
- Each story should complete in one focused session (single context window)
- 5-7 acceptance criteria per story (clear, verifiable)
- Order by dependency: schema → backend → UI
- Stories are refined during planning to ensure session-fit
- Implementation Hints give the implementing agent a head start (key files, patterns, gotchas)
- More stories with fewer criteria > fewer stories with many criteria

Story count is not a target — what matters is that each story:
- Has single responsibility (one concern)
- Is session-fit (completable in one context window)
- Has clear, verifiable acceptance criteria
- Has implementation hints (3-5 bullet points of guidance)

Never compress scope by dropping criteria to fit a story size target.
If a story needs more criteria, split the story instead.

OPERATOR-ONLY STEPS: if a story can only be done by a person (a live deploy,
a paid or irreversible action, a sign-off), start its title with [HUMAN]:
  ### US-00N: [HUMAN] Run the production smoke test
Autonomous execution never runs a [HUMAN] story. It records it as
awaiting_human, and the spec isn't archived until the operator does it and
ticks its checkboxes. Keep [HUMAN] stories small and put them last.
If the run itself has the operator's go-ahead for a gated step (a live
action the project's AGENTS.md says needs approval), say so in that story's
Implementation Hints, or the implementer will pause the run to ask.
-->

### US-001: {{Story Title}}

**Priority:** {{P1|P2|P3}} <!-- P1 = MVP-viable subset; the feature is useful with only P1 stories done -->

**Description:** As a {{user type}}, I want {{feature/capability}} so that {{benefit/outcome}}.

**Independent Test:** {{One sentence: how this story is verified on its own and what standalone value it delivers}}

**Implementation Hints:**
- {{Key file path or module to modify}}
- {{Existing pattern or function to follow/use}}
- {{Relevant gotcha or constraint}}

**Acceptance Criteria:**
- [ ] {{Specific, verifiable criterion}}
- [ ] {{Another criterion}}
- [ ] Tests written/updated for new functionality
- [ ] Full test suite passes
- [ ] `{{typecheck/lint command}}` passes
<!-- Emit the static-analysis line ONLY if the project has a real typecheck/lint
     command (e.g. `ruff check .`, `eslint src/`, `tsc --noEmit`). If it has
     none, DELETE the line — a generic unverifiable "Typecheck/lint passes"
     blocks every story on a gate nobody can satisfy. -->
<!-- For UI stories, add concrete criteria that name what the UI contract
     (kit_tools/docs/UI_STYLE_GUIDE.md) provides, e.g.:
     - [ ] Results render in `Card` (variant `outlined`); no new card markup
     - [ ] Shows `Skeleton` while loading, `EmptyState` with no results, `ErrorState` with retry on failure
     - [ ] Colours, spacing and type use contract tokens only (no raw values)
     - [ ] Filter controls are keyboard-operable and every field has a label
     Never "looks good", "is modern", or a bare "verify in browser". -->
<!-- For doc/config-only stories, remove the test criteria above -->

### US-002: {{Story Title}}

**Priority:** {{P1|P2|P3}}

**Description:** As a {{user type}}, I want {{feature/capability}} so that {{benefit/outcome}}.

**Independent Test:** {{How this story is verified on its own}}

**Implementation Hints:**
- {{Key file path or module to modify}}
- {{Existing pattern to follow}}

**Acceptance Criteria:**
- [ ] {{Criterion}}
- [ ] Tests written/updated for new functionality
- [ ] Full test suite passes
- [ ] `{{typecheck/lint command}}` passes
<!-- Omit the line above if the project has no typecheck/lint command. -->

<!-- Add more user stories as needed -->

## Edge Cases

<!--
Boundary conditions and failure scenarios the stories must handle, each with the
story that owns it. Sweep: empty/zero states, error paths, concurrent access,
boundary conditions, partial failures. An edge case nobody owns is a gap.
-->

- {{Edge case — e.g., "Recall against an empty store returns empty result, not error"}} (US-00N)
- {{Edge case — e.g., "Concurrent writes to the same key: last-write-wins"}} (US-00N)

## Out of Scope

<!--
What this feature will NOT include. Critical for managing scope and preventing creep.
-->

- {{Explicitly out of scope item 1}}
- {{Explicitly out of scope item 2}}

## Assumptions

<!--
Every default settled without hard evidence during planning. The autonomous
implementer reads these instead of re-deriving (or mis-guessing) them mid-session.
-->

- {{Assumption — e.g., "Single-user access; no concurrent-editor handling needed"}}
- {{Assumption — e.g., "Existing auth system is reused as-is"}}

## Technical Considerations

<!--
Architecture notes, constraints, dependencies.
Link to relevant CODE_ARCH.md sections.
-->

- {{Known constraint or dependency}}
- {{Integration point with existing system}}
- {{Performance requirement}}

## Design Considerations

<!--
Fill this in when the feature has user-facing UI; delete it otherwise.
It's the UI plan the UI reviewer and the implementer work from: which
existing components and tokens each screen uses, and what's new.
Name things from the project's UI contract (kit_tools/docs/UI_STYLE_GUIDE.md).
-->

- **Screens / surfaces:** {{each screen or component this feature adds or changes, and the story that owns it}}
- **Reuses:** {{existing components and variants, e.g. `Card` (outlined), `DataTable`, `EmptyState`}}
- **New shared components:** {{name, where it goes, the story that registers it in the inventory — or "None"}}
- **New tokens:** {{tokens to add to the token source — or "None"}}
- **States:** {{loading / empty / error / disabled handling, per screen}}
- **Mockup:** {{link, if any}}

## Related Documentation

<!--
KitTools extension: Link to relevant project docs.
Remove any that don't apply.
-->

- Architecture: [CODE_ARCH.md](../arch/CODE_ARCH.md)
- Known Issues: [GOTCHAS.md](../docs/GOTCHAS.md)
- Conventions: [CONVENTIONS.md](../docs/CONVENTIONS.md)

## Implementation Notes

<!--
Populated during and after implementation.
Capture learnings, gotchas discovered, patterns that worked.
This section is valuable for future reference and archival.
-->

## Refinement Notes

<!--
Populated during planning refinement. Documents research conducted and decisions made.
-->

### Research Findings
<!--
Decisions from pre-story research (codebase + optional landscape research), in the form:
**Decision:** [what was chosen]
**Rationale:** [why — grounded in something actually seen]
**Alternatives considered:** [what else, and why rejected]
**Source:** [file:line for codebase findings; URL + date for landscape findings]
-->

### Scope Adjustments
<!-- Stories that were split, combined, or modified during refinement -->

### Decisions Made
<!-- Key decisions and their rationale -->

## Clarifications

<!--
Q&A audit trail from planning clarification rounds. Append a new session per
planning/re-planning pass. The "why" behind scope choices lives here.
-->

### Session {{DATE}}
- Q: {{Question asked}} → A: {{Answer chosen}}

## Open Questions

<!--
Unresolved questions or areas needing clarification, classified by impact.
[BLOCKING] = answering it differently would change stories, architecture, or
data shape — any unresolved [BLOCKING] question sets session_ready: false in
the frontmatter and gates execution.
Remove this section when all questions are answered.
-->

- [ ] [BLOCKING] {{Question that would change what gets built}}
- [ ] {{Non-blocking question — answerable during/after implementation}}
