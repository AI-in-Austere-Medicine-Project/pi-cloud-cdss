"""Build server/v6_english_words.txt: the real English words the search never reads as another word (owner,
2026-12-18: the spelling fix never changes a word that is already a real word).

The list is SCOWL's en_US Hunspell dictionary (size 60, 2020.12.07), every word with its affixes applied,
lower case, letters only, five letters or more (the search reads only words of five letters or more).
The old Webster's list at /usr/share/dict/words is not used for this: it carries old spellings such as
"tention", which a medic types for "tension".

    python server/tools/v6_english_words.py path/to/en_US.dic path/to/en_US.aff
"""
import pathlib
import re
import sys

OUT = pathlib.Path(__file__).resolve().parent.parent / "v6_english_words.txt"


def rules(aff: str) -> dict:
    """flag -> (kind, cross, [(strip, add, condition regex)])"""
    out, lines = {}, aff.splitlines()
    for i, line in enumerate(lines):
        p = line.split()
        if len(p) == 4 and p[0] in ("SFX", "PFX") and p[2] in ("Y", "N"):
            kind, flag, cross, n = p[0], p[1], p[2] == "Y", int(p[3])
            rows = []
            for r in lines[i + 1:i + 1 + n]:
                _, _, strip, add, cond = r.split()[:5]
                strip = "" if strip == "0" else strip
                add = "" if add == "0" else add.split("/")[0]
                rows.append((strip, add, re.compile((cond + "$") if kind == "SFX" else ("^" + cond))))
            out[flag] = (kind, cross, rows)
    return out


def forms(word: str, flags: str, rule: dict) -> set:
    out, sfx, pfx = {word}, [word], []
    for f in flags:
        kind, cross, rows = rule.get(f, (None, False, []))
        for strip, add, cond in rows:
            if kind == "SFX" and cond.search(word) and word.endswith(strip):
                w = word[:len(word) - len(strip)] + add
                out.add(w)
                if cross:
                    sfx.append(w)
            elif kind == "PFX" and cond.search(word) and word.startswith(strip):
                out.add(add + word[len(strip):])
                if cross:
                    pfx.append((strip, add))
    for strip, add in pfx:                       # a prefix with a suffix ("unhurried")
        out.update(add + w[len(strip):] for w in sfx if w.startswith(strip))
    return out


def main(dic: str, aff: str) -> None:
    rule = rules(pathlib.Path(aff).read_text(encoding="utf-8"))
    words = set()
    for line in pathlib.Path(dic).read_text(encoding="utf-8").splitlines()[1:]:
        word, _, flags = line.strip().partition("/")
        words.update(forms(word, flags, rule))
    keep = sorted({w.lower() for w in words if re.fullmatch(r"[A-Za-z]{5,}", w)})
    OUT.write_text("\n".join(keep) + "\n", encoding="utf-8")
    print(f"{len(keep)} words -> {OUT}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
