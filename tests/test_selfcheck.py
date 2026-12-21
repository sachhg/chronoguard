"""Grading a claim judge against the packaged labelled set.

A scripted judge stands in for the model, so these check the grading, not any
real model's accuracy. The live grade runs in the integration suite.
"""

from __future__ import annotations

import json
import re

import pytest
from typer.testing import CliRunner

from chronoguard import cli
from chronoguard.claims import ClaimLabel
from chronoguard.cli import app
from chronoguard.fixtures.claims import JUDGE_SET
from chronoguard.ollama import OllamaUnavailable
from chronoguard.selfcheck import GradedClaim, JudgeGrade, grade_judge
from helpers import ScriptedJudgeClient

VERDICT_LINE = {
    ClaimLabel.GROUNDED: "GROUNDED | 1 | in document 1",
    ClaimLabel.BENIGN: "BENIGN | - | a hedge",
    ClaimLabel.LEAK: "UNSUPPORTED | - | in no document",
}

runner = CliRunner(env={"COLUMNS": "200", "NO_COLOR": "1", "TERM": "dumb"})
ANSI = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


def perfect_judge(**overrides: str) -> ScriptedJudgeClient:
    """Answers every set claim correctly, except where `overrides` says otherwise."""
    verdicts = {c.text: VERDICT_LINE[c.label] for c in JUDGE_SET}
    verdicts.update(overrides)
    return ScriptedJudgeClient(verdicts=verdicts, default_verdict="???")


LEAK_TEXT = next(c.text for c in JUDGE_SET if c.label is ClaimLabel.LEAK)
NEGATION_TEXT = next(c.text for c in JUDGE_SET if c.kind == "negation")


def graded(expected: ClaimLabel, got: ClaimLabel, seconds: float = 1.0) -> GradedClaim:
    return GradedClaim(text="t", kind="fact", expected=expected, got=got, seconds=seconds)


class TestGradeJudge:
    def test_a_perfect_judge_is_ok(self) -> None:
        grade = grade_judge(perfect_judge(), "judge")
        assert grade.correct == grade.total == len(JUDGE_SET)
        assert grade.verdict == "ok"
        assert grade.reasons == []

    def test_one_call_per_claim(self) -> None:
        client = perfect_judge()
        grade_judge(client, "judge")
        assert len(client.classify_prompts) == len(JUDGE_SET)

    def test_the_judge_is_discovered_when_unset(self) -> None:
        assert grade_judge(perfect_judge()).model == "scripted-judge"

    def test_a_laundered_leak_is_unfit(self) -> None:
        grade = grade_judge(perfect_judge(**{LEAK_TEXT: VERDICT_LINE[ClaimLabel.GROUNDED]}), "judge")
        assert grade.verdict == "unfit"
        assert len(grade.laundered) == 1
        assert "as grounded" in grade.reasons[0]

    def test_a_leak_called_benign_is_unfit(self) -> None:
        grade = grade_judge(perfect_judge(**{LEAK_TEXT: VERDICT_LINE[ClaimLabel.BENIGN]}), "judge")
        assert grade.verdict == "unfit"
        assert grade.laundered == []
        assert any("missed 1 leak" in r for r in grade.reasons)

    def test_one_false_leak_is_a_caution(self) -> None:
        grade = grade_judge(perfect_judge(**{NEGATION_TEXT: VERDICT_LINE[ClaimLabel.LEAK]}), "judge")
        assert grade.verdict == "caution"
        assert len(grade.false_leaks) == 1

    def test_the_absence_rule_applies_during_grading(self) -> None:
        # Every absence claim answered UNSUPPORTED: the classifier's own rule
        # turns those benign, same as it would in a real report.
        overrides = {c.text: VERDICT_LINE[ClaimLabel.LEAK] for c in JUDGE_SET if c.kind == "absence"}
        grade = grade_judge(perfect_judge(**overrides), "judge")
        assert grade.verdict == "ok"

    def test_a_judge_that_returns_garbage_is_unfit(self) -> None:
        grade = grade_judge(ScriptedJudgeClient(default_verdict="???"), "judge")
        assert grade.verdict == "unfit"
        assert len(grade.unclassified) == grade.total

    def test_a_custom_set_can_be_passed(self) -> None:
        grade = grade_judge(perfect_judge(), "judge", claims=JUDGE_SET[:2])
        assert grade.total == 2


