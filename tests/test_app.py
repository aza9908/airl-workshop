"""Smoke test of the lead backend app/app.py. Stdlib only, no network.

  python3 -m unittest discover -s tests -v

Starts `app.py serve` on a free local port with a temporary DATA_DIR and every
outgoing channel (Google Sheet, Telegram, Bitrix24) switched off, then talks to
it over HTTP like the landing page and the admin do.
"""
import base64
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "app.py")
ADMIN_PASSWORD = "test-only-password"
RATE_LIMIT = 3


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class AppSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port = free_port()
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("TELEGRAM_", "BITRIX_", "FORWARD_"))}
        env.update(HOST="127.0.0.1", PORT=str(cls.port), DATA_DIR=cls.tmp.name,
                   BACKUP_DIR=os.path.join(cls.tmp.name, "backups"), ADMIN_PASSWORD=ADMIN_PASSWORD,
                   RATE_LIMIT_PER_10MIN=str(RATE_LIMIT), FORWARD_URL="", TELEGRAM_BOT_TOKEN="",
                   TELEGRAM_CHAT_ID="", BITRIX_WEBHOOK_URL="", TELEGRAM_API="http://127.0.0.1:9")
        cls.log = open(os.path.join(cls.tmp.name, "app.log"), "w+")
        cls.proc = subprocess.Popen([sys.executable, APP, "serve"], env=env,
                                    stdout=cls.log, stderr=subprocess.STDOUT)
        deadline = time.time() + 15
        while True:
            try:
                if cls.get("/api/health")[0] == 200:
                    break
            except OSError:
                pass
            if time.time() > deadline or cls.proc.poll() is not None:
                cls.tearDownClass()
                raise RuntimeError("app.py did not start")
            time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls.log.close()
        cls.tmp.cleanup()

    @classmethod
    def request(cls, method, path, body=None, headers=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (cls.port, path), data=body,
                                     method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    @classmethod
    def get(cls, path, headers=None):
        return cls.request("GET", path, headers=headers)

    def post_lead(self, ip, **fields):
        lead = {"name": "Тест Тестов", "phone": "+7 701 000 00 01", "city": "Астана",
                "utm_source": "test"}
        lead.update(fields)
        code, body = self.request("POST", "/api/lead", json.dumps(lead).encode(),
                                  {"Content-Type": "application/json", "X-Forwarded-For": ip})
        return code, json.loads(body or b"{}")

    def leads(self):
        return json.loads(self.get("/api/health")[1])["leads"]

    def test_health_reports_channels_off(self):
        code, body = self.get("/api/health")
        data = json.loads(body)
        self.assertEqual(code, 200)
        self.assertTrue(data["ok"])
        self.assertFalse(data["forward"] or data["telegram"] or data["bitrix"])

    def test_lead_saved_and_duplicate_ignored(self):
        before = self.leads()
        code, data = self.post_lead("10.0.0.1", phone="+7 701 111 22 33")
        self.assertEqual((code, data["ok"]), (200, True))
        self.assertEqual(self.leads(), before + 1)
        # same phone within 2 minutes: same id, no new row
        code, again = self.post_lead("10.0.0.1", phone="+7 (701) 111-22-33")
        self.assertEqual((code, again.get("id")), (200, data["id"]))
        self.assertEqual(self.leads(), before + 1)
        with sqlite3.connect(os.path.join(self.tmp.name, "leads.db")) as db:
            row = db.execute("SELECT name, city, utm_source, forward_status, tg_status, bx_status "
                             "FROM leads WHERE id=?", (data["id"],)).fetchone()
        self.assertEqual(row, ("Тест Тестов", "Астана", "test", "skipped", "skipped", "skipped"))

    def test_honeypot_is_ignored(self):
        before = self.leads()
        code, data = self.post_lead("10.0.0.2", phone="+7 701 222 33 44", website="http://spam")
        self.assertEqual((code, data), (200, {"ok": True}))
        self.assertEqual(self.leads(), before)

    def test_invalid_lead_rejected(self):
        self.assertEqual(self.post_lead("10.0.0.3", name="A")[0], 400)
        self.assertEqual(self.post_lead("10.0.0.3", phone="123")[0], 400)
        self.assertEqual(self.post_lead("10.0.0.3", city="")[0], 400)

    def test_rate_limit_returns_429(self):
        codes = [self.post_lead("10.0.0.4", phone="+7 702 000 00 %02d" % i)[0]
                 for i in range(RATE_LIMIT + 1)]
        self.assertEqual(codes, [200] * RATE_LIMIT + [429])
        self.assertEqual(self.post_lead("10.0.0.5", phone="+7 703 000 00 01")[0], 200)

    def test_wrong_method_and_oversized_body(self):
        self.assertEqual(self.get("/api/lead")[0], 405)
        big = json.dumps({"name": "x" * 20000}).encode()
        code, _ = self.request("POST", "/api/lead", big, {"Content-Type": "application/json"})
        self.assertEqual(code, 413)

    def test_admin_needs_password(self):
        self.post_lead("10.0.0.6", name="Админ Проверка", phone="+7 704 000 00 01")
        self.assertEqual(self.get("/admin")[0], 401)
        bad = "Basic " + base64.b64encode(b"admin:wrong").decode()
        self.assertEqual(self.get("/admin", {"Authorization": bad, "X-Forwarded-For": "10.0.0.7"})[0], 401)
        good = {"Authorization": "Basic " + base64.b64encode(("admin:" + ADMIN_PASSWORD).encode()).decode()}
        code, body = self.get("/admin", good)
        self.assertEqual(code, 200)
        self.assertIn("Админ Проверка", body.decode())
        code, csv_body = self.get("/admin/leads.csv", good)
        self.assertEqual(code, 200)
        self.assertIn("Админ Проверка", csv_body.decode("utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
