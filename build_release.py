"""Makes dist/BodyController-Windows.zip. Needs PyInstaller: python build_release.py"""
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

import vgamepad

ROOT = Path(__file__).parent
APP = ROOT / "dist" / "BodyController"

subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", APP.name,
                "--distpath", ROOT / "dist", "--workpath", ROOT / "build", "--specpath", ROOT / "build",
                "--collect-all", "mediapipe", "--collect-all", "vgamepad", ROOT / "main.py"], check=True)

for name in ("demon_slayer.toml", "any_game.toml"):
    shutil.copy(ROOT / name, APP)
shutil.copytree(ROOT / "models", APP / "models", dirs_exist_ok=True)
shutil.copytree(ROOT / "docs", APP / "guide", dirs_exist_ok=True)
for bat in ROOT.glob("*.bat"):
    text = bat.read_bytes().replace(b".venv\\Scripts\\python main.py", b"BodyController.exe")
    (APP / bat.name).write_bytes(text)
driver = Path(vgamepad.__file__).parent / "win/vigem/install/x64/ViGEmBusSetup_x64.msi"
shutil.copy(driver, APP / "install_driver_first.msi")
for package in ("mediapipe", "vgamepad", "opencv-python", "numpy"):
    for f in distribution(package).files or []:
        if "licen" in str(f).lower() and f.locate().is_file():
            target = APP / "licences" / package / f.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f.locate(), target)
print(shutil.make_archive(str(ROOT / "dist" / "BodyController-Windows"), "zip", APP.parent, APP.name))
