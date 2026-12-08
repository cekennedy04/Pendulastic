"""The USB kits must be complete: a file a kit program imports but the kit lacks only shows up
on the other computer, where nobody can fix it."""
import ast
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "usb_kit"))
import build_usb  # noqa: E402

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None
    or subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True).returncode != 0,
    reason="needs the git checkout")


def _local_imports(path):
    with open(path, encoding="utf-8-sig") as fh:
        tree = ast.parse(fh.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def test_fixture_kit_carries_everything_its_programs_import(tmp_path):
    kit = build_usb.build_fixture(str(tmp_path))
    repo_modules = {f[:-3] for f in os.listdir(ROOT) if f.endswith(".py")}
    repo_packages = {d for d in os.listdir(ROOT) if os.path.isfile(os.path.join(ROOT, d, "__init__.py"))}
    missing = set()
    for folder, _, names in os.walk(kit):
        for name in names:
            if not name.endswith(".py"):
                continue
            for mod in _local_imports(os.path.join(folder, name)):
                top = mod.split(".")[0]
                if top in repo_modules and not os.path.isfile(os.path.join(kit, top + ".py")):
                    missing.add(top)
                if top in repo_packages:
                    rel = mod.replace(".", os.sep)
                    if not (os.path.isfile(os.path.join(kit, rel + ".py"))
                            or os.path.isfile(os.path.join(kit, rel, "__init__.py"))):
                        missing.add(mod)
    assert not missing, f"the fixture kit imports these but does not carry them: {sorted(missing)}"


def test_fixture_kit_layout_matches_what_the_hub_and_the_readme_expect(tmp_path):
    kit = build_usb.build_fixture(str(tmp_path))
    # encoder_fixture_hub.upload_firmware compiles <its folder>/fixture_firmware/encoder_logger
    assert os.path.isfile(os.path.join(kit, "fixture_firmware", "encoder_logger", "encoder_logger.ino"))
    for name in ("encoder_fixture_hub.py", "fixture_hub_page.html", "encoder_pendulum_validation.py",
                 "requirements.txt", "RUN_SHEET.md", "README.txt"):
        assert os.path.isfile(os.path.join(kit, name)), name
    readme = open(os.path.join(kit, "README.txt"), encoding="utf-8").read()
    assert build_usb.stamp()["commit"] in readme


def test_fixture_requirements_name_every_third_party_package():
    _, third = build_usb.fixture_files()
    with open(os.path.join(ROOT, "usb_kit", "fixture_requirements.txt"), encoding="utf-8") as fh:
        listed = {line.strip().lower() for line in fh if line.strip() and not line.startswith("#")}
    pip_name = {"serial": "pyserial"}
    need = {pip_name.get(t, t).lower() for t in third}
    assert need <= listed, f"fixture_requirements.txt lacks {sorted(need - listed)}"


def test_recorder_kit_has_the_launcher_beside_a_copy_of_the_repository(tmp_path):
    kit = build_usb.build_recorder(str(tmp_path))
    assert os.path.isfile(os.path.join(kit, "START_RECORDER.bat"))
    assert os.path.isfile(os.path.join(kit, "README.txt"))
    app = os.path.join(kit, "Pendulastic")
    for name in ("pendulastic_app.py", "pendulastic_imu_server.py", "motive_sync.py", "requirements.txt"):
        assert os.path.isfile(os.path.join(app, name)), name
    assert not os.path.exists(os.path.join(app, ".venv"))


def test_replace_refuses_to_delete_recordings(tmp_path):
    kit = build_usb.build_recorder(str(tmp_path))
    held = os.path.join(kit, "Pendulastic", "OptiTrack_Recordings", "Participant_1")
    os.makedirs(held)
    with pytest.raises(build_usb.KitError):
        build_usb.build_recorder(str(tmp_path), replace=True)
    assert os.path.isdir(held)
