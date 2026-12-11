"""Tests of app/sitetool.py and build.py. Stdlib only, no internet.

  python3 -m unittest discover -s tests -v

mirror runs against a local HTTP server that serves a copy of site/, never
against the live airl-workshop.web.app.
"""
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITETOOL = os.path.join(ROOT, "app", "sitetool.py")
SITE = os.path.join(ROOT, "site")


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def run(*args):
    return subprocess.run([sys.executable, SITETOOL] + list(args), capture_output=True, text=True,
                          timeout=120)


class MirrorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.www = os.path.join(self.tmp, "www")
        shutil.copytree(SITE, self.www, ignore=shutil.ignore_patterns(".mirror.json"))
        handler = functools.partial(Quiet, directory=self.www)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.tmp)

    def mirror(self, *extra):
        out = os.path.join(self.tmp, "out")
        shutil.rmtree(out, ignore_errors=True)
        return run("mirror", "--source", self.url, "--out", out, *extra), out

    def test_full_copy_matches_site(self):
        r, out = self.mirror("--previous", os.path.join(SITE, ".mirror.json"))
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(out, ".mirror.json")) as f:
            got = json.load(f)["files"]
        with open(os.path.join(SITE, ".mirror.json")) as f:
            want = json.load(f)["files"]
        self.assertEqual(got, want)

    def test_missing_asset_fails_without_manifest(self):
        with open(os.path.join(SITE, ".mirror.json")) as f:
            assets = sorted(p for p in json.load(f)["files"] if p.startswith("/assets/"))
        os.remove(os.path.join(self.www, assets[0].lstrip("/")))
        r, out = self.mirror()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(assets[0], r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out, ".mirror.json")))

    def test_much_smaller_copy_fails(self):
        with open(os.path.join(SITE, ".mirror.json")) as f:
            prev = json.load(f)
        prev["files"].update({"/assets/old-%d.png" % i: "0" * 64 for i in range(len(prev["files"]))})
        prev_path = os.path.join(self.tmp, "prev.json")
        with open(prev_path, "w") as f:
            json.dump(prev, f)
        r, _ = self.mirror("--previous", prev_path)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("previous copy had", r.stderr)
        r, _ = self.mirror("--previous", prev_path, "--max-drop", "1")
        self.assertEqual(r.returncode, 0, r.stderr)


class BuildTest(unittest.TestCase):
    def test_build_for_airl_kz_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "dist")
            r = run("build", "--mirror", SITE, "--out", out, "--overlay", os.path.join(ROOT, "hq"),
                    "--source", "https://airl-workshop.web.app",
                    "--base-url", "https://airl.kz/ai-for-work/workshop",
                    "--base-path", "/ai-for-work/workshop/",
                    "--api-url", "https://server.airl.kz/api/lead", "--whatsapp", "77072314955")
            self.assertEqual(r.returncode, 0, r.stderr)
            info = json.loads(r.stdout)
            self.assertEqual(info["whatsapp"], "77072314955")
            self.assertTrue(info["forward_url"].startswith("https://script.google.com/macros/s/"))
            with open(os.path.join(out, "index.html"), encoding="utf-8") as f:
                html = f.read()
            self.assertIn("/ai-for-work/workshop/assets/", html)
            self.assertNotIn("airl-workshop.web.app", html)

    def test_install_sh_matches_build(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "build.py"), "--check"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
