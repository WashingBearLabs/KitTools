# Execute Epic — Reference

Detailed formats, schemas, and examples for the execute-epic workflow. Read this for edge cases and detailed field descriptions.

---

## Execution Config Schema

### Standalone Feature Spec (legacy/fallback path)

Used when no `epic-*.md` is found and a feature spec is selected directly. This is a backwards-compatibility path — epic config is now standard.

```json
{
  "spec_path": "kit_tools/specs/feature-auth.md",
  "project_dir": "/absolute/path/to/project",
  "branch_name": "feature/auth",
  "feature_name": "auth",
  "mode": "autonomous",
  "max_retries": null,
  "tmux_session": "kit-exec-auth",
  "completion_strategy": "pr",
  "implementer_template": "... raw story-implementer.md content ...",
  "verifier_template": "... raw story-verifier.md content ...",
  "project_context": {
    "synopsis": "kit_tools/SYNOPSIS.md",
    "code_arch": "kit_tools/arch/CODE_ARCH.md",
    "conventions": "kit_tools/docs/CONVENTIONS.md",
    "gotchas": "kit_tools/docs/GOTCHAS.md",
    "spec_overview": "... feature spec overview section ..."
  }
}
```

### Epic (multiple feature specs in sequence)

This is the standard path. Derived from the selected `epic-*.md` wrapper.

```json
{
  "project_dir": "/absolute/path/to/project",
  "branch_name": "epic/arxiv",
  "mode": "autonomous",
  "max_retries": null,
  "tmux_session": "kit-exec-arxiv",
  "completion_strategy": "pr",
  "implementer_template": "... raw story-implementer.md content ...",
  "verifier_template": "... raw story-verifier.md content ...",
  "project_context": {
    "synopsis": "kit_tools/SYNOPSIS.md",
    "code_arch": "kit_tools/arch/CODE_ARCH.md",
    "conventions": "kit_tools/docs/CONVENTIONS.md",
    "gotchas": "kit_tools/docs/GOTCHAS.md",
    "spec_overview": "... feature spec overview section ..."
  },
  "epic_name": "arxiv",
  "epic_pause_between_specs": false,
  "epic_specs": [
    {
      "spec_path": "/abs/path/kit_tools/specs/feature-arxiv-source.md",
      "feature_name": "arxiv-source",
      "epic_seq": 1,
      "epic_final": false
    },
    {
      "spec_path": "/abs/path/kit_tools/specs/feature-arxiv-api.md",
      "feature_name": "arxiv-api",
      "epic_seq": 2,
      "epic_final": false
    },
    {
      "spec_path": "/abs/path/kit_tools/specs/feature-arxiv-ui.md",
      "feature_name": "arxiv-ui",
      "epic_seq": 3,
      "epic_final": true
    }
  ]
}
```

When `epic_specs` is present, the orchestrator runs in epic mode. When absent, it runs in single-feature-spec mode. Exclude already-completed/archived feature specs from `epic_specs`.

`epic_pause_between_specs` must match the execution mode: `true` for supervised (user reviews between specs), `false` for autonomous and guarded (continuous execution). The example above shows `false` because autonomous is the most common mode for epic execution.

`completion_strategy` controls post-execution behavior: `"pr"` (push + create GitHub PR, recommended), `"merge"` (auto-merge to main, blocked if validation finds critical issues), or `"none"` (leave branch as-is). Default: `"pr"`.

**Session timeouts (optional).** Implementation and verification timeouts come from the spec's `size` (a story's own `**Size:**` line wins), and are re-read before every attempt, so raising a size takes effect on the next attempt without a restart:

| Size | Implement | Verify | Validation (spec / epic-wide) |
|---|---|---|---|
| S | 600s | 300s | 900s |
| M (default) | 900s | 600s | 1200s |
| L | 1500s | 900s | 1800s |
| XL | 1800s | 1200s | 2400s |

Epic-wide validation uses the largest spec's size. Two config keys override these for every story and spec, in whole seconds: `verify_timeout` and `validation_timeout`. Set them when the project's full test suite alone takes longer than the table allows (a 20-minute suite needs a `validation_timeout` well above 1200). A validation session that times out twice pauses the run with a message that says it timed out, rather than that validation failed.

