"""The shapes the v6 pipeline must hand back (V6_PLAN.md sections 12 to 14), and today's stand-in.

The acceptance tests call turn(record, text) and read what it returns. Today nothing builds a summary, a
screen, a label or a patient record, so the stand-in returns what the bench serves for that question (the
model lane's A2b answer, when the question is in the bench set) in the new shape, with everything else
empty. The tests fail today by design. To test the built pipeline, replace turn() with it.
"""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "flagged"))


@dataclasses.dataclass
class Record:
    """The patient, kept by code (P5). "New patient" empties it."""
    age_years: float | None = None
    weight_kg: float | None = None
    given: list = dataclasses.field(default_factory=list)
    conditions: list = dataclasses.field(default_factory=list)
    vitals: dict = dataclasses.field(default_factory=dict)
    said: list = dataclasses.field(default_factory=list, compare=False, repr=False)  # stand-in only

    def is_empty(self) -> bool:
        return self == Record()


@dataclasses.dataclass
class Finding:
    guideline: str          # the guideline's title, as the screen shows it
    page: int | str
    text: str               # after the check (V6_CHECK_RULES.md 6a.1)


@dataclasses.dataclass
class DrugRow:
    name: str
    use: str
    in_pocket: bool
    mark: str               # "in Pocket" or "not in Pocket: name and use only"


@dataclasses.dataclass
class Screen:
    findings: list = dataclasses.field(default_factory=list)   # [Finding]
    drugs: list = dataclasses.field(default_factory=list)      # [DrugRow]
    markers: list = dataclasses.field(default_factory=list)    # ["<Drug>: ask for the dose."]

    def text(self) -> str:
        return "\n".join([f"{f.guideline} p.{f.page}\n{f.text}" for f in self.findings]
                         + [f"{d.name}: {d.use}" for d in self.drugs] + list(self.markers))


@dataclasses.dataclass
class Answer:
    label: str | None             # "Signed" | "Protocol" | "Reference"
    lane: str                     # "card" | "model" | "pocket" | "record"
    spoken: str                   # everything said aloud
    summary: str | None = None    # the spoken summary (model lane only), fixed lines included
    screen: Screen | None = None
    card_id: str | None = None
    model_called: bool = False
    pocket: dict | None = None    # Pocket's turn as sent: {"kind", "text", "asks", "choices"}


def new_record() -> Record:
    return Record()


# ── today's stand-in ────────────────────────────────────────────────────────

def _bench_answer(text: str, history: list) -> str | None:
    """The bench's served answer (MedGemma 2 26B, A2b, the adopted check) for a bench question, else None."""
    try:
        import test_flagged as tf
    except Exception:  # pragma: no cover - the bench data is missing
        return None
    qs, _, _ = tf._data()
    for qid, q in qs.items():
        if q["query"].strip().lower() == text.strip().lower() and [h["query"] for h in q.get("history") or []] == history:
            return tf.served("medgemma2-26b-a4b-Q4", qid)
    return None


def turn(record: Record, text: str) -> Answer:
    """TODAY: the bench's model-lane answer, shaped as an Answer. No label, summary, screen, card, Pocket
    hand-off or record exists yet. Replace with the v6 pipeline."""
    served = _bench_answer(text, list(record.said))
    record.said.append(text)
    return Answer(label=None, lane="model", spoken=served or "", summary=None, screen=None,
                  model_called=served is not None)