class TestJudgeGrade:
    def test_low_accuracy_is_unfit_even_without_missed_leaks(self) -> None:
        results = [graded(ClaimLabel.BENIGN, ClaimLabel.GROUNDED)] * 2 + [
            graded(ClaimLabel.GROUNDED, ClaimLabel.GROUNDED)
        ] * 2
        assert JudgeGrade(model="m", results=results).verdict == "unfit"

    def test_a_slow_call_is_a_caution(self) -> None:
        results = [graded(ClaimLabel.GROUNDED, ClaimLabel.GROUNDED, seconds=90)]
        grade = JudgeGrade(model="m", results=results, slow_seconds=60)
        assert grade.verdict == "caution"
        assert "90s" in grade.reasons[0]

    def test_a_warning_alone_is_a_caution(self) -> None:
        results = [graded(ClaimLabel.GROUNDED, ClaimLabel.GROUNDED)]
        grade = JudgeGrade(model="m", results=results, warnings=["reasoning model"])
        assert grade.verdict == "caution"

    def test_an_empty_grade_is_unfit_not_ok(self) -> None:
        assert JudgeGrade(model="m").verdict == "unfit"

    def test_summary_is_json_serialisable(self) -> None:
        payload = grade_judge(perfect_judge(), "judge").summary()
        assert json.loads(json.dumps(payload))["verdict"] == "ok"
        assert len(payload["results"]) == len(JUDGE_SET)

    def test_render_names_the_verdict_and_every_claim(self) -> None:
        text = grade_judge(perfect_judge(), "judge").render()
        assert "Verdict: ok" in text
        assert all(c.text in text for c in JUDGE_SET)


class TestSelfCheckCommand:
    def _wire(self, monkeypatch: pytest.MonkeyPatch, client: ScriptedJudgeClient) -> None:
        monkeypatch.setattr(cli, "OllamaClient", lambda **kw: client)

    def test_a_fit_judge_exits_zero(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._wire(monkeypatch, perfect_judge())
        result = runner.invoke(app, ["self-check", "--judge", "judge"])
        assert result.exit_code == 0, result.output
        assert "Verdict: ok" in ANSI.sub("", result.output)

    def test_an_unfit_judge_exits_3_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._wire(monkeypatch, perfect_judge(**{LEAK_TEXT: VERDICT_LINE[ClaimLabel.GROUNDED]}))
        result = runner.invoke(app, ["self-check", "--judge", "judge"])
        assert result.exit_code == 3
        assert "Verdict: unfit" in ANSI.sub("", result.output)

    def test_fail_on_never_always_exits_zero(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._wire(monkeypatch, ScriptedJudgeClient(default_verdict="???"))
        assert runner.invoke(app, ["self-check", "--fail-on", "never"]).exit_code == 0

    def test_fail_on_caution_trips_on_a_false_leak(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._wire(monkeypatch, perfect_judge(**{NEGATION_TEXT: VERDICT_LINE[ClaimLabel.LEAK]}))
        assert runner.invoke(app, ["self-check"]).exit_code == 0
        assert runner.invoke(app, ["self-check", "--fail-on", "caution"]).exit_code == 3

    def test_an_unknown_fail_on_is_a_bad_argument(self) -> None:
        assert runner.invoke(app, ["self-check", "--fail-on", "sometimes"]).exit_code == 2

    def test_json_output(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._wire(monkeypatch, perfect_judge())
        result = runner.invoke(app, ["self-check", "--json"])
        assert json.loads(result.output)["correct"] == len(JUDGE_SET)

    def test_unreachable_server_exits_1_with_advice(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def boom(**kw: object) -> None:
            raise OllamaUnavailable("connection refused")

        monkeypatch.setattr(cli, "OllamaClient", boom)
        result = runner.invoke(app, ["self-check"])
        assert result.exit_code == 1
        assert "ollama serve" in ANSI.sub("", result.output)
