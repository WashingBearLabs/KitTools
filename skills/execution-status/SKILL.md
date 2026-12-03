---
name: execution-status
description: Check progress and status of autonomous epic execution
---

# Execution Status

Check on the progress of an autonomous or guarded execution launched by `/kit-tools:execute-epic`. Mostly read-only — this skill inspects state files and logs, and (only when it detects a dead orchestrator) reconciles the registry status.

---

## Step 0: Resolve the execution directory

Autonomous/guarded executions run in an **isolated worktree**, so their state files do **not** live in your current checkout. Resolve the execution via the registry so this skill works from anywhere:

```bash
python3 "$CLAUDE_PLUGIN_ROOT/scripts/orchestrator/registry.py" census
```

- **One or more records returned:** each carries `worktree`, `branch`, `tmux`, `status`, and signals (`worktree_exists`, `tmux_alive`, `disposition`). If a `[name]` argument was given, pick that record; if exactly one, use it; if several, list them (epic · status · disposition) and ask which. Set **`EXEC_DIR`** = that record's `worktree`, use its `tmux` as the session name, and use `tmux_alive` for the effective-status table. Remember the record's `epic` as **`KEY`** (for registry updates).
- **`[]` returned (no records):** legacy in-dir execution (or none). Set `EXEC_DIR` = current project root; there is no registry `KEY`.
- **Not a git repo / error:** set `EXEC_DIR` = current project root.