---

## Config Creation Pattern

**Always use Python to create `.execution-config.json`.** Never use shell heredocs or `$(cat ...)` to embed template content — single-quoted heredocs suppress command substitution entirely, and double-quoted heredocs break on backslashes, backticks, and `$` signs in the template files.

The correct approach reads agent templates via Python file I/O:

> **Registration happens in Step 4, not here.** For autonomous/guarded mode,
> `registry.py provision-worktree` already created the worktree and registered
> the execution (with `env_link` recorded). This script only writes the config
> file into that worktree. Pass `project_dir` = the `worktree` path returned by
> provisioning, and `main_repo` = the main checkout. (Supervised mode: pass the
> main checkout for both; there's no worktree and nothing to register.)

```python
import json, os, sys

plugin_root = sys.argv[1]   # passed as first argument from the skill
project_dir = sys.argv[2]   # WORKTREE path (from provision-worktree) for autonomous/guarded; main checkout for supervised
main_repo   = sys.argv[3]   # main checkout (== project_dir in supervised mode)

with open(f"{plugin_root}/agents/story-implementer.md") as f:
    impl_template = f.read()
with open(f"{plugin_root}/agents/story-verifier.md") as f:
    verif_template = f.read()

config = {
    # --- fill remaining fields from skill context ---
    "project_dir": project_dir,     # the orchestrator runs here (the worktree)
    "main_repo": main_repo,         # where the .kit/ registry lives (Phase 1+)
    "branch_name": "epic/<name>",   # the branch provision-worktree created
    "mode": "autonomous",           # or "guarded"
    "max_retries": None,
    "tmux_session": "kit-exec-<name>",
    "completion_strategy": "pr",
    "implementer_template": impl_template,
    "verifier_template": verif_template,
    "project_context": {
        "synopsis": "kit_tools/SYNOPSIS.md",
        "code_arch": "kit_tools/arch/CODE_ARCH.md",
        "conventions": "kit_tools/docs/CONVENTIONS.md",
        "gotchas": "kit_tools/docs/GOTCHAS.md",
        "spec_overview": "... inline overview text ..."
    },
    # Optional: per-run model selection. Omit to use orchestrator defaults
    # (implementer=sonnet, verifier=opus, validator=opus). Values are model
    # aliases ("sonnet", "opus") or full IDs ("claude-sonnet-4-6") —
    # anything the local `claude` CLI's --model flag accepts. Partial
    # overrides are supported; missing keys keep their defaults. "escalation"
    # accepts either a flat model name (legacy) or a policy dict
    # {"to": "opus", "on_attempt": 2, "sizes": ["L", "XL"]}.
    # "model_config": {
    #     "implementer": "sonnet",
    #     "verifier": "opus",
    #     "validator": "opus",    # session running /kit-tools:validate-implementation
    # },
    # Required (Step 1's pre-flight check, above): records whether the spec's
    # session_ready gate was satisfied, and whether the user proceeded anyway.
    "session_ready_gate": {"spec_ready": True, "proceeded_despite_false": False},
    # Optional: set only by an external research harness (e.g. the companion
    # benchmarking app) driving a controlled ablation — never by this skill's
    # own interactive flow. Free-form; null/absent for a normal run.
    # "experiment_id": "ablation-2026-07",
    # "arm": "treatment:escalation-threshold",
    # Epic fields (omit for a standalone spec, which sets "spec_path" and
    # "feature_name" instead). Each epic_specs entry is an object; see the Epic
    # schema above. A plain path string is also accepted and normalised.
    "epic_name": "<name>",
    "epic_pause_between_specs": False,  # True only for supervised mode
    "epic_specs": [
        {"spec_path": f"{project_dir}/kit_tools/specs/feature-<a>.md",
         "feature_name": "<a>", "epic_seq": 1, "epic_final": False},
        {"spec_path": f"{project_dir}/kit_tools/specs/feature-<b>.md",
         "feature_name": "<b>", "epic_seq": 2, "epic_final": True},
    ],
}

# Config lives inside the worktree (project_dir), so the orchestrator finds it
# regardless of the user's cwd in the main checkout.
output_path = f"{project_dir}/kit_tools/specs/.execution-config.json"
os.makedirs(os.path.dirname(output_path), exist_ok=True)
with open(output_path, "w") as f:
    json.dump(config, f, indent=2)

print(f"Config written to {output_path}")
```

**How to invoke from the skill:**

Write the script to a temp file, then execute it — avoid inline `-c` strings for multi-line scripts:

Substitute **literal absolute paths** for the two arguments — the worktree path is the `worktree` field from the `provision-worktree` JSON (Step 4), and the main checkout is `registry.py resolve-main`. Don't rely on shell variables set in an earlier command; they don't persist between separate command invocations.

```bash
cat > /tmp/kit_write_config.py << 'PYEOF'
<script content — safe because PYEOF wraps Python source, not file contents>
PYEOF
# Autonomous/guarded: <worktree> = provision-worktree's `worktree`, <main> = resolve-main.
python3 /tmp/kit_write_config.py "$CLAUDE_PLUGIN_ROOT" "<worktree>" "<main>"
# Supervised: no worktree — pass the main checkout for both.
#   python3 /tmp/kit_write_config.py "$CLAUDE_PLUGIN_ROOT" "<main>" "<main>"
rm /tmp/kit_write_config.py
```

The critical constraint is that `implementer_template` and `verifier_template` are populated by Python `open()` calls inside the script, not by shell substitution before the script runs.

**The orchestrator checks the config at launch.** It requires `project_dir`, a `mode` of `autonomous`/`guarded`/`supervised`, and either `epic_specs` + `epic_name` or `spec_path`. Every problem is reported at once and the run doesn't start. If `branch_name` is missing, the branch the worktree is on is used, unless that's the default branch or a detached HEAD.

---

## Execution State Schema

**Important:** For autonomous/guarded mode, the skill must NOT pre-create `.execution-state.json`. The orchestrator creates it with the correct schema on first run. Pre-creating state with the wrong schema causes crashes. Only create state for supervised mode (single-spec only).

### Single Feature Spec State

Created by the orchestrator's `load_or_create_state()`:

```json
{
  "spec": "feature-auth.md",
  "branch": "feature/auth",
  "mode": "autonomous",
  "max_retries": null,
  "started_at": "2026-02-06T10:30:00Z",
  "updated_at": "2026-02-06T10:30:00Z",
  "status": "running",
  "stories": {},
  "sessions": {
    "total": 0,
    "implementation": 0,
    "verification": 0,
    "validation": 0
  }
}
```

### Epic State

Created by the orchestrator's `load_or_create_epic_state()`:

```json
{
  "epic": "arxiv",
  "branch": "epic/arxiv",
  "mode": "autonomous",
  "max_retries": null,
  "started_at": "2026-02-06T10:30:00Z",
  "updated_at": "2026-02-06T10:30:00Z",
  "status": "running",
  "current_spec": null,
  "specs": {},
  "sessions": {
    "total": 0,
    "implementation": 0,
    "verification": 0,
    "validation": 0
  }
}
```

Key differences from single-spec: `epic` instead of `spec`, `specs` dict instead of `stories`, `current_spec` tracking field. The orchestrator populates `specs[basename]` entries as each feature spec starts.

Note: The orchestrator also tracks `token_estimates` at the top level (rough char/4 approximation), added via `setdefault` during execution. This field is not pre-created.

### Run and story statuses

Run `status`: `running`, `paused`, `completed`, `failed`, `crashed`, `blocked` (a dependency isn't archived), or `incomplete` (the run ended with stories that need the operator; see below). Any leftover status is reset to `running` when the orchestrator is relaunched.

Story `status`:

| Status | Meaning | Run again? |
|---|---|---|
| `completed` | Verified and merged | No |
| `retrying` / `failed` | Attempt failed | Yes, until retries run out |
| `skipped` | Supervisor `skip_story` | No. Counts as outstanding |
| `split` | Supervisor `split_story`; replaced by new stories | No |
| `awaiting_human` | A `[HUMAN]` story, never run autonomously | No. Counts as outstanding |
| `blocked` | The implementer reported it needs the operator; the run is paused | Yes, after the operator resumes |

State from orchestrators before 2.11.1 recorded skips and splits as `failed` with `failure_type` `SUPERVISOR_SKIP` / `SUPERVISOR_SPLIT`; those are read as `skipped` / `split`.

### `[HUMAN]` stories

A story whose title starts with `[HUMAN]` (`### US-007: [HUMAN] Run the live deploy`) is a step only the operator can do: a live deploy, a paid action, a sign-off. The orchestrator never hands it to the implementer. It records the story as `awaiting_human` and moves on.

### Stories blocked on the operator

An implementer that hits a step only the operator can clear (the project requires explicit approval for a live action and the hints don't give it, missing credentials, a paid or irreversible action) does what it can, commits it, and reports `status: "blocked"` with a `blocked_reason` and `operator_action`. The orchestrator then, in every mode:

- keeps the attempt's work on `<branch>-<story>-blocked`, which the next attempt starts from;
- doesn't charge the attempt to the retry limit (attempt numbers still go up, so the log never repeats one);
- writes a pause file saying what's needed, sends a critical notification (desktop too), and writes `.supervisor_stop` with `needs-review`, because the supervisor can't approve anything.

To continue, put the go-ahead or missing piece in the story's **Implementation Hints** (each attempt re-reads the story), then remove the pause file. Or queue a skip/split and leave the pause file in place. To avoid the pause, say in the hints up front when a run has the operator's approval, or make the step a `[HUMAN]` story.

Attempt numbers also stay cumulative across guarded retry-exhaustion pauses: a new round after a pause continues from the last number instead of starting again at 2.

### Specs with outstanding stories

A spec that ends with `skipped` or `awaiting_human` stories (checkboxes still unticked) is **not** validated, tagged or archived. Its work is committed, its state entry gets `status: "incomplete"` and an `outstanding` list, and the epic carries on with the next spec. A later spec that `depends_on` it stops at the dependency gate.

When the loop finishes with any incomplete spec, the run ends as `incomplete`: no epic-wide validation, PR or merge, and a warning notification lists the stories. To finish, do those stories, tick their acceptance-criteria checkboxes in the worktree's copy of the spec, commit on the epic branch there, and relaunch `/kit-tools:execute-epic` (its Step 0 reuses the existing worktree and config). The relaunch passes over the ticked stories, then validates, archives and completes as normal. To have the orchestrator retry a skipped story instead, delete that story's entry from `.execution-state.json` before relaunching.

---

## Placeholder Token Reference

These tokens are used in the agent templates and interpolated by this skill (supervised) or the orchestrator (autonomous/guarded):

| Token | Source |
|-------|--------|
| `{{STORY_ID}}` | Story ID (e.g., "US-003") |
| `{{STORY_TITLE}}` | Story title from feature spec |
| `{{STORY_DESCRIPTION}}` | Full story description |
| `{{IMPLEMENTATION_HINTS}}` | Per-story hints from planning (or fallback message) |
| `{{ACCEPTANCE_CRITERIA}}` | Checkbox list from feature spec |
| `{{FEATURE}}` | Feature name from feature spec frontmatter |
| `{{SPEC_OVERVIEW}}` | Overview + goals + tech considerations + out of scope |
| `{{SYNOPSIS_PATH}}` | Path to SYNOPSIS.md |
| `{{CODE_ARCH_PATH}}` | Path to CODE_ARCH.md |
| `{{CONVENTIONS_PATH}}` | Path to CONVENTIONS.md |
| `{{GOTCHAS_PATH}}` | Path to GOTCHAS.md |
| `{{UI_CONTRACT_PATH}}` | `kit_tools/docs/UI_STYLE_GUIDE.md` if it exists, else `None — this project has no UI contract; follow the existing UI's components and styling.` (autonomous runs resolve this automatically; `project_context.ui_contract` overrides the path) |
| `{{PRIOR_LEARNINGS}}` | Learnings from completed stories (pruned) |
| `{{RETRY_CONTEXT}}` | Empty on first attempt; failure details on retry |
| `{{PREVIOUS_ATTEMPT_DIFF}}` | Git diff from last failed attempt (for retries) |
| `{{DIFF_STAT}}` | `git diff --stat` output showing scale of changes (verifier only) |
| `{{DIFF_CONTENT}}` | Inline diff content, truncated at 20KB (verifier only) |
| `{{FILES_CHANGED}}` | Files changed from git diff (verifier only) |
| `{{SPEC_PATH}}` | Path to the feature spec file for cross-reference (verifier only) |
| `{{TEST_COMMAND}}` | Auto-detected test command or skip instruction (verifier only) |
| `{{RESULT_FILE_PATH}}` | Path where agent should write its JSON result |

---

## Epic Flow Details

### Epic selection

Check `kit_tools/specs/` for `epic-*.md` files. Each epic wrapper contains a Decomposition table listing the ordered feature specs. Read the wrapper to get:

1. Epic name and description
2. Ordered list of feature specs with `epic_seq`
3. Which specs are already completed (check `kit_tools/specs/archive/` for archived copies)

Present the list with completion status so the user can choose an epic to execute.

### Epic user options

- **A. Execute all remaining specs** — Runs all unarchived specs in sequence. Pause behavior is determined by the execution mode: supervised pauses between specs (`epic_pause_between_specs: true`), autonomous and guarded run continuously (`epic_pause_between_specs: false`).
- **B. Execute just one specific spec** — Standalone on the `epic/[name]` branch.

### Epic orchestrator behavior

The orchestrator chains feature spec execution:
1. Execute all stories in feature spec N (if any end `skipped` or `awaiting_human`, stop here for this spec and mark it `incomplete`; see "Specs with outstanding stories")
2. Validate feature spec N
3. Tag checkpoint: `[epic-name]/[feature-name]-complete`
4. Archive feature spec N (update frontmatter, move to archive/)
5. Commit: `chore([epic-name]): complete [feature-name]`
6. (Optional: pause between feature specs)
7. Move to feature spec N+1

---

## Pre-flight Check Details

### 1. Session readiness
Read the feature spec frontmatter. Check for `session_ready: true`.
- If `session_ready: false`: Warn and ask to continue anyway.
- If field missing: Proceed with a note.

Remember the outcome — write it into `.execution-config.json` as `session_ready_gate` in
Step 4 (see Config Creation Pattern below): `{"spec_ready": true|false|null, "proceeded_despite_false": true|false}`.
This doesn't change the check above (still a soft warn-and-ask, never a hard block) — it just
makes the outcome observable in the trace, so a later ablation can tell "gate satisfied" runs
from "human overrode a not-ready spec" runs instead of only seeing the execution outcome.

### 2. Dependency check
Read `depends_on` from feature spec frontmatter. For each dependency:
- Check if a completed feature spec exists in `kit_tools/specs/archive/` (check both `feature-[dep].md` and `prd-[dep].md` for backwards compatibility)
- If dependencies not met: Warn with specific missing deps, ask to continue.

### 3. Clean working tree
Run `git status --porcelain` via Bash.
- If output is non-empty: Stop and ask user to commit or stash changes first.

### 4. Uncompleted stories exist
Parse feature spec for stories with unchecked criteria.
- If all stories complete: Report that nothing to execute, suggest `/kit-tools:complete-implementation`.

### 5. No concurrent execution
Check `.execution-state.json` for `status: running`.
- If running: Report existing execution and abort.

### 6. Branch base point (new branch only)
If the feature/epic branch does NOT already exist:
- Verify current branch is `main` by running `git branch --show-current`
- If not on main: switch to main first with `git checkout main`

If the branch already exists (resuming):
- Verify the branch is based on main: `git merge-base --is-ancestor main [branch-name]`
- If check fails: Warn that the branch may contain commits from another feature.

### 7. Dependency gate (epic feature specs)
For feature specs with an `epic` field: this is a **hard gate**.
- All feature specs listed in `depends_on` **must** be archived in `kit_tools/specs/archive/`
- If any dependency is not archived, **block execution**

For standalone feature specs (no `epic` field): soft warning only.

---

## Supervised Mode Details

For each uncompleted story (in feature spec order):

1. **Read agent templates:** Read `$CLAUDE_PLUGIN_ROOT/agents/story-implementer.md`, interpolate placeholders
2. **Spawn implementer:** Task tool with `subagent_type: "general-purpose"`, read JSON result file
3. **Gather verifier context:** `git diff --name-only` + `git diff --stat`, detect test command
4. **Read verifier template:** Interpolate with git-sourced file list, diff stat, test command, context paths, and feature spec path
5. **Spawn verifier:** Task tool, read JSON result file
6. **If PASS:** Update feature spec checkboxes (skill/orchestrator handles this after verification), update state, log success, commit
7. **If FAIL:** Log failure, present to user with verifier's notes, ask: retry, adjust, or stop?

> The implementer does NOT self-verify or update feature spec checkboxes. The verifier is the sole quality gate.

---

## Autonomous Launch Details

### Why tmux?

Claude Code prevents running `claude -p` from within an existing Claude session to avoid infinite recursion. Since the orchestrator spawns `claude -p` subprocesses, launching it via `run_in_background` from inside a skill fails. A detached tmux session runs in a completely separate process tree, bypassing this restriction.

### tmux session naming

- **Session name pattern:** `kit-exec-{epic_name}` (e.g., `kit-exec-oauth`, `kit-exec-processing-pipeline`). For fallback single-spec mode: `kit-exec-{feature_name}`.
- The session name is stored in `.execution-config.json` as `tmux_session` so that `execution-status` can find it.
- If the derived session name already exists (`tmux has-session -t {name}`), append a suffix (e.g., `-2`) or ask the user.
- The orchestrator kills its own tmux session on completion via `kill_tmux_session()`, so no manual cleanup is needed.

### Launch command

The config lives **inside the worktree** and its `project_dir` points there, so
the orchestrator's working directory must be the worktree. Substitute the
literal absolute worktree path (`provision-worktree`'s `worktree` field) for
`<worktree>` — shell variables don't persist between separate commands:

```bash
tmux new-session -d -s {session_name} -c "<worktree>" \
  "unset CLAUDECODE; python3 \"$CLAUDE_PLUGIN_ROOT/scripts/execute_orchestrator.py\" \
  --config \"<worktree>/kit_tools/specs/.execution-config.json\""
```

(Supervised fallback, no worktree: use `$(pwd)` for `-c` and the config path.)

### Fallback (no tmux)

If `which tmux` fails, print a copy-pasteable command for the user to run in a separate terminal window. Use the actual resolved paths (not environment variables) so the command works standalone:

```
cd "/resolved/worktree/path" && \
python3 "/resolved/plugin/root/scripts/execute_orchestrator.py" \
  --config "/resolved/worktree/path/kit_tools/specs/.execution-config.json"
```

### Monitoring commands

After launching, report these to the user (using the actual session name and
resolved worktree path). The execution's state/log/pause files live **inside
the worktree**, not the user's main checkout — `/kit-tools:execution-status`
resolves this automatically via the registry, so prefer it for monitoring:

| Command | Purpose |
|---------|---------|
| `/kit-tools:execution-status` | Full status report with progress, errors, and actions (registry-resolved — run from anywhere) |
| `tmux attach -t {session_name}` | Attach to watch live output |
| `tail -f "<worktree>/kit_tools/EXECUTION_LOG.md"` | Follow the execution log |
| `cat "<worktree>/kit_tools/specs/.execution-state.json"` | Check current state |
| `touch "<worktree>/kit_tools/.pause_execution"` | Pause after current story |

(Substitute the resolved absolute worktree path for `<worktree>` when you print
these, so they're copy-pasteable from the main checkout.)

---

## Branch-per-Attempt Strategy

The orchestrator uses temporary branches for each implementation attempt:

1. **Before attempt:** Create `[feature-branch]-[story-id]-attempt-[N]` from the feature branch
2. **Implementation runs** on the attempt branch
3. **If PASS:** Merge attempt branch into feature branch, delete attempt branch
4. **If FAIL:** Capture diff for retry context, delete attempt branch, retry on new branch

This replaces the old `git reset --hard` + `git clean -fd` approach, preserving:
- Clean feature branch history
- Diff context for retries
- No risk of losing tracking files
