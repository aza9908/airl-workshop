#!/usr/bin/env bash
# One command before every commit. Offline: never touches the live page or the server.
#   bash scripts/check.sh
# Needs only python3 and bash; shellcheck is used when installed.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"

echo "== syntax"
"$PY" - <<'PYEOF'
import py_compile, sys, tempfile, os
with tempfile.TemporaryDirectory() as tmp:
    for f in ("app/app.py", "app/sitetool.py", "build.py"):
        py_compile.compile(f, cfile=os.path.join(tmp, "x.pyc"), doraise=True)
PYEOF
for f in install.sh install.template.sh build-airl.sh; do bash -n "$f"; done
if command -v shellcheck >/dev/null; then
  shellcheck -S warning install.sh build-airl.sh
else
  echo "shellcheck not installed, skipped"
fi
echo "== install.sh is built from install.template.sh + app/*.py"
"$PY" build.py --check
echo "== tests"
"$PY" -m unittest discover -s tests
echo "== all checks passed"
