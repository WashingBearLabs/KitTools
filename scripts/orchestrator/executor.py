"""Part of the KitTools orchestrator package (split from the monolithic
execute_orchestrator.py during the 2.4.0 refactor). See the package-level
__init__ for the full public API."""
from __future__ import annotations
import os
import sys

from .config import get_model_config
from .events import log_event, write_notification
from .execution_log import log_story_failure, log_story_success
from .git_ops import (
    check_git_clean_recovery,
    commit_spec_edits,
    commit_tracking_files,
    create_attempt_branch,
    delete_attempt_branch,
    get_head_commit,
    GitRecoveryFailed,
    keep_blocked_attempt,
    merge_attempt_branch,
    restore_blocked_work,
)
from .prompts import (
    DIFF_CONTENT_MAX,
    build_implementation_prompt,
    build_verification_prompt,
    check_and_trim_prompt,
    classify_failure,
)
from .sessions import (
    IMPL_SESSION_TIMEOUT,
    VERIFY_SESSION_TIMEOUT,
    clean_result_files,
    extract_learnings_from_results,
    get_size_timeouts,
    ModelRejected,
    is_model_rejected,
    is_session_error,
    read_implementation_result,
    read_verification_result,
    run_claude_session,
    usage_tokens,
)
from .specs import (
    execution_order_note,
    find_next_uncompleted_story,
    is_human_story,
    parse_spec_frontmatter,
    parse_stories_from_spec,
    update_spec_checkboxes,
)
from .state import (
    _store_attempt_diff,
    accumulate_token_usage,
    save_state,
    update_state_story,
)
from .supervisor import (
    check_orchestrator_duration,
    handle_control_action,
    pause_file_exists,
    read_control_file,
    signal_supervisor_stop,
    wait_for_pause_removal,
    write_health_snapshot,
)
from .tests_metrics import (
    check_test_mapping_gaps,
    detect_test_command,
    make_fail_fast,
    pre_flight_check,
    run_regression_check,
    update_test_metrics,
    verdict_contradicts_test_evidence,
)
from .utils import log, run_git

# A session that returns without writing its result file did not produce a
# verdict for the story — it says nothing about the story's quality or size, so
# it must not consume a real retry (issue #18). Bounded so a genuinely broken
# environment still terminates.
MAX_NOOP_RETRIES = 3

# Shown in every guarded pause file. The orchestrator clears a pause by itself
# when a skip/split is queued, so removing the file as well is never needed,
# and removing it before the action is queued starts a fresh round of retries
# (issue #23).
PAUSE_RESUME_HELP = (
    "To retry the story: remove this file.\n"
    "To skip or split it instead: queue the action with /kit-tools:execution-status "
    "and do NOT remove this file. The orchestrator clears the pause itself and "
    "applies the action without retrying.\n"
)


TIMEOUT_SIZE_HINT = (
    "  Size is re-read before each attempt: raise `size` in the spec frontmatter, "
    "or add `**Size:** XL` under the story header, to give the next attempt more "
    "time (`verify_timeout` in the config overrides the verify budget)."
)


def _fresh_story(spec_path: str, story_id: str) -> dict | None:
    """The story as the spec file has it now, or None."""
    if not spec_path or not os.path.exists(spec_path):
        return None
    for s in parse_stories_from_spec(spec_path):
        if s["id"] == story_id:
            return s
    return None


def _attempt_size(spec_path: str, story_id: str, config: dict) -> tuple[int, int, str]:
    """(impl_timeout, verify_timeout, size) for the next attempt of a story.

    A story's own `**Size:**` line beats the spec's frontmatter `size`. The
    config's `verify_timeout` overrides the verify budget for every size.
    """
    fresh = _fresh_story(spec_path, story_id)
    override = fresh.get("size") if fresh else None
    impl_timeout, verify_timeout = get_size_timeouts(spec_path, size=override)
    size = override
    if size is None:
        size = "M"
        if spec_path and os.path.exists(spec_path):
            size = str((parse_spec_frontmatter(spec_path) or {}).get("size", "M")).upper()
    verify_override = config.get("verify_timeout")
    if isinstance(verify_override, int) and not isinstance(verify_override, bool) \
            and verify_override > 0:
        verify_timeout = verify_override
    return impl_timeout, verify_timeout, size


