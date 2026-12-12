"""Create or update the repository's labels from .github/labels.yml.

    pip install pyyaml
    python scripts/sync_labels.py            # create or update
    python scripts/sync_labels.py --dry-run  # only print what it would do
    python scripts/sync_labels.py --prune    # also delete labels that are not in the file

Requires the GitHub CLI (gh) logged in with write access to the repository.
"""
import json
import pathlib
import subprocess
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
dry_run = "--dry-run" in sys.argv
prune = "--prune" in sys.argv


def gh(*args):
    if dry_run and args[:2] != ("label", "list"):
        print("would run: gh", " ".join(args))
        return ""
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


wanted = yaml.safe_load((ROOT / ".github" / "labels.yml").read_text(encoding="utf-8"))
existing = {label["name"] for label in json.loads(gh("label", "list", "--limit", "200", "--json", "name"))}

for label in wanted:
    gh("label", "create", label["name"], "--color", label["color"], "--description", label["description"], "--force")
    print(("would " if dry_run else "") + ("update " if label["name"] in existing else "create ") + label["name"])

if prune:
    for name in sorted(existing - {label["name"] for label in wanted}):
        gh("label", "delete", name, "--yes")
        print(("would " if dry_run else "") + "delete " + name)
