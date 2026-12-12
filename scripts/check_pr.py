"""Check that a pull request follows CONTRIBUTING.md. Run by .github/workflows/checks.yml; also runnable locally:

    HEAD_REF=v0.0.0/12-add-aws-discovery BASE_REF=v0.0.0/toward-v0.1.0 PR_BODY="Closes #12" \
        CHANGED_FILES="changes/12-add-aws-discovery.md" python scripts/check_pr.py
"""
import os
import re
import sys

VERSION = r"v\d+\.\d+\.\d+"
VERBS = "add|redo|rework|polish|fix|cut|research|docs"
MILESTONE = re.compile(rf"^{VERSION}/toward-{VERSION}$")
TASK = re.compile(rf"^{VERSION}/(\d+-)?({VERBS})-[a-z0-9]+(-[a-z0-9]+)*$")
RELEASE_FIX = re.compile(rf"^{VERSION}-\d+-fix-[a-z0-9]+(-[a-z0-9]+)*$")
# The one task branch allowed into main: the repository's foundations (CONTRIBUTING.md section 0).
BOOTSTRAP = "v0.0.0/add-foundations"
ISSUE_REF = re.compile(r"\b(close[sd]?|fix(e[sd])?|resolve[sd]?|refs?)\s+#\d+", re.IGNORECASE)
NO_ISSUE = re.compile(r"^\s*sin issue:\s*\S", re.IGNORECASE | re.MULTILINE)

head = os.environ.get("HEAD_REF", "")
base = os.environ.get("BASE_REF", "")
body = os.environ.get("PR_BODY", "") or ""
changed = [f for f in os.environ.get("CHANGED_FILES", "").split() if f]

problems = []

if MILESTONE.match(head):
    if base != "main":
        problems.append(f"A milestone branch merges into main, not into '{base}'.")
else:
    if TASK.match(head):
        short = head.split("/", 1)[1]
        if MILESTONE.match(base) is None and not (head == BOOTSTRAP and base == "main"):
            problems.append(f"A task branch merges into the milestone branch (*/toward-*), not into '{base}'.")
    elif RELEASE_FIX.match(head):
        short = head
        if base != "main":
            problems.append(f"A fix to a published version merges into main, not into '{base}'.")
    else:
        short = None
        problems.append(
            f"Branch name '{head}' does not follow docs/process/versionado.md: "
            "<origin>/<issue>-<verb>-<part>, for example v0.0.0/12-add-aws-discovery."
        )
    if not ISSUE_REF.search(body) and not NO_ISSUE.search(body):
        problems.append("The description must link its issue ('Closes #N' or 'Refs #N'), or say 'Sin issue: <why>'.")
    if short and f"changes/{short}.md" not in changed:
        problems.append(f"Add the change note changes/{short}.md (what the user gains, one or two sentences).")

for problem in problems:
    print("FAIL " + problem)
if not problems:
    print("ok   pull request follows CONTRIBUTING.md")
sys.exit(1 if problems else 0)
