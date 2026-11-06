"""RV6 part B re-run at the settings part A found best for the combined reconstruction
(2 Hz / KIGA 4.6 / 1000 pA: the loop tracks; 10 Hz / KIGA 4.6 / 2000 pA: today's line rate).
Output rv6b.json"""
import json, os
import rv6_sim as V
res = V.part_b([{"line_rate_hz": 2.0, "kiga": 4.6, "setpoint_pa": 1000.0},
                {"line_rate_hz": 10.0, "kiga": 4.6, "setpoint_pa": 2000.0}])
json.dump({"B_paths": res, "assumptions": V.OUT["assumptions"]},
          open(os.path.join(V.HERE, "rv6b.json"), "w"), indent=1, default=float)
print("written rv6b.json")
