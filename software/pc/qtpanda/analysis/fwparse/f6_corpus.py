"""Audit F6: every command ever journaled, parsed as the firmware reads it (PROT 1 = Teensy
Serial.parseInt/parseFloat, PROT 2 = FW 5.7 strtol/strtod), against the value the PC meant
(Python parse of the whitespace tokens).  Read-only.  Output f6.json"""
# repo-relative paths (no machine-specific paths in version control, CLAUDE.md)
import os as _os, sys as _sys
_QT = _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
_REPO = _os.path.abspath(_os.path.join(_QT, "..", "..", ".."))
if _QT not in _sys.path:
    _sys.path.insert(0, _QT)
import data_paths  # noqa: E402
import collections, glob, json, math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
import numpy as np
import fw_args as A

DATA = (data_paths.DATA_ROOT + "/")
SIG = A.signatures()


def meant(cmd, sig):
    toks = cmd[4:].split()
    out = []
    for k, t in zip(sig, toks + [None] * len(sig)):
        if t is None:
            out.append(None); continue
        try:
            out.append(int(float(t)) if k == "i" else float(np.float32(float(t))))
        except ValueError:
            out.append("?")
    return tuple(out)


def same(a, b):
    return a == b or (isinstance(a, float) and isinstance(b, float) and math.isclose(a, b, rel_tol=1e-6))


cmds = collections.Counter()
for jp in glob.glob(DATA + "*/session_*.jsonl"):
    for ln in open(jp, encoding="utf-8", errors="replace"):
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if r.get("type") == "command":
            cmds[str(r["data"].get("cmd", ""))] += 1
res = {"distinct": len(cmds), "total": sum(cmds.values()), "unknown_commands": {}, "diverge": {1: [], 2: []},
       "missing_args": []}
for c, n in cmds.items():
    name = c[:4]
    if name not in SIG:
        res["unknown_commands"][name] = res["unknown_commands"].get(name, 0) + n
        continue
    sig = SIG[name]
    if not sig:
        continue
    want = meant(c, sig)
    if None in want:
        res["missing_args"].append([c, n])
    for prot in (1, 2):
        got = A.parse(c, prot, sig)
        if not all(w is None or same(w, g) for w, g in zip(want, got)):
            res["diverge"][prot].append([c, n, list(want), list(got)])
print("distinct", res["distinct"], "total", res["total"])
for prot in (1, 2):
    d = res["diverge"][prot]
    print(f"PROT {prot}: {len(d)} distinct commands ({sum(x[1] for x in d)} sends) parse differently from what was meant")
    for x in sorted(d, key=lambda x: -x[1])[:12]:
        print("   ", x)
print("missing args:", res["missing_args"][:10])
print("not in firmware:", res["unknown_commands"])
json.dump(res, open(os.path.join(HERE, "f6.json"), "w"), indent=1)
