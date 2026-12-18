"""fw_config — the firmware's own settings report (D65) and the intent check.

With CFGR 1 (FW 5.7, cap CFGR) the firmware answers RUN, and every command it handles while
X/Y are busy, with one line:

    CFG cmd=SETP ok=1 t=123456789 boot=4711 scan=1 ramping=0 cc=1 size=200000 ppl=512 ...

stamped with the tick the command took effect on.  The recording keeps these as the
reference settings (sidecar ``fw_settings`` = the RUN report, ``fw_changes`` = later ones);
the GUI's values stay as its intent.  ``intent_from_sent`` turns the last argument the PC sent
for each command into the same keys, and ``mismatches`` lists every key where the firmware
holds something else (a clamp, a refusal, a rounding difference): the sweep is recreated from
what the firmware ran, and the difference is visible instead of silent (audit A8).

Qt-free.
"""

INT_KEYS = ("t", "boot", "scan", "ramping", "cc", "size", "ppl", "spp", "lrpt", "lrat_c",
            "sppx", "sppr", "dt_us", "xo", "yo", "xoc", "yoc", "path", "cos", "sin", "seq",
            "ramp", "lfmt", "setp", "invz", "vofs", "dacx", "dacy", "dacz", "bias", "prot")
LIST_KEYS = ("p", "vthr")
FLOAT_KEYS = ("kp", "ki")


def parse_cfg(line):
    """'CFG k=v ...' -> dict (ints, int lists, floats; cmd and ok kept), or None."""
    if not line.startswith("CFG "):
        return None
    out = {}
    for tok in line[4:].split():
        k, sep, v = tok.partition("=")
        if not sep:
            continue
        try:
            if k == "cmd":
                out[k] = v
            elif k == "ok":
                out[k] = v == "1"
            elif k in LIST_KEYS:
                out[k] = [int(x) for x in v.split(",")]
            elif k in FLOAT_KEYS:
                out[k] = float(v)
            else:
                out[k] = int(v)
        except ValueError:
            out[k] = v                      # keep unparsed values verbatim
    return out


def _ints(args):
    out = []
    for tok in args.replace(",", " ").split():
        try:
            out.append(int(float(tok)))
        except ValueError:
            pass
    return out


def intent_from_sent(last_sent):
    """{command: argument string last sent} -> the CFG keys the firmware should then hold.
    The firmware's own clamps are NOT applied here, so a clamp shows up as a mismatch."""
    it = {}
    one = {"SCSZ": "size", "IPLN": "ppl", "LRAT": "lrat_c", "XOFS": "xoc", "YOFS": "yoc",
           "SETP": "setp", "SETD": "dt_us", "SPPX": "sppx", "LRPT": "lrpt", "SPPR": "sppr",
           "LFMT": "lfmt", "SSEQ": "seq", "VOFS": "vofs"}
    for cmd, key in one.items():
        v = _ints(last_sent.get(cmd, ""))
        if v:
            it[key] = v[0]
    if "SSEQ" in last_sent and "seq" in it:
        it["seq"] = 1 if it["seq"] == 1 else 0
    if "SPPR" in last_sent and "sppr" in it:
        it["sppr"] = 1 if it["sppr"] == 1 else 0
    if "SPPX" in last_sent and "sppx" in it:
        it["sppx"] = max(0, it["sppx"])
    v = _ints(last_sent.get("RAMP", ""))
    if v:
        it["ramp"] = 1 if v[0] != 0 else 0
    for cmd, key in (("KPGA", "kp"), ("KIGA", "ki")):
        try:
            it[key] = float(last_sent[cmd].split()[0])
        except (KeyError, IndexError, ValueError):
            pass
    v = _ints(last_sent.get("SPTH", ""))
    if v:
        it["path"] = v[0]
        it["p"] = (v[1:] + [0, 0, 0, 0])[:4]
    v = _ints(last_sent.get("SROT", ""))
    if len(v) >= 2:
        it["cos"], it["sin"] = v[0], v[1]
    v = _ints(last_sent.get("VTHR", ""))
    if len(v) >= 2:
        it["vthr"] = v[:2]
    return it


def mismatches(cfg, intent):
    """[(key, intended, firmware)] for every intended key the firmware reports differently."""
    out = []
    for k, want in intent.items():
        if k not in cfg:
            continue
        got = cfg[k]
        if k in FLOAT_KEYS:
            # printed with 9 decimals from a float32: allow both roundings
            if abs(got - want) > 1e-9 + 1e-6 * abs(want):
                out.append((k, want, got))
        elif got != want:
            out.append((k, want, got))
    return out


def summary(mm):
    return ", ".join(f"{k} {w}->{g}" for k, w, g in mm)
