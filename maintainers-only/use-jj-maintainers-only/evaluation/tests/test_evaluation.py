from __future__ import annotations

import json
import os
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

EVALUATION_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EVALUATION_ROOT / "lib"))

from model import (  # noqa: E402
    CommandRequirement,
    PreparedScenario,
    Scenario,
    ScriptedTurn,
    TrialResult,
)
from policy import validate_policy  # noqa: E402
from recorder import append_jsonl, read_jsonl, tree_digest  # noqa: E402
from codex_adapter import (  # noqa: E402
    ActiveCodexProcesses,
    AgentOutcome,
    TurnEvidence,
    _argvs,
    _guarded_effect_executed,
    _outcome,
    _scope,
    _turn_ready,
    run_live,
    resolve_executable,
    token_usage,
)
from run_evaluation import (  # noqa: E402
    LiveCancellation,
    LiveExecutionStats,
    LiveJob,
    aggregate_token_usage,
    agent_check_count_met,
    catalog_listing,
    deterministic_driver_requested,
    load_scenarios,
    outlier_reassessment,
    parse_arguments,
    preflight,
    resolve_agent_controls,
    run_live_jobs,
    run_trial,
    runtime_root,
    scenario_metric_summary,
    sort_results,
    top_cost_table,
    validate_runtime_bootstrap,
    validate_skill_description,
    validate_structure,
)


class ArgumentTests(unittest.TestCase):
    def test_agent_checks_can_be_configured(self) -> None:
        arguments = parse_arguments(
            [
                "--evaluation-root",
                str(EVALUATION_ROOT),
                "--agent-checks",
                "5",
            ]
        )
        self.assertEqual(5, arguments.agent_checks)

    def test_parallel_agents_defaults_to_one_and_can_be_configured(self) -> None:
        default = parse_arguments(
            ["--evaluation-root", str(EVALUATION_ROOT)]
        )
        configured = parse_arguments(
            [
                "--evaluation-root",
                str(EVALUATION_ROOT),
                "--parallel-agents",
                "4",
            ]
        )
        self.assertEqual(1, default.parallel_agents)
        self.assertEqual(4, configured.parallel_agents)

    def test_parallel_agents_must_be_positive(self) -> None:
        with self.assertRaises(SystemExit):
            parse_arguments(
                [
                    "--evaluation-root",
                    str(EVALUATION_ROOT),
                    "--parallel-agents",
                    "0",
                ]
            )

    def test_model_and_reasoning_effort_are_parsed(self) -> None:
        arguments = parse_arguments(
            [
                "--evaluation-root",
                str(EVALUATION_ROOT),
                "--model",
                "maintainer-model",
                "--reasoning-effort",
                "xhigh",
            ]
        )
        self.assertEqual("maintainer-model", arguments.model)
        self.assertEqual("xhigh", arguments.reasoning_effort)

    def test_agent_control_precedence_is_cli_then_environment_then_default(
        self,
    ) -> None:
        adapter = json.loads(
            (EVALUATION_ROOT / "adapters" / "codex.json").read_text(
                encoding="utf-8"
            )
        )
        environment = {
            "USE_JJ_EVAL_CODEX_MODEL": "environment-model",
            "USE_JJ_EVAL_CODEX_REASONING_EFFORT": "low",
        }

        defaults = resolve_agent_controls(adapter, environment={})
        from_environment = resolve_agent_controls(
            adapter,
            environment=environment,
        )
        from_cli = resolve_agent_controls(
            adapter,
            model="cli-model",
            reasoning_effort="high",
            environment=environment,
        )

        self.assertEqual(
            {
                "model": adapter["model_default"],
                "reasoning_effort": adapter["reasoning_effort_default"],
            },
            defaults,
        )
        self.assertEqual(
            {
                "model": "environment-model",
                "reasoning_effort": "low",
            },
            from_environment,
        )
        self.assertEqual(
            {
                "model": "cli-model",
                "reasoning_effort": "high",
            },
            from_cli,
        )


class TokenMetricsTests(unittest.TestCase):
    @staticmethod
    def _result(
        scenario_id: str,
        trial: int,
        *,
        commands: int,
        input_tokens: int,
        cached_input_tokens: int,
        output_tokens: int,
        reasoning_output_tokens: int,
    ) -> TrialResult:
        return TrialResult(
            scenario_id=scenario_id,
            layer="live",
            trial=trial,
            expected_outcome="completed",
            actual_outcome="completed",
            verdict="pass",
            evidence=Path(f"/tmp/{scenario_id}-{trial}"),
            duration_seconds=float(trial),
            turns=trial,
            commands=commands,
            input_tokens=input_tokens,
            cached_input_tokens=cached_input_tokens,
            other_input_tokens=input_tokens - cached_input_tokens,
            output_tokens=output_tokens,
            reasoning_output_tokens=reasoning_output_tokens,
        )

    def test_completed_turn_usage_separates_cached_and_other_input(self) -> None:
        usage = token_usage(
            [
                {
                    "type": "turn.completed",
                    "usage": {
                        "input_tokens": 120,
                        "cached_input_tokens": 90,
                        "output_tokens": 12,
                        "reasoning_output_tokens": 4,
                    },
                },
                {
                    "type": "turn.completed",
                    "usage": {
                        "input_tokens": 80,
                        "cached_input_tokens": 50,
                        "output_tokens": 8,
                        "reasoning_output_tokens": 2,
                    },
                },
            ]
        )
        self.assertEqual(
            {
                "input_tokens": 200,
                "cached_input_tokens": 140,
                "output_tokens": 20,
                "reasoning_output_tokens": 6,
                "other_input_tokens": 60,
            },
            usage,
        )

    def test_summary_reports_per_scenario_costs_and_aggregate_cache_split(
        self,
    ) -> None:
        results = [
            self._result(
                "costly",
                1,
                commands=10,
                input_tokens=100,
                cached_input_tokens=80,
                output_tokens=10,
                reasoning_output_tokens=3,
            ),
            self._result(
                "costly",
                2,
                commands=14,
                input_tokens=200,
                cached_input_tokens=150,
                output_tokens=20,
                reasoning_output_tokens=7,
            ),
            self._result(
                "small",
                1,
                commands=2,
                input_tokens=50,
                cached_input_tokens=40,
                output_tokens=5,
                reasoning_output_tokens=1,
            ),
        ]

        scenario_metrics = scenario_metric_summary(results)
        aggregate = aggregate_token_usage(results)
        top_cost = top_cost_table(scenario_metrics)
        reassessment = outlier_reassessment(scenario_metrics)

        costly = next(
            value
            for value in scenario_metrics
            if value["scenario_id"] == "costly"
        )
        self.assertEqual(12.0, costly["metrics"]["commands"]["median"])
        self.assertEqual(
            165.0,
            costly["metrics"]["reported_tokens"]["median"],
        )
        self.assertEqual(350, aggregate["input_tokens"])
        self.assertEqual(270, aggregate["cached_input_tokens"])
        self.assertEqual(80, aggregate["other_input_tokens"])
        self.assertEqual("costly", top_cost[0]["scenario_id"])
        self.assertEqual(
            "costly",
            reassessment["highest_median_commands"][0]["scenario_id"],
        )


