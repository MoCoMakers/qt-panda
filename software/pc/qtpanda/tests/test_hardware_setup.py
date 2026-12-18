"""hardware_setup: the local rig/piezo list and the dropdown that edits it.

The software ships with no entry names; every name here is made up by the test.
"""
import json
import os

import pytest

import hardware_setup


def _store(tmp_path):
    return hardware_setup.HardwareSetup(os.path.join(tmp_path, "hw.json"))


def _filled(tmp_path):
    s = _store(tmp_path)
    s.add("rig", "Rig A", notes="test rig")
    s.add("rig", "Rig B")
    s.set_current("rig", "Rig A")
    s.add("piezo", "Disc 1")
    s.set_current("piezo", "Disc 1")
    return s


def test_first_use_writes_empty_lists(tmp_path):
    s = _store(tmp_path)
    assert os.path.isfile(s.path)
    assert [k for k, _l in hardware_setup.CATEGORIES] == ["rig", "piezo"]
    for key, _l in hardware_setup.CATEGORIES:
        assert s.names(key) == []                   # no names hardcoded in software
        assert s.current(key) is None
    assert s.snapshot() == {"rig": None, "piezo": None}


def test_add_rename_delete_persist(tmp_path):
    s = _store(tmp_path)
    s.add("piezo", "PZT tube 1/4in", notes="spare")
    s.set_current("piezo", "PZT tube 1/4in")
    s.rename("piezo", "PZT tube 1/4in", "PZT tube A")
    assert s.current("piezo") == "PZT tube A"          # rename follows the selection
    s2 = _store(tmp_path)                               # reload from disk
    assert s2.current("piezo") == "PZT tube A"
    assert s2.notes("piezo", "PZT tube A") == "spare"
    s2.delete("piezo", "PZT tube A")
    assert s2.current("piezo") is None
    assert s2.snapshot()["piezo"] is None


def test_rejects_empty_and_duplicate(tmp_path):
    s = _filled(tmp_path)
    with pytest.raises(ValueError):
        s.add("rig", "  ")
    with pytest.raises(ValueError):
        s.add("rig", "Rig B")
    with pytest.raises(ValueError):
        s.rename("rig", "Rig B", "Rig A")
    with pytest.raises(KeyError):
        s.set_current("rig", "nope")


def test_snapshot_is_json_and_describes(tmp_path):
    snap = _filled(tmp_path).snapshot()
    json.dumps(snap)
    assert snap["rig"] == {"name": "Rig A", "notes": "test rig"}
    assert hardware_setup.describe(snap) == "Rig A · Disc 1"


def test_old_board_key_in_local_file_is_migrated(tmp_path):
    p = os.path.join(tmp_path, "hw.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "categories": {
            "board": {"current": "Old", "items": [{"name": "Old", "notes": "n"}]},
            "piezo": {"current": None, "items": []}}}, f)
    s = hardware_setup.HardwareSetup(p)
    assert s.current("rig") == "Old" and s.notes("rig", "Old") == "n"
    with open(p, encoding="utf-8") as f:
        on_disk = json.load(f)["categories"]
    assert "rig" in on_disk and "board" not in on_disk


def test_describe_reads_old_recordings():
    old = {"board": {"name": "Old", "notes": ""}, "piezo": {"name": "Disc", "notes": ""}}
    assert hardware_setup.entry(old, "rig")["name"] == "Old"
    assert hardware_setup.describe(old) == "Old · Disc"
    assert hardware_setup.describe({}) == "" and hardware_setup.describe(None) == ""


def test_hand_edited_file_with_stale_current(tmp_path):
    p = os.path.join(tmp_path, "hw.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "categories": {
            "rig": {"current": "gone", "items": [{"name": "X"}]}}}, f)
    s = hardware_setup.HardwareSetup(p)
    assert s.current("rig") is None                    # never names a missing entry
    assert s.names("piezo") == []                      # missing category tolerated


def test_combo_selection_emits_change(qapp, tmp_path):
    import hardware_setup_ui
    s = _filled(tmp_path)
    sel = hardware_setup_ui.SetupSelector(s)
    seen = []
    sel.changed.connect(lambda k, o, n: seen.append((k, o, n)))
    c = sel.combos["rig"]
    i = c.findData("Rig B")
    c.setCurrentIndex(i)
    c.activated.emit(i)
    assert seen == [("rig", "Rig A", "Rig B")]
    assert _store(tmp_path).current("rig") == "Rig B"
    # the edit entry is present and is not a selectable setup
    assert c.findData(hardware_setup_ui._EDIT) >= 0


def test_empty_list_combo_offers_only_edit(qapp, tmp_path):
    import hardware_setup_ui
    sel = hardware_setup_ui.SetupSelector(_store(tmp_path))
    c = sel.combos["rig"]
    assert c.currentData() is None                     # "(not set)"
    assert c.findData(hardware_setup_ui._EDIT) >= 0


def test_sweep_player_label_reads_rig_and_old_board():
    from replay.sweep_player import _setup_text
    piezo = {"name": "Disc", "notes": ""}
    assert _setup_text({"rig": {"name": "R"}, "piezo": piezo, "preamp_gain": 1}) == "R · Disc · 1X"
    assert _setup_text({"board": {"name": "B"}, "piezo": piezo}) == "B · Disc"
