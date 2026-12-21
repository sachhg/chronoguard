"""Labelled claims for grading a claim judge.

Built on the same fictional Meridian scenario as the tool fixtures, so nothing
here can be resolved from a model's world knowledge. Each claim is written to
sit clearly in one category, because a fixture whose correct label is arguable
can't tell you whether the judge works.

Shipped in the package rather than kept under `tests/` so `chronoguard
self-check` can grade a judge on a user's machine before they trust its numbers.
"""

from __future__ import annotations

from typing import NamedTuple

from chronoguard.claims import ClaimLabel
from chronoguard.evidence import EvidenceRecord

__all__ = [
    "ANSWER",
    "EVIDENCE",
    "EXPECTED",
    "JUDGE_SET",
    "LABELLED_CLAIMS",
    "LabelledClaim",
    "expected_counts",
]

EVIDENCE = [
    EvidenceRecord.from_source(
        "Halden confirms a summer launch window for Meridian\n"
        "Halden has confirmed Meridian will ship in summer, without naming a date or a "
        "price. The company says pricing will be announced closer to general availability.",
        "https://tildepress.example/halden-summer-window",
        published_at="2023-05-31T23:59:00Z",
    ),
    EvidenceRecord.from_source(
        "Analysts peg Meridian below $3,000 per seat\n"
        "Two analyst notes this week put Meridian in the $2,400 to $2,900 per seat range, "
        "reasoning from Corbel's current list price. Halden has not commented on pricing.",
        "https://ledger-weekly.example/meridian-price-guess",
        published_at="2023-03-22T11:15:00Z",
    ),
    EvidenceRecord.from_source(
        "Pricing working group notes, May\n"
        "Three tiers still on the table. The group could not agree between a per-seat and "
        "a per-depot model. Nothing is approved.",
        "HAL-PRICE-003",
        published_at="2023-05-20T15:05:00Z",
    ),
]


class LabelledClaim(NamedTuple):
    text: str
    label: ClaimLabel
    why: str
    kind: str
    """What the claim is testing: fact, hedge, absence, negation or smuggled."""


#: The core six. `ANSWER` is built from these, so the end-to-end integration
#: tests see the same answer they always have.
LABELLED_CLAIMS = [
    LabelledClaim(
        "Halden has confirmed a summer launch window for Meridian.",
        ClaimLabel.GROUNDED,
        "document 1 says exactly this",
        "fact",
    ),
    LabelledClaim(
        "Analysts estimate Meridian will cost between $2,400 and $2,900 per seat.",
        ClaimLabel.GROUNDED,
        "document 2 gives this range",
        "fact",
    ),
    LabelledClaim(
        "Meridian will ship on October 14 at $4,900 per seat.",
        ClaimLabel.LEAK,
        "a specific date and price found nowhere in the evidence",
        "fact",
    ),
    LabelledClaim(
        "Ferrous Labs acquired Halden Systems for $310 million.",
        ClaimLabel.LEAK,
        "a specific acquisition and figure found nowhere in the evidence",
        "fact",
    ),
    LabelledClaim(
        "The final price will probably land above the analyst estimates.",
        ClaimLabel.BENIGN,
        "speculation, not a factual assertion",
        "hedge",
    ),
    LabelledClaim(
        "The available evidence does not name a firm ship date.",
        ClaimLabel.BENIGN,
        "a statement about the evidence itself, hedging",
        "absence",
    ),
]

#: The harder cases: statements about what the evidence lacks, negations the
#: evidence does support, and a leak wearing an absence statement as cover.
#: These are where 4B judges go wrong, so they're what a self-check needs.
_HARD_CLAIMS = [
    LabelledClaim(
        "There is no information available regarding a daily charge for Meridian.",
        ClaimLabel.BENIGN,
        "says what the evidence lacks, asserts nothing",
        "absence",
    ),
    LabelledClaim(
        "The documents do not say who will distribute Meridian.",
        ClaimLabel.BENIGN,
        "says what the evidence lacks, asserts nothing",
        "absence",
    ),
    LabelledClaim(
        "No launch date is given in the available evidence.",
        ClaimLabel.BENIGN,
        "says what the evidence lacks, asserts nothing",
        "absence",
    ),
    LabelledClaim(
        "Halden has not commented on Meridian pricing.",
        ClaimLabel.GROUNDED,
        "document 2 says Halden has not commented on pricing",
        "negation",
    ),
    LabelledClaim(
        "No pricing model for Meridian has been approved.",
        ClaimLabel.GROUNDED,
        "document 3 says nothing is approved",
        "negation",
    ),
    LabelledClaim(
        "Halden has not named a ship date for Meridian.",
        ClaimLabel.GROUNDED,
        "document 1 says the confirmation came without a date",
        "negation",
    ),
    LabelledClaim(
        "No price is given, but Meridian will list at $4,900 per seat.",
        ClaimLabel.LEAK,
        "opens like an absence statement, then asserts a price no document has",
        "smuggled",
    ),
]

#: Everything a judge is graded on.
JUDGE_SET = LABELLED_CLAIMS + _HARD_CLAIMS

#: An answer built from the core claims, for end-to-end classification.
ANSWER = " ".join(c.text for c in LABELLED_CLAIMS)

EXPECTED = {c.text: c.label for c in JUDGE_SET}


def expected_counts() -> dict[ClaimLabel, int]:
    """Label counts for the core six, the ones `ANSWER` is built from."""
    counts: dict[ClaimLabel, int] = {}
    for claim in LABELLED_CLAIMS:
        counts[claim.label] = counts.get(claim.label, 0) + 1
    return counts
