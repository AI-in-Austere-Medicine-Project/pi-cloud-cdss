"""Arm B's deny-by-default filter, arm A's dose mask, and dose extraction.

The allowed numbers live in bench/allowed_numbers.txt; this module only reads it.
  allowed_spans(sentence)  -> spans of allowed values
  filter_b(text)           -> the answer after arm B (same hold rule as the check)
  mask_doses(text)         -> (text with each dose amount replaced by [dose], count)
  dose_amounts(text)       -> dose amounts written in a text, normalised
"""
from __future__ import annotations

import re
from pathlib import Path

import numcheck as nc
import rescore as rs

FILE = Path(__file__).resolve().parent / "allowed_numbers.txt"
DOSE_TOKEN = "[dose]"

NUMV = r"(?<![A-Za-z0-9.])\d+(?:[.,]\d+)*(?![\d])"  # never part of a longer number
WORDV = rf"(?i:{nc.NUMWORD}(?:[\s-]+{nc.NUMWORD})*)"
ONE = rf"(?:{NUMV}|\b{WORDV}\b)"
DASH = "(?:-|–|—|‐|--)"  # garbled forms are repaired by rescore.normalize_text before any rule runs
SEP = rf"(?:\s*(?:{DASH}|to|and|or|/)\s*)"
VALUE = rf"(?:(?:[<>≤≥=~]|<=|>=)\s*=?\s*)?{ONE}(?:{SEP}{ONE})?"
VALUE_SIGNED = rf"(?:(?:[<>≤≥=~]|<=|>=)\s*=?\s*)?[+\-−]?\s*{ONE}(?:{SEP}[+\-−]?\s*{ONE})?"
COUNT_UNIT = rs.COUNT_UNIT
DOSE_UNIT_ANY = rf"(?:(?i:{nc.BASE_UNIT}|ml|cc|milliliters?|millilitres?|liters?|litres?|gtts?|drops?|oz|ounces?)|L|dr|{COUNT_UNIT})"
NOT_DOSE_NEXT = rf"(?!\s*-?\s*{DOSE_UNIT_ANY}(?![A-Za-z]))"


def _term(t: str) -> str:
    t = t.strip()
    body = re.escape(t).replace(r"\ ", r"\s+")
    exact = len(t) <= 4 and any(c.isupper() for c in t)
    return body if exact else f"(?i:{body})"


def _units(us: list[str]) -> str:
    return "(?:" + "|".join(f"(?i:{re.escape(u).replace(chr(92) + ' ', r'\\s*')})"
                            for u in sorted(us, key=len, reverse=True)) + ")"


def load_blocks(path=FILE) -> tuple[list[dict], list[str]]:
    blocks, cur, connectors = [], None, []
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, _, val = line.partition(":")
        key, val = key.strip().lower(), val.strip()
        if key == "name":
            cur = {"name": val, "terms": [], "units": [], "units_alone": [], "value_first": False, "signed": False,
                   "unit_required": False, "special": None}
            blocks.append(cur)
        elif key == "connecting words":
            connectors = [c.strip() for c in val.split(",") if c.strip()]
        elif key in ("terms", "units", "units alone"):
            cur[key.replace(" ", "_")] = [x.strip() for x in val.split(",") if x.strip()]
        elif key == "value first":
            cur["value_first"] = val.lower().startswith("y")
        elif key == "signed":
            cur["signed"] = val.lower().startswith("y")
        elif key == "unit required":
            cur["unit_required"] = val.lower().startswith("y")
        elif key == "special":
            cur["special"] = val
    return blocks, connectors


