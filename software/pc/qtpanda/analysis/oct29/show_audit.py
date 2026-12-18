"""Print out/audit.json (written by scan_audit.py) part by part: python show_audit.py C1 C2 ..."""
import json
import os
import sys

r = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "audit.json")))
parts = sys.argv[1:] or ["C1", "C2", "C3", "C4", "C5"]

if "C1" in parts:
    c = r["C1_repeat"]
    print("C1 valid", {k: round(v, 2) for k, v in c["valid_frac"].items()})
    for p in c["pairs"]:
        print(" ", p["a"], p["b"], "dt", p["dt_s"],
              *[f"s{s}: {p[f's{s}']['ncc']}@{p[f's{s}']['shift']} null {p[f's{s}']['null_max']}"
                for s in (0, 2, 4)])
if "C2" in parts:
    print("C2 rotation")
    for x in r["C2_rotation"]:
        print(" ", x["scan"], "rot", x["rot_deg"], "ref", x["ref"], "best phi", x["best_phi"], x["best"],
              "at+", x["at_plus"], "at-", x["at_minus"], "median %.3f p90 %.3f" % (x["median"], x["p90"]))
if "C3" in parts:
    c = r["C3_crosshatch"]
    print("C3 valid", {k: round(v, 2) for k, v in c["valid_frac"].items()}, "transposed", c["transposed_flag"])
    for p in c["pairs"]:
        print(" ", p["kind"], p["a"], p["b"], *[f"s{s}: {p[f's{s}']['ncc']}@{p[f's{s}']['shift']}"
                                                  for s in (0, 2, 4, 8)], "null", p["null_s0"])
    print(" orient (sigma 2):")
    for o in c["orient"]:
        print("  ", o)
    best = {}
    for s in c["scale"]:
        k = (s["a"], s["b"])
        if k not in best or s["ncc"] > best[k]["ncc"]:
            best[k] = s
    print(" best axis scale:", list(best.values()))
    print(" scale at 1,1:", [s for s in c["scale"] if s["sx"] == 1.0 and s["sy"] == 1.0])
    print(" aniso:")
    for k, v in c["aniso"].items():
        print("  ", k, v)
    print(" rot90 scan rotated back vs:", c["rot90_ref"])
if "C4" in parts:
    print("C4 spokes", r["C4_spokes"])
if "C5" in parts:
    print("C5", r["C5_updown"])
if "C6" in parts:
    print("C6 row-pair (up row r vs down row r+k)")
    for c in r.get("C6_rowpair", []):
        print("  %s/%s near0 %s base %.3f +- %.3f" % (c["up"], c["down"], c["peak_near_0"],
                                                       c["base_mean"] or 0, c["base_sd"] or 0))
        print("     ", [(k, round(v, 3)) for k, v, _ in c["curve"] if v is not None and abs(k) <= 6])
if "C7" in parts:
    print("C7 anisotropy (lag at 0.5 / r1): fast axis vs slow axis")
    for n, v in r.get("C7_aniso_all", {}).items():
        f = v["fast"]; s = "y" if f == "x" else "x"
        fmt = lambda a: "%2d/%.2f | %2d/%.2f" % (a[f]["lag_at_0.5"], a[f]["r1"] or 0, a[s]["lag_at_0.5"], a[s]["r1"] or 0)
        print("  %-5s fast=%s valid %.2f  Zlev %s   Zraw %s   ERRraw %s" % (n, f, v["valid"], fmt(v["z_levelled"]),
                                                                       fmt(v["z_raw"]), fmt(v["err_raw"])))
