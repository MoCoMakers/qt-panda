"""C1 (pipeline v2): the mode-first Scan panel — capability gating, blocks that round-trip into
firmware commands, the integer-overflow check that blocks RUN, and the derived numbers."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

import scan_paths as S
import scan_panel as SPN

SPEC = S.Spec(spp=19, bins=512, scan_size=100000)


@pytest.fixture
def panel(qapp):
    p = SPN.ScanPathPanel()
    p.set_spec_source(lambda: (SPEC, 30.0, 100000.0))
    yield p
    p.close()


def test_default_is_todays_raster_and_experimental_needs_spth(panel):
    assert panel.path() == "raster" and panel.is_default()
    assert panel.problem(SPEC) is None
    blk = panel.block(SPEC)
    assert blk["id"] == "raster" and blk["transform"]["cos_q15"] == 32768
    model = panel.cmb.model()
    assert all(not model.item(i).isEnabled() for i in range(1, model.rowCount()))
    assert not panel.sb_rot.isEnabled()


def test_rotated_crosshatch_needs_xord(panel):
    """FW 5.8+ transposes cross-hatch odd frames before rotating (cap XORD); without it the
    panel refuses rotation + cross-hatch (the order would differ from the reconstruction)."""
    panel.set_capabilities({"RUN", "SPTH"})
    panel.set_path("spiral_fermat", {"turns": 128, "direction": "out-in", "sense": -1},
                   rotation_deg=15.0, sequence="crosshatch")
    assert panel.problem(SPEC) == "rotation with cross-hatch needs FW 5.8 (XORD)"


def test_spth_enables_paths_and_blocks_round_trip(panel):
    # Updated 2026-12-17: FW 5.8+ reports XORD; without it rotation + cross-hatch is refused
    # (test_rotated_crosshatch_needs_xord).  The test predated that gate.
    panel.set_capabilities({"RUN", "SPTH", "XORD"})
    model = panel.cmb.model()
    assert all(model.item(i).isEnabled() for i in range(model.rowCount() - 1))   # custom stays off
    panel.set_path("spiral_fermat", {"turns": 128, "direction": "out-in", "sense": -1},
                   rotation_deg=15.0, sequence="crosshatch")
    blk = panel.block(SPEC)
    assert blk["params"] == {"turns": 128, "direction": "out-in", "sense": -1}
    assert blk["sequence"]["id"] == "crosshatch" and blk["transform"]["rotation_deg"] == 15.0
    cmds = S.fw_commands(blk)
    assert cmds[0] == "SPTH 2 128 2 -1 0" and cmds[2] == "SSEQ 1"
    assert panel.problem(SPEC) is None
    # losing the capability (older firmware connected) falls back to the default raster
    panel.set_capabilities({"RUN"})
    assert panel.is_default()


@pytest.mark.parametrize("key,params", [
    ("spiral_arch", {"turns": 8, "speed": "cav", "direction": "in", "sense": 1}),
    ("loops_centre", {"loops": 16, "rotate_per_loop": S.TURN // 7, "sense": 1}),
    ("spokes", {"spokes": 64, "stride": 13, "sense": -1}),
    ("rose", {"loops": 32, "precession_turns_q16": 1 << 15}),
])
def test_every_path_param_survives_the_widgets(panel, key, params):
    panel.set_capabilities({"SPTH"})
    panel.set_path(key, params)
    assert S.fw_params(panel.block(SPEC)) == S.fw_params(S.make_block(key, params, SPEC))


def test_overflow_combination_blocks_run(panel):
    panel.set_capabilities({"SPTH"})
    panel.set_path("spiral_arch", {"turns": 4096})            # N * turns >= 2^31 at 512 px
    why = panel.problem(SPEC)
    assert why and "turns" in why
    panel.refresh()
    assert panel.lbl_check.text().startswith("Cannot run")


def test_derived_numbers_match_the_reviewed_mockup():
    rows = dict(SPN.derived(S.default_block(SPEC), 30.0, 100000.0))
    assert rows["Realised line rate"].startswith("10.28 Hz") and rows["Frame time"] == "49.8 s"
    assert rows["Coverage"].startswith("100%")
    assert "154.2 Hz" in rows["Drive near 158.7 Hz"]
