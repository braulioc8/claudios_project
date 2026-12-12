"""After a pull request is merged: close the issues it names and delete its branch.

GitHub closes 'Closes #N' issues by itself only when the PR targets the default branch (main). Task PRs target the
milestone branch, so this script does it for every merged PR. Run by .github/workflows/after-merge.yml; locally:

    PR_NUMBER=7 PR_BODY="Closes #3" HEAD_REF=v0.0.0/3-add-web SAME_REPO=true python scripts/after_merge.py --dry-run
"""
import os
import re
import subprocess
import sys

CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.IGNORECASE)
# Only branches made under docs/process/versionado.md are deleted: task branches and fixes to a published version.
# Milestone branches, main and any branch with another name (someone's own long-lived branch) are always kept.
DELETABLE = re.compile(r"^(v\d+\.\d+\.\d+/(?!toward-)[a-z0-9-]+|v\d+\.\d+\.\d+-\d+-fix-[a-z0-9-]+)$")
dry_run = "--dry-run" in sys.argv

pr = os.environ["PR_NUMBER"]
body = os.environ.get("PR_BODY", "") or ""
head = os.environ.get("HEAD_REF", "")
same_repo = os.environ.get("SAME_REPO", "false") == "true"


def gh(*args):
    if dry_run:
        print("would run: gh", " ".join(args))
        return
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    print(("ok   " if result.returncode == 0 else "WARN ") + "gh " + " ".join(args[:3]) + " " + result.stderr.strip())


for issue in sorted(set(CLOSING.findall(body)), key=int):
    gh("issue", "close", issue, "--reason", "completed", "--comment", f"Cerrado al fusionar #{pr}.")

if same_repo and DELETABLE.match(head):
    gh("api", "-X", "DELETE", f"repos/{{owner}}/{{repo}}/git/refs/heads/{head}")
else:
    print(f"keep branch '{head}'")