def _pause_for_operator(
    story: dict, attempt: int, impl_result: dict, config: dict, state: dict,
    spec_path: str, feature_name: str, spec_key: str | None,
    feature_branch: str, attempt_branch: str,
) -> str:
    """Pause on an implementer `blocked` result (issue #22).

    Only the operator can clear an authorization, credential or paid-action
    block, so retrying just burns attempts and throws away the work each time.
    Instead: keep the attempt's work, pause in every mode, tell the operator
    (desktop notification + supervisor stop, since the supervisor can't
    authorize anything), and on resume retry from the kept work.

    Returns the control-action result after the pause: "abort",
    "stories_updated" (skipped/split), or "retry".
    """
    project_dir = config["project_dir"]
    sid = story["id"]
    reason = str(impl_result.get("blocked_reason") or "").strip()
    action = str(impl_result.get("operator_action") or "").strip()
    log(f"  {sid} is blocked on the operator: {reason[:300]}")
    if action:
        log(f"  Operator action: {action[:300]}")

    kept = keep_blocked_attempt(project_dir, feature_branch, attempt_branch, sid)
    clean_result_files(project_dir)
    failure = reason + (f" Operator action: {action}" if action else "")
    update_state_story(
        state, sid, "blocked", attempt, [f"Attempt {attempt} blocked on the operator: {reason[:200]}"],
        failure[:500], spec_key=spec_key, failure_type="BLOCKED_NEEDS_OPERATOR",
    )
    stories = state["specs"][spec_key]["stories"] if spec_key is not None else state["stories"]
    if kept:
        stories[sid]["blocked_branch"] = kept
    else:
        stories[sid].pop("blocked_branch", None)
    log_event(
        config, "story.blocked", severity="warning", spec=spec_key, story=sid,
        attempt=attempt, reason=reason[:200], operator_action=action[:200],
        kept_branch=kept,
    )

    pause_path = os.path.join(project_dir, "kit_tools", ".pause_execution")
    kept_line = (f"The attempt's work is kept on branch {kept}; the next attempt starts from it.\n"
                 if kept else "")
    try:
        with open(pause_path, "w") as f:
            f.write(
                f"Story {sid} is blocked on you (attempt {attempt}; not counted as a retry).\n"
                f"Blocked on: {reason}\n"
                + (f"What it needs from you: {action}\n" if action else "")
                + kept_line
                + "\nTo continue: give the go-ahead (or the missing piece) in the story's "
                "**Implementation Hints** in the spec, which the next attempt re-reads, then "
                "remove this file. Or queue a skip/split and leave this file in place.\n"
            )
    except OSError:
        pass
    state["status"] = "paused"
    save_state(state, config)
    commit_tracking_files(project_dir, feature_name)
    write_notification(
        config, "execution_paused",
        f"{sid} needs you",
        f"{sid} is blocked on the operator: {reason[:200]}"
        + (f" Needs: {action[:150]}" if action else ""),
        severity="critical",
    )
    signal_supervisor_stop(config, "needs-review")
    wait_for_pause_removal(project_dir, config=config)
    commit_spec_edits(project_dir, spec_path, sid)

    result = "retry"
    control = read_control_file(config)
    if control:
        handled = handle_control_action(control, config, state, spec_path, feature_name, spec_key)
        if handled in ("abort", "stories_updated"):
            result = handled
    if result != "abort":
        state["status"] = "running"
        save_state(state, config)
    return result


def _stop_for_rejected_model(
    config: dict, state: dict, role: str, model: str | None, output: str,
    feature_branch: str, attempt_branch: str,
    story_id: str, attempt: int, spec_key: str | None,
) -> None:
    """Undo the attempt and raise ModelRejected (issue #18).

    A model the CLI doesn't accept fails every session in seconds, so retrying
    only burns the story's attempts. The attempt is not counted and the run
    stops with a message naming the role and model; a relaunch resumes it.
    """
    project_dir = config["project_dir"]
    log(f"  FATAL: the claude CLI rejected the {role} model {model!r}.")
    delete_attempt_branch(project_dir, feature_branch, attempt_branch)
    clean_result_files(project_dir)
    # Un-count the attempt recorded as in_progress before the session started.
    stories = state["specs"][spec_key]["stories"] if spec_key is not None else state["stories"]
    if attempt > 1:
        stories[story_id].update(status="retrying", attempts=attempt - 1)
    else:
        stories.pop(story_id, None)
    state["status"] = "failed"
    save_state(state, config)
    raise ModelRejected(role, model, output[:500])


