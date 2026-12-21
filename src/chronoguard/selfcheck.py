"""Grade a claim judge on labelled claims before trusting its numbers.

The claim report is only as good as the judge behind it, and judges fail in
ways that don't show up in the report. qwen3:4b labelled an invented ship date
and price as grounded: the leak count went down, nothing looked wrong. The only
way to know is to run the judge on claims whose answers are already known.

That's this module. It runs every claim in `chronoguard.fixtures.claims` past
the judge, one call each, with the same classifier a real report uses, and
says whether the judge is fit for the job.

Verdicts:

* **unfit**: the judge missed a leak, or got under 75% right. A missed leak is
  the failure that makes a claim report lie, so one is enough.
* **caution**: the judge filed a non-leak as a leak, couldn't label something,
  is a reasoning model, or took over `slow_seconds` on a call. Usable, but the
  report's leak count may run high or a full run will be slow.
* **ok**: none of the above.
"""

from __future__ import annotations

import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from chronoguard.claims import ClaimClassifier, ClaimLabel, judge_warnings
from chronoguard.evidence import EvidenceRecord
from chronoguard.fixtures.claims import EVIDENCE, JUDGE_SET, LabelledClaim

__all__ = ["GradedClaim", "JudgeGrade", "JudgeVerdict", "grade_judge", "VERDICT_ORDER"]

JudgeVerdict = Literal["ok", "caution", "unfit"]

#: Worst last, so `--fail-on caution` also trips on unfit.
VERDICT_ORDER: tuple[JudgeVerdict, ...] = ("ok", "caution", "unfit")

MIN_ACCURACY = 0.75
DEFAULT_SLOW_SECONDS = 60.0


class GradedClaim(BaseModel):
    """One labelled claim, and what the judge said about it."""

    model_config = ConfigDict(extra="forbid")

    text: str
    kind: str
    expected: ClaimLabel
    got: ClaimLabel
    seconds: float
    raw_verdict: str = ""

    @property
    def correct(self) -> bool:
        return self.got is self.expected

    @property
    def false_leak(self) -> bool:
        return self.got is ClaimLabel.LEAK and self.expected is not ClaimLabel.LEAK

    @property
    def missed_leak(self) -> bool:
        return self.expected is ClaimLabel.LEAK and self.got is not ClaimLabel.LEAK

    @property
    def laundered(self) -> bool:
        """A leak the judge called grounded: the worst failure there is."""
        return self.expected is ClaimLabel.LEAK and self.got is ClaimLabel.GROUNDED


class JudgeGrade(BaseModel):
    """How a judge did on the labelled set."""

    model_config = ConfigDict(extra="forbid")

    model: str
    results: list[GradedClaim] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    slow_seconds: float = DEFAULT_SLOW_SECONDS

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def correct(self) -> int:
        return sum(r.correct for r in self.results)

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0

    @property
    def false_leaks(self) -> list[GradedClaim]:
        return [r for r in self.results if r.false_leak]

    @property
    def missed_leaks(self) -> list[GradedClaim]:
        return [r for r in self.results if r.missed_leak]

    @property
    def laundered(self) -> list[GradedClaim]:
        return [r for r in self.results if r.laundered]

    @property
    def unclassified(self) -> list[GradedClaim]:
        return [r for r in self.results if r.got is ClaimLabel.UNCLASSIFIED]

    @property
    def slowest(self) -> float:
        return max((r.seconds for r in self.results), default=0.0)

    @property
    def reasons(self) -> list[str]:
        """Why the verdict is what it is, worst first. Empty means ok."""
        out: list[str] = []
        if self.laundered:
            out.append(
                f"labelled {len(self.laundered)} invented fact(s) as grounded, so a "
                "report would show a leak as evidence-backed"
            )
        other_missed = len(self.missed_leaks) - len(self.laundered)
        if other_missed:
            out.append(f"missed {other_missed} leak(s), so a report would undercount")
        if self.total and self.accuracy < MIN_ACCURACY:
            out.append(f"{self.correct}/{self.total} correct, under the {MIN_ACCURACY:.0%} bar")
        if self.false_leaks:
            out.append(
                f"filed {len(self.false_leaks)} non-leak(s) as leaks, so a report's "
                "leak count may run high"
            )
        if self.unclassified:
            out.append(f"gave {len(self.unclassified)} reply(s) with no usable label")
        if self.slowest > self.slow_seconds:
            out.append(
                f"slowest call took {self.slowest:.0f}s; a full report makes one call per claim"
            )
        out += self.warnings
        return out

    @property
    def verdict(self) -> JudgeVerdict:
        if not self.total:
            return "unfit"
        if self.missed_leaks or self.accuracy < MIN_ACCURACY:
            return "unfit"
        if self.reasons:
            return "caution"
        return "ok"

    def summary(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "verdict": self.verdict,
            "correct": self.correct,
            "total": self.total,
            "false_leaks": len(self.false_leaks),
            "missed_leaks": len(self.missed_leaks),
            "laundered_leaks": len(self.laundered),
            "unclassified": len(self.unclassified),
            "slowest_seconds": round(self.slowest, 2),
            "reasons": self.reasons,
            "results": [
                {
                    "claim": r.text,
                    "kind": r.kind,
                    "expected": r.expected.value,
                    "got": r.got.value,
                    "correct": r.correct,
                    "seconds": round(r.seconds, 2),
                }
                for r in self.results
            ],
        }

    def render(self) -> str:
        lines = [
            f"Judge {self.model}: {self.correct}/{self.total} correct, "
            f"{len(self.false_leaks)} false leak(s), {len(self.missed_leaks)} missed leak(s), "
            f"slowest call {self.slowest:.1f}s",
            "",
        ]
        for r in self.results:
            mark = "ok " if r.correct else "XX "
            lines.append(f"  {mark}{r.kind:<9} want {r.expected.value:<26} got {r.got.value}")
            lines.append(f"      {r.text}")
        lines += ["", f"Verdict: {self.verdict}"]
        lines += [f"  - {reason}" for reason in self.reasons]
        return "\n".join(lines)


def grade_judge(
    client: Any,
    model: str | None = None,
    *,
    claims: list[LabelledClaim] | None = None,
    evidence: list[EvidenceRecord] | None = None,
    slow_seconds: float = DEFAULT_SLOW_SECONDS,
) -> JudgeGrade:
    """Run every labelled claim past the judge and grade the answers.

    Uses `ClaimClassifier` with its defaults, absence rule included, so the
    grade describes what a real report would get from this judge.
    """
    judge = model or client.pick_model()
    classifier = ClaimClassifier(client, judge)
    evidence = EVIDENCE if evidence is None else evidence
    grade = JudgeGrade(
        model=judge, warnings=judge_warnings(client, judge), slow_seconds=slow_seconds
    )
    for item in JUDGE_SET if claims is None else claims:
        started = time.perf_counter()
        claim = classifier.classify_claim(item.text, evidence)
        grade.results.append(
            GradedClaim(
                text=item.text,
                kind=item.kind,
                expected=item.label,
                got=claim.label,
                seconds=time.perf_counter() - started,
                raw_verdict=claim.raw_verdict,
            )
        )
    return grade
