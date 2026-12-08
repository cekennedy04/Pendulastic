"""Build the two folders that go on a USB stick for another computer.

    python usb_kit/build_usb.py --dest D:\\                 # both kits
    python usb_kit/build_usb.py --dest D:\\ --kit fixture   # one of: fixture, recorder
    python usb_kit/build_usb.py --dest D:\\ --replace       # overwrite kits already there

    <dest>/Pendulum_Fixture_Arduino/      the encoder pendulum: board program, laptop hub,
                                          delay test and the app-against-encoder analysis
    <dest>/Pendulastic_USB/Recorder/      the sync recorder (phone IMU + OptiTrack + camera):
                                          START_RECORDER.bat and a copy of this repository

Everything is taken from the commit that is checked out (`git archive HEAD` for the recorder,
`git show HEAD:<file>` for the fixture), so a kit never carries an uncommitted edit, a recording or
a virtual environment. The instructions on the stick are the files beside this script:
FIXTURE_README.txt, RECORDER_README.txt, fixture_requirements.txt. START_RECORDER.bat is
the repository's own, at its root.

The fixture kit's file list is worked out from the programs' own imports, so a new import in
`encoder_fixture_hub.py` or `encoder_pendulum_validation.py` is carried without editing this.
`--replace` deletes only the folders this script writes (never MotorRig, never recordings: it
stops if the old recorder folder holds a Recordings or OptiTrack_Recordings folder).
"""
from __future__ import annotations

import argparse
import ast
import datetime
import io
import os
import shutil
import subprocess
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

FIXTURE_DIR = "Pendulum_Fixture_Arduino"
RECORDER_DIR = os.path.join("Pendulastic_USB", "Recorder")

#: The programs someone runs from the fixture kit. Their imports decide the rest.
FIXTURE_ROOTS = ("encoder_fixture_hub", "encoder_pendulum_validation", "encoder_delay_test",
                 "encoder_esp32_csv", "encoder_pendulum_synth")
#: Not Python, so no import names them.
FIXTURE_EXTRA = (("fixture_hub_page.html", "fixture_hub_page.html"),
                 ("fixture_firmware/encoder_logger/encoder_logger.ino",
                  "fixture_firmware/encoder_logger/encoder_logger.ino"),
                 ("docs/bench/ENCODER_PENDULUM_PILOT_RUN_SHEET.md", "RUN_SHEET.md"))
#: Folders a recorder copy may hold that must never be deleted by --replace.
KEEP_IF_PRESENT = ("Recordings", "OptiTrack_Recordings", "participants")


class KitError(RuntimeError):
    pass


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def tracked() -> set[str]:
    return set(git("ls-files").splitlines())


def stamp() -> dict:
    return {"commit": git("rev-parse", "--short", "HEAD"),
            "date": datetime.date.today().isoformat()}


def _module_file(name: str, files: set[str]) -> str | None:
    p = name.replace(".", "/")
    for c in (p + ".py", p + "/__init__.py"):
        if c in files:
            return c
    return None


def import_closure(roots, files: set[str]) -> tuple[list[str], list[str]]:
    """(repository files the roots import, directly or not; third-party top-level names)."""
    seen: dict[str, str] = {}
    third: set[str] = set()
    todo = list(roots)
    while todo:
        mod = todo.pop()
        path = _module_file(mod, files)
        if mod in seen or path is None:
            continue
        seen[mod] = path
        package = mod if path.endswith("__init__.py") else mod.rpartition(".")[0]
        with open(os.path.join(ROOT, path), encoding="utf-8-sig") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    up = package.split(".")[:len(package.split(".")) - (node.level - 1)] if package else []
                    base = ".".join([*up, base]).strip(".")
                names = [base] + [f"{base}.{a.name}" for a in node.names]
            for n in names:
                parts = n.split(".")
                hit = False
                for i in range(len(parts), 0, -1):
                    cand = ".".join(parts[:i])
                    if _module_file(cand, files):
                        todo.append(cand)
                        hit = True
                if not hit and parts[0] and parts[0] not in sys.stdlib_module_names:
                    third.add(parts[0])
    return sorted(set(seen.values())), sorted(third)


