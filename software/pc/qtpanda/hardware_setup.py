"""hardware_setup — the operator's list of physical setups (rig, piezo).

These are informational: nothing here changes how the instrument is driven.
They matter for replay: a recording is only interpretable if it says which rig
(the frame that holds the piezo) and which piezo produced it.  On 2026-11-19 the
rig was swapped and nothing in the data said so.

The software ships with NO entry names.  Every group builds its own lists from
the GUI ('Edit list…') and they live only in a local, gitignored config file,
so another lab's rigs never collide with ours.  The current selection is
written into every scan sidecar (settings.setup), the raw-capture header and the
session journal (session_start + a "setting" entry on every change).

Storage: ONE local JSON file beside the code, the same way settings_store pins
qtpanda.ini — machine state, gitignored, env-overridable:

  1. QTPANDA_SETUP                  — full path to a .json (explicit override)
  2. <this folder>/hardware_setup.json

Created empty on first use; plain JSON, so it can also be edited by hand
while the GUI is closed:

    {"version": 1,
     "categories": {
       "rig":   {"current": "<name>", "items": [{"name": "<name>", "notes": "..."}]},
       "piezo": {"current": "<name>", "items": [...]}}}

Back-compat: the category was first called "board" (2026-11-20).  A local file
with "board" is migrated to "rig" on load, and readers of old recordings use
rig_entry(), which falls back to "board".

No Qt here: the GUI (main.py) owns the widgets; tests drive this directly.
"""
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))

# Display order and labels of the categories the GUI shows.
CATEGORIES = (("rig", "Rig"), ("piezo", "Piezo"))

# Old category keys -> current key (local files and recorded snapshots).
_RENAMED = {"board": "rig"}


def _empty():
    return {"version": 1,
            "categories": {key: {"current": None, "items": []} for key, _l in CATEGORIES}}


def setup_path():
    env = os.environ.get("QTPANDA_SETUP")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.join(_HERE, "hardware_setup.json")


class HardwareSetup:
    """The local list of known rigs/piezos and which one is installed now."""

    def __init__(self, path=None):
        self.path = path or setup_path()
        self.data = self._load()

    # ------------------------------------------------------------- storage
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except FileNotFoundError:
            d = _empty()
            self.data = d
            self.save()
            return d
        cats = d.setdefault("categories", {})
        migrated = False
        for old, new in _RENAMED.items():
            if old in cats and new not in cats:
                cats[new] = cats.pop(old)
                migrated = True
        if migrated:
            self.data = d
            self.save()
        for key, _label in CATEGORIES:
            c = cats.setdefault(key, {})
            c.setdefault("items", [])
            if c.get("current") not in self.names(key, d):
                c["current"] = None
        return d

    def save(self):
        d = os.path.dirname(self.path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)          # never a half-written list

    # -------------------------------------------------------------- queries
    def _cat(self, key, d=None):
        return (d or self.data)["categories"][key]

    def names(self, key, d=None):
        return [it["name"] for it in self._cat(key, d)["items"]]

    def current(self, key):
        return self._cat(key).get("current")

    def notes(self, key, name):
        for it in self._cat(key)["items"]:
            if it["name"] == name:
                return it.get("notes", "")
        return None

    def snapshot(self):
        """What a recording stores: {"rig": {"name", "notes"}|None, "piezo": ...}."""
        out = {}
        for key, _label in CATEGORIES:
            name = self.current(key)
            out[key] = None if name is None else {"name": name,
                                                  "notes": self.notes(key, name)}
        return out

    # ------------------------------------------------------------ mutations
    @staticmethod
    def _clean(name):
        name = (name or "").strip()
        if not name:
            raise ValueError("name is empty")
        return name

    def add(self, key, name, notes=""):
        name = self._clean(name)
        if name in self.names(key):
            raise ValueError(f"{name!r} already exists")
        self._cat(key)["items"].append({"name": name, "notes": notes})
        self.save()
        return name

    def rename(self, key, old, new):
        new = self._clean(new)
        if new != old and new in self.names(key):
            raise ValueError(f"{new!r} already exists")
        for it in self._cat(key)["items"]:
            if it["name"] == old:
                it["name"] = new
                break
        else:
            raise KeyError(old)
        if self.current(key) == old:
            self._cat(key)["current"] = new
        self.save()
        return new

    def set_notes(self, key, name, notes):
        for it in self._cat(key)["items"]:
            if it["name"] == name:
                it["notes"] = notes
                self.save()
                return
        raise KeyError(name)

    def delete(self, key, name):
        c = self._cat(key)
        c["items"] = [it for it in c["items"] if it["name"] != name]
        if c.get("current") == name:
            c["current"] = None
        self.save()

    def set_current(self, key, name):
        if name is not None and name not in self.names(key):
            raise KeyError(name)
        self._cat(key)["current"] = name
        self.save()


def entry(snap, key):
    """One category's {"name", "notes"} from a recorded snapshot, or None.
    Reads the old key too ("board" before 2026-11-21), so old recordings work."""
    if not snap:
        return None
    if snap.get(key):
        return snap[key]
    for old, new in _RENAMED.items():
        if new == key and snap.get(old):
            return snap[old]
    return None


def describe(snap):
    """One short line for labels: "<rig> · <piezo>" ('' if nothing)."""
    parts = [(entry(snap, k) or {}).get("name") for k, _l in CATEGORIES]
    return " · ".join(p for p in parts if p)
