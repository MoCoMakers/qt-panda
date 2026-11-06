"""Audit P6 gate: old day sweep numbers (snapshot of the pre-v6 indexes,
analysis/revalidation/old_numbering.json) still point at the same records under the current
index.  Small days only (Oct 8, Oct 22) for speed; the all-days run is
analysis/revalidation/p6_numbering.py (4,342 numbers, 0 violations on 2026-10-25).  Skipped
where the day's data is not on this machine."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REV = os.path.join(HERE, "..", "analysis", "revalidation")
sys.path.insert(0, REV)


@pytest.mark.parametrize("day", ["2026-Oct-08", "2026-Oct-22"])
def test_old_numbers_point_at_the_same_records(day):
    import p6_numbering as P
    import data_paths
    P.DATA = data_paths._default_root() + "/"        # the recordings (read-only), not the
    if not os.path.isdir(P.DATA + day):              # suite's scratch data root
        pytest.skip("day data not on this machine")
    old = json.load(open(P.SNAP))[day]
    r = P.check_day(day, old)
    assert r["violations"] == 0, r["examples"]
    assert sum(r["kinds"].values()) == len(old)
