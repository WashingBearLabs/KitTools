---
name: execute-epic
description: Execute an epic's feature specs autonomously, supervised, or guarded
---

# Execute Epic

Execute user stories from an epic's feature specs. Supports three modes: supervised (in-session with review between stories), autonomous (multi-session, runs until complete), and guarded (multi-session, pauses on failures).

Read `REFERENCE.md` in this skill directory for detailed schemas, token tables, and edge cases.

## Dependencies

| File | Required | Purpose |
|------|----------|---------|
| `kit_tools/specs/epic-*.md` | Yes (primary) | Epic wrapper with decomposition table |
| `kit_tools/specs/feature-*.md` | Yes | Feature specs with user stories to execute |
| `$CLAUDE_PLUGIN_ROOT/agents/story-implementer.md` | Yes | Implementation agent template |
| `$CLAUDE_PLUGIN_ROOT/agents/story-verifier.md` | Yes | Verification agent template |
| `$CLAUDE_PLUGIN_ROOT/scripts/execute_orchestrator.py` | For autonomous/guarded | Python orchestrator script |

**Creates:** `.execution-state.json`, `.execution-config.json`, `EXECUTION_LOG.md`
**Creates (autonomous/guarded):** an isolated git worktree under `~/.kit/worktrees/<project-id>/<epic>/` and a registry entry in `.kit/executions/<epic>.json` (main checkout). The orchestrator runs in the worktree; your main checkout is left untouched.
**Modifies:** Feature spec checkboxes (updated by orchestrator/skill after verification passes)

---

## Step 0: Existing Worktree Execution? (relaunch)

Autonomous and guarded runs keep their state in their worktree, not in this checkout, so check the registry before anything else:

```bash
python3 "$CLAUDE_PLUGIN_ROOT/scripts/orchestrator/registry.py" census
```

