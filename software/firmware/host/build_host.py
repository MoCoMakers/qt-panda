"""Build the firmware-in-the-loop emulator: the real FW 5.7 sources compiled for this PC.

Copies software/firmware/arduinosrc/main (main.ino -> main_fw.cpp, every firmware header
verbatim) into build/src, leaves out the three hardware drivers (AD5761, LTC2326_16,
EfficientStepper: their host versions are in stubs/, with the Arduino core subset), and
compiles with the host C++ compiler named by QTPANDA_HOST_CXX (a MinGW-w64 g++; never a path in
version control).  Output: build/fwhost.exe (gitignored).  The firmware logic is unchanged:
only what lies below the Arduino API is replaced (time, serial, DAC/ADC/stepper hardware).

    python build_host.py          # prints the exe path, or the compiler errors
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FW = os.path.abspath(os.path.join(HERE, "..", "arduinosrc", "main"))
BUILD = os.path.join(HERE, "build")
SRC = os.path.join(BUILD, "src")
EXE = os.path.join(BUILD, "fwhost.exe")
HARDWARE = ("AD5761", "LTC2326_16", "EfficientStepper")


def sources_changed():
    """True when the exe is missing or older than any firmware / host source."""
    if not os.path.exists(EXE):
        return True
    t = os.path.getmtime(EXE)
    for d in (FW, HERE, os.path.join(HERE, "stubs")):
        for f in os.listdir(d):
            if f.endswith((".hpp", ".h", ".cpp", ".ino")) and os.path.getmtime(os.path.join(d, f)) > t:
                return True
    return False


def build(cxx=None, quiet=False):
    cxx = cxx or os.environ.get("QTPANDA_HOST_CXX")
    if not cxx:
        raise RuntimeError("set QTPANDA_HOST_CXX to a MinGW-w64 g++ to build the firmware host")
    if os.path.isdir(SRC):
        shutil.rmtree(SRC)
    os.makedirs(SRC)
    for f in os.listdir(FW):
        if f.endswith(".hpp") and f[:-4] not in HARDWARE:
            shutil.copy2(os.path.join(FW, f), SRC)
    shutil.copy2(os.path.join(FW, "main.ino"), os.path.join(SRC, "main_fw.cpp"))
    tmp = os.path.join(BUILD, "tmp")                  # compiler temp files stay in the repo
    os.makedirs(tmp, exist_ok=True)
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp,
               PATH=os.path.dirname(cxx) + os.pathsep + os.environ.get("PATH", ""))
    cmd = [cxx, "-std=gnu++17", "-O2", "-static", "-Wall", "-Wno-unused-variable",
           "-Wno-unused-function", "-DQTPANDA_HOST=1",
           "-I", os.path.join(HERE, "stubs"), "-I", HERE, "-I", SRC,
           os.path.join(HERE, "host_core.cpp"), os.path.join(HERE, "host_model.cpp"),
           os.path.join(HERE, "host_main.cpp"), os.path.join(SRC, "main_fw.cpp"),
           "-o", EXE, "-lwinmm"]
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError("firmware host build failed:\n" + (r.stderr or r.stdout)[-6000:])
    if not quiet and r.stderr.strip():
        print(r.stderr[-4000:])
    return EXE


if __name__ == "__main__":
    try:
        print(build())
    except RuntimeError as e:
        print(e)
        sys.exit(1)
