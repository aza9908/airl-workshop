#!/usr/bin/env python3
"""Assemble install.sh from install.template.sh + app/*.py (single file to upload to the VPS).

  python3 build.py           write install.sh
  python3 build.py --check   exit 1 if install.sh is not what build.py would write
"""
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))


def render():
    tpl = open(os.path.join(here, "install.template.sh"), encoding="utf-8").read()
    for marker, name, delim in (("@@APP_PY@@", "app.py", "AIRL_APP_PY_EOF"),
                                ("@@SITETOOL_PY@@", "sitetool.py", "AIRL_SITETOOL_PY_EOF")):
        code = open(os.path.join(here, "app", name), encoding="utf-8").read().rstrip("\n")
        assert delim not in code, "heredoc delimiter found inside " + name
        assert marker in tpl
        tpl = tpl.replace(marker, code)
    return tpl


def main(argv):
    out = os.path.join(here, "install.sh")
    tpl = render()
    if "--check" in argv:
        current = open(out, encoding="utf-8", newline="").read() if os.path.exists(out) else ""
        if current != tpl:
            print("install.sh is out of date: run python3 build.py and commit it")
            return 1
        print("install.sh matches install.template.sh + app/*.py")
        return 0
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(tpl)
    os.chmod(out, 0o755)
    print("written", out, len(tpl), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