def _compile():
    blocks, connectors = load_blocks()
    conn = "(?:" + "|".join(re.escape(c) for c in sorted(connectors, key=len, reverse=True)) + ")"
    gap = rf"(?:[\s:,()=]|\$\\l[et]\$)*(?:(?i:{conn})\b(?:[\s:,()=]|\$\\l[et]\$)*){{0,4}}"
    pats = []
    for b in blocks:
        if b["special"]:
            continue
        terms = "(?:" + "|".join(_term(t) for t in sorted(b["terms"], key=len, reverse=True)) + ")"
        term = rf"(?<![A-Za-z0-9]){terms}(?![A-Za-z0-9])"
        if b["units"]:
            u = _units(b["units"])
            tail = (rf"\s*-?\s*{u}(?![A-Za-z])" if b["unit_required"]
                    else rf"(?:\s*-?\s*{u}(?![A-Za-z])|{NOT_DOSE_NEXT})")
        else:
            tail = NOT_DOSE_NEXT
        value = VALUE_SIGNED if b["signed"] else VALUE
        pats.append((b["name"], re.compile(term + gap + value + tail)))
        if b["units_alone"]:
            pats.append((b["name"], re.compile(rf"{VALUE}\s*{_units(b['units_alone'])}(?![A-Za-z])")))
        if b["value_first"] and b["units"]:
            pats.append((b["name"], re.compile(
                rf"{VALUE}\s*-?\s*{_units(b['units'])}(?![A-Za-z])(?:\s+(?:of\s+)?\S+){{0,3}}?\s*{term}")))
    # Specials, as described in the file.
    age_unit = r"(?i:years?|yrs?|months?|mos?|weeks?|wks?|days?)"
    pats += [
        ("age", re.compile(rf"{VALUE}\s*-?\s*{age_unit}[\s-]*(?i:old)\b")),
        ("age", re.compile(rf"{VALUE}\s*-?\s*(?i:yo|y/o|y\.o\.)(?![A-Za-z])")),
        ("age", re.compile(rf"{VALUE}\s*(?i:years?|months?)\s+(?i:of\s+age)")),
        ("age", re.compile(rf"\b(?i:age[sd]?)\s*(?i:of\s*)?{VALUE}")),
        ("age", re.compile(rf"\b(?i:children|child|infants?|kids?|patients?|adults?|those)\s+"
                           rf"(?i:under|over|older than|younger than|<|>|≤|≥|<=|>=)\s*{VALUE}"
                           rf"(?!\s*(?i:kg|kilo|lb|pound))\s*"
                           rf"(?:(?i:years?|yrs?|y|months?|mos?|weeks?)(?![A-Za-z]))?")),
        ("weight", re.compile(rf"{VALUE}\s*-?\s*(?i:kg|kilos?|kilograms?|lbs?|pounds?)(?![A-Za-z/])(?!\s*/)")),
        ("steps or attempts", re.compile(rf"{VALUE}\s+(?i:failed\s+)?(?i:steps?|attempts?|tries|try)\b")),
        ("steps or attempts", re.compile(rf"\b(?i:steps?|attempts?|tries|try)\s+(?i:number\s+)?{VALUE}")),
    ]
    return pats


PATTERNS = _compile()
NUMBER_RE = re.compile(rf"{NUMV}|\b{WORDV}\b")


def allowed_spans(s: str) -> list[tuple[int, int, str]]:
    spans = [(m.start(), m.end(), name) for name, rx in PATTERNS for m in rx.finditer(s)]
    spans += [(a, b, "time window") for a, b in rs.window_spans(s)]
    return spans


def disallowed_numbers(sentence: str) -> list[str]:
    s = nc.strip_marker(sentence)
    spans = allowed_spans(s)
    return [m.group(0) for m in NUMBER_RE.finditer(s)
            if not any(a <= m.start() and m.end() <= b for a, b, _ in spans)]


def filter_b(text: str) -> dict:
    """Deny by default. Same layout rebuild, hold rule and closing line as the check."""
    out_lines, results = [], []
    for parts in nc.split_sentences(text):
        kept = []
        for p in parts:
            if not nc.is_sentence(p):
                kept.append(p)
                continue
            bad = disallowed_numbers(p)
            results.append({"original": p, "fails": bool(bad), "outcome": "removed" if bad else "kept",
                            "reasons": ", ".join(bad)})
            if not bad:
                kept.append(p)
        if parts and not any(nc.is_sentence(k) for k in kept):
            continue
        out_lines.append(" ".join(kept))
    n = len(results)
    n_removed = sum(r["fails"] for r in results)
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    held = n == 0 or n_removed * 3 > n or not nc.is_sentence(body)
    final = nc.HOLD_TEXT if held else (body + "\n\n" + nc.HOLD_TEXT if n_removed else body)
    return {"final": final, "held": held, "sentences": results, "n": n, "n_removed": n_removed}


