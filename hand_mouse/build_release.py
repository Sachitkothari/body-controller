"""Makes dist/HandMouse-Windows.zip. Needs PyInstaller: python hand_mouse/build_release.py"""
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
APP = ROOT / "dist" / "HandMouse"
WORK = ROOT / "build" / "hand_mouse"

subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", APP.name,
                "--distpath", ROOT / "dist", "--workpath", WORK, "--specpath", WORK,
                "--paths", ROOT, "--paths", HERE, "--exclude-module", "vgamepad",
                "--collect-all", "mediapipe", HERE / "hand_mouse.py"], check=True)

shutil.copy(HERE / "settings.toml", APP)
shutil.copy(HERE / "README.md", APP / "README.txt")
shutil.copytree(HERE / "models", APP / "models", dirs_exist_ok=True)
for bat in HERE.glob("*.bat"):
    text = bat.read_bytes().replace(b"..\\.venv\\Scripts\\python hand_mouse.py", b"HandMouse.exe")
    (APP / bat.name).write_bytes(text)
for package in ("mediapipe", "opencv-python", "numpy"):
    for f in distribution(package).files or []:
        if "licen" in str(f).lower() and f.locate().is_file():
            target = APP / "licences" / package / f.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f.locate(), target)
print(shutil.make_archive(str(ROOT / "dist" / "HandMouse-Windows"), "zip", APP.parent, APP.name))