For each record with `worktree_exists: true`, read `<worktree>/kit_tools/specs/.execution-state.json` (the record's literal `worktree` path).

- **`tmux_alive: true`:** the orchestrator is still running. Report its progress and the monitoring commands (Step 7.6). Do **not** launch anything.
- **`tmux_alive: false` and the state's `status` is `incomplete`, `paused`, `blocked`, `crashed`, `failed`, or `running`:** the run has stopped and can be **relaunched** where it left off. Offer: **A. Relaunch** (recommended), **B. Start fresh** (tear down with `/kit-tools:close-session` first), **C. Cancel**.
- **`status: completed`, or no state file:** nothing to relaunch; go on to Step 1.

If no records come back, go on to Step 1.

### Relaunching a stopped run

A relaunch reuses the existing worktree, branch and config. It never provisions a new worktree: `provision-worktree` fails on a worktree that already exists, and that dead end is what used to send relaunches down an improvised path that archived the spec but never pushed or opened the PR (issue #24).

1. **Keep the existing config.** `<worktree>/kit_tools/specs/.execution-config.json` holds the run's mode, `completion_strategy`, `epic_specs` and models. Don't rewrite it. If the user wants one setting changed (for example `validation_timeout`), edit only that key.
2. **`incomplete` runs:** list each spec's `outstanding` stories from the state file. The operator's work and ticked checkboxes must be **committed on the epic branch in the worktree**, in `<worktree>/kit_tools/specs/`. Ticking them in this checkout does nothing for the run. Check with `git -C "<worktree>" status --porcelain` and the spec's checkboxes. The orchestrator refuses to start on a dirty tree, so commit first.
3. **Pause file:** if `<worktree>/kit_tools/.pause_execution` exists, show its contents. Remove it only if the user says the reason is resolved; otherwise the relaunched orchestrator waits on it straight away.
4. **Mark it running:** `python3 "$CLAUDE_PLUGIN_ROOT/scripts/orchestrator/registry.py" set-status "<key>" running`
5. **Launch** in tmux exactly as in Step 7.4, using the record's `tmux` name. If `tmux has-session -t <name>` says it exists, don't kill it; pick another name. Without tmux, print the Step 7.5 command.
6. **Monitoring:** offer the supervisor cron (Step 7.7) as for a new run.

The orchestrator resumes from its state file: it passes over completed specs and ticked stories, validates and archives the rest, runs the epic-wide validation, then completes with the configured `completion_strategy` (push + PR, or merge). **Don't do any of that by hand during a relaunch**: no `complete-implementation`, no `git push`, no `gh pr create`. If the orchestrator's completion fails, its log and notifications say why.

---

## Step 1: Select Epic

Check `kit_tools/specs/.execution-state.json` (supervised and legacy in-dir runs; worktree runs were handled in Step 0):
- **`status: running`** — Report progress table, offer monitoring commands
- **`status: completed`** — Report completion, suggest `/kit-tools:validate-implementation`
- **`status: failed/paused/incomplete`** — Offer: resume, start fresh, or abort

**If no state:** Check `kit_tools/specs/` for `epic-*.md` files. If found, list them with status (how many specs completed vs. remaining). User selects which epic to execute.

From the selected `epic-*.md`, read the Decomposition table to get the ordered list of feature specs. Check `.execution-state.json` for any running/paused/completed state for each spec.

Present options:
- **A.** Execute all remaining specs (recommended)
- **B.** Execute just one specific spec (ask which)
- **C.** Cancel

> **Pause behavior is determined by mode, not by this choice.** Supervised mode always pauses between specs (the user is reviewing in-session). Autonomous and guarded modes never pause between specs — they run continuously. The `epic_pause_between_specs` config field must match the mode: `true` for supervised, `false` for autonomous/guarded.

**Fallback:** If no `epic-*.md` files are found, fall back to listing feature specs directly from `kit_tools/specs/`. This is a backwards-compatibility path for projects that predate the epic-wrapper convention. In fallback mode, if a selected feature spec has an `epic` frontmatter field, scan for sibling specs by that field to assemble the execution order.

---

## Step 2: Permission Level

- **A. Supervised** — In-session, review between stories
- **B. Autonomous** — Multi-session, unlimited retries (show warning + confirmation)
- **C. Autonomous with limit** — Ask for max retries (suggest 5)
- **D. Guarded** — Pause after 3 failed retries (adjustable)

---

## Step 2a: Monitoring (Autonomous/Guarded only)

If the user selected Autonomous or Guarded mode, ask:

> **Enable supervisor monitoring?** This keeps the current Claude session active as a supervisor, checking orchestrator health every 30 minutes. The supervisor can detect crashes, kill runaway processes, split oversized stories, and pause execution if problems persist.
>
> - **A. Yes** (recommended for long-running epics)
> - **B. No** — fire and forget

Store as `monitor: true/false` in `.execution-config.json`. Default: `false`.

**Important lifetime note to surface to the user if they pick Yes:**

> The supervisor runs via a cron scheduled to your current Claude Code session. It only fires while *this session is alive* — if you close this terminal / Claude Code window, the supervisor stops checking. The orchestrator itself keeps running in tmux regardless, but no one's watching for crashes or hung processes while the session is closed. For overnight runs where you'll close your laptop: either leave this session open, or pick "fire and forget" and rely on the 24-hour orchestrator safety net + execution notifications on your next session.
>
> Known quirk: if your laptop sleeps mid-run, cron fires queued during sleep may all run in quick succession on wake. This is usually harmless (each one just re-reads the health snapshot) but can produce a burst of supervisor log lines after your laptop wakes.

Then ask:

> **Keep the machine awake during the run?** A long unattended run is wasted if the laptop sleeps and suspends the orchestrator. This holds a sleep assertion (macOS `caffeinate`, Linux `systemd-inhibit`) that prevents idle/system sleep for the duration of the run — the display is still free to sleep, and the assertion releases automatically when the run finishes.
>
> - **A. Yes** (recommended for overnight / unattended runs)
> - **B. No** — leave power settings alone

Store as `keep_awake: true/false` in `.execution-config.json`. Default: `false`. The orchestrator starts the inhibitor on launch and releases it on exit (including crashes); on an unsupported OS it logs a no-op and continues.

Skip this step for Supervised mode (the user is already present).

Then ask (Autonomous/Guarded only):

> **Verify the test baseline across your checkout and the worktree?** The execution worktree is built from *committed* state, so a test that passes in your checkout but fails in the worktree means something the build depends on isn't committed (a gitignored or untracked file the tests read). Enabling this re-runs the detected test suite once in your main checkout too and diffs it against the worktree, reporting any discrepancy up front as a clear "uncommitted dependency" signal instead of confusing downstream failures.
>
> - **A. Yes** — catch uncommitted/gitignored dependencies early
> - **B. No** (default) — skip the extra run

Store as `verify_baseline: true/false` in `.execution-config.json`. Default: `false`. This roughly doubles pre-flight test time (it adds one full-suite run in the main checkout), reuses the merge-base baseline run the orchestrator already does for issue #6, and only runs on a fresh launch, never on resume. It is best-effort and never blocks the run — a non-pytest runner or a suite that can't be enumerated simply produces no diff.

---

## Step 2b: Completion Strategy

After all stories pass and validation completes, how should the feature be finalized?

- **A. Create PR** (recommended) — Push branch, create GitHub PR for review. **Needs a remote + authenticated `gh`.**
- **B. Merge** — For worktree (autonomous/guarded) executions this is a **server-side merge** (push → `gh pr merge`), because the orchestrator can't safely check out the integration branch in its worktree. **It needs a remote + `gh`.** Blocked if validation finds critical issues.
- **C. None** — Leave the branch as-is, clean up tmux only. The user merges/PRs it themselves later.

Store as `completion_strategy` in `.execution-config.json`: `"pr"`, `"merge"`, or `"none"`. Default: `"pr"`.

> **Local-only / no GitHub?** Both `pr` and worktree-`merge` require a remote + `gh`. If the project has no remote, they degrade to "branch pushed/left for manual merge" — which strands a novice. For a purely local repo, prefer **`none`**, and merge from your own checkout afterward (`git merge <epic-branch>`), or use `/kit-tools:complete-implementation` which can guide the merge. (Offline auto-merge into your live checkout is intentionally *not* done — that's the contamination worktree isolation prevents.)

---

## Step 2c: Model Selection (optional)

The orchestrator can use different models for each role. Defaults:

- **implementer** — Sonnet (cost-optimized for bulk code generation)
- **verifier** — Opus (quality-critical independent review)
- **validator** — Opus (the session that runs `/kit-tools:validate-implementation` after all stories pass; it makes judgment calls about finding severity and fix prioritization)
- **escalation** — Opus (the model to retry large (L/XL) stories with on a later attempt)

**Project defaults come from `kit_tools/model_preferences.json`** (the shared, committed preferences the whole plugin reads — see `$CLAUDE_PLUGIN_ROOT/skills/configure-models/REFERENCE.md`). The orchestrator loads this file itself and layers it beneath any per-run override, so you don't need to re-ask when it's already set:

- **If `kit_tools/model_preferences.json` exists:** those role values are the defaults for this run. Briefly show them and ask only whether the user wants a **one-off override for this run** (most say no). Don't run the full menu.
- **If it does not exist:** present the canonical Selection menu **once** (A. Defaults / B. All Opus / C. All Sonnet / D. Custom — see `configure-models/REFERENCE.md`), write the choice to `kit_tools/model_preferences.json`, and continue. This becomes the project default; you won't be asked again on later runs. The user can change it anytime via `/kit-tools:configure-models`.

**Per-run override (optional).** If the user wants different models for *this run only* (without changing the committed default), store them as `model_config` in `.execution-config.json`:

```json
{
  "model_config": {
    "implementer": "sonnet",
    "verifier": "opus",
    "validator": "opus"
  }
}
```

Resolution order (lowest to highest): built-in `DEFAULT_MODEL_CONFIG` (the Sonnet/Opus split) → committed `model_preferences.json` → this per-run `model_config`. Partial overrides are supported — missing keys fall through to the layer below. Values must be aliases the local `claude` CLI accepts (e.g., `sonnet`, `opus`, or full model IDs like `claude-sonnet-4-6`).

Skip the per-run override entirely if the user just wants the project defaults.

---

## Step 3: Pre-flight Checks

**Git readiness (hard gate — check first).** Autonomous/guarded execution creates branches and worktrees off the integration branch, so before anything else:
- `git rev-parse --git-dir` must succeed. If it fails, **stop** and tell the user this isn't a git repository — run `/kit-tools:init-project` (which can initialize one on `main`) or `git init` first. Don't attempt to launch; the orchestrator would just abort.
- There must be at least one commit (`git rev-parse HEAD` succeeds) — a branch with no commits can't be branched into a worktree. If there are none, tell the user to make an initial commit.
- Resolve the integration branch: `git symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null` (remote default) else a local `main`/`master`. KitTools uses this automatically; just report it so the user knows what the epic branches from and merges into.

Then run these checks and report pass/fail for each:

1. **Session readiness** — `session_ready: true` in frontmatter
2. **Dependency check** — `depends_on` feature specs archived
3. **Specs committed** — The autonomous/guarded worktree is created from committed `main`, so uncommitted spec/doc edits won't reach it. **Supervised mode:** require a clean tree (`git status --porcelain` empty) as before, since it runs in the main checkout. **Autonomous/guarded mode:** the main checkout no longer needs to be clean (the orchestrator runs in a separate worktree), but the selected `epic-*.md` / `feature-*.md` and the `kit_tools/` context docs **must be committed** — warn and offer to commit if `git status --porcelain` shows uncommitted changes to those files.
4. **Uncompleted stories** — At least one story with unchecked criteria
5. **No concurrent execution** — State not `running`
6. **Branch base** — New branch from `main`, or existing branch based on `main`
7. **Epic dependency gate** — Hard gate: all `depends_on` feature specs must be archived
8. **tmux available** (autonomous/guarded only) — `which tmux` succeeds
   - If not installed: warn, offer manual launch fallback (print command for separate terminal)
9. **Story quality check** — Scan uncompleted stories for potential issues:
   - Stories with fewer than 2 acceptance criteria (may be under-specified)
   - Acceptance criteria that are vague (e.g., "works correctly", "is fast", "looks good")
   - If issues found: warn with specifics, ask user to confirm or refine before proceeding
10. **gh auth** (if `completion_strategy` is `"pr"`) — Run `gh auth status`. If fails, warn and ask user to pick a different strategy or fix auth.
11. **Operator-gated stories** — Look for stories whose steps need the operator's go-ahead: live or paid cloud actions, production deploys, anything the project's AGENTS.md / CLAUDE.md says needs explicit approval. For each, ask whether the run has that approval. If it does, say so in the story's **Implementation Hints** (e.g. "Operator approved running the live deploy in this run"). If not, suggest making it a `[HUMAN]` story. The implementer can report `blocked` and pause the run without burning retries, but a pause still waits for you.

---

## Step 4: Working Directory & Branch Setup

Branch naming (all modes):
- **Epic feature spec:** Branch `epic/[epic-name]`
- **Standalone feature spec (fallback):** Branch `feature/[feature-name]`

The *working directory* depends on mode.

### Supervised mode — main checkout (unchanged)

Supervised execution runs in **this** session — you are the single writer — so it works directly in the main checkout, as before. Create the branch new (`git checkout -b epic/[name] main`) or check out the existing branch. Skip the rest of this step.

### Autonomous / Guarded mode — isolated worktree

Autonomous and guarded modes spawn a background orchestrator: a **second writer** in the repo. Sharing the user's live directory is exactly what caused commit contamination (unrelated untracked files scooped into a commit) and checkout collisions. So the orchestrator runs in its own **git worktree**.

The deterministic git/registry mechanics (resolve main → `git worktree add` → symlink secrets → register) are done in **one tested command**, `registry.py provision-worktree`, so this skill doesn't orchestrate them through fragile multi-step shell. The only parts that stay here are the genuinely project-specific ones: reading the contract and the **echo-and-confirm gate** for bootstrap commands.

0. **Retrofit safety (pre-2.6.0 projects).** Before anything, make sure this repo has the worktree-isolation furniture — a project that predates 2.6.0 won't:
   - **Ensure `.kit/` is gitignored** (silent, non-negotiable — otherwise a `git add -A` could commit the registry):
     ```bash
     python3 "$CLAUDE_PLUGIN_ROOT/scripts/orchestrator/registry.py" ensure-gitignore
     ```
     If it reports `modified: true`, mention you added the KitTools `.gitignore` block. If `untracked` is non-empty, mention you untracked stale run artifacts (e.g. a previously-committed `EXECUTION_LOG.md`) — a tracked, mid-run-rewritten log is the dirty-tree trigger behind the silent-merge data loss, so this is a real fix, not cosmetic.
   - **If `kit_tools/worktree.yaml` is missing,** offer to scaffold it from `$CLAUDE_PLUGIN_ROOT/templates/worktree.yaml` (or point the user to re-run `/kit-tools:init-project`). If the user declines **and the repo has no dependency manifest**, proceed with an empty contract (defaults are fine for dependency-free projects). If the user declines and a dependency manifest **does** exist (`package.json`, `pyproject.toml`, etc.), **stop here** — a contract-less worktree won't be runnable and every verification will fail; require the scaffold or `/kit-tools:init-project` before continuing.

1. **Read the contract** `kit_tools/worktree.yaml` for `root`, `env_bootstrap`, `env_link`, `path_links`, `run_prefix`. If it's still missing after step 0, use empty values and the default root. Let `<key>` = the epic name (or feature name in standalone fallback).

   **⚠️ Dependency reality check.** A fresh worktree does **not** inherit gitignored files — `.venv`, `node_modules`, build outputs are absent. If `env_bootstrap` is **empty** *and* the repo has a dependency manifest (`package.json`, `pyproject.toml`, `requirements.txt`, `Cargo.toml`, `go.mod`, `Gemfile`, …), the worktree won't have installed dependencies and **verification tests will fail with import/module errors**. Warn the user and recommend they add the install command(s) to `env_bootstrap` (e.g. `uv sync`, `npm install` — KitTools is language-agnostic, so the command is theirs to specify). Ask whether to proceed anyway (fine for dependency-free projects or vendored deps).

   **⚠️ Environment reality check (`run_prefix`).** `env_bootstrap` *creates* the environment, but the detached orchestrator does not automatically *use* it — it inherits the ambient `PATH` that launched it, not an activated project shell. If the project's runner lives inside an isolated environment (uv, poetry, nix, hatch: i.e. `env_bootstrap` creates a `.venv` or equivalent) and `run_prefix` is **empty**, the orchestrator's regression checks can crash at collection and read the crash as a real failure. Recommend setting `run_prefix` (e.g. `uv run`, `poetry run`) in `kit_tools/worktree.yaml` — the orchestrator prepends it to every test/regression command it constructs. (Python projects get a best-effort fallback — the orchestrator auto-detects a worktree `.venv` or `uv.lock` — but the explicit contract is authoritative and covers every stack.)

   **⚠️ Local path-dependency check.** If a manifest declares a **local sibling dependency** (e.g. `pyproject.toml` `path = "../Roots"`, a pnpm/yarn workspace pointing at `../shared`, a Cargo `path = "../crate"`), a fresh worktree has no sibling to resolve it against and the install fails. Add those sibling paths to `path_links` in `kit_tools/worktree.yaml` (e.g. `path_links: ["../Roots"]`) — provisioning symlinks them at the worktree's matching relative path, portably.

   **⚠️ Gitignored-config check (`env_link`).** A fresh worktree does **not** inherit gitignored files, and `env_link` is the *only* mechanism that reconciles "isolated worktree" with "app reads a gitignored config/secret file at runtime". The contract scaffolds `env_link: []`, and nothing else checks whether it should be non-empty — a missing local database config or credentials file provisions **silently**, then surfaces much later as a wall of unrelated-looking verification failures (and, in guarded mode, burns retries on stories that were never broken). Inspect `.gitignore` for **file** entries (not directory/glob ignores) that resolve to a file that **actually exists** in the repo root, excluding obvious build/cache output (`__pycache__`, `node_modules`, `.venv`, `venv`, `dist`, `build`, `*.pyc`, `.pytest_cache`, `.mypy_cache`, coverage/log artifacts). For each such file **not** listed in `env_link`, warn:

   > `<path>` is gitignored and present in your checkout but not listed in `env_link`. The execution worktree will not have it. Add it to `kit_tools/worktree.yaml` `env_link`, or confirm the app doesn't need it at runtime.

   Ask whether to proceed. (`env_link` entries are symlinked into the worktree, so no secret is duplicated; teardown scrubbing covers the rare copy-fallback case.)

   **⚠️ Generic-criterion reality check.** Grep the epic's feature specs for the auto-injected static-analysis criterion (a `Typecheck/lint passes` line, or a `` `<cmd>` passes `` line naming a linter/typechecker). If any spec contains one, confirm the referenced command is actually discoverable in this project (recorded in `CONVENTIONS.md` / `TESTING_GUIDE.md`, or a matching linter config exists). If specs demand a typecheck/lint gate that this project has **no command for**, stop and report: *"N stories require a typecheck/lint command; none is configured in this project — every one will fail verification on an unsatisfiable criterion. Remove the line from the specs or add the command."* Catching it here turns a whole-epic slow bleed into a five-second error.

2. **Derive the tmux session name** now: `kit-exec-<key>`. Check for a collision — `tmux has-session -t kit-exec-<key> 2>/dev/null`; if it exists, **do NOT kill it** (another execution may own it) — append a suffix (`-2`) or ask the user. You'll pass the final name to provisioning so the registry record carries it.

3. **Echo & confirm `env_bootstrap` — SECURITY GATE.** If `env_bootstrap` is non-empty, those commands run shell in the new worktree. Because the contract is committed (PR-mutable), surface them before anything runs:
   > These bootstrap commands from `kit_tools/worktree.yaml` will run in the new worktree:
   >   - `<command 1>`
   >   - `<command 2>`
   - **Guarded:** require explicit confirmation before proceeding.
   - **Autonomous:** log the exact commands prominently to `EXECUTION_LOG.md` and proceed (trusted contract, but never run hidden).

4. **Provision the worktree** — one call creates the worktree (new branch or resume), symlinks each `env_link` secret (copy-fallback where unavailable) and each `path_links` sibling, and registers the execution:
   ```bash
   python3 "$CLAUDE_PLUGIN_ROOT/scripts/orchestrator/registry.py" provision-worktree \
     "<key>" --branch "epic/<key>" --mode "<autonomous|guarded>" --tmux "kit-exec-<key>" \
     [--root "<contract root>"] [--link ".env" --link ".env.vault"] \
     [--link-path "../Roots" --link-path "../shared"]
   ```
   Pass one `--link` per `env_link` entry and one `--link-path` per `path_links` entry from the contract. It prints JSON: `{worktree, branch, created, linked, copied, skipped, path_linked, path_skipped, registered, messages}`. **Read the `worktree` value from that JSON and use it as a literal absolute path in every later command** (do not rely on a shell variable surviving between commands — it won't). If `created` is `false` (e.g. the branch is already checked out in another worktree → a live execution), **stop and report** the `messages`; don't force. If any `path_skipped` entries appear, warn that those sibling deps weren't found and the install may fail.

5. **Bootstrap env:** run each confirmed `env_bootstrap` command with cwd = the worktree path from step 4, in order, stopping at the first failure. On failure, warn that the worktree may not be runnable (verification could fail) and ask whether to continue. (Provisioning records `env_link` in the registry so teardown/close-session can scrub copied secrets later — a no-op for symlinks.)

> **Merge-base test baseline (issue #6).** On a fresh launch (not a resume) the orchestrator runs the project's detected test command once *before the first story commits*, while the worktree HEAD still equals the merge base, and records which tests already fail on `state["baseline"]`. A **red baseline** is surfaced to you at launch (log + `baseline_red` notification) and its failing test node ids are injected into the final validation prompt so pre-existing failures are reported as informational instead of sinking the gate. This is best-effort and never blocks: a missing runner or timeout records a `skipped` baseline and validation behaves exactly as before. If you see a red-baseline warning at launch, consider fixing those tests separately — they are not caused by this epic.

> From here on the orchestrator's working directory is the provisioned worktree. The user keeps working in the main checkout, undisturbed, and finds the execution via the `.kit/` registry.

**Legacy / in-flight executions:** if `.execution-state.json` shows `status: running` but there is **no** registry entry (`registry.py get <key>` returns nothing), this is a pre-worktree execution started by an older KitTools. Do **not** launch a second one — report it and let it finish (or have the user stop it) before starting a worktree-isolated run.

---

## Step 5: Context Assembly

Discover paths (do NOT inline file contents):

| File | Context Key |
|------|-------------|
| `kit_tools/SYNOPSIS.md` | `synopsis` |
| `kit_tools/arch/CODE_ARCH.md` | `code_arch` |
| `kit_tools/docs/CONVENTIONS.md` | `conventions` |
| `kit_tools/docs/GOTCHAS.md` | `gotchas` |
| Feature spec: Overview, Goals, Tech, Out of Scope | `spec_overview` (inline — small) |

Agents read context files on-demand via their Read tool.

---

## Step 6: Initialize State

**Autonomous/Guarded mode:** Do NOT create `.execution-state.json`. The orchestrator creates it with the correct schema (single-spec or epic) on first run. Pre-creating state causes schema mismatches. If you find one already exists at this point without a running orchestrator (registry shows no live execution), it is stale — surface it to the user rather than launching over it.

**Supervised mode:** Create `.execution-state.json` **now, in this step — before entering the Step 7 loop** — using the single-spec schema from REFERENCE.md (supervised mode does not support epics). This is the only mode where the skill itself creates state.

**All modes:** Append a run header to `EXECUTION_LOG.md`.

---

## Step 7: Execution Loop

### Supervised Mode

For each uncompleted story:
1. Read + interpolate `story-implementer.md`, spawn via Task tool
2. Read implementer JSON result file
3. Get files changed from `git diff --name-only` and `git diff --stat`
4. Read + interpolate `story-verifier.md` (with diff stat, test command, full context paths), spawn via Task tool
5. Read verifier JSON result file
6. **PASS:** Update feature spec checkboxes (orchestrator/skill handles this), commit, log success, ask to continue
7. **FAIL:** Log failure, present to user, ask: retry / adjust / stop

> The implementer does NOT self-verify or update feature spec checkboxes. The verifier is the sole quality gate. Feature spec checkboxes are updated by the orchestrator (autonomous/guarded) or this skill (supervised) after verification passes.

### Autonomous/Guarded Mode

> The worktree was created in Step 4. The config below is written **into the worktree** (`<worktree>/kit_tools/specs/.execution-config.json`) and its `project_dir` points there, so the orchestrator operates entirely inside the worktree.

> Use the **literal absolute worktree path** from Step 4's `provision-worktree` JSON (shown as `<worktree>` below) and the main checkout from `resolve-main` (`<main>`). Don't rely on shell variables persisting between commands.

1. Write `.execution-config.json` using a Python inline script that reads the agent templates via Python file I/O — **never use shell heredocs or `$(cat ...)` substitution to embed template content** (single-quoted heredocs suppress expansion; double-quoted heredocs break on special characters). Pass the script `<worktree>` (as `project_dir`) and `<main>` (as `main_repo`); it writes the config into the worktree. Registration already happened in Step 4 (provision-worktree). The tmux session name (step 3) must match what you passed to `--tmux` at provision time. See REFERENCE.md for the schema and creation pattern.
2. Check for tmux: `which tmux`
3. **tmux session name:** reuse the `kit-exec-<key>` name you chose and passed to `provision-worktree --tmux` in Step 4 (collision already handled there). Set it as `tmux_session` in the config so it matches the registry record.
4. **If tmux available:** Launch the orchestrator in a detached tmux session whose working directory is the worktree (`-c <worktree>`):
   ```bash
   tmux new-session -d -s {session_name} -c "<worktree>" \
     "unset CLAUDECODE; python3 \"$CLAUDE_PLUGIN_ROOT/scripts/execute_orchestrator.py\" \
     --config \"<worktree>/kit_tools/specs/.execution-config.json\""
   ```
   The orchestrator kills its own tmux session on completion. Progress is reported to the parent Claude session via file-based notifications (surfaced on the user's next prompt).
5. **If no tmux:** Print the command for the user to run in a separate terminal (use the resolved absolute worktree path):
   ```
   Run this in a separate terminal window:

   cd "<worktree_path>" && \
   python3 "<plugin_root>/scripts/execute_orchestrator.py" \
     --config "<worktree_path>/kit_tools/specs/.execution-config.json"
   ```
6. Report monitoring commands. The state/log/pause files live in the worktree, so prefer the registry-resolved status skill; print absolute worktree paths for the raw commands:
   - `/kit-tools:execution-status` — check progress, errors, and available actions (resolves the worktree via the registry — run from anywhere)
   - `tmux attach -t {session_name}` — attach to watch live output
   - `tail -f "<worktree_path>/kit_tools/EXECUTION_LOG.md"` — follow the execution log
   - `cat "<worktree_path>/kit_tools/specs/.execution-state.json"` — check current state
   - `touch "<worktree_path>/kit_tools/.pause_execution"` — pause after current story
7. **If `monitor: true` in config:** Set up the supervisor loop using CronCreate:
   ```
   CronCreate(cron: "*/30 * * * *", prompt: "/kit-tools:execution-status", recurring: true)
   ```
   Then run `/kit-tools:execution-status` immediately for the first check.
   
   Tell the user:
   > Supervisor monitoring active. I'll check orchestrator health every 30 minutes and intervene if needed (restart crashes, split oversized stories, pause on repeated failures). The supervisor stops on its own when the run finishes or hits something only you can resolve (so it won't keep polling while you're away) — and you'll get a desktop notification when it needs you. You can close this session to stop monitoring — the orchestrator will continue running independently.

---

## Step 8: Completion

- Update state to `completed`
- Write summary to `EXECUTION_LOG.md`
- Report: stories completed, total attempts, session count
- Suggest `/kit-tools:validate-implementation`

---

## Related Skills

| Skill | When to use |
|-------|-------------|
| `/kit-tools:plan-epic` | To create an epic and feature specs before executing |
| `/kit-tools:validate-epic` | To validate epic specs before execution |
| `/kit-tools:complete-implementation` | To archive feature spec after all stories pass |
| `/kit-tools:validate-implementation` | To validate the full feature branch against its feature spec |