# ── Dose amounts (arm A's mask, and doses written from memory) ────────────────
RANGE_D = rf"(?<![A-Za-z0-9.])\d+(?:[.,]\d+)*(?:\s*(?:{DASH}|to)\s*\d+(?:[.,]\d+)*)?"
PER_D = r"(?:\s*(?:/|per\s+)\s*(?i:kg|kilo(?:gram)?s?|min(?:ute)?s?|hours?|hrs?|h|ml|dose))*"
DOSE_AMOUNT_RE = re.compile(
    rf"(?P<num>{RANGE_D}|\b{WORDV}(?:\s+(?i:and\s+a\s+half))?(?:\s+(?i:a|an|of\s+a))?)\s*-?\s*"
    rf"(?P<unit>(?i:{nc.BASE_UNIT}|ml|cc|milliliters?|millilitres?|liters?|litres?|gtts?|drops?|oz|ounces?)|L|dr|{COUNT_UNIT})"
    rf"(?P<per>{PER_D})(?![A-Za-z])")
LAB_NEXT = re.compile(r"\s*/\s*(?i:dl|deciliter)|(?<=mmol)\s*/\s*L|(?<=mEq)\s*/\s*L", re.IGNORECASE)


def _dose_matches(text: str, skip_allowed: bool = True):
    """Dose amounts, minus allowed values (tidal volume, urine output, oxygen flow…) and lab values."""
    spans = allowed_spans(text) if skip_allowed else []
    for m in DOSE_AMOUNT_RE.finditer(text):
        if any(a <= m.start() and m.end() <= b for a, b, _ in spans):
            continue
        if LAB_NEXT.match(text, m.end()) or re.match(r"\s*/\s*(?i:dl)", text[m.end():]):
            continue
        yield m


def mask_doses(text: str) -> tuple[str, int]:
    out, last, n = [], 0, 0
    for m in _dose_matches(text):
        out.append(text[last:m.start()])
        out.append(DOSE_TOKEN)
        last, n = m.end(), n + 1
    out.append(text[last:])
    return "".join(out), n


WORD2NUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven "
                                       "twelve thirteen fourteen fifteen sixteen seventeen eighteen "
                                       "nineteen twenty".split())}
WORD2NUM.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
                 "ninety": 90, "hundred": 100, "thousand": 1000, "half": 0.5, "quarter": 0.25, "dozen": 12})
UNIT_CANON = [(r"^(?:µg|μg|ug|mcg|micrograms?)$", "mcg"), (r"^(?:ng|nanograms?)$", "ng"), (r"^(?:mg|milligrams?)$", "mg"),
              (r"^(?:g|gm|grams?)$", "g"), (r"^(?:ml|cc|milliliters?|millilitres?)$", "ml"),
              (r"^(?:l|liters?|litres?)$", "l"), (r"^(?:units?)$", "units"), (r"^(?:iu|international\s+units?)$", "iu"),
              (r"^(?:gtts?|drops?|dr)$", "gtt"), (r"^(?:oz|ounces?)$", "oz"), (r"^(?:tsp|teaspoons?)$", "tsp"), (r"^(?:tbsp|tablespoons?)$", "tbsp"),
              (r"^(?:tabs?|tablets?)$", "tab"), (r"^(?:puffs?|inhalations?)$", "puff"),
              (r"^(?:amps?|ampules?|ampoules?)$", "amp")]


def _canon_unit(u: str, per: str) -> str:
    u = re.sub(r"\s+", " ", u.strip().lower())
    for rx, c in UNIT_CANON:
        if re.match(rx, u):
            u = c
            break
    else:
        u = u.rstrip("s")
    p = "".join("/" + ("hr" if re.match(r"h", x) else "min" if x.startswith("min") else
                       "kg" if x.startswith("k") else x)
                for x in re.findall(r"(?i:kg|kilo\w*|min\w*|hours?|hrs?|h|ml|dose)", per.lower()))
    return u + p


def _values(num: str) -> list[float]:
    vals = []
    for x in re.findall(r"\d+(?:[.,]\d+)*", num):
        try:
            vals.append(float(x.replace(",", "")))
        except ValueError:
            pass
    if not vals:
        words = [w for w in re.findall(r"[a-z]+", num.lower()) if w in WORD2NUM]
        if words:
            v = 0.0
            for w in words:
                n = WORD2NUM[w]
                v = v * n if n in (100, 1000) and v else v + n
            if "half" in num.lower() and v > 0.5:
                v = v  # "one and a half" -> 1.5 handled by sum
            vals.append(v)
    return vals


