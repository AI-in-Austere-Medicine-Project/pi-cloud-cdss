"""Aliases for the packs (owner, 2026-12-16; finding 60): a medic's description linked to a condition.

A medic may describe a condition without naming it ("drank a lot of water, now confused"), and the search finds
the guideline but under the score floor, and the topic match needs a word of its title or headings. An alias
names the condition for the search. The score floor is unchanged.

Every entry needs the owner's approval: an entry is used only when "approved" is true, with "approved_by" and
"approved_on". An alias is tried only when the question as asked finds nothing, and an answer found through one
shows "Searched as: <condition>" above its findings.
"""
from __future__ import annotations

import json
import pathlib
import re

FILE = pathlib.Path(__file__).resolve().parent / "v6_pack_aliases.json"


def _norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower().replace("'", "")))


class Aliases:
    def __init__(self, path=None):
        path = pathlib.Path(path or FILE)
        rows = json.loads(path.read_text())["aliases"] if path.exists() else []
        self.rows = [r for r in rows if r.get("approved") is True]

    def match(self, question: str):
        """The condition of the first approved entry one of whose descriptions is in the question, or None."""
        q = f" {_norm(question)} "
        for r in self.rows:
            if any(f" {_norm(d)} " in q for d in r["descriptions"]):
                return r["condition"]
        return None