def _write_text(path: str, text: str) -> None:
    """Instructions and .bat files go out with Windows line ends (Notepad, cmd)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(text.replace("\r\n", "\n"))


def _template(name: str, commit: str | None = None, date: str | None = None) -> str:
    """An instructions file; with a commit, a line saying which commit this copy was built from."""
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        text = fh.read()
    if commit:
        first, _, rest = text.partition("\n")
        text = (f"{first}\nThis copy: built {date} from github.com/cekennedy04/Pendulastic, "
                f"commit {commit}, by usb_kit/build_usb.py.\n{rest}")
    return text


def _prepare(target: str, replace: bool) -> None:
    if not os.path.exists(target):
        return
    if not replace:
        raise KitError(f"{target} already exists. Add --replace to overwrite it.")
    for base in (target, os.path.join(target, "Pendulastic")):
        for d in KEEP_IF_PRESENT:
            held = os.path.join(base, d)
            if os.path.isdir(held) and os.listdir(held):
                raise KitError(f"{held} holds data. Move it off first; this script will not "
                               f"delete recordings.")
    data = os.path.join(target, "Pendulastic", "data")
    if os.path.isdir(data) and any(n.startswith("PID_") for n in os.listdir(data)):
        raise KitError(f"{data} holds recorded trials (PID_... files). Move them off first; "
                       f"this script will not delete recordings.")
    shutil.rmtree(target)


def fixture_files() -> tuple[list[tuple[str, str]], list[str]]:
    """[(repository path, path in the kit)], third-party packages."""
    files = tracked()
    py, third = import_closure(FIXTURE_ROOTS, files)
    pairs = [(p, p) for p in py]
    # data files that sit beside a carried package module (e.g. neuromech/*.json)
    packages = {os.path.dirname(p) for p in py if "/" in p}
    for f in sorted(files):
        if os.path.dirname(f) in packages and f.endswith(".json"):
            pairs.append((f, f))
    for src, dst in FIXTURE_EXTRA:
        if src not in files:
            raise KitError(f"{src} is not in the repository; the fixture kit needs it.")
        pairs.append((src, dst))
    return pairs, third


def build_fixture(dest: str, replace: bool = False) -> str:
    target = os.path.join(dest, FIXTURE_DIR)
    _prepare(target, replace)
    pairs, _ = fixture_files()
    for src, dst in pairs:
        out = os.path.join(target, dst.replace("/", os.sep))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as fh:
            fh.write(subprocess.run(["git", "-C", ROOT, "show", f"HEAD:{src}"], check=True,
                                    capture_output=True).stdout)
    _write_text(os.path.join(target, "README.txt"), _template("FIXTURE_README.txt", **stamp()))
    _write_text(os.path.join(target, "requirements.txt"), _template("fixture_requirements.txt"))
    return target


def build_recorder(dest: str, replace: bool = False) -> str:
    target = os.path.join(dest, RECORDER_DIR)
    _prepare(target, replace)
    app = os.path.join(target, "Pendulastic")
    os.makedirs(app)
    data = subprocess.run(["git", "-C", ROOT, "archive", "--format=tar", "HEAD"], check=True,
                          capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(app, filter="data")
    shutil.copyfile(os.path.join(app, "START_RECORDER.bat"), os.path.join(target, "START_RECORDER.bat"))
    _write_text(os.path.join(target, "README.txt"), _template("RECORDER_README.txt", **stamp()))
    return target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dest", required=True, help="the stick, e.g. D:\\")
    ap.add_argument("--kit", choices=("fixture", "recorder", "all"), default="all")
    ap.add_argument("--replace", action="store_true", help="overwrite a kit that is already there")
    x = ap.parse_args(argv)
    if not os.path.isdir(x.dest):
        print(f"STOPPED: {x.dest} is not a folder (is the stick plugged in?)")
        return 2
    if git("status", "--porcelain", "--untracked-files=no"):
        print("NOTE: there are uncommitted edits. The kits are built from the last commit, without them.")
    try:
        if x.kit in ("fixture", "all"):
            print("wrote", build_fixture(x.dest, x.replace))
        if x.kit in ("recorder", "all"):
            print("wrote", build_recorder(x.dest, x.replace))
    except KitError as e:
        print("STOPPED:", e)
        return 2
    s = stamp()
    print(f"from commit {s['commit']} on {s['date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
