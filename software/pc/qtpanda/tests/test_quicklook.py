"""quicklook.register: recovers a known shift and its sign on a synthetic band-passed field."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "analysis"))
import numpy as np
import quicklook as q


def test_register_recovers_shift_and_sign():
    rng = np.random.default_rng(1)
    a = q.ndi.gaussian_filter(rng.normal(size=(128, 256)), 2.0)
    b = np.roll(a, (-12, 23), (0, 1))
    m = np.ones_like(a, bool)
    dy, dx, r = q.register(a, m, b, m)
    assert (dy, dx) == (-12, 23) and r > 0.99


def test_register_with_holes():
    rng = np.random.default_rng(2)
    a = q.ndi.gaussian_filter(rng.normal(size=(128, 256)), 2.0)
    b = np.roll(a, (5, -9), (0, 1))
    m0 = rng.random(a.shape) > 0.2
    m1 = rng.random(a.shape) > 0.2
    dy, dx, r = q.register(a, m0, b, m1)
    assert (dy, dx) == (5, -9) and r > 0.95
