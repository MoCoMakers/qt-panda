"""fw_args — literal Python ports of the firmware's command-argument parsers (audit F6).

PROT 1 (FW 5.6 wire format, FW 5.7 default): Teensy core 1.60 Stream::parseInt / parseFloat
(cores/teensy4/Stream.cpp) with SKIP_ALL lookahead, reading the command's argument tail; the
stream ends where the tail ends (the PC sends one command per write; a timed-out peek = end).
PROT 2 (FW 5.7, A9): main.ino argInt / argFloat on the received line (strtol / strtod after
skipping).  `signatures()` reads each command's argInt/argFloat sequence from main.ino.
"""
import os
import re

INT32 = 1 << 32
MAIN_INO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "firmware",
                                        "arduinosrc", "main", "main.ino"))


def _wrap32(v):
    v &= INT32 - 1
    return v - INT32 if v >= INT32 >> 1 else v


class Prot1:
    """Serial.parseInt / parseFloat over one argument tail."""

    def __init__(self, tail):
        self.s, self.i = tail, 0

    def _peek(self):
        return self.s[self.i] if self.i < len(self.s) else None

    def _next_digit(self, decimal):
        while True:
            c = self._peek()
            if c is None or c == "-" or c.isdigit() or (decimal and c == "."):
                return c
            self.i += 1

    def parse_int(self):
        c = self._next_digit(False)
        if c is None:
            return 0
        neg, v = False, 0
        while True:
            if c == "-":
                neg = True
            elif c.isdigit():
                v = _wrap32(v * 10 + ord(c) - 48)          # 32-bit long
            self.i += 1
            c = self._peek()
            if not (c is not None and c.isdigit()):
                break
        return _wrap32(-v) if neg else v

    def parse_float(self):
        import numpy as np
        c = self._next_digit(True)
        if c is None:
            return 0.0
        neg = frac = False
        v, f = 0, np.float32(1.0)
        while True:
            if c == "-":
                neg = True
            elif c == ".":
                frac = True
            elif c.isdigit():
                v = _wrap32(v * 10 + ord(c) - 48)
                if frac:
                    f = np.float32(f * 0.1)                   # float fraction *= 0.1 (double 0.1)
            self.i += 1
            c = self._peek()
            if not (c is not None and (c.isdigit() or (c == "." and not frac))):
                break
        if neg:
            v = _wrap32(-v)
        return float(np.float32(v * f)) if frac else float(np.float32(v))


class Prot2:
    """main.ino argInt / argFloat on a received line (after the 4-char command)."""
    _INT = re.compile(r"[+-]?\d+")
    _FLT = re.compile(r"[+-]?(?:(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|inf(?:inity)?|nan)",
                      re.IGNORECASE)

    def __init__(self, tail):
        self.s, self.i = tail, 0

    def _skip(self, decimal):
        while self.i < len(self.s) and not (self.s[self.i].isdigit() or self.s[self.i] == "-"
                                            or (decimal and self.s[self.i] == ".")):
            self.i += 1

    def parse_int(self):
        self._skip(False)
        m = self._INT.match(self.s, self.i)
        if not m:
            self.i += self.i < len(self.s)                    # a bare '-' is consumed (F6)
            return 0
        self.i = m.end()
        v = int(m.group())
        return max(-(INT32 >> 1), min(v, (INT32 >> 1) - 1))  # strtol clamps (32-bit long)

    def parse_float(self):
        import numpy as np
        self._skip(True)
        m = self._FLT.match(self.s, self.i)
        if not m:
            self.i += self.i < len(self.s)
            return 0.0
        self.i = m.end()
        return float(np.float32(float(m.group())))


def fw_float(v, sig=8):
    """A float argument the firmware reads exactly under both protocols: positional (Teensy
    parseFloat has no exponent: "1e-05" reads as 1.0), at most `sig` significant digits (its
    32-bit digit accumulator overflows past 9).  Values below the last digit become 0."""
    import numpy as np
    s = np.format_float_positional(float(v), precision=sig, unique=True, fractional=False,
                                   trim="-")
    return "0" if s in ("-0", "") else s


def signatures(path=MAIN_INO):
    """{command: ('i'|'f', ...)} from the argInt()/argFloat() calls in each command branch."""
    src = open(path, encoding="utf-8", errors="replace").read()
    body = src[src.index("void serialCommand"):]
    out = {}
    parts = re.split(r'command == "([A-Z0-9 ]{4})"', body)
    for name, block in zip(parts[1::2], parts[2::2]):
        out[name] = tuple("i" if m == "Int" else "f" for m in re.findall(r"arg(Int|Float)\(\)", block))
    return out


def parse(cmd, prot, sig):
    """Arguments of one command line as the firmware reads them."""
    tail = cmd[4:]
    p = (Prot1 if prot == 1 else Prot2)(tail)
    return tuple(p.parse_int() if k == "i" else p.parse_float() for k in sig)
