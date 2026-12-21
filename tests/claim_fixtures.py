"""The labelled claim fixtures live in the package now.

`chronoguard self-check` needs them on a user's machine, so they moved to
`chronoguard.fixtures.claims`. Re-exported here so existing tests and snippets
keep working.
"""

from __future__ import annotations

from chronoguard.fixtures.claims import (  # noqa: F401
    ANSWER,
    EVIDENCE,
    EXPECTED,
    JUDGE_SET,
    LABELLED_CLAIMS,
    LabelledClaim,
    expected_counts,
)
