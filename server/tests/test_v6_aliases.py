"""Finding 60 (owner, 2026-12-16): an aliases file links a medic's description to a condition. Every entry needs
the owner's approval before it is used; an answer found through one shows "Searched as: <condition>"."""
import json

import pytest

import v6_aliases
import v6_lane as lane
from test_v6_lane import API, FakeModel, chunk, needs_pocket

EAH = [chunk("Exercise-Associated Hyponatremia Guideline", 9, "Restrict fluids for a patient with exercise-associated "
             "hyponatremia. Evacuate a patient with confusion or seizures at once. Monitor the airway.", 0.4)]


def _file(tmp_path, approved):
    p = tmp_path / "aliases.json"
    p.write_text(json.dumps({"note": "", "aliases": [
        {"condition": "exercise-associated hyponatremia", "descriptions": ["drinking a lot of water"],
         "approved": approved}]}))
    return p


def test_an_approved_alias_names_its_condition(tmp_path):
    a = v6_aliases.Aliases(_file(tmp_path, True))
    assert a.match("Marathoner confused after Drinking a lot of water, what now?") == "exercise-associated hyponatremia"
    assert a.match("Marathoner confused and vomiting") is None


def test_an_alias_not_approved_is_never_used(tmp_path):
    assert v6_aliases.Aliases(_file(tmp_path, False)).match("drinking a lot of water") is None


def test_no_entry_in_the_repository_is_approved_without_the_owner():
    """Approval is the owner's act: an entry is approved only with the date and who approved it."""
    for e in json.loads(v6_aliases.FILE.read_text())["aliases"]:
        assert e["condition"] and e["descriptions"]
        assert e["approved"] is False or (e.get("approved_by") and e.get("approved_on"))


def _lane(aliases):
    def search(q):
        return list(EAH) if "hyponatremia" in q else []
    return lane.Lane(search=search, model=FakeModel("Restrict fluids."), api=API, aliases=aliases)


@needs_pocket
def test_an_answer_found_through_an_alias_says_what_it_searched_as(tmp_path):
    scr = _lane(v6_aliases.Aliases(_file(tmp_path, True))).screen_for("marathoner drinking a lot of water, confused")
    assert scr.findings and scr.searched_as == "exercise-associated hyponatremia"
    assert scr.text().startswith("Searched as: exercise-associated hyponatremia")


@needs_pocket
def test_without_an_approved_alias_nothing_is_found(tmp_path):
    scr = _lane(v6_aliases.Aliases(_file(tmp_path, False))).screen_for("marathoner drinking a lot of water, confused")
    assert not scr.findings and scr.searched_as is None


@needs_pocket
def test_an_alias_is_not_used_when_the_question_already_finds_something(tmp_path):
    ln = lane.Lane(search=lambda q: list(EAH), model=FakeModel(""), api=API,
                   aliases=v6_aliases.Aliases(_file(tmp_path, True)))
    assert ln.screen_for("drinking a lot of water and hyponatremia").searched_as is None


def test_the_aliases_file_is_read_when_the_lane_is_made_not_when_the_module_loads(tmp_path, monkeypatch):
    monkeypatch.setattr(v6_aliases, "FILE", _file(tmp_path, True))
    assert v6_aliases.Aliases().match("drinking a lot of water") == "exercise-associated hyponatremia"
