"""plain_pytest — run a test module with plain Python where pytest is not installed (the
project's Docker image has Python and numpy only).

    python tests/test_scan_paths.py          # from software/pc/qtpanda

A test module that supports this does

    from plain_pytest import pytest          # the real pytest when installed, else a stand-in
    ...
    if __name__ == "__main__":
        plain_pytest.run(globals())

Importing this module also puts the qtpanda package folder on sys.path (conftest.py does that
under pytest).  The stand-in covers mark.parametrize (stacked too), mark.skipif, raises and
approx.  Fixtures are not: run() skips a test whose arguments are not all parametrized, and
says so.
"""
import inspect
import itertools
import os
import sys
import traceback

_PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PKG not in sys.path:
    sys.path.insert(0, _PKG)

try:
    import pytest
except ImportError:
    class _Mark:
        @staticmethod
        def parametrize(names, values):
            def deco(fn):
                fn.__dict__.setdefault("plain_params", []).append((names, list(values)))
                return fn
            return deco

        @staticmethod
        def skipif(cond, reason=""):
            def deco(fn):
                if cond:
                    fn.plain_skip = reason
                return fn
            return deco

    class _Raises:
        def __init__(self, exc, match=None):
            self.exc = exc

        def __enter__(self):
            return self

        def __exit__(self, t, v, tb):
            assert t is not None and issubclass(t, self.exc), f"{self.exc.__name__} not raised"
            return True

    class _Approx:
        def __init__(self, v, rel=1e-6, abs=1e-12):
            self.v, self.rel, self.abs = v, rel, abs

        def __eq__(self, other):
            import math
            return math.isclose(other, self.v, rel_tol=self.rel, abs_tol=self.abs)

    class pytest:                                # noqa: N801  (stands in for the module)
        mark = _Mark()
        raises = _Raises
        approx = _Approx

        @staticmethod
        def fixture(fn=None, **_kw):             # defined, never injected: run() skips users
            return fn if fn is not None else (lambda f: f)


def _params(fn):
    """[(names, values), ...] from the stand-in or from real pytest marks."""
    if hasattr(fn, "plain_params"):
        return fn.plain_params
    return [tuple(m.args[:2]) for m in getattr(fn, "pytestmark", []) if m.name == "parametrize"]


def _skip(fn):
    if hasattr(fn, "plain_skip"):
        return fn.plain_skip
    for m in getattr(fn, "pytestmark", []):
        if m.name == "skipif" and m.args and m.args[0]:
            return m.kwargs.get("reason", "skipif")
    return None


def run(ns):
    """Call every test_* function of a module namespace, once per parametrized case."""
    passed, failed, skipped = 0, 0, []
    for name, fn in list(ns.items()):
        if not (name.startswith("test_") and inspect.isfunction(fn)):
            continue
        why = _skip(fn)
        groups = []
        for names, values in _params(fn):
            keys = [s.strip() for s in names.split(",") if s.strip()] if isinstance(names, str) \
                else list(names)
            groups.append([dict(zip(keys, v if len(keys) > 1 else (v,))) for v in values])
        given = {k for g in groups for k in (g[0] if g else {})}
        missing = [a for a in inspect.signature(fn).parameters if a not in given]
        if why or missing:
            skipped.append(f"{name} ({why or 'needs fixtures: ' + ', '.join(missing)})")
            continue
        for combo in itertools.product(*groups) if groups else [()]:
            kw = {k: v for d in combo for k, v in d.items()}
            try:
                fn(**kw)
                passed += 1
            except Exception:
                failed += 1
                print(f"FAIL {name} {kw}")
                traceback.print_exc()
    for s in skipped:
        print(f"skip {s}")
    print(f"{passed} passed, {failed} failed, {len(skipped)} skipped")
    if failed:
        sys.exit(1)