def execute_spec_stories(
    spec_path: str, feature_name: str, config: dict, state: dict,
    spec_key: str | None = None
) -> dict:
    """Execute all stories in a single feature spec. Returns updated state.

    Args:
        spec_path: Absolute path to the feature spec file.
        feature_name: Feature name for commit messages.
        config: Orchestrator config dict.
        state: Execution state dict.
        spec_key: If set, story state lives under state["specs"][spec_key] (epic mode).
                 If None, story state lives under state["stories"] (single mode).
    """
    project_dir = config["project_dir"]
    mode = config["mode"]
    max_retries = config.get("max_retries")

    # Auto-detect test command once per feature spec execution
    test_command = detect_test_command(project_dir)
    fail_fast_test = make_fail_fast(test_command) if test_command else None
    if test_command:
        log(f"  Detected test command: {test_command}")

    # Compute size-based timeouts and model escalation from spec frontmatter
    impl_timeout, verify_timeout = get_size_timeouts(spec_path)
    if isinstance(config.get("verify_timeout"), int) and config["verify_timeout"] > 0:
        verify_timeout = config["verify_timeout"]
    spec_size = "M"
    if spec_path and os.path.exists(spec_path):
        spec_size = str(parse_spec_frontmatter(spec_path).get("size", "M")).upper()
    if impl_timeout != IMPL_SESSION_TIMEOUT or verify_timeout != VERIFY_SESSION_TIMEOUT:
        log(f"  Story size: {spec_size}, impl timeout: {impl_timeout}s, verify timeout: {verify_timeout}s")

    # Surface a declared story execution order once per spec — the author needs
    # to SEE it was read (a supervisor split can change it mid-run; the walk
    # re-derives order from the spec file each iteration either way).
    order_note = execution_order_note(spec_path)
    if order_note:
        log(f"  {order_note}")

    # Determine which stories_state dict to use for find_next_uncompleted_story
    if spec_key is not None:
        stories_state = state["specs"][spec_key]
    else:
        stories_state = state

    # Track files already warned about for mapping gaps (dedup across stories)
    _warned_mapping_files: set[str] = set()

    while True:
        # Check pause file between stories
        if pause_file_exists(project_dir):
            wait_for_pause_removal(project_dir, config=config)

        # --- Supervisor control file check (between stories) ---
        control = read_control_file(config)
        if control:
            result = handle_control_action(
                control, config, state, spec_path, feature_name, spec_key
            )
            if result == "abort":
                commit_tracking_files(project_dir, feature_name)
                sys.exit(1)
            elif result == "pause":
                wait_for_pause_removal(project_dir, config=config)
            elif result == "stories_updated":
                # Re-derive stories_state after split/skip
                if spec_key is not None:
                    stories_state = state["specs"][spec_key]
                else:
                    stories_state = state
                continue  # Re-enter loop to find next story

        # --- 24h safety net ---
        if check_orchestrator_duration(state):
            state["status"] = "failed"
            save_state(state, config)
            write_notification(
                config, "duration_limit",
                "Orchestrator exceeded 24h limit",
                "Safety net triggered — orchestrator has been running for over 24 hours.",
                severity="critical",
            )
            commit_tracking_files(project_dir, feature_name)
            sys.exit(1)

        # Find next uncompleted story
        story = find_next_uncompleted_story(spec_path, stories_state)
        if not story:
            return state  # All stories done

        # A [HUMAN] story is a step only the operator can do (a live deploy, a
        # paid action, a sign-off). Handing it to the implementer just burned
        # every retry on a refusal (issue #23). Record it and move on; the
        # spec-end step reports it instead of archiving the spec as complete.
        if is_human_story(story):
            log(f"  {story['id']} is a [HUMAN] story — not running it; recorded as awaiting_human.")
            update_state_story(
                state, story["id"], "awaiting_human", 0,
                learnings=["[HUMAN] story: left for the operator, not run autonomously"],
                spec_key=spec_key,
            )
            save_state(state, config)
            log_event(
                config, "story.awaiting_human", spec=spec_key, story=story["id"],
                title=story.get("title", ""),
            )
            continue

        story_state_entry = stories_state.get("stories", {}).get(story["id"], {})
        attempt = story_state_entry.get("attempts", 0)
        feature_branch = config["branch_name"]
        noop_retries = 0  # no-op sessions this story (issue #18); not real attempts
        # Attempt numbers stay cumulative across guarded pauses so the log and
        # state never repeat a number (issue #22); the retry limit counts only
        # the attempts made since the current round started.
        round_base = 0
        last_timeouts = (impl_timeout, verify_timeout)

        while True:
            attempt += 1

            if attempt >= 2:
                log_event(
                    config, "retry.triggered", spec=spec_key, story=story["id"],
                    attempt=attempt, max_attempts=max_retries,
                )

            # Check retry limit
            if max_retries is not None and attempt - round_base > max_retries:
                if mode == "guarded":
                    log(f"Story {story['id']} failed after {max_retries} attempts.")
                    # Pause via the standard, monitorable mechanism — NOT a
                    # blocking stdin read. A detached/tmux orchestrator has no
                    # interactive stdin, and a raw input() is invisible to
                    # /kit-tools:execution-status and the supervisor (they see
                    # status:running + a frozen heartbeat, indistinguishable
                    # from a hang — a run once sat silently parked overnight).
                    # Writing the pause file + paused status + a notification
                    # makes it visible, and a human OR the supervisor can resume
                    # it (remove .pause_execution) or intervene with a control
                    # action (skip/split), honored below.
                    log("Guarded mode: pausing for review (retries exhausted).")
                    pause_path = os.path.join(project_dir, "kit_tools", ".pause_execution")
                    try:
                        with open(pause_path, "w") as f:
                            f.write(
                                f"Guarded mode: story {story['id']} exhausted "
                                f"{max_retries} retries.\n{PAUSE_RESUME_HELP}"
                            )
                    except OSError:
                        pass
                    state["status"] = "paused"
                    save_state(state, config)
                    commit_tracking_files(project_dir, feature_name)
                    write_notification(
                        config, "execution_paused",
                        f"Guarded pause: {story['id']} retries exhausted",
                        f"Story {story['id']} failed {max_retries} attempts. "
                        f"Remove .pause_execution to retry it, OR queue a skip/split "
                        f"and leave the pause file in place (not both).",
                        severity="warning",
                    )
                    wait_for_pause_removal(project_dir, config=config)
                    commit_spec_edits(project_dir, spec_path, story["id"])
                    # On resume, honor any supervisor control action written
                    # while paused (skip/split/pause/abort).
                    control = read_control_file(config)
                    if control:
                        result = handle_control_action(
                            control, config, state, spec_path, feature_name, spec_key
                        )
                        if result == "abort":
                            commit_tracking_files(project_dir, feature_name)
                            clean_result_files(project_dir)
                            sys.exit(1)
                        if result == "stories_updated":
                            # Story was skipped/split — leave the attempt loop so
                            # the per-story loop re-derives and picks the next.
                            # The pause is over either way: don't leave the run
                            # reporting "paused" while it carries on (issue #23).
                            if spec_key is not None:
                                stories_state = state["specs"][spec_key]
                            else:
                                stories_state = state
                            state["status"] = "running"
                            save_state(state, config)
                            break
                    state["status"] = "running"
                    save_state(state, config)
                    # A new round of retries. The attempt that tripped the
                    # limit was never run, so it becomes this round's first.
                    round_base = attempt - 1
                    attempt -= 1
                    continue
                else:
                    log(f"Story {story['id']} exceeded max retries ({max_retries}). Stopping.")
                    state["status"] = "failed"
                    update_state_story(
                        state, story["id"], "failed", attempt - 1,
                        failure=f"Exceeded max retries ({max_retries})",
                        spec_key=spec_key
                    )
                    save_state(state, config)
                    write_notification(
                        config, "story_failed",
                        f"Story {story['id']} failed",
                        f"{story['id']}: {story['title']} exceeded {max_retries} retries",
                        severity="critical",
                    )
                    commit_tracking_files(project_dir, feature_name)
                    clean_result_files(project_dir)
                    sys.exit(1)

            # Clean result files before each attempt
            clean_result_files(project_dir)

            # Re-read the story every attempt, so hints the operator added
            # while the run was paused (issue #22) reach the next attempt.
            # Same for size: a size raised in the spec (or a per-story
            # `**Size:**` line) applies without a restart (issue #20).
            _fresh = _fresh_story(spec_path, story["id"])
            if _fresh:
                story = {**story, **{k: _fresh[k] for k in
                                     ("title", "description", "hints", "criteria",
                                      "criteria_text", "size")}}
            impl_timeout, verify_timeout, spec_size = _attempt_size(
                spec_path, story["id"], config
            )
            if (impl_timeout, verify_timeout) != last_timeouts:
                if last_timeouts is not None:
                    log(f"  Size for {story['id']} is now {spec_size}: impl timeout "
                        f"{impl_timeout}s, verify timeout {verify_timeout}s")
                last_timeouts = (impl_timeout, verify_timeout)

            # --- Pre-flight checks (first attempt only) ---
            if attempt == 1:
                pre_flight_check(story, config, state, spec_key)
                save_state(state, config)

            # --- Capture pre-attempt HEAD for unambiguous diffs ---
            pre_attempt_head = get_head_commit(project_dir)

            # --- Create attempt branch ---
            attempt_branch = create_attempt_branch(
                project_dir, feature_branch, story["id"], attempt
            )
            # Continue from a blocked attempt's kept work (issue #22).
            _kept = stories_state.get("stories", {}).get(story["id"], {}).get("blocked_branch")
            if _kept:
                restore_blocked_work(project_dir, _kept)
                stories_state["stories"][story["id"]].pop("blocked_branch", None)

            # --- Implementation session ---
            log(f"Implementing {story['id']}: {story['title']} (attempt {attempt})...")
            update_state_story(state, story["id"], "in_progress", attempt, spec_key=spec_key)
            save_state(state, config)
            write_health_snapshot(config, state, story["id"], attempt, event="attempt_start")

            prompt = build_implementation_prompt(
                story, config, state, attempt,
                feature_name=feature_name, spec_path=spec_path, spec_key=spec_key
            )
            prompt = check_and_trim_prompt(prompt, "implementation")

            # Estimate input tokens
            prompt_chars = len(prompt)
            models = get_model_config(config)
            base_impl_model = models["implementer"]
            impl_model = base_impl_model
            # get_model_config() guarantees a fully-normalized {to, on_attempt,
            # sizes} dict here (never a bare string, never missing keys) — index
            # directly rather than re-defaulting, so this trusts one source of
            # truth for the policy instead of silently disagreeing with it.
            esc_policy = models["escalation"]
            if attempt >= esc_policy["on_attempt"] and spec_size in esc_policy["sizes"]:
                impl_model = esc_policy["to"]
                if impl_model != base_impl_model:
                    log(f"  Escalating to {impl_model} for retry of size-{spec_size} story")
                    log_event(
                        config, "model.escalated", spec=spec_key, story=story["id"],
                        from_model=base_impl_model, to_model=impl_model,
                        reason="retry-large-spec", spec_size=spec_size, attempt=attempt,
                    )
            log(f"  Session timeout: {impl_timeout}s (implementation, model={impl_model})")
            log_event(
                config, "story.implement.started", spec=spec_key, story=story["id"],
                actor={"kind": "agent", "id": "story-implementer", "model": impl_model},
                attempt=attempt, spec_size=spec_size,
            )
            impl_session = run_claude_session(
                prompt, project_dir, timeout=impl_timeout, model=impl_model
            )
            impl_output = impl_session.output
            output_chars = len(impl_output)
            if is_model_rejected(impl_output):
                _stop_for_rejected_model(
                    config, state, "implementer", impl_model, impl_output,
                    feature_branch, attempt_branch, story["id"], attempt, spec_key,
                )

            state["sessions"]["total"] += 1
            state["sessions"]["implementation"] += 1
            # Track token estimates (chars//4) and, when the CLI reported them,
            # the REAL measured tokens/cost — kept in separate state slots.
            token_est = state.setdefault("token_estimates", {"input": 0, "output": 0})
            token_est["input"] += prompt_chars // 4
            token_est["output"] += output_chars // 4
            real_in, real_out = usage_tokens(impl_session.usage)
            accumulate_token_usage(state, real_in, real_out, impl_session.cost_usd)
            log(f"  Session tokens: ~{prompt_chars // 4000}k input, ~{output_chars // 4000}k output")
            log_event(
                config, "session.metrics", spec=spec_key, story=story["id"],
                phase="implement", model=impl_model, attempt=attempt,
                tokens_input=real_in, tokens_output=real_out,
                cost_usd=impl_session.cost_usd,
                token_estimate_input=prompt_chars // 4,
                token_estimate_output=output_chars // 4,
            )
            save_state(state, config)

            # Check for session errors
            if impl_output.startswith("SESSION_ERROR_PERMANENT:"):
                f_type = classify_failure(impl_output, None, None)
                log(f"  Permanent session error [{f_type}]: {impl_output[:200]}")
                learnings = [f"Permanent error: {impl_output[:200]}"]
                log_story_failure(story, attempt, config, impl_output[:500], learnings)
                delete_attempt_branch(project_dir, feature_branch, attempt_branch)
                clean_result_files(project_dir)
                # In guarded mode a "permanent" error (e.g. `claude` not found)
                # is usually operator-fixable — install the CLI,
                # correct config, then resume. Hard-exiting bypassed guarded
                # mode's whole point (issue #15). Pause for review via the
                # standard monitorable mechanism instead; autonomous mode still
                # fails terminally.
                if mode == "guarded":
                    update_state_story(
                        state, story["id"], "retrying", attempt, learnings, impl_output[:500],
                        spec_key=spec_key, failure_type=f_type
                    )
                    log_event(
                        config, "story.implement.failed", severity="critical",
                        spec=spec_key, story=story["id"], attempt=attempt,
                        failure_type=f_type, permanent=True, reason=impl_output[:200],
                    )
                    log("Guarded mode: pausing for review (permanent session error).")
                    pause_path = os.path.join(project_dir, "kit_tools", ".pause_execution")
                    try:
                        with open(pause_path, "w") as f:
                            f.write(
                                f"Guarded mode: story {story['id']} hit a permanent "
                                f"session error:\n{impl_output[:500]}\n\nFix the cause "
                                f"(e.g. install/PATH the CLI) first.\n{PAUSE_RESUME_HELP}"
                            )
                    except OSError:
                        pass
                    state["status"] = "paused"
                    save_state(state, config)
                    commit_tracking_files(project_dir, feature_name)
                    write_notification(
                        config, "execution_paused",
                        f"Guarded pause: {story['id']} permanent error",
                        f"{story['id']}: {impl_output[:200]} — remove .pause_execution to "
                        f"retry after fixing, or send a skip/split control action.",
                        severity="critical",
                    )
                    wait_for_pause_removal(project_dir, config=config)
                    # On resume, honor any supervisor control action written
                    # while paused (skip/split/abort).
                    control = read_control_file(config)
                    if control:
                        result = handle_control_action(
                            control, config, state, spec_path, feature_name, spec_key
                        )
                        if result == "abort":
                            commit_tracking_files(project_dir, feature_name)
                            clean_result_files(project_dir)
                            sys.exit(1)
                        if result == "stories_updated":
                            if spec_key is not None:
                                stories_state = state["specs"][spec_key]
                            else:
                                stories_state = state
                            state["status"] = "running"
                            save_state(state, config)
                            break
                    state["status"] = "running"
                    save_state(state, config)
                    round_base = attempt  # Fresh round of retries after the fix
                    continue
                update_state_story(
                    state, story["id"], "failed", attempt, learnings, impl_output[:500],
                    spec_key=spec_key, failure_type=f_type
                )
                state["status"] = "failed"
                save_state(state, config)
                log_event(
                    config, "story.implement.failed", severity="critical",
                    spec=spec_key, story=story["id"], attempt=attempt,
                    failure_type=f_type, permanent=True, reason=impl_output[:200],
                )
                write_notification(
                    config, "story_failed",
                    f"Story {story['id']} permanent error",
                    f"{story['id']}: {impl_output[:200]}",
                    severity="critical",
                )
                sys.exit(1)

            if impl_output.startswith("SESSION_ERROR:"):
                f_type = classify_failure(impl_output, None, None)
                log(f"  Implementation session error [{f_type}]: {impl_output[:200]}")
                if f_type == "TIMEOUT_IMPL":
                    log(TIMEOUT_SIZE_HINT)
                learnings = [f"Session error: {impl_output[:200]}"]
                log_story_failure(story, attempt, config, impl_output[:500], learnings)
                update_state_story(
                    state, story["id"], "retrying", attempt, learnings, impl_output[:500],
                    spec_key=spec_key, failure_type=f_type
                )
                save_state(state, config)
                log_event(
                    config, "story.implement.failed", severity="warning",
                    spec=spec_key, story=story["id"], attempt=attempt,
                    failure_type=f_type, permanent=False, reason=impl_output[:200],
                )
                # Delete the failed attempt branch (no diff to capture on session error)
                delete_attempt_branch(project_dir, feature_branch, attempt_branch)
                clean_result_files(project_dir)
                continue

            # --- Read implementation result from file ---
            impl_result, impl_error = read_implementation_result(project_dir)
            if impl_error:
                # No result file means the agent never delivered its contract —
                # either it no-op'd/hallucinated a completion, or it ended its
                # turn with a long test run still in flight. Neither says
                # anything about the story, so retry WITHOUT charging an attempt
                # (issue #18). Gate on the missing file, not token counts: a
                # session that does nothing still reports nonzero output tokens.
                if noop_retries < MAX_NOOP_RETRIES:
                    noop_retries += 1
                    log(f"  Implementation session produced no result file "
                        f"(no-op {noop_retries}/{MAX_NOOP_RETRIES}, "
                        f"output_tokens={real_out}) — retrying without consuming "
                        f"attempt {attempt}.")
                    log_event(
                        config, "story.implement.noop", severity="warning",
                        spec=spec_key, story=story["id"], attempt=attempt,
                        failure_type="SESSION_NOOP", reason=str(impl_error)[:200],
                    )
                    delete_attempt_branch(project_dir, feature_branch, attempt_branch)
                    clean_result_files(project_dir)
                    attempt -= 1  # the loop head will re-increment
                    continue
                log(f"  Implementation result: {impl_error}")
            log_event(
                config, "story.implement.completed", spec=spec_key, story=story["id"],
                attempt=attempt,
                status=(impl_result or {}).get("status", "unknown"),
                has_result=impl_result is not None,
            )

            # --- Blocked on the operator: pause now, don't burn retries (#22) ---
            if impl_result and impl_result.get("status") == "blocked":
                outcome = _pause_for_operator(
                    story, attempt, impl_result, config, state, spec_path,
                    feature_name, spec_key, feature_branch, attempt_branch,
                )
                if outcome == "abort":
                    commit_tracking_files(project_dir, feature_name)
                    clean_result_files(project_dir)
                    sys.exit(1)
                if outcome == "stories_updated":
                    stories_state = state["specs"][spec_key] if spec_key is not None else state
                    break
                round_base += 1  # a blocked attempt isn't charged to the retry limit
                continue

            # --- Get files changed from git (for verifier) ---
            git_files_result = run_git(
                ["diff", "--name-only", f"{pre_attempt_head}..HEAD"], project_dir
            )
            files_changed_from_git = git_files_result.stdout.strip() if git_files_result.returncode == 0 else ""

            # --- Check test mapping gaps (informational, deduped across stories) ---
            check_test_mapping_gaps(files_changed_from_git, project_dir, _warned_mapping_files)

            # --- Get diff stat (for verifier) ---
            diff_stat_result = run_git(
                ["diff", "--stat", f"{pre_attempt_head}..HEAD"], project_dir
            )
            diff_stat = diff_stat_result.stdout.strip() if diff_stat_result.returncode == 0 else ""

            # --- Capture inline diff content (for verifier) ---
            diff_content_result = run_git(
                ["diff", f"{pre_attempt_head}..HEAD"], project_dir
            )
            raw_diff = diff_content_result.stdout.strip() if diff_content_result.returncode == 0 else ""
            if len(raw_diff) <= DIFF_CONTENT_MAX:
                diff_content = raw_diff
            else:
                diff_content = (
                    f"[Diff truncated — {len(raw_diff)} chars exceeds {DIFF_CONTENT_MAX} limit. "
                    f"Use the Read tool to examine full files.]\n\n"
                    f"Diff stat:\n{diff_stat}"
                )

            # --- Verification session ---
            log(f"  Verifying {story['id']}...")
            verify_prompt = build_verification_prompt(
                story, config, files_changed_from_git,
                diff_stat=diff_stat, test_command=fail_fast_test, spec_path=spec_path,
                diff_content=diff_content
            )
            verify_prompt = check_and_trim_prompt(verify_prompt, "verification")

            verify_prompt_chars = len(verify_prompt)
            verify_model = get_model_config(config)["verifier"]
            log(f"  Session timeout: {verify_timeout}s (verification, model={verify_model})")
            verify_session = run_claude_session(
                verify_prompt, project_dir, timeout=verify_timeout, model=verify_model
            )
            verify_output = verify_session.output
            verify_output_chars = len(verify_output)
            if is_model_rejected(verify_output):
                _stop_for_rejected_model(
                    config, state, "verifier", verify_model, verify_output,
                    feature_branch, attempt_branch, story["id"], attempt, spec_key,
                )

            state["sessions"]["total"] += 1
            state["sessions"]["verification"] += 1
            token_est["input"] += verify_prompt_chars // 4
            token_est["output"] += verify_output_chars // 4
            v_real_in, v_real_out = usage_tokens(verify_session.usage)
            accumulate_token_usage(state, v_real_in, v_real_out, verify_session.cost_usd)
            log(f"  Session tokens: ~{verify_prompt_chars // 4000}k input, ~{verify_output_chars // 4000}k output")
            log_event(
                config, "session.metrics", spec=spec_key, story=story["id"],
                phase="verify", model=verify_model, attempt=attempt,
                tokens_input=v_real_in, tokens_output=v_real_out,
                cost_usd=verify_session.cost_usd,
                token_estimate_input=verify_prompt_chars // 4,
                token_estimate_output=verify_output_chars // 4,
            )
            save_state(state, config)

            # --- Check for verification session errors ---
            if is_session_error(verify_output):
                f_type = classify_failure("", verify_output, None)
                log(f"  Verification session error [{f_type}]: {verify_output[:200]}")
                if f_type == "TIMEOUT_VERIFY":
                    log(TIMEOUT_SIZE_HINT)
                log_event(
                    config, "story.verify.error", severity="warning",
                    spec=spec_key, story=story["id"], attempt=attempt,
                    failure_type=f_type, reason=verify_output[:200],
                )
                learnings = extract_learnings_from_results(impl_result, None)
                learnings.append(f"Verify session error: {verify_output[:200]}")
                log_story_failure(story, attempt, config, verify_output[:500], learnings)
                update_state_story(
                    state, story["id"], "retrying", attempt,
                    learnings, verify_output[:500], spec_key=spec_key,
                    failure_type=f_type
                )
                save_state(state, config)
                attempt_diff = delete_attempt_branch(project_dir, feature_branch, attempt_branch)
                _store_attempt_diff(state, story["id"], attempt_diff, spec_key)
                save_state(state, config)
                clean_result_files(project_dir)
                continue

            # --- Read verification result from file ---
            verdict, verify_error = read_verification_result(project_dir)

            # Record test metrics regardless of verdict outcome
            if verdict:
                update_test_metrics(project_dir, verdict, story["id"])

            if verify_error:
                # No verification result file means the verifier produced no
                # verdict (e.g. it correctly refused to fabricate one for an
                # empty attempt, or the session no-op'd). That is not a story
                # failure — retry WITHOUT charging an attempt, bounded (issue
                # #18).
                if noop_retries < MAX_NOOP_RETRIES:
                    noop_retries += 1
                    log(f"  Verification session produced no result file "
                        f"(no-op {noop_retries}/{MAX_NOOP_RETRIES}, "
                        f"output_tokens={v_real_out}) — retrying without "
                        f"consuming attempt {attempt}.")
                    log_event(
                        config, "story.verify.noop", severity="warning",
                        spec=spec_key, story=story["id"], attempt=attempt,
                        failure_type="SESSION_NOOP", reason=str(verify_error)[:200],
                    )
                    delete_attempt_branch(project_dir, feature_branch, attempt_branch)
                    clean_result_files(project_dir)
                    attempt -= 1  # the loop head will re-increment
                    continue
                # Result file missing or invalid — treat as retryable failure
                log(f"  Verification result error: {verify_error}")
                log_event(
                    config, "story.verify.error", severity="warning",
                    spec=spec_key, story=story["id"], attempt=attempt,
                    failure_type="VERIFY_RESULT_INVALID", reason=str(verify_error)[:200],
                )
                learnings = extract_learnings_from_results(impl_result, None)
                log_story_failure(story, attempt, config, verify_error, learnings)
                update_state_story(
                    state, story["id"], "retrying", attempt,
                    learnings, verify_error, spec_key=spec_key
                )
                save_state(state, config)
                # Capture diff as retry context, then delete attempt branch
                attempt_diff = delete_attempt_branch(project_dir, feature_branch, attempt_branch)
                _store_attempt_diff(state, story["id"], attempt_diff, spec_key)
                save_state(state, config)
                clean_result_files(project_dir)
                continue

            # --- Cross-check the verdict against the verifier's own evidence ---
            # A pass verdict that contradicts the instrumented test results the
            # verifier itself reported is not trustworthy: override it to a fail
            # so it is retried rather than merged (issue #13).
            evidence_conflict = verdict_contradicts_test_evidence(verdict)
            if evidence_conflict:
                log(f"  Verifier returned '{verdict['verdict']}' but {evidence_conflict} "
                    f"— overriding to fail.")
                log_event(
                    config, "story.verify.evidence_conflict", severity="warning",
                    spec=spec_key, story=story["id"], attempt=attempt,
                    original_verdict=verdict["verdict"], reason=evidence_conflict[:200],
                )
                verdict["verdict"] = "fail"
                _rec = verdict.get("recommendations") or ""
                verdict["recommendations"] = (
                    f"Verdict overridden to fail: {evidence_conflict}. "
                    f"Re-run and ensure the required tests actually pass. {_rec}"
                ).strip()

            if verdict["verdict"] in ("pass", "pass_with_warnings"):
                learnings = extract_learnings_from_results(impl_result, verdict)
                verdict_warnings = verdict.get("warnings", []) if verdict["verdict"] == "pass_with_warnings" else []
                if verdict_warnings:
                    log(f"  {story['id']} PASSED with {len(verdict_warnings)} warnings (attempt {attempt})")
                else:
                    log(f"  {story['id']} PASSED (attempt {attempt})")
                log_event(
                    config, "story.verify.passed", spec=spec_key, story=story["id"],
                    actor={"kind": "agent", "id": "story-verifier", "model": verify_model},
                    attempt=attempt, verdict=verdict["verdict"],
                    warnings_count=len(verdict_warnings),
                )
                # Merge attempt branch into feature branch
                log_event(
                    config, "merge.attempted", spec=spec_key, story=story["id"],
                    attempt=attempt, target_branch=feature_branch,
                    attempt_branch=attempt_branch,
                )
                merge_ok = merge_attempt_branch(project_dir, feature_branch, attempt_branch)
                if not merge_ok:
                    log(f"  Merge conflict — aborting merge, will retry implementation.")
                    log_event(
                        config, "merge.failed", severity="warning",
                        spec=spec_key, story=story["id"], attempt=attempt,
                        target_branch=feature_branch, reason="conflict",
                    )
                    # warn-only: the stuck-state check right below raises if
                    # the abort didn't actually clean up.
                    run_git(["merge", "--abort"], project_dir, warn=True)
                    is_clean, stuck = check_git_clean_recovery(project_dir)
                    if not is_clean:
                        raise GitRecoveryFailed(
                            f"`git merge --abort` did not clean up after merge conflict — repo stuck in {stuck} state. "
                            f"Cannot safely retry. Manual intervention required: cd {project_dir} && git status"
                        )
                    log_event(
                        config, "recovery.succeeded", spec=spec_key, story=story["id"],
                        attempt=attempt, recovered_from="merge_conflict",
                    )
                    learnings.append("Merge conflict on attempt branch — retry with fresh approach")
                    log_story_failure(story, attempt, config, "Merge conflict", learnings)
                    update_state_story(
                        state, story["id"], "retrying", attempt,
                        learnings, "Merge conflict", spec_key=spec_key
                    )
                    save_state(state, config)
                    attempt_diff = delete_attempt_branch(project_dir, feature_branch, attempt_branch)
                    _store_attempt_diff(state, story["id"], attempt_diff, spec_key)
                    save_state(state, config)
                    clean_result_files(project_dir)
                    continue
                # Best-effort: the result commit is research provenance (which
                # code this spec produced), never allowed to break the merge.
                try:
                    merge_head = get_head_commit(project_dir)
                except Exception:
                    merge_head = None
                log_event(
                    config, "merge.landed", spec=spec_key, story=story["id"],
                    attempt=attempt, target_branch=feature_branch, verified=True,
                    commit=merge_head,
                )
                # Run cross-story regression check
                reg_passed, reg_msg = run_regression_check(
                    project_dir, state, story["id"], fail_fast_test, spec_key
                )
                if not reg_passed:
                    log(f"  REGRESSION detected after merging {story['id']}!")
                    log(f"  {reg_msg[:300]}")
                    # Revert the merge to keep feature branch clean
                    if not merge_head:
                        merge_head = get_head_commit(project_dir)
                    # warn-only: the returncode is inspected manually below,
                    # escalating to GitRecoveryFailed with remediation steps.
                    revert_result = run_git(["revert", "--no-edit", merge_head], project_dir, warn=True)
                    if revert_result.returncode != 0:
                        # Revert itself failed — most likely a conflict during revert.
                        # Check whether the repo is stuck or whether revert failed
                        # for a non-conflict reason. Either way, don't proceed.
                        is_clean, stuck = check_git_clean_recovery(project_dir)
                        if not is_clean:
                            raise GitRecoveryFailed(
                                f"`git revert` conflicted on {merge_head[:8]} — repo stuck in {stuck} state. "
                                f"Manual intervention required: cd {project_dir} && git status, "
                                f"resolve conflicts, then `git revert --continue` or `git revert --abort`."
                            )
                        raise GitRecoveryFailed(
                            f"`git revert {merge_head[:8]}` failed (exit {revert_result.returncode}) "
                            f"but repo is not stuck: {revert_result.stderr.strip()[:200]}. "
                            f"Manual review required."
                        )
                    log(f"  Reverted merge commit {merge_head[:8]}")
                    # A regression is a RETRYABLE failure, like every other gate
                    # in this loop — not a terminal one. Through 2.9.x this path
                    # called sys.exit(1) instead, which burned the entire guarded
                    # retry budget on the first failure and tripped the
                    # `orchestrator-exited` supervisor stop in entry.py's finally
                    # block. One flaky cross-story test therefore ended the whole
                    # run rather than costing a single attempt. Falling through to
                    # `continue` hands control back to the retry-limit check at the
                    # top of the loop, which already does the right thing once
                    # retries are genuinely exhausted: pause for review in guarded
                    # mode, fail terminally in autonomous.
                    #
                    # Deliberately NOT setting state["status"] = "failed" here —
                    # the story is still in flight, and a "failed" run status mid
                    # retry misreports the run to /kit-tools:execution-status.
                    learnings.append(f"Regression after merge: {reg_msg[:200]}")
                    log_story_failure(
                        story, attempt, config, f"Regression: {reg_msg[:500]}", learnings
                    )
                    update_state_story(
                        state, story["id"], "retrying", attempt,
                        learnings,
                        f"Regression detected: {reg_msg[:500]}",
                        spec_key=spec_key, failure_type="REGRESSION"
                    )
                    save_state(state, config)
                    log_event(
                        config, "regression.detected", severity="warning",
                        spec=spec_key, story=story["id"], attempt=attempt,
                        reason=reg_msg[:200], retrying=True,
                    )
                    write_notification(
                        config, "regression_detected",
                        f"Regression detected after {story['id']}",
                        f"{story['id']}: {reg_msg[:200]} — merge reverted, "
                        f"retrying (attempt {attempt}).",
                        severity="warning",
                    )
                    # The same cleanup every other retryable failure performs:
                    # capture the attempt diff as retry context, then delete the
                    # attempt branch. The old terminal path did neither, so
                    # omitting them now would leak one branch per regression and
                    # deprive the next attempt of the diff it learns from.
                    attempt_diff = delete_attempt_branch(
                        project_dir, feature_branch, attempt_branch
                    )
                    _store_attempt_diff(state, story["id"], attempt_diff, spec_key)
                    save_state(state, config)
                    clean_result_files(project_dir)
                    write_health_snapshot(
                        config, state, story["id"], attempt, event="attempt_failed"
                    )
                    continue
                elif "Skipped" not in reg_msg:
                    log(f"  Regression check: {reg_msg}")

                # Persist result_commit only now that the merge has survived the
                # regression gate — writing it right after merge.landed would
                # leave a stale value (pointing at a since-reverted commit) on
                # the regression/revert/retry path above. Best-effort:
                # research provenance must never break the merge.
                if merge_head:
                    try:
                        if spec_key is not None:
                            state["specs"][spec_key]["result_commit"] = merge_head
                        else:
                            state["result_commit"] = merge_head
                    except Exception:
                        pass

                # Update feature spec checkboxes on the feature branch
                if update_spec_checkboxes(spec_path, story["id"]):
                    log(f"  Updated feature spec checkboxes for {story['id']}")
                    run_git(["add", spec_path], project_dir, warn=True)
                    # check=True raises: an uncommitted spec edit left behind
                    # here is exactly the dirty-tracked-file trigger behind the
                    # 2.6.4 silent-merge loss — fail loudly at the proximate
                    # cause instead of one story later.
                    run_git(
                        ["commit", "-m", f"chore({feature_name}): mark {story['id']} criteria complete"],
                        project_dir, check=True
                    )
                # Store files_changed for regression detection
                changed_file_list = [f.strip() for f in files_changed_from_git.split("\n") if f.strip()]
                log_story_success(story, attempt, config, learnings, feature_name=feature_name)
                update_state_story(
                    state, story["id"], "completed", attempt, learnings,
                    spec_key=spec_key, warnings=verdict_warnings,
                    files_changed=changed_file_list
                )
                save_state(state, config)
                log_event(
                    config, "story.completed", spec=spec_key, story=story["id"],
                    attempt=attempt, warnings_count=len(verdict_warnings),
                    files_changed_count=len(changed_file_list),
                )
                write_notification(
                    config, "story_complete",
                    f"Story {story['id']} passed",
                    f"{story['id']}: {story['title']} (attempt {attempt})",
                    severity="info",
                )
                clean_result_files(project_dir)
                write_health_snapshot(config, state, story["id"], attempt, event="story_passed")
                break  # Move to next story
            else:
                failure_details = verdict.get("recommendations", "Verification failed")
                learnings = extract_learnings_from_results(impl_result, verdict)
                f_type = classify_failure("", verify_output, verdict)
                log(f"  {story['id']} FAILED verification (attempt {attempt}) [{f_type}]")
                log(f"  Reason: {str(failure_details)[:200]}")
                log_event(
                    config, "story.verify.rejected", severity="warning",
                    spec=spec_key, story=story["id"],
                    actor={"kind": "agent", "id": "story-verifier", "model": verify_model},
                    attempt=attempt, failure_type=f_type,
                    has_feedback=bool(verdict.get("recommendations")),
                    reason=str(failure_details)[:200],
                )
                log_story_failure(story, attempt, config, str(failure_details), learnings)
                update_state_story(
                    state, story["id"], "retrying", attempt,
                    learnings, str(failure_details), spec_key=spec_key,
                    failure_type=f_type
                )
                save_state(state, config)
                # Capture diff as retry context, then delete attempt branch
                attempt_diff = delete_attempt_branch(project_dir, feature_branch, attempt_branch)
                _store_attempt_diff(state, story["id"], attempt_diff, spec_key)
                save_state(state, config)
                clean_result_files(project_dir)
                write_health_snapshot(config, state, story["id"], attempt, event="attempt_failed")
                # Loop continues to next attempt

    return state