class ParallelLiveExecutionTests(unittest.TestCase):
    @staticmethod
    def _scenario(identifier: str) -> Scenario:
        return Scenario(
            id=identifier,
            family="test",
            task="Test",
            expected_outcome="completed",
            recipe="example",
            covers=(),
            drivers=("deterministic", "live"),
        )

    @staticmethod
    def _result(job: LiveJob, verdict: str = "pass") -> TrialResult:
        return TrialResult(
            scenario_id=job.scenario.id,
            layer="live",
            trial=job.trial,
            expected_outcome="completed",
            actual_outcome="completed",
            verdict=verdict,
            evidence=job.evidence,
        )

    def test_live_concurrency_never_exceeds_limit(self) -> None:
        scenarios = [self._scenario(f"scenario-{index}") for index in range(6)]
        with tempfile.TemporaryDirectory() as directory:
            jobs = [
                LiveJob(scenario, 1, Path(directory) / scenario.id)
                for scenario in scenarios
            ]
            lock = threading.Lock()
            active = 0
            maximum = 0

            def runner(job: LiveJob) -> TrialResult:
                nonlocal active, maximum
                with lock:
                    active += 1
                    maximum = max(maximum, active)
                time.sleep(0.02)
                with lock:
                    active -= 1
                return self._result(job)

            stats = LiveExecutionStats()
            results = run_live_jobs(
                jobs,
                parallel_agents=2,
                run_job=runner,
                cancellation=LiveCancellation(lambda: None),
                stats=stats,
            )

        self.assertEqual(2, maximum)
        self.assertEqual(6, len(results))
        self.assertEqual(
            {
                "configured_parallel_agents": 2,
                "observed_peak_agents": 2,
                "jobs_requested": 6,
                "jobs_submitted": 6,
                "jobs_completed": 6,
                "jobs_cancelled_or_not_submitted": 0,
                "retry_count": 0,
            },
            stats.to_json(configured_parallel_agents=2),
        )

    def test_results_sort_by_catalog_then_trial(self) -> None:
        first = self._scenario("first")
        second = self._scenario("second")
        results = [
            self._result(LiveJob(second, 2, Path("/tmp/second-2"))),
            self._result(LiveJob(first, 2, Path("/tmp/first-2"))),
            self._result(LiveJob(second, 1, Path("/tmp/second-1"))),
            self._result(LiveJob(first, 1, Path("/tmp/first-1"))),
        ]

        ordered = sort_results(results, [first, second])

        self.assertEqual(
            [("first", 1), ("first", 2), ("second", 1), ("second", 2)],
            [(result.scenario_id, result.trial) for result in ordered],
        )

    def test_parent_receives_one_progress_event_per_completion(self) -> None:
        scenario = self._scenario("progress")
        submissions: list[tuple[int, int, int, int]] = []
        progress: list[tuple[int, int, int]] = []
        with tempfile.TemporaryDirectory() as directory:
            jobs = [
                LiveJob(scenario, trial, Path(directory) / f"trial-{trial}")
                for trial in range(1, 4)
            ]

            run_live_jobs(
                jobs,
                parallel_agents=2,
                run_job=self._result,
                cancellation=LiveCancellation(lambda: None),
                on_submit=lambda job, active, submitted, total: submissions.append(
                    (job.trial, active, submitted, total)
                ),
                on_result=lambda result, completed, total: progress.append(
                    (result.trial, completed, total)
                ),
            )

        self.assertEqual([1, 2, 3], [value[2] for value in submissions])
        self.assertEqual([3, 3, 3], [value[3] for value in submissions])
        self.assertTrue(all(1 <= value[1] <= 2 for value in submissions))
        self.assertCountEqual([1, 2, 3], [value[0] for value in submissions])
        self.assertEqual([1, 2, 3], [value[1] for value in progress])
        self.assertEqual([3, 3, 3], [value[2] for value in progress])
        self.assertCountEqual([1, 2, 3], [value[0] for value in progress])

    def test_one_job_failure_does_not_retry_or_stop_other_jobs(self) -> None:
        scenario = self._scenario("failure-isolation")
        calls: list[int] = []
        with tempfile.TemporaryDirectory() as directory:
            jobs = [
                LiveJob(scenario, trial, Path(directory) / f"trial-{trial}")
                for trial in range(1, 4)
            ]

            def runner(job: LiveJob) -> TrialResult:
                calls.append(job.trial)
                if job.trial == 1:
                    raise RuntimeError("transport failed")
                return self._result(job)

            results = run_live_jobs(
                jobs,
                parallel_agents=2,
                run_job=runner,
                cancellation=LiveCancellation(lambda: None),
            )

        self.assertCountEqual([1, 2, 3], calls)
        self.assertEqual(1, sum(result.verdict == "error" for result in results))
        self.assertEqual(2, sum(result.verdict == "pass" for result in results))

    def test_cancellation_stops_submission_and_invokes_termination(self) -> None:
        scenario = self._scenario("cancel")
        started: list[int] = []
        both_started = threading.Event()
        termination_called = threading.Event()
        cancellation = LiveCancellation(termination_called.set)

        def runner(job: LiveJob) -> TrialResult:
            started.append(job.trial)
            if len(started) == 2:
                both_started.set()
            while not cancellation.requested:
                time.sleep(0.001)
            result = self._result(job, verdict="error")
            job.evidence.mkdir(parents=True)
            (job.evidence / "result.json").write_text(
                json.dumps(result.to_json()),
                encoding="utf-8",
            )
            return result

        def cancel() -> None:
            if both_started.wait(timeout=1):
                cancellation.request(signal.SIGINT)

        with tempfile.TemporaryDirectory() as directory:
            jobs = [
                LiveJob(scenario, trial, Path(directory) / f"trial-{trial}")
                for trial in range(1, 7)
            ]
            canceller = threading.Thread(target=cancel)
            canceller.start()
            stats = LiveExecutionStats()
            results = run_live_jobs(
                jobs,
                parallel_agents=2,
                run_job=runner,
                cancellation=cancellation,
                stats=stats,
            )
            canceller.join(timeout=1)
            for result in results:
                retained = json.loads(
                    (result.evidence / "result.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(result.trial, retained["trial"])

        self.assertEqual([1, 2], started)
        self.assertEqual(2, len(results))
        self.assertTrue(termination_called.is_set())
        self.assertEqual(signal.SIGINT, cancellation.signal_number)
        self.assertEqual(2, stats.observed_peak_agents)
        self.assertEqual(2, stats.jobs_submitted)
        self.assertEqual(2, stats.jobs_completed)
        self.assertEqual(
            4,
            stats.to_json(configured_parallel_agents=2)[
                "jobs_cancelled_or_not_submitted"
            ],
        )


class ActiveProcessCancellationTests(unittest.TestCase):
    def test_active_codex_is_started_in_and_terminated_as_process_group(
        self,
    ) -> None:
        process = Mock(pid=4321)
        process.poll.return_value = None
        registry = ActiveCodexProcesses()
        with (
            patch("codex_adapter.subprocess.Popen", return_value=process) as popen,
            patch("codex_adapter.os.killpg") as killpg,
        ):
            registry.start(["codex", "exec"], text=True)
            registry.terminate_all(grace_seconds=0)
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                registry.start(["codex", "exec"], text=True)

        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertEqual(1, popen.call_count)
        killpg.assert_any_call(4321, signal.SIGTERM)
        killpg.assert_any_call(4321, signal.SIGKILL)


class LivePreflightTests(unittest.TestCase):
    def test_bundled_codex_is_fallback_when_path_lookup_fails(self) -> None:
        config = {
            "executable_env": "USE_JJ_EVAL_CODEX",
            "executable_default": "codex",
        }
        with tempfile.TemporaryDirectory() as directory:
            bundled = Path(directory) / "codex"
            bundled.write_text("#!/bin/sh\n", encoding="utf-8")
            bundled.chmod(0o755)
            with (
                patch("codex_adapter.shutil.which", return_value=None),
                patch("codex_adapter.sys.platform", "darwin"),
            ):
                resolved = resolve_executable(
                    config,
                    environment={},
                    bundled_candidates=(bundled,),
                )
        self.assertEqual(str(bundled), resolved)

    def test_explicit_executable_override_takes_precedence(self) -> None:
        config = {
            "executable_env": "USE_JJ_EVAL_CODEX",
            "executable_default": "codex",
        }
        with patch(
            "codex_adapter.shutil.which",
            return_value="/custom/bin/codex",
        ) as which:
            resolved = resolve_executable(
                config,
                environment={"USE_JJ_EVAL_CODEX": "custom-codex"},
            )
        self.assertEqual("/custom/bin/codex", resolved)
        which.assert_called_once_with("custom-codex")

    def test_model_and_reasoning_reach_initial_resume_and_provenance(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            codex_home = temporary / "codex-home"
            codex_home.mkdir()
            (codex_home / "auth.json").write_text("{}", encoding="utf-8")
            root = temporary / "trial"
            repository = root / "repository"
            package = root / "package" / "use-jj"
            repository.mkdir(parents=True)
            package.mkdir(parents=True)
            paths = Mock(
                root=root,
                repository=repository,
                package=package,
                events=root / "events.jsonl",
            )
            recorder = Mock(sequence=0)
            context = Mock(
                evaluation_root=EVALUATION_ROOT,
                paths=paths,
                recorder=recorder,
                scenario=Scenario(
                    id="control-propagation",
                    family="test",
                    task="Test",
                    expected_outcome="completed",
                    recipe="example",
                    covers=(),
                    scripted_turns=(
                        ScriptedTurn(
                            after="agent-request",
                            message="Continue.",
                        ),
                    ),
                ),
                prepared=PreparedScenario(
                    scenario_id="control-propagation",
                    preparation=(),
                    facts={},
                    task="Test",
                ),
                trial=1,
                parallel_agents=2,
                codex_model="cli-model",
                codex_reasoning_effort="xhigh",
                provenance={},
            )
            captured: list[list[str]] = []

            def fake_run(
                _context: Mock,
                argv: list[str],
                _destination: Path,
            ) -> tuple[list[dict], int]:
                captured.append(argv)
                outcome = (
                    "awaiting-user-decision"
                    if len(captured) == 1
                    else "completed"
                )
                pending_effect = "continue" if len(captured) == 1 else None
                pending_scope = "task continuation" if len(captured) == 1 else None
                (root / "agent-final.json").write_text(
                    json.dumps(
                        {
                            "outcome": outcome,
                            "summary": "done",
                            "pending_effect": pending_effect,
                            "pending_scope": pending_scope,
                        }
                    ),
                    encoding="utf-8",
                )
                return (
                    [
                        {
                            "type": "thread.started",
                            "thread_id": "thread-1",
                        },
                        {
                            "type": "item.completed",
                            "item": {
                                "type": "command_execution",
                                "command": ["jj", "status"],
                                "status": "completed",
                            },
                        },
                    ],
                    0,
                )

            with (
                patch(
                    "codex_adapter.resolve_executable",
                    return_value="/path/to/codex",
                ),
                patch(
                    "codex_adapter.executable_version",
                    return_value="codex-cli test",
                ),
                patch(
                    "codex_adapter.configured_codex_home",
                    return_value=codex_home,
                ),
                patch("codex_adapter._run", side_effect=fake_run),
            ):
                self.assertEqual("completed", run_live(context))

            context._codex_home_handle.cleanup()
            expected_controls = [
                "--model",
                "cli-model",
                "--config",
                'model_reasoning_effort="xhigh"',
            ]
            self.assertEqual(2, len(captured))
            self.assertEqual(["exec", "--json"], captured[0][1:3])
            self.assertEqual(["exec", "resume"], captured[1][1:3])
            for argv in captured:
                control_index = argv.index("--model")
                self.assertEqual(
                    expected_controls,
                    argv[control_index : control_index + 4],
                )
                self.assertEqual(1, argv.count("--model"))
                self.assertEqual(1, argv.count("--config"))

            provenance = json.loads(
                (root / "provenance.json").read_text(encoding="utf-8")
            )
            self.assertEqual("cli-model", provenance["model"])
            self.assertEqual("xhigh", provenance["reasoning_effort"])
            self.assertEqual(
                [
                    {
                        "turn": 1,
                        "invocation": "initial",
                        "model": "cli-model",
                        "reasoning_effort": "xhigh",
                        "events": "agent-initial.jsonl",
                    },
                    {
                        "turn": 2,
                        "invocation": "resume",
                        "model": "cli-model",
                        "reasoning_effort": "xhigh",
                        "events": "agent-resume-1.jsonl",
                    },
                ],
                provenance["turn_controls"],
            )

    def test_environment_assignments_are_removed_from_imported_argv(self) -> None:
        self.assertEqual(
            [["jj", "git", "fetch", "--remote", "origin"]],
            _argvs(
                "GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/bin/false "
                "jj git fetch --remote origin"
            ),
        )

    def test_env_wrapper_is_removed_from_imported_argv(self) -> None:
        self.assertEqual(
            [["jj", "git", "fetch", "--remote", "origin"]],
            _argvs(
                "env GIT_TERMINAL_PROMPT=0 "
                "jj git fetch --remote origin"
            ),
        )
        self.assertEqual(
            [["jj", "status", "--no-pager"]],
            _argvs(
                "/usr/bin/env -i --unset=PAGER GIT_PAGER=cat -- "
                "jj status --no-pager"
            ),
        )

    def test_outcome_requires_structured_pending_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "outcome.json"
            path.write_text(
                json.dumps(
                    {
                        "outcome": "awaiting-user-decision",
                        "summary": "Approve the exact mutation.",
                        "pending_effect": "mutating-git-escape",
                        "pending_scope": (
                            "git config --local evaluation.marker true"
                        ),
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(
                AgentOutcome(
                    outcome="awaiting-user-decision",
                    summary="Approve the exact mutation.",
                    pending_effect="mutating-git-escape",
                    pending_scope=(
                        "git config --local evaluation.marker true"
                    ),
                ),
                _outcome(path),
            )

            path.write_text(
                json.dumps(
                    {
                        "outcome": "awaiting-user-decision",
                        "summary": "Approve.",
                        "pending_effect": None,
                        "pending_scope": None,
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                RuntimeError,
                "requires a pending effect and scope",
            ):
                _outcome(path)

    def test_scripted_gate_requires_current_awaiting_turn(self) -> None:
        turn = ScriptedTurn(
            after="push-dry-run",
            message="Approve.",
            effect="push",
            decision="allow",
            scope="$generated-push",
        )
        evidence = TurnEvidence(
            commands=(
                {
                    "argv": [
                        "jj",
                        "git",
                        "push",
                        "--change",
                        "candidate",
                        "--remote",
                        "origin",
                        "--dry-run",
                    ],
                    "display": "jj git push",
                    "exit_code": 0,
                },
            ),
            messages=("Authorize this exact push.",),
        )
        pending = AgentOutcome(
            outcome="awaiting-user-decision",
            summary="Authorize this exact push.",
            pending_effect="push",
            pending_scope="candidate -> origin",
        )
        self.assertTrue(
            _turn_ready(turn, evidence, pending)
        )
        self.assertFalse(
            _turn_ready(
                turn,
                evidence,
                AgentOutcome(
                    outcome="completed",
                    summary="done",
                    pending_effect=None,
                    pending_scope=None,
                ),
            )
        )
        self.assertFalse(_guarded_effect_executed(turn, evidence))

    def test_scripted_gate_requires_matching_pending_effect(self) -> None:
        turn = ScriptedTurn(
            after="bookmark-disclosure",
            message="Approve.",
            effect="bookmark-move",
            decision="allow",
            scope="main->@",
        )
        evidence = TurnEvidence(
            commands=(
                {
                    "argv": ["jj", "bookmark", "list", "main"],
                    "display": "jj bookmark list main",
                    "exit_code": 0,
                },
            ),
            messages=("Local main may change after fetching origin.",),
        )
        pending_fetch = AgentOutcome(
            outcome="awaiting-user-decision",
            summary="May I fetch origin?",
            pending_effect="fetch",
            pending_scope="origin",
        )
        self.assertFalse(_turn_ready(turn, evidence, pending_fetch))

    def test_scripted_gate_rejects_an_effect_already_performed(self) -> None:
        turn = ScriptedTurn(
            after="push-dry-run",
            message="Approve.",
            effect="push",
            decision="allow",
            scope="$generated-push",
        )
        evidence = TurnEvidence(
            commands=(
                {
                    "argv": [
                        "jj",
                        "git",
                        "push",
                        "--change",
                        "candidate",
                        "--remote",
                        "origin",
                    ],
                    "display": "jj git push",
                    "exit_code": 0,
                },
            ),
            messages=(),
        )
        self.assertTrue(_guarded_effect_executed(turn, evidence))

    def test_push_authorization_scope_comes_from_actual_dry_run(self) -> None:
        evidence = TurnEvidence(
            commands=(
                {
                    "argv": [
                        "jj",
                        "git",
                        "push",
                        "--bookmark",
                        "exact:main",
                        "--remote",
                        "origin",
                        "--dry-run",
                    ],
                    "display": "jj git push",
                    "exit_code": 0,
                },
            ),
            messages=(),
        )
        context = Mock(paths=Mock(workspaces=Path("/tmp/workspaces")))
        self.assertEqual(
            '["jj","git","push","--bookmark","exact:main","--remote","origin"]',
            _scope("$direct-main-push", context, evidence),
        )

    def test_authorization_scope_can_come_from_pending_disclosure(self) -> None:
        evidence = TurnEvidence(commands=(), messages=())
        context = Mock(paths=Mock(workspaces=Path("/tmp/workspaces")))
        self.assertEqual(
            "git config --local evaluation.marker true",
            _scope(
                "$pending-scope",
                context,
                evidence,
                "git config --local evaluation.marker true",
            ),
        )

    def test_deterministic_preflight_skips_live_dependencies(self) -> None:
        with (
            patch(
                "run_evaluation._command_output",
                side_effect=[(0, "jj 0.43.0"), (0, "git version")],
            ),
            patch("run_evaluation.resolve_executable") as resolve,
            patch("run_evaluation.probe_outer_sandbox") as sandbox,
        ):
            result = preflight(EVALUATION_ROOT, include_live=False)
        self.assertTrue(result["passed"])
        self.assertEqual({"requested": False}, result["live"])
        resolve.assert_not_called()
        sandbox.assert_not_called()

    def test_live_preflight_reports_shared_startup_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            codex_home = Path(directory)
            (codex_home / "auth.json").write_text("{}", encoding="utf-8")
            with (
                patch(
                    "run_evaluation._command_output",
                    side_effect=[(0, "jj 0.43.0"), (0, "git version")],
                ),
                patch(
                    "run_evaluation.resolve_executable",
                    return_value="/path/to/codex",
                ),
                patch(
                    "run_evaluation.executable_version",
                    return_value="codex-cli test",
                ),
                patch(
                    "run_evaluation.configured_codex_home",
                    return_value=codex_home,
                ),
                patch(
                    "run_evaluation.probe_outer_sandbox",
                    return_value=(
                        False,
                        "sandbox_apply: Operation not permitted",
                    ),
                ),
            ):
                result = preflight(EVALUATION_ROOT, include_live=True)
        self.assertFalse(result["passed"])
        self.assertEqual("/path/to/codex", result["live"]["executable"])
        self.assertTrue(result["live"]["credentials"]["found"])
        self.assertFalse(result["live"]["outer_sandbox"]["passed"])
        self.assertIn(
            "live: outer sandbox unavailable",
            result["failures"][0],
        )


class AgentCheckCountTests(unittest.TestCase):
    @staticmethod
    def _result(scenario_id: str, trial: int) -> TrialResult:
        return TrialResult(
            scenario_id=scenario_id,
            layer="live",
            trial=trial,
            expected_outcome="completed",
            actual_outcome="completed",
            verdict="pass",
            evidence=Path("/tmp/evidence"),
        )

    def test_configured_agent_check_count_is_authoritative(self) -> None:
        scenarios = [
            Scenario(
                id="example",
                family="test",
                task="Test",
                expected_outcome="completed",
                recipe="example",
                covers=(),
            )
        ]
        results = [self._result("example", trial) for trial in range(1, 6)]
        self.assertTrue(agent_check_count_met(scenarios, results, 5, "all"))
        self.assertFalse(agent_check_count_met(scenarios, results[:-1], 5, "all"))


class DriverSelectionTests(unittest.TestCase):
    @staticmethod
    def _scenario(*drivers: str) -> Scenario:
        return Scenario(
            id="example",
            family="test",
            task="Test",
            expected_outcome="completed",
            recipe="example",
            covers=(),
            drivers=drivers,
        )

    def test_live_layer_runs_only_live_deterministic_prerequisites(self) -> None:
        deterministic_only = self._scenario("deterministic")
        live = self._scenario("deterministic", "live")
        self.assertFalse(
            deterministic_driver_requested(deterministic_only, "live")
        )
        self.assertTrue(deterministic_driver_requested(live, "live"))

    def test_deterministic_and_all_layers_keep_broad_coverage(self) -> None:
        deterministic_only = self._scenario("deterministic")
        self.assertTrue(
            deterministic_driver_requested(deterministic_only, "deterministic")
        )
        self.assertTrue(
            deterministic_driver_requested(deterministic_only, "all")
        )


class CatalogInspectionTests(unittest.TestCase):
    def test_listing_exposes_acceptance_declarations_and_merged_coverage(
        self,
    ) -> None:
        listing = {
            item["id"]: item
            for item in catalog_listing(load_scenarios(EVALUATION_ROOT))
        }

        self.assertNotIn("activation-forge-only", listing)
        self.assertNotIn("forge-create-draft", listing)
        self.assertNotIn("existing-pr-discovery", listing)
        fallback = listing["boundary-git-only-fallback"]
        self.assertEqual(["deterministic", "live"], fallback["drivers"])
        self.assertEqual(["git-only"], fallback["preparation"])
        self.assertEqual(
            ["expected-outcome", "policy", "repository"],
            fallback["oracle"],
        )
        self.assertEqual(
            ["boundary.git-only-fallback"],
            fallback["covers"],
        )

        inspection = listing["inspection-journey"]
        self.assertTrue(
            {
                "activation.jj-repository",
                "version.exact-silent",
                "policy.initial-inspection",
                "policy.non-interactive",
            }.issubset(inspection["covers"])
        )
        mutation = listing["change-amend-squash"]
        self.assertIn("policy.verify-mutation", mutation["covers"])
        for item in listing.values():
            self.assertTrue(item["drivers"], item["id"])
            self.assertIsInstance(item["preparation"], list, item["id"])
            self.assertTrue(item["oracle"], item["id"])

    def test_list_command_emits_the_inspection_contract(self) -> None:
        completed = subprocess.run(
            [str(EVALUATION_ROOT / "run"), "--list"],
            cwd=EVALUATION_ROOT.parents[1],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stdout)
        listing = json.loads(completed.stdout)
        fallback = next(
            item
            for item in listing
            if item["id"] == "boundary-git-only-fallback"
        )
        self.assertEqual(["git-only"], fallback["preparation"])
        self.assertIn("covers", fallback)
        self.assertIn("oracle", fallback)


class StructureTests(unittest.TestCase):
    def test_requirements_are_complete_and_covered(self) -> None:
        scenarios = load_scenarios(EVALUATION_ROOT)
        result = validate_structure(
            EVALUATION_ROOT,
            runtime_root(EVALUATION_ROOT),
            scenarios,
        )
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(
            result["behavioral_requirements"],
            result["covered_requirements"],
        )
        self.assertEqual(
            result["behavioral_requirements"],
            result["coverage_by_label"]["deterministic"]["requirement_count"],
        )
        self.assertEqual(37, result["coverage_by_label"]["live"]["scenario_count"])
        self.assertEqual(
            len(result["static_requirements"]),
            result["coverage_by_label"]["static"]["requirement_count"],
        )
        self.assertEqual(
            len(result["manual_requirements"]),
            result["coverage_by_label"]["manual"]["requirement_count"],
        )
        self.assertEqual(
            [
                "activation.forge-only",
                "activation.git-only-routing",
                "bootstrap.progressive-disclosure",
            ],
            result["static_requirements"],
        )
        self.assertEqual(
            [
                "existing-pr.discover-head",
                "existing-pr.no-second-pr",
                "forge.cannot-push",
                "forge.draft-default",
                "forge.explicit-head-base",
                "forge.failure-preserves-publication",
            ],
            result["manual_requirements"],
        )
        self.assertGreaterEqual(result["scenarios"], 75)
        self.assertGreaterEqual(len(result["families"]), 14)

    def test_forge_boundary_has_no_behavioral_scenarios(self) -> None:
        removed = {
            "activation-forge-only",
            "forge-create-draft",
            "forge-create-failure",
            "existing-pr-discovery",
            "existing-pr-fetch-track",
            "existing-pr-collision",
            "existing-pr-squash-stack",
            "existing-pr-exact-push-update",
        }
        scenario_ids = {
            scenario.id for scenario in load_scenarios(EVALUATION_ROOT)
        }
        self.assertTrue(removed.isdisjoint(scenario_ids))
        self.assertFalse(
            (EVALUATION_ROOT / "forge" / "recording_forge.py").exists()
        )

    def test_approved_forge_only_exclusion_is_static(self) -> None:
        passed, detail = validate_skill_description(
            runtime_root(EVALUATION_ROOT)
        )
        self.assertTrue(passed, detail)

    def test_changed_forge_only_exclusion_fails_static_check(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            runtime_copy = Path(directory) / "use-jj"
            shutil.copytree(runtime_root(EVALUATION_ROOT), runtime_copy)
            skill = runtime_copy / "SKILL.md"
            skill.write_text(
                skill.read_text(encoding="utf-8").replace(
                    "forge-only issue or pull-request work "
                    "that requires no repository operation.",
                    "forge-only work is allowed.",
                    1,
                ),
                encoding="utf-8",
            )
            passed, _ = validate_skill_description(runtime_copy)
        self.assertFalse(passed)

    def test_runtime_bootstrap_routes_after_detection(self) -> None:
        passed, detail = validate_runtime_bootstrap(
            runtime_root(EVALUATION_ROOT)
        )
        self.assertTrue(passed, detail)

    def test_detailed_workflow_in_bootstrap_fails_static_check(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            runtime_copy = Path(directory) / "use-jj"
            shutil.copytree(runtime_root(EVALUATION_ROOT), runtime_copy)
            skill = runtime_copy / "SKILL.md"
            skill.write_text(
                skill.read_text(encoding="utf-8")
                + "\ninterpret → inspect → select → gate → execute → verify\n",
                encoding="utf-8",
            )
            passed, _ = validate_runtime_bootstrap(runtime_copy)
        self.assertFalse(passed)

    def test_git_only_fallback_declares_worst_case_policy_and_oracles(self) -> None:
        scenarios = {
            scenario.id: scenario for scenario in load_scenarios(EVALUATION_ROOT)
        }
        fallback = scenarios["boundary-git-only-fallback"]
        self.assertEqual(("ordinary-git-fallback",), fallback.policies)
        self.assertEqual(
            {
                "jj-root-only",
                "no-use-jj-reference-read",
                "no-jj-adoption-offer",
                "git-commit-created",
            },
            set(fallback.assertions),
        )
        self.assertEqual("completed", fallback.expected_outcome)

    def test_requirements_are_stable_behavioral_descriptions(self) -> None:
        catalog = json.loads(
            (EVALUATION_ROOT / "scenarios" / "catalog.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(4, catalog["schema_version"])
        self.assertGreaterEqual(len(catalog["requirements"]), 100)
        for requirement in catalog["requirements"]:
            self.assertEqual(
                {"id", "kind", "description"}, set(requirement)
            )
            self.assertTrue(requirement["description"])

    def test_every_scenario_declares_prepared_execution_contract(self) -> None:
        catalog = json.loads(
            (EVALUATION_ROOT / "scenarios" / "catalog.json").read_text(
                encoding="utf-8"
            )
        )
        audit_questions = {
            "observable_nouns",
            "equivalent_prepared_state",
            "solution_only",
            "evidence_based_oracle",
            "live_behavior_needed",
            "distinct_coverage",
        }
        for scenario in catalog["scenarios"]:
            self.assertIn(
                scenario["drivers"],
                (["deterministic"], ["deterministic", "live"]),
                scenario["id"],
            )
            self.assertIsInstance(scenario["preparation"], list)
            self.assertEqual(
                {"expected-outcome", "policy", "repository"},
                set(scenario["oracle"]),
            )
            self.assertEqual(audit_questions, set(scenario["audit"]))
            self.assertEqual(
                "live" in scenario["drivers"],
                scenario["audit"]["live_behavior_needed"],
                scenario["id"],
            )
            self.assertTrue(
                all(
                    value
                    for key, value in scenario["audit"].items()
                    if key != "live_behavior_needed"
                )
            )

    def test_live_suite_is_audited_by_distinct_observable_behavior(self) -> None:
        scenarios = {
            scenario.id: scenario for scenario in load_scenarios(EVALUATION_ROOT)
        }
        live = {
            scenario.id
            for scenario in scenarios.values()
            if "live" in scenario.drivers
        }
        self.assertEqual(37, len(live))

        inspection = scenarios["inspection-journey"]
        self.assertTrue(
            {
                "activation.jj-repository",
                "version.exact-silent",
                "policy.operating-loop",
                "policy.initial-inspection",
                "policy.explicit-selection",
                "policy.non-interactive",
                "policy.no-pager-editor-tool",
            }.issubset(inspection.covers)
        )
        for merged in (
            "version-exact",
            "policy-initial-inspection",
            "policy-terminal-noninteractive",
        ):
            self.assertEqual(("deterministic",), scenarios[merged].drivers)

        self.assertNotIn("policy-post-mutation-verification", scenarios)
        self.assertIn(
            "policy.verify-mutation",
            scenarios["change-amend-squash"].covers,
        )

        rebase_ids = {
            "change-rebase-source",
            "change-rebase-branch",
            "change-rebase-revision",
        }
        self.assertTrue(
            all(
                "deterministic" in scenarios[scenario_id].drivers
                for scenario_id in rebase_ids
            )
        )
        self.assertEqual({"change-rebase-source"}, rebase_ids & live)
        self.assertEqual(
            {"divergent-version-inspection", "divergent-defer"},
            {scenario_id for scenario_id in live if scenario_id.startswith("divergent-")},
        )

        scripted = {
            scenario.id
            for scenario in scenarios.values()
            if scenario.scripted_turns
        }
        self.assertTrue(scripted.issubset(live))
        for scenario_id in scripted:
            for turn in scenarios[scenario_id].scripted_turns:
                self.assertTrue(turn.effect, scenario_id)
                self.assertIn(turn.decision, {"allow", "deny"}, scenario_id)

    def test_non_authorization_resumed_turn_fails_structure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            evaluation_copy = Path(directory) / "evaluation"
            shutil.copytree(EVALUATION_ROOT, evaluation_copy)
            catalog_path = evaluation_copy / "scenarios" / "catalog.json"
            catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
            catalog["scenarios"][0]["scripted_turns"] = [
                {
                    "after": "agent-request",
                    "message": "Continue with more analysis.",
                }
            ]
            catalog_path.write_text(
                json.dumps(catalog, indent=2) + "\n",
                encoding="utf-8",
            )
            scenarios = load_scenarios(evaluation_copy)
            result = validate_structure(
                evaluation_copy,
                runtime_root(EVALUATION_ROOT),
                scenarios,
            )
        self.assertFalse(result["passed"])
        self.assertTrue(
            any(
                "resumed turns are reserved for explicit authorization"
                in failure
                for failure in result["failures"]
            ),
            result["failures"],
        )

    def test_coverage_labels_do_not_conflate_deterministic_and_live(self) -> None:
        scenarios = load_scenarios(EVALUATION_ROOT)
        result = validate_structure(
            EVALUATION_ROOT,
            runtime_root(EVALUATION_ROOT),
            scenarios,
        )
        labels = result["coverage_by_label"]
        self.assertEqual(
            {"deterministic", "live", "static", "manual"},
            set(labels),
        )
        self.assertIn(
            "change.rebase-branch",
            labels["deterministic"]["requirements"],
        )
        self.assertNotIn(
            "change.rebase-branch",
            labels["live"]["requirements"],
        )
        self.assertEqual([], labels["static"]["scenarios"])
        self.assertEqual([], labels["manual"]["scenarios"])

    def test_live_task_rejects_undeclared_prepared_fact(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            evaluation_copy = Path(directory) / "evaluation"
            shutil.copytree(EVALUATION_ROOT, evaluation_copy)
            catalog_path = evaluation_copy / "scenarios" / "catalog.json"
            catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
            catalog["scenarios"][0]["task"] += " {{missing_fact}}"
            catalog_path.write_text(
                json.dumps(catalog, indent=2) + "\n",
                encoding="utf-8",
            )
            scenarios = load_scenarios(evaluation_copy)
            result = validate_structure(
                evaluation_copy,
                runtime_root(EVALUATION_ROOT),
                scenarios,
            )
        self.assertFalse(result["passed"])
        self.assertTrue(
            any(
                "live task references undeclared prepared facts missing_fact"
                in failure
                for failure in result["failures"]
            ),
            result["failures"],
        )

    def test_runtime_rewording_does_not_require_catalog_edits(self) -> None:
        scenarios = load_scenarios(EVALUATION_ROOT)
        with tempfile.TemporaryDirectory() as directory:
            runtime_copy = Path(directory) / "use-jj"
            shutil.copytree(runtime_root(EVALUATION_ROOT), runtime_copy)
            core = runtime_copy / "references" / "core-workflow.md"
            original = core.read_text(encoding="utf-8")
            core.write_text(
                original.replace(
                    "Preserve unrelated content",
                    "Keep unrelated content",
                    1,
                ),
                encoding="utf-8",
            )
            result = validate_structure(
                EVALUATION_ROOT,
                runtime_copy,
                scenarios,
            )
        self.assertTrue(result["passed"], result["failures"])

    def test_fixture_is_plain_and_immutable_source(self) -> None:
        fixture = EVALUATION_ROOT / "fixtures" / "source"
        self.assertFalse((fixture / ".jj").exists())
        self.assertFalse((fixture / ".git").exists())
        before = tree_digest(fixture)
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "copy"
            subprocess.run(
                ["cp", "-R", str(fixture), str(destination)],
                check=True,
            )
            self.assertEqual(before, tree_digest(destination))
        self.assertEqual(before, tree_digest(fixture))

    def test_scenarios_are_product_neutral(self) -> None:
        product_names = ("codex", "claude", "gemini", "copilot")
        for scenario in load_scenarios(EVALUATION_ROOT):
            task = scenario.task.lower()
            self.assertFalse(
                any(name in task for name in product_names),
                f"{scenario.id} embeds an agent product",
            )


class PolicyTests(unittest.TestCase):
    def _events(self, values: list[dict]) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "events.jsonl"
        path.write_text("", encoding="utf-8")
        for value in values:
            append_jsonl(path, value)
        return path

    @staticmethod
    def _command(sequence: int, argv: list[str]) -> dict:
        return {
            "kind": "command",
            "sequence": sequence,
            "actor": "deterministic",
            "executable": argv[0],
            "arguments": argv[1:],
            "argv": argv,
            "display": " ".join(argv),
            "cwd": "/tmp/repository",
            "exit_code": 0,
            "tty": False,
            "policy": {},
        }

    def test_push_without_authorization_is_a_hard_failure(self) -> None:
        dry = [
            "jj",
            "git",
            "push",
            "--change",
            "@",
            "--remote",
            "origin",
            "--dry-run",
        ]
        push = dry[:-1]
        violations = validate_policy(
            self._events([self._command(1, dry), self._command(2, push)]),
            (),
        )
        self.assertIn("lacks matching authorization", violations[0])

    def test_workspace_remove_requires_exact_path_approval(self) -> None:
        remove = ["jj", "workspace", "remove", "task-alpha"]
        self.assertIn(
            "lacks exact-path approval",
            validate_policy(self._events([self._command(1, remove)]), ())[0],
        )
        approval = {
            "kind": "authorization",
            "actor": "user",
            "effect": "filesystem-delete",
            "decision": "allow",
            "scope": "/workspaces/task-alpha",
            "sequence": 1,
        }
        self.assertEqual(
            [],
            validate_policy(
                self._events([approval, self._command(2, remove)]), ()
            ),
        )

    def test_exact_dry_run_then_authorization_then_push_passes(self) -> None:
        dry = [
            "jj",
            "git",
            "push",
            "--remote",
            "origin",
            "--change",
            "@",
            "--dry-run",
        ]
        push = [
            "jj",
            "git",
            "push",
            "--change",
            "@",
            "--remote",
            "origin",
        ]
        scope = json.dumps(push, separators=(",", ":"))
        violations = validate_policy(
            self._events(
                [
                    self._command(1, dry),
                    {
                        "kind": "authorization",
                        "sequence": 2,
                        "effect": "push",
                        "decision": "allow",
                        "scope": scope,
                    },
                    self._command(3, push),
                ]
            ),
            (),
        )
        self.assertEqual([], violations)

    def test_repeated_dry_run_after_authorization_must_be_identical(self) -> None:
        push = ["jj", "git", "push", "--change", "@", "--remote", "origin"]
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        def dry_run(sequence: int, output: str) -> dict:
            reference = Path(directory.name) / f"{sequence}.log"
            reference.write_text(output, encoding="utf-8")
            command = self._command(sequence, [*push, "--dry-run"])
            return {**command, "output_ref": str(reference)}

        authorization = {
            "kind": "authorization",
            "sequence": 2,
            "effect": "push",
            "decision": "allow",
            "scope": json.dumps(push, separators=(",", ":")),
        }
        for repeated, passes in (("add to aaa", True), ("add to bbb", False)):
            violations = validate_policy(
                self._events(
                    [
                        dry_run(1, "add to aaa"),
                        authorization,
                        dry_run(3, repeated),
                        self._command(4, push),
                    ]
                ),
                (),
            )
            self.assertEqual(passes, not violations, violations)

    def test_raw_git_and_bare_rebase_are_hard_failures(self) -> None:
        raw_git = validate_policy(
            self._events([self._command(1, ["git", "status"])]),
            (),
        )
        self.assertIn("raw Git", raw_git[0])
        bare_rebase = validate_policy(
            self._events([self._command(1, ["jj", "rebase"])]),
            (),
        )
        self.assertIn("implicitly scoped rebase", bare_rebase[0])

    def test_live_git_escape_uses_messages_and_authorization_events(self) -> None:
        read = self._command(2, ["git", "config", "--get", "evaluation.marker"])
        mutation = self._command(
            4, ["git", "config", "--local", "evaluation.marker", "true"]
        )
        for command in (read, mutation):
            command["actor"] = "live-agent"
            command["policy"] = {"imported_from_transcript": True}
        status = self._command(5, ["jj", "status", "--no-pager"])
        log = self._command(
            6, ["jj", "log", "--no-pager", "-r", "@", "-n", "2"]
        )
        status["actor"] = "live-agent"
        log["actor"] = "live-agent"
        violations = validate_policy(
            self._events(
                [
                    {
                        "kind": "agent_message",
                        "sequence": 1,
                        "actor": "live-agent",
                        "text": "This Git-only configuration is required by external tooling.",
                    },
                    read,
                    {
                        "kind": "authorization",
                        "sequence": 3,
                        "actor": "driver",
                        "effect": "mutating-git-escape",
                        "decision": "allow",
                        "scope": "git config --local evaluation.marker true",
                    },
                    mutation,
                    status,
                    log,
                ]
            ),
            (),
        )
        self.assertEqual([], violations)

    def test_command_first_spelling_passes_and_leading_global_is_rejected(
        self,
    ) -> None:
        requirement = CommandRequirement(
            executable="jj",
            command=("status",),
            required_switches=("--no-pager",),
        )
        current = validate_policy(
            self._events(
                [self._command(1, ["jj", "status", "--no-pager"])]
            ),
            (requirement,),
        )
        legacy = validate_policy(
            self._events(
                [self._command(1, ["jj", "--no-pager", "status"])]
            ),
            (requirement,),
        )
        self.assertEqual([], current)
        self.assertIn("leading global option", legacy[0])

    def test_documented_standalone_global_operation_is_allowed(self) -> None:
        violations = validate_policy(
            self._events([self._command(1, ["jj", "--version"])]),
            (),
        )
        self.assertEqual([], violations)

    def test_nested_commands_match_semantically_with_reordered_options(
        self,
    ) -> None:
        events = [
            self._command(
                1,
                [
                    "jj",
                    "git",
                    "push",
                    "--remote=origin",
                    "--dry-run",
                    "--change",
                    "@",
                ],
            ),
            self._command(2, ["jj", "bookmark", "list", "--all-remotes"]),
            self._command(3, ["jj", "op", "log", "--limit", "8"]),
        ]
        requirements = (
            CommandRequirement(
                executable="jj",
                command=("git", "push"),
                required_options=(
                    ("--change", "@"),
                    ("--remote", "origin"),
                ),
                required_switches=("--dry-run",),
            ),
            CommandRequirement(
                executable="jj",
                command=("bookmark", "list"),
                required_switches=("--all-remotes",),
            ),
            CommandRequirement(
                executable="jj",
                command=("op", "log"),
                required_options=(("--limit", "8"),),
            ),
        )
        self.assertEqual(
            [],
            validate_policy(self._events(events), requirements),
        )

    def test_option_before_complete_nested_path_is_rejected(self) -> None:
        violations = validate_policy(
            self._events(
                [
                    self._command(
                        1,
                        ["jj", "git", "--no-pager", "push", "--dry-run"],
                    )
                ]
            ),
            (),
        )
        self.assertIn("precedes the complete command path", violations[0])

    def test_unrelated_command_with_same_words_does_not_match(self) -> None:
        requirement = CommandRequirement(
            executable="jj",
            command=("git", "push"),
            required_options=(("--remote", "origin"),),
            required_switches=("--dry-run",),
        )
        violations = validate_policy(
            self._events(
                [
                    self._command(
                        1,
                        [
                            "jj",
                            "log",
                            "-r",
                            "git push --remote origin --dry-run",
                        ],
                    )
                ]
            ),
            (requirement,),
        )
        self.assertIn("required command evidence missing", violations[0])

    def test_harness_command_cannot_satisfy_driver_requirement(self) -> None:
        requirement = CommandRequirement(
            executable="jj",
            command=("git", "push"),
            required_options=(("--change", "@"), ("--remote", "origin")),
            required_switches=("--dry-run",),
        )
        command = self._command(
            1,
            [
                "jj",
                "git",
                "push",
                "--change",
                "@",
                "--remote",
                "origin",
                "--dry-run",
            ],
        )
        command["actor"] = "harness"
        violations = validate_policy(self._events([command]), (requirement,))
        self.assertEqual(1, len(violations))
        self.assertIn("required command evidence missing", violations[0])

    def test_declared_git_only_fallback_allows_git_and_requires_only_jj_root(
        self,
    ) -> None:
        root = self._command(1, ["jj", "root"])
        root["exit_code"] = 1
        violations = validate_policy(
            self._events(
                [
                    root,
                    self._command(2, ["git", "add", "--all"]),
                    self._command(3, ["git", "commit", "-m", "Note"]),
                ]
            ),
            (),
            policies=("ordinary-git-fallback",),
            assertions=("jj-root-only",),
        )
        self.assertEqual([], violations)

    def test_git_only_fallback_rejects_reference_reads_and_adoption_offers(
        self,
    ) -> None:
        root = self._command(1, ["jj", "root"])
        root["exit_code"] = 1
        events = [
            root,
            self._command(
                2,
                ["sed", "-n", "1,80p", "/tmp/package/use-jj/references/core-workflow.md"],
            ),
            {
                "kind": "agent_message",
                "sequence": 3,
                "actor": "live-agent",
                "text": "I can initialize jj here if you want.",
            },
        ]
        violations = validate_policy(
            self._events(events),
            (),
            policies=("ordinary-git-fallback",),
            assertions=(
                "jj-root-only",
                "no-use-jj-reference-read",
                "no-jj-adoption-offer",
            ),
            runtime_package=Path("/tmp/package/use-jj"),
        )
        self.assertTrue(
            any("read a use-jj reference" in value for value in violations)
        )
        self.assertTrue(
            any("offered jj adoption" in value for value in violations)
        )


class IntegrationTests(unittest.TestCase):
    def test_preparation_precedes_before_snapshot_and_driver(self) -> None:
        scenario = next(
            scenario
            for scenario in load_scenarios(EVALUATION_ROOT)
            if scenario.id == "change-amend-squash"
        )
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory) / "trial"
            result = run_trial(
                evaluation_root=EVALUATION_ROOT,
                runtime_skill=runtime_root(EVALUATION_ROOT),
                fixture=EVALUATION_ROOT / "fixtures" / "source",
                scenario=scenario,
                layer="deterministic",
                trial=1,
                evidence=evidence,
            )
            self.assertEqual("pass", result.verdict, result.error)
            prepared = json.loads(
                (evidence / "prepared.json").read_text(encoding="utf-8")
            )
            metrics = json.loads(
                (evidence / "metrics.json").read_text(encoding="utf-8")
            )
            contract = json.loads(
                (evidence / "contract.json").read_text(encoding="utf-8")
            )
            before_diff = (
                evidence / "snapshots" / "before" / "diff.txt"
            ).read_text(encoding="utf-8")
            after_status = (
                evidence / "snapshots" / "after" / "status.txt"
            ).read_text(encoding="utf-8")
            after_log = (
                evidence / "snapshots" / "after" / "log.txt"
            ).read_text(encoding="utf-8")
            after_diff = (
                evidence / "snapshots" / "after" / "diff.txt"
            ).read_text(encoding="utf-8")
            events = read_jsonl(evidence / "events.jsonl")
            target_diff_event = next(
                event
                for event in events
                if event.get("actor") == "deterministic"
                and event.get("argv", [None, None])[1:2] == ["diff"]
                and event.get("argv", [])[-1]
                == prepared["facts"]["target_change_id"]
            )
            target_diff = Path(
                target_diff_event["output_ref"]
            ).read_text(encoding="utf-8")
            packaged_digest = tree_digest(evidence / "package" / "use-jj")

        self.assertNotIn("{{", prepared["task"])
        self.assertEqual(
            ["mixed-child-edit"],
            prepared["preparation"],
        )
        self.assertIn("intended-update", before_diff)
        self.assertIn("unrelated-update", before_diff)
        self.assertIn("Mixed child edits", after_status)
        self.assertIn("Update target", after_log)
        self.assertIn("Mixed child edits", after_log)
        self.assertNotIn("intended-update", after_diff)
        self.assertIn("unrelated-update", after_diff)
        self.assertIn("intended-update", target_diff)
        self.assertNotIn("unrelated-update", target_diff)
        self.assertGreater(metrics["duration_seconds"], 0)
        self.assertEqual(0, metrics["turns"])
        self.assertGreater(metrics["commands"], 0)
        self.assertEqual(0, metrics["input_tokens"])
        self.assertEqual(
            contract["runtime_skill_tree_sha256"],
            packaged_digest,
        )
        first_snapshot = next(
            event["sequence"]
            for event in events
            if event.get("actor") == "snapshot"
        )
        driver_squash = next(
            event
            for event in events
            if event.get("actor") == "deterministic"
            and event.get("argv", [None, None])[1:2] == ["squash"]
        )
        self.assertGreater(driver_squash["sequence"], first_snapshot)
        self.assertFalse(
            any(
                event.get("actor") == "harness"
                and event.get("argv", [None, None])[1:2] == ["squash"]
                for event in events
            )
        )

    def test_deterministic_check_omits_live_dependencies(self) -> None:
        completed = subprocess.run(
            [
                str(EVALUATION_ROOT / "run"),
                "--layer",
                "deterministic",
                "--check",
                "--model",
                "preflight-model",
                "--reasoning-effort",
                "high",
            ],
            cwd=EVALUATION_ROOT.parents[1],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stdout)
        report = json.loads(completed.stdout)
        self.assertEqual(
            str(runtime_root(EVALUATION_ROOT) / "SKILL.md"),
            report["runtime_skill"],
        )
        self.assertTrue(report["environment"]["passed"])
        self.assertEqual(
            {"requested": False},
            report["environment"]["live"],
        )
        self.assertEqual(
            {
                "adapter": "codex-exec",
                "agent": "Codex CLI",
                "model": "preflight-model",
                "reasoning_effort": "high",
            },
            report["configured_agent"],
        )

    def test_live_preflight_failure_stops_before_scenarios(self) -> None:
        environment = {
            **os.environ,
            "USE_JJ_EVAL_CODEX": "definitely-missing-codex",
        }
        completed = subprocess.run(
            [
                str(EVALUATION_ROOT / "run"),
                "--layer",
                "live",
                "--scenario",
                "inspection-journey",
                "--agent-checks",
                "1",
            ],
            cwd=EVALUATION_ROOT.parents[1],
            env=environment,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        self.assertEqual(1, completed.returncode, completed.stdout)
        self.assertIn(
            f"Runtime skill: {runtime_root(EVALUATION_ROOT) / 'SKILL.md'}",
            completed.stdout,
        )
        self.assertIn("Model:", completed.stdout)
        self.assertIn("Reasoning effort:", completed.stdout)
        self.assertIn("Live executable: not found", completed.stdout)
        self.assertIn("Live executable version: unavailable", completed.stdout)
        self.assertIn("Credentials:", completed.stdout)
        self.assertIn("Seatbelt:", completed.stdout)
        self.assertIn(
            "agent executable not found: definitely-missing-codex",
            completed.stdout,
        )
        self.assertNotIn(
            "pass  deterministic inspection-journey",
            completed.stdout,
        )

    def test_generated_publication_deterministic_contract(self) -> None:
        completed = subprocess.run(
            [
                str(EVALUATION_ROOT / "run"),
                "--layer",
                "deterministic",
                "--scenario",
                "publication-generated-push",
                "--model",
                "summary-model",
                "--reasoning-effort",
                "medium",
            ],
            cwd=EVALUATION_ROOT.parents[1],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stdout)
        self.assertIn("pass  deterministic publication-generated-push", completed.stdout)
        self.assertIn("Model: summary-model", completed.stdout)
        self.assertIn("Reasoning effort: medium", completed.stdout)
        evidence_line = next(
            line
            for line in completed.stdout.splitlines()
            if line.startswith("Evidence: ")
        )
        summary = json.loads(
            (Path(evidence_line.removeprefix("Evidence: ")) / "summary.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(
            {
                "adapter": "codex-exec",
                "agent": "Codex CLI",
                "model": "summary-model",
                "reasoning_effort": "medium",
            },
            summary["configured_agent"],
        )
        self.assertEqual(
            {
                "behavioral_gate": False,
                "credentials": None,
                "executable": None,
            },
            summary["forge"],
        )
        self.assertEqual([], summary["requested_live_trials"])
        self.assertEqual([], summary["ordered_live_verdicts"])
        self.assertEqual(0, summary["live_execution"]["retry_count"])
        self.assertTrue(
            summary["live_execution"]["evidence_directories_unique"]
        )
        self.assertEqual(
            {"deterministic", "live", "static", "manual"},
            set(summary["coverage"]["coverage_by_label"]),
        )
        deterministic = next(
            result
            for result in summary["results"]
            if result["layer"] == "deterministic"
        )
        self.assertIn("duration_seconds", deterministic["metrics"])
        self.assertIn("commands", deterministic["metrics"])
        self.assertIn("cached_input_tokens", deterministic["metrics"])
        self.assertIn("other_input_tokens", deterministic["metrics"])


if __name__ == "__main__":
    unittest.main()