> **`EXEC_DIR` is a value you resolve once and substitute literally** into the paths below — it is *not* a shell variable that survives between separate commands (this harness doesn't persist shell state across tool calls). Read e.g. `<EXEC_DIR>/kit_tools/specs/.execution-state.json` using the actual absolute path. When you print commands or pause instructions for the user, use that absolute path so they're copy-pasteable from the main checkout.

---

## Step 0b: Supervisor stop signal (deterministic)

Before anything else, check for the orchestrator's stop marker:

```bash
cat "<EXEC_DIR>/kit_tools/.supervisor_stop" 2>/dev/null
```

If the file **exists**, the orchestrator has told the supervisor to stand down — either the run has exited (`reason`: `completed` / `failed` / `crashed` / `orchestrator-exited`) or it's blocked on something only you can resolve (`reason`: `needs-review` — critical validation findings to review in `AUDIT_FINDINGS.md`, or a story the implementer reported `blocked` on the operator (the pause file says what it needs); or `blocked-deps`). When the marker is present:

1. **Clean up the supervisor cron** (see Supervisor Cron Cleanup below) — there's nothing left to poll, so stop firing.
2. Report the `reason` to the user plus a one-line final status (e.g. "Execution completed." / "Paused for your review of critical findings — resolve them and re-run `/kit-tools:execute-epic` to resume.").
3. **Stop here.** Do not run the rest of this skill.

This is what makes the supervisor stop reliably on terminal/blocked states instead of polling indefinitely. **Guarded retry-pauses deliberately do *not* write this marker** — the orchestrator stays alive and the supervisor keeps running so it can heal them (skip/split); see Step 3b.

---

## Step 1: Check for Active Execution

Read `"$EXEC_DIR/kit_tools/specs/.execution-state.json"`:

- **Not found:** Clean up any leftover supervisor cron jobs (see Supervisor Cron Cleanup below), then report "No execution state found. Run `/kit-tools:execute-epic` to start." and stop.
- **Found:** Continue to Step 2.

The `census` from Step 0 already told you the tmux session name (`tmux` field) and whether it's alive (`tmux_alive`). For a legacy in-dir execution (no record), read `"$EXEC_DIR/kit_tools/specs/.execution-config.json"` for `tmux_session` and check `tmux has-session -t {tmux_session} 2>/dev/null`; if missing, fall back to `kit-exec-{feature_name}` derived from the state file's `spec` field.

Record whether the session is running or not — this affects the status report.

---

## Step 2: Build Status Report

Parse the state file and present a structured report.

### Overall Status

Determine the effective status:

| State JSON `status` | tmux alive? | Effective Status |
|---------------------|-------------|------------------|
| `running` | Yes | **Running** |
| `running` | No | **Stale** (orchestrator not running) |
| `crashed` | — | **Crashed** |
| `completed` | — | **Completed** |
| `failed` | — | **Failed** |
| `paused` | — | **Paused** |
| `blocked` | — | **Blocked** (a dependency spec isn't archived) |
| `incomplete` | — | **Incomplete** (stories need the operator) |

Check for pause file: `"$EXEC_DIR/kit_tools/.pause_execution"` — if present, status is **Paused** regardless of state JSON.

> **Note:** Execution notifications are surfaced automatically via a `UserPromptSubmit` hook — when the orchestrator completes, fails, crashes, or pauses, you will see a summary the next time the user sends a message. The tmux session is cleaned up automatically on completion. This skill provides full details on demand.

### Progress

Parse the feature spec file referenced in the state (`state.spec`) to get the total story count using the same `### US-XXX:` pattern the orchestrator uses.

Count from `state.stories` (or `state.specs[current_spec].stories` in epic mode):
- **Completed:** stories with `status: "completed"`
- **Failed/Retrying:** stories with `status: "retrying"` or `status: "failed"`
- **In Progress:** stories with `status: "in_progress"`
- **Skipped:** stories with `status: "skipped"` (supervisor skip; older runs: `failed` with `failure_type: "SUPERVISOR_SKIP"`)
- **Awaiting human:** stories with `status: "awaiting_human"` (`[HUMAN]` stories, never run autonomously)
- **Split:** stories with `status: "split"` (replaced by new stories; leave them out of the total)
- **Pending:** stories not yet in the state dict

Calculate and display: `completed / total * 100`%

Show the current story (the one with `status: "in_progress"` or `"retrying"`).

### Per-Story Table

```
| Story | Status | Attempts | Last Result |
|-------|--------|----------|-------------|
| US-001 | completed | 1 | PASS |
| US-002 | retrying | 2 | FAIL: criterion 3 not met |
| US-003 | in_progress | 1 | — |
| US-004 | pending | 0 | — |
```

For each story from the feature spec (in order):
- Look up the story in the state dict
- **Status:** from state, or `pending` if not present
- **Attempts:** from `entry.attempts`, or `0` if not present
- **Last Result:** `PASS` if completed, `FAIL: <entry.last_failure>` if failed/retrying, `SKIPPED` / `NEEDS HUMAN` / `SPLIT` for those statuses, `—` if pending/in_progress

### Session Stats

From the state file:
- **Sessions spawned:** `state.sessions.total` (breakdown: `state.sessions.implementation` impl, `state.sessions.verification` verify, `state.sessions.validation` validation)
- **Estimated tokens:** `state.token_estimates.input` input, `state.token_estimates.output` output (display in k units: `value / 1000`). If `token_estimates` is missing, omit this line.
- **Time elapsed:** `state.started_at` to now
- **Last activity:** `state.updated_at` — flag as **stale** if more than 5 minutes ago

### Epic Mode

If `state.specs` exists (epic mode), show a per-feature-spec progress table:

```
| Feature Spec | Status | Stories | Progress |
|--------------|--------|---------|----------|
| feature-oauth-schema.md | completed | 3/3 | 100% |
| feature-oauth-provider.md | in_progress | 1/4 | 25% |
| feature-oauth-api.md | pending | 0/5 | 0% |
```

- **Current feature spec:** `state.current_spec`
- For each feature spec in `state.specs`: count completed vs total stories

---

## Step 3: Recent Activity

Read the last 20 lines of `"$EXEC_DIR/kit_tools/EXECUTION_LOG.md"` and display them under a "Recent Activity" heading. This shows the latest story attempts, pass/fail results, and any error messages.

If the file doesn't exist, report "No execution log found."

---

## Step 3b: Supervisor Assessment (monitoring mode only)

Check `"$EXEC_DIR/kit_tools/specs/.execution-config.json"` for `"monitor": true`. If not set, skip to Step 4.

If monitoring is active **and** the orchestrator is running, read the health snapshot:

### Read Health Data

Read `"$EXEC_DIR/kit_tools/specs/.execution-health.json"`. If missing, note "No health data yet — orchestrator may not have completed its first attempt" and skip to Step 4.

### Health Checks

Assess these conditions in order:

1. **Heartbeat staleness** — If `heartbeat` is more than 20 minutes old, the orchestrator may be hung. The orchestrator refreshes `heartbeat` every ~60 seconds for the whole run (independent of how long the current implementation session takes), so on a current orchestrator a stale heartbeat is a real anomaly, not a long story.
   - Read the execution log tail for clues (stuck on tests? waiting on API?)
   - Check if tmux session is responsive: `tmux has-session -t {session_name}`
   - If tmux is dead: report crash, suggest resume
   - If tmux is alive but heartbeat stale: the orchestrator process is likely wedged. Log a prominent warning; if `.execution-state.json`'s `updated_at` is also stale past the current story's session timeout (L/XL stories run up to 1500-1800s), escalate to the user rather than waiting indefinitely.
   - **Host-suspend stalls (laptops):** a child session whose network died with a host sleep/hibernate can leave the heartbeat stale for hours while the process stays alive (the OS suspends rather than kills processes). Since 2.10.1 an independent wall-clock watchdog force-terminates any child that outlives its session timeout plus a 5-minute grace, so the run recovers on its own via the normal retry path — but if you see a multi-hour stale heartbeat with a live process, that recovery is in progress or the host only just resumed.
   - **Runs started by an older orchestrator (pre-2.10.1)** stamp the heartbeat only between attempts, so a healthy 25-35 minute story legitimately exceeds 20 minutes there — for those, compare staleness against the story-size session timeout before alarming.

2. **Memory usage** — If `memory_mb` exceeds 2000 MB (2 GB), warn about high memory usage. This is informational — the process cleanup fixes in 2.2.3 should prevent runaway memory, but flag it for awareness.

3. **Consecutive failures** — Apply graduated intervention:
   - **1-2 failures:** Note the pattern, no action needed. The orchestrator handles retries.
   - **3+ failures on the same story (retries exhausted):** The orchestrator has given up on this story and will stop or move on depending on mode. Assess whether a split would help:
     - Read the feature spec to understand the story's scope
     - Read the execution log for failure patterns (timeout → scope too large, test failure → specific issue, verdict fail → criteria unclear)
     - **If the story is too large** (timeout failures, many criteria): Write a `split_story` control action to `kit_tools/specs/.execution-control.json`
     - **If the failures are non-scope-related** (same test keeps failing, API issue, etc.): Write a `pause` control action with a clear reason, so the user can investigate
   - **Intervention already attempted for THIS story** (check `control_history[<current_story_id>]` in the health file; for pre-2.10.1 runs that field is absent, so fall back to the global `last_control_action`): If a prior split or correction **on the same story** didn't help, write a `pause` control action — escalate to the user. A split/skip on an *earlier* story must NOT suppress healing of a later one — always scope this check to the current story.

### Writing Control Actions

When the supervisor decides to intervene, write the action to `"$EXEC_DIR/kit_tools/specs/.execution-control.json"`. The orchestrator reads and consumes this file between story attempts.

**Split story format:**
```json
{
  "action": "split_story",
  "story_id": "US-003",
  "reason": "Timed out 3x — scope too large for single implementation session",
  "new_stories": [
    {
      "id": "US-010",
      "title": "First part of original story",
      "description": "Focused description...",
      "criteria": ["- [ ] Criterion 1", "- [ ] Criterion 2"],
      "hints": "Implementation approach..."
    },
    {
      "id": "US-011",
      "title": "Second part of original story",
      "description": "Focused description...",
      "criteria": ["- [ ] Criterion 3", "- [ ] Criterion 4"],
      "hints": "Implementation approach..."
    }
  ]
}
```

**Important:** New story IDs must be major numbers (US-010, US-011, etc.) — never sub-letters (US-003a). Pick IDs higher than any existing story to avoid collisions.

**Pause format:**
```json
{
  "action": "pause",
  "reason": "Story US-003 has failed 3x after supervisor split — needs human investigation"
}
```

**Skip story format:**
```json
{
  "action": "skip_story",
  "story_id": "US-003",
  "reason": "Blocked by external dependency — skip and continue with remaining stories"
}
```

A skipped story is never run again. Its spec ends `incomplete`: not validated or archived until the operator finishes the story and relaunches. Skip only when the remaining stories can still make progress without it.

**Guarded retry-pause:** write the control file and leave `.pause_execution` in place. The orchestrator clears the pause itself and applies the action without retrying. Never remove the pause file as well: if it's removed before the action is queued, the orchestrator starts a new round of retries first.

### Supervisor Report

After assessment, always report:
- Health status (OK / warning / intervention needed)
- What action was taken (if any)
- Next check in ~30 minutes (from CronCreate)

If no intervention is needed, keep the report brief — one or two lines of status.

---

## Step 4: Available Actions

Present available actions based on current state using AskUserQuestion:

### If Running (tmux alive)

- **Pause** — `touch "$EXEC_DIR/kit_tools/.pause_execution"` (pauses after current story completes)
- **Attach to tmux** — Print `tmux attach -t {tmux_session}` for user to run
- **Refresh** — Re-read state and show updated status

### If Crashed (status is `crashed`)

Warn: "The orchestrator crashed. The process exited unexpectedly."

- **Reconcile the registry** (worktree executions only): if `KEY` is set and the record's status isn't already `crashed`, run `python3 "$CLAUDE_PLUGIN_ROOT/scripts/orchestrator/registry.py" set-status "$KEY" crashed` so the census stays truthful.
- Clean up any leftover supervisor cron jobs (see Supervisor Cron Cleanup below) — the orchestrator isn't making progress, no reason to keep polling
- **Resume execution** — Suggest running `/kit-tools:execute-epic` (it will detect the existing state, resume, and create a fresh supervisor cron if monitoring is re-enabled)
- **Reset state** — Delete `"$EXEC_DIR/kit_tools/specs/.execution-state.json"` to start fresh
- **View log** — Show full `"$EXEC_DIR/kit_tools/EXECUTION_LOG.md"`

### If Stale (tmux dead but status is `running`)

Warn: "The orchestrator is not running but state shows `running`. The process may have crashed or been interrupted."

- **Reconcile the registry** (worktree executions only): if `KEY` is set, run `python3 "$CLAUDE_PLUGIN_ROOT/scripts/orchestrator/registry.py" set-status "$KEY" crashed` — a dead orchestrator with `running` state is a crash by another name, and this keeps the registry/census accurate.
- Clean up any leftover supervisor cron jobs (see Supervisor Cron Cleanup below) — there's nothing for the supervisor to watch
- **Resume execution** — Suggest running `/kit-tools:execute-epic` (it will detect the existing state, resume, and create a fresh supervisor cron if monitoring is re-enabled)
- **Reset state** — Delete `"$EXEC_DIR/kit_tools/specs/.execution-state.json"` to start fresh
- **View log** — Show full `"$EXEC_DIR/kit_tools/EXECUTION_LOG.md"`

### If Paused

- **Resume (retry the story)** — `rm "$EXEC_DIR/kit_tools/.pause_execution"`
- **Skip or split the story instead** — write the control action (formats in Step 3b) and **do not** remove the pause file. The orchestrator clears the pause itself and applies the action without retrying. Doing both risks a new round of retries before the action is read.
- **Attach to tmux** — Print `tmux attach -t {tmux_session}` for user to run
- **View findings** — If `.pause_execution` references `AUDIT_FINDINGS.md`, suggest reading it

### If Completed

- Clean up any leftover supervisor cron jobs (see Supervisor Cron Cleanup below)
- **Validate** — Suggest `/kit-tools:validate-implementation`
- **Complete** — Suggest `/kit-tools:complete-implementation`
- **View log** — Show full execution log

### If Incomplete (status is `incomplete`)

The run finished every story it could. The rest are `skipped` or `awaiting_human`, listed under each spec's `outstanding` in the state file. Those specs were committed but not validated or archived, and no PR or merge happened.

- Clean up any leftover supervisor cron jobs (see Supervisor Cron Cleanup below)
- List the outstanding stories per spec
- **Finish and resume** — the user does each story and ticks its acceptance-criteria checkboxes in the spec **in the worktree** (`<EXEC_DIR>/kit_tools/specs/`), commits on the epic branch there, then runs `/kit-tools:execute-epic`. Its Step 0 relaunches the existing worktree run; the orchestrator passes over ticked stories, then validates, archives and completes with the configured strategy (push + PR, or merge). Don't push or open the PR by hand.
- **Retry a skipped story autonomously** — delete that story's entry from `.execution-state.json`, then relaunch.

### If Failed

- Show failure details from the last story with `status: "failed"` or `status: "retrying"`
- Clean up any leftover supervisor cron jobs (see Supervisor Cron Cleanup below) — the orchestrator stopped trying; a resumed run will create a fresh cron if monitoring is re-enabled
- **Retry** — Suggest `/kit-tools:execute-epic` to resume
- **View log** — Show full execution log

Ask the user which action to take, then execute it.

---

## Supervisor Cron Cleanup

When execution is completed or no execution state exists, clean up the supervisor cron job that was created by `/kit-tools:execute-epic`:

1. Call `CronList` to get all active cron jobs
2. Find any entry whose prompt contains `/kit-tools:execution-status`
3. Call `CronDelete` for each matching entry

This prevents the supervisor from polling indefinitely after the orchestrator has finished and cleaned up its state files.

---

## Related Skills

| Skill | When to use |
|-------|-------------|
| `/kit-tools:execute-epic` | To start or resume autonomous execution |
| `/kit-tools:validate-implementation` | To validate the full feature branch after execution |
| `/kit-tools:complete-implementation` | To archive feature spec after all stories pass |
