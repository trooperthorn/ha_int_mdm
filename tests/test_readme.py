"""The README's summary of the policy switches follows POLICY_FLAGS.

The README once said thirteen switches after two more had been added, so the
count and the list are checked against the code instead of by hand.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from custom_components.local_mdm.const import POLICY_FLAGS

ROOT = Path(__file__).resolve().parent.parent
NUMBER_WORDS = (
    "Zero",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
    "Twenty",
)


def _switch_names() -> list[str]:
    """The names Home Assistant shows for the policy switches."""
    strings = json.loads(
        (ROOT / "custom_components/local_mdm/translations/en.json").read_text(encoding="utf-8")
    )
    return [strings["entity"]["switch"][key]["name"] for key in POLICY_FLAGS]


def test_readme_counts_and_lists_every_policy_switch() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    # The bullet wraps over several lines; [^)] also matches the line breaks.
    match = re.search(r"^- (\w+) policy switches \(([^)]*)\)", readme, re.MULTILINE)
    assert match, "README.md has no '- <Number> policy switches (...)' bullet"

    assert len(POLICY_FLAGS) < len(NUMBER_WORDS), "extend NUMBER_WORDS"
    assert match.group(1) == NUMBER_WORDS[len(POLICY_FLAGS)]

    listed = [item.strip() for item in " ".join(match.group(2).split()).split(",")]
    assert sorted(item.casefold() for item in listed) == sorted(
        name.casefold() for name in _switch_names()
    )
