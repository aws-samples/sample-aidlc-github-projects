#!/usr/bin/env bash
# Print (do NOT run) the commands that publish ../../project-template as its own
# GitHub template repository, e.g. <org>/aidlc-project-template.
#
# GitHub template repositories are whole repositories, so the project-template/
# directory of this sample must be pushed as a separate repository before
# setup_org.py / new_project.py can use it.
#
# Usage:
#   bash platform/bootstrap/publish_template.sh <org> [--public|--private|--internal] [--repo <name>]
#
# Defaults: --public (GitHub Free orgs need public repos for rulesets and
# environment reviewers), --repo aidlc-project-template.
# This script only prints commands. Review them, then copy and run them yourself.

set -euo pipefail

usage() {
  sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
}

ORG=""
VISIBILITY="public"
REPO="aidlc-project-template"

while [ $# -gt 0 ]; do
  case "$1" in
    --public)   VISIBILITY="public" ;;
    --private)  VISIBILITY="private" ;;
    --internal) VISIBILITY="internal" ;;
    --repo)     shift; REPO="${1:-}" ;;
    -h|--help)  usage; exit 0 ;;
    -*)         echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    *)          ORG="$1" ;;
  esac
  shift
done

if [ -z "$ORG" ] || [ -z "$REPO" ]; then
  usage >&2
  exit 2
fi

# Only allow GitHub-style names so the printed commands are safe to paste.
case "$ORG$REPO" in
  *[!A-Za-z0-9._-]*) echo "Invalid org or repo name: $ORG / $REPO" >&2; exit 2 ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SAMPLE_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

cat <<EOF
# ---------------------------------------------------------------------------
# Commands to publish project-template/ as ${ORG}/${REPO} (${VISIBILITY})
# Nothing has been executed. Review, then run these commands yourself.
# Prerequisites: gh auth login; gh auth refresh -h github.com -s repo,workflow
# ---------------------------------------------------------------------------

# 0. Keep the platform config and the template copy in sync (local files only)
python3 "${SAMPLE_ROOT}/platform/bootstrap/sync_config.py" --check

# 1. Export only the committed files of project-template/ into a fresh directory
WORK="\$(mktemp -d)"
git -C "${SAMPLE_ROOT}" archive --format=tar HEAD:project-template | tar -x -C "\$WORK"
#    (Not a git checkout? Use: rsync -a --exclude .venv --exclude .env --exclude '*.pem' \\
#     --exclude __pycache__ "${SAMPLE_ROOT}/project-template/" "\$WORK/")

# 2. Create a new single-commit repository from it
cd "\$WORK"
git init -b main
git add -A
git commit -m "Initial AI-DLC project template"

# 3. Create the GitHub repository, push, and mark it as a template repository
gh repo create "${ORG}/${REPO}" --${VISIBILITY} --source . --push --description "AI-DLC project template"
gh repo edit "${ORG}/${REPO}" --template

# 4. Next: initialize the org, then create projects from the template
#   cd "${SAMPLE_ROOT}/platform"
#   python3 bootstrap/setup_org.py --org ${ORG} --members-file env/<your-team>.json --dry-run
#   python3 bootstrap/new_project.py --org ${ORG} --repo <repo-name> --title "<project title>" --template-repo ${REPO} --dry-run
EOF