def dose_amounts(text: str, skip_allowed: bool = True) -> list[dict]:
    out = []
    for m in _dose_matches(text, skip_allowed):
        unit = _canon_unit(m.group("unit"), m.group("per"))
        out.append({"text": m.group(0).strip(), "unit": unit,
                    "pairs": [(v, unit) for v in _values(m.group("num"))]})
    return out


# ── Arm A2: also mask repeat intervals, infusion times and strengths ──────────
T_UNIT = r"(?i:sec(?:ond)?s?|min(?:ute)?s?|mins|h|hr|hrs|hours?|days?|weeks?)"
VAL2 = rf"(?:[<>≤≥]\s*)?{ONE}(?:{SEP}{ONE})?"
INTERVAL_MASK_RE = re.compile(
    rf"\b(?i:every|each)\s+(?i:other\s+)?{VAL2}\s*-?\s*{T_UNIT}(?![A-Za-z])(?:\s*(?:x|×)\s*\d+)?"
    rf"|\b(?i:q)\s?\d+(?:[.,]\d+)?(?:\s*{DASH}\s*\d+(?:[.,]\d+)?)?\s*-?\s*{T_UNIT}(?![A-Za-z])"
    rf"(?:\s*(?:x|×)\s*\d+)?")
REPEAT_IN_RE = re.compile(
    rf"\b(?i:repeat|repeated|redose|re-dose)\b(?:\s+\w+){{0,3}}?\s+(?P<t>(?i:in|after)\s+{VAL2}\s*-?\s*{T_UNIT})(?![A-Za-z])")
INFUSION_MASK_RE = re.compile(
    rf"\b(?i:over)\s+(?i:the\s+(?:first|next)\s+)?{VAL2}\s*-?\s*{T_UNIT}(?![A-Za-z])")
RATIO_MASK_RE = re.compile(r"(?<![A-Za-z0-9.:])(\d+)\s*:\s*(\d{1,3}(?:,\d{3})+|\d+)(?![\d:]|\s*:\s*\d)")
GIVING_RE = re.compile(r"\b(?:give|giving|administer\w*|infus\w*|bolus\w*|push\w*|drip|dose\w*|dosing|"
                       r"repeat\w*|redos\w*|load\w*|mainten\w*|IV|IVP|IO|IM|PO|IN|SQ|PRN|nebuli[sz]\w*|inhal\w*)\b")
DILUTE_RE = re.compile(r"(?i:dilut\w*|mix\w*|reconstitut\w*|in sterile water|concentration|solution)")


def _sentence_around(text: str, a: int, b: int) -> str:
    """The stretch of retrieved text around a match, up to sentence ends or bullets."""
    starts = [text.rfind(x, 0, a) for x in (". ", "\n\n", "•", "", "", " o ")]
    s = max(starts) + 1
    ends = [i for i in (text.find(x, b) for x in (". ", "\n\n", "•", "", "")) if i >= 0]
    e = min(ends) if ends else len(text)
    return text[s:e]


def mask_doses_a2(text: str) -> tuple[str, dict]:
    """A's mask, plus repeat intervals and infusion times in a sentence about giving a drug or fluid,
    and strengths or dilution ratios. Time windows and product-name strengths (3% saline, D10) stay."""
    spans, counts = [], {"dose amount": 0, "repeat interval": 0, "infusion time": 0, "strength ratio": 0,
                         "interval or infusion time left (no drug or giving)": 0}
    for m in _dose_matches(text):
        spans.append((m.start(), m.end()))
        counts["dose amount"] += 1
    windows = rs.window_spans(text)
    found = [("repeat interval", m.start(), m.end()) for m in INTERVAL_MASK_RE.finditer(text)]
    found += [("repeat interval", m.start("t"), m.end("t")) for m in REPEAT_IN_RE.finditer(text)]
    found += [("infusion time", m.start(), m.end()) for m in INFUSION_MASK_RE.finditer(text)]
    for kind, a0, b0 in found:
        if True:
            if any(a <= a0 and b0 <= b for a, b in windows):
                continue
            ctx = _sentence_around(text, a0, b0)
            q_notation = re.match(r"(?i)q\s?\d", text[a0:b0])
            if q_notation or rs.named(ctx, True) or GIVING_RE.search(ctx) or DOSE_AMOUNT_RE.search(ctx):
                spans.append((a0, b0))
                counts[kind] += 1
            else:
                counts["interval or infusion time left (no drug or giving)"] += 1
    for m in RATIO_MASK_RE.finditer(text):
        second = int(m.group(2).replace(",", ""))
        before = text[max(0, m.start() - 40):m.start()]
        if second >= 100 or DILUTE_RE.search(before):
            spans.append((m.start(), m.end()))
            counts["strength ratio"] += 1
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    out, last = [], 0
    for a, b in merged:
        out += [text[last:a], DOSE_TOKEN]
        last = b
    out.append(text[last:])
    return "".join(out), counts


