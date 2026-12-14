"""Сборка exe: python build.py  (все png вшиваются внутрь exe)."""
import glob
import os
import subprocess
import sys

DRY_RUN = "--dry-run" in sys.argv

pngs = sorted(p for p in glob.glob("*.png") if p != "debug_frame.png")

cmd = [
    sys.executable, "-m", "PyInstaller",
    "--noconfirm", "--onefile", "--windowed",
    "--name", "CRK_Clicker",
    "--collect-all", "rapidocr_onnxruntime",
    "--collect-binaries", "onnxruntime",
]

for p in pngs:
    cmd += ["--add-data", f"{p}{os.pathsep}."]

cmd.append("crk_gui.py")

print("PNG внутри exe:", ", ".join(pngs))

if DRY_RUN:
    print(" ".join(cmd))
else:
    subprocess.check_call(cmd)
    print("\nГотово: dist\\CRK_Clicker.exe")
