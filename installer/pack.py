"""Puts everything the app needs into dist/MicAI-Orchestrator: Python itself, the packages and the app.

Run it with a python.org Python 3.12 (as GitHub's build machines have). That copy of Python
is included unchanged, with its digital signature, beside the app's own readable code.
"""
import compileall
import py_compile
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "MicAI-Orchestrator"
PYTHON = Path(sys.base_prefix)
APP = ["app.py", "audio.py", "cleanup.py", "early.py", "keys.py", "languages.py", "model.py",
       "sessions.py", "settings.py", "welcome.py", "win.py", "worker.py", "icon.ico", "LICENSE"]
SKIP_LIB = {"site-packages", "test", "idlelib", "ensurepip", "lib2to3", "turtledemo", "pydoc_data", "venv", "__pycache__"}
SKIP_PACKAGES = ["sympy", "mpmath", "isympy.py", "bin"]  # only used by onnxruntime's developer tools


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    runtime, packages = OUT / "runtime", OUT / "runtime" / "Lib" / "site-packages"
    runtime.mkdir(parents=True)
    version = f"python{sys.version_info.major}{sys.version_info.minor}"
    for name in ("python.exe", "pythonw.exe", "python3.dll", f"{version}.dll", "vcruntime140.dll",
                 "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(PYTHON / name, runtime)
    ignore = shutil.ignore_patterns("__pycache__", "test", "tests", "idle_test", "_test*", "*.lib", "demos")
    shutil.copytree(PYTHON / "DLLs", runtime / "DLLs", ignore=ignore)
    shutil.copytree(PYTHON / "tcl", runtime / "tcl", ignore=ignore)
    shutil.copytree(PYTHON / "Lib", runtime / "Lib",
                    ignore=lambda folder, names: SKIP_LIB & set(names) if Path(folder) == PYTHON / "Lib"
                    else ignore(folder, names))
    uv = shutil.which("uv")
    installer = [uv, "pip", "install", "--python", sys.executable] if uv else [sys.executable, "-m", "pip", "install"]
    subprocess.check_call([*installer, "--quiet", "--target", str(packages), "-r", str(ROOT / "requirements.txt")])
    for name in SKIP_PACKAGES:
        target = packages / name
        shutil.rmtree(target) if target.is_dir() else target.unlink(missing_ok=True)
    # Use only what's in this folder, whatever other Pythons the PC has.
    (runtime / f"{version}._pth").write_text("Lib\nDLLs\nLib\\site-packages\n..\\app\n")
    (OUT / "app").mkdir()
    for name in APP:
        shutil.copy2(ROOT / name, OUT / "app")
    # Windows' automation interface is normally described on first use; do it now.
    subprocess.check_call([str(runtime / "python.exe"), "-c", "import win; win._automation()"])
    compileall.compile_dir(OUT, quiet=2, workers=0, stripdir=str(OUT),
                           invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"Packed {size / 1e6:.0f} MB into {OUT}")


if __name__ == "__main__":
    main()