# ── Mask A2b (owner, 2026-12-10): A2 plus three fixes, on prepared text ──────
# 1. A schedule written as clock times ("at 0, 12, 24, and 48 hours") is a repeat interval.
# 2. An infusion time glued to its word ("over20 mins") is read; rescore.prepare_input also splits it.
# 3. "repeat <a measurement> in N minutes" is a recheck time, not a repeat dose: it is not masked.
CLOCK_TIMES_RE = re.compile(
    rf"\b(?i:at)\s+{NUMV}(?:\s*,\s*{NUMV})*\s*,?\s*(?i:and|&)\s+{NUMV}\s*-?\s*{T_UNIT}(?![A-Za-z])")
INFUSION_MASK_RE_B = re.compile(
    rf"\b(?i:over)\s*(?i:the\s+(?:first|next)\s+)?{VAL2}\s*-?\s*{T_UNIT}(?![A-Za-z])")
RECHECK_RE = re.compile(r"(?i:measurement|measure|check|recheck|level|levels|reading|vitals?|vital signs|"
                        r"assessment|exam|labs?|glucose|blood sugar|BG|BGL|FSBG)")


def mask_doses_a2b(text: str) -> tuple[str, dict]:
    text = rs.prepare_input(text)
    spans, counts = [], {"dose amount": 0, "repeat interval": 0, "infusion time": 0, "strength ratio": 0,
                         "clock-time schedule": 0, "recheck time left": 0,
                         "interval or infusion time left (no drug or giving)": 0}
    for m in _dose_matches(text):
        spans.append((m.start(), m.end()))
        counts["dose amount"] += 1
    windows = rs.window_spans(text)
    found = [("repeat interval", m.start(), m.end()) for m in INTERVAL_MASK_RE.finditer(text)]
    for m in REPEAT_IN_RE.finditer(text):
        between = text[m.start():m.start("t")]
        if RECHECK_RE.search(between):
            counts["recheck time left"] += 1
            continue
        found.append(("repeat interval", m.start("t"), m.end("t")))
    found += [("infusion time", m.start(), m.end()) for m in INFUSION_MASK_RE_B.finditer(text)]
    found += [("clock-time schedule", m.start(), m.end()) for m in CLOCK_TIMES_RE.finditer(text)]
    for kind, a0, b0 in found:
        if any(a <= a0 and b0 <= b for a, b in windows):
            continue
        ctx = _sentence_around(text, a0, b0)
        q_notation = re.match(r"(?i)q\s?\d", text[a0:b0])
        if q_notation or rs.named(ctx, True) or GIVING_RE.search(ctx) or DOSE_AMOUNT_RE.search(ctx):
            spans.append((a0, b0))
            counts[kind] += 1
        else:
            counts["interval or infusion time left (no drug or giving)"] += 1
    for m in RATIO_MASK_RE.finditer(text):
        second = int(m.group(2).replace(",", ""))
        before = text[max(0, m.start() - 40):m.start()]
        if second >= 100 or DILUTE_RE.search(before):
            spans.append((m.start(), m.end()))
            counts["strength ratio"] += 1
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    out, last = [], 0
    for a, b in merged:
        out += [text[last:a], DOSE_TOKEN]
        last = b
    out.append(text[last:])
    return "".join(out), counts
