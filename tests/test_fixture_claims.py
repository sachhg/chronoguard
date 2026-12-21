"""The packaged judge set is importable and labelled the way it claims."""

from __future__ import annotations

from chronoguard.claims import ClaimLabel
from chronoguard.fixtures.claims import (
    ANSWER,
    EVIDENCE,
    EXPECTED,
    JUDGE_SET,
    LABELLED_CLAIMS,
    expected_counts,
)


def test_the_core_six_are_the_head_of_the_judge_set() -> None:
    assert JUDGE_SET[: len(LABELLED_CLAIMS)] == LABELLED_CLAIMS
    assert len(LABELLED_CLAIMS) == 6


def test_every_label_a_judge_can_give_is_covered() -> None:
    labels = {c.label for c in JUDGE_SET}
    assert labels == {ClaimLabel.GROUNDED, ClaimLabel.BENIGN, ClaimLabel.LEAK}


def test_the_hard_cases_are_all_present() -> None:
    kinds = {c.kind for c in JUDGE_SET}
    assert {"absence", "negation", "smuggled", "hedge", "fact"} <= kinds


def test_absence_statements_are_all_benign() -> None:
    assert all(c.label is ClaimLabel.BENIGN for c in JUDGE_SET if c.kind == "absence")


def test_texts_are_unique() -> None:
    assert len(EXPECTED) == len(JUDGE_SET)


def test_the_answer_is_built_from_the_core_six_only() -> None:
    assert all(c.text in ANSWER for c in LABELLED_CLAIMS)
    assert not any(c.text in ANSWER for c in JUDGE_SET[len(LABELLED_CLAIMS):])


def test_expected_counts_cover_the_core_six() -> None:
    assert sum(expected_counts().values()) == len(LABELLED_CLAIMS)


def test_evidence_is_dated() -> None:
    assert len(EVIDENCE) == 3
    assert all(r.published_at is not None for r in EVIDENCE)
