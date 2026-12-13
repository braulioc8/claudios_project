"""Assemble infra/build/backend/, the code package of every Lambda. Run it before `sam deploy`.

Replaces `sam build` so that neither Docker nor a local Python 3.12 is needed.
"""
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "infra" / "build" / "backend"

if OUT.exists():
    shutil.rmtree(OUT)
shutil.copytree(ROOT / "backend", OUT / "backend",
                ignore=shutil.ignore_patterns("tests", "__pycache__", "*.md", "requirements.txt"))
shutil.copytree(ROOT / "contract" / "fixtures", OUT / "contract" / "fixtures")
subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-compile",
                "--target", str(OUT), "--python-version", "3.12", "--only-binary=:all:",
                "-r", str(ROOT / "backend" / "requirements.txt")], check=True)
print(f"ok   {OUT}")
