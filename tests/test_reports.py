import csv
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote_from_bytes

import common  # noqa: F401

from cliproom import reports, server
from cliproom.cli import main
from cliproom.common import Problem, dump, parse
from cliproom.evaluate import analyze
from cliproom.tables import table

SOURCE = b"id,title,content,label,prediction\n001,Private-title,Secret-body,1,wrong\n002,Second,More,0,0\n"


class Outputs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name)
        self.fixture = analyze(table(SOURCE, "t.csv"), {})

    def test_report_outputs(self):
        reports.save(self.fixture, self.dest)
        self.assertEqual(
            sorted(p.name for p in self.dest.iterdir()), sorted(reports.FILES)
        )
        if os.name == "posix":
            for p in self.dest.iterdir():
                self.assertEqual(p.stat().st_mode & 0o077, 0)
        self.assertEqual(reports.load_report(self.dest / "result.json"), self.fixture)
        with (self.dest / "confusion_matrix.csv").open(encoding="utf-8-sig") as f:
            self.assertEqual(
                list(csv.reader(f))[1:], [["0", "1", "0", "0"], ["1", "0", "0", "1"]]
            )
        self.assertNotIn(b"Secret-body", (self.dest / "summary.json").read_bytes())
        self.assertRaises(Problem, reports.save, self.fixture, self.dest)

    def test_partial_cleanup(self):
        original = os.link

        def simulated(a, b):
            if b.name == "predictions.csv":
                raise OSError("Fixture")
            original(a, b)

        with patch.object(reports.os, "link", side_effect=simulated):
            self.assertRaises(OSError, reports.save, self.fixture, self.dest)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_untrusted_text_in_csv_and_html(self):
        raw = b"id,title,content,label\n=1+1,</script><a>&, +1,0"
        x = analyze(table(raw, "r.csv"), {})
        page, csp = reports.page(x)
        self.assertNotIn(b"</script><a>", page)
        self.assertIn(b"\\u003c/script\\u003e", page)
        self.assertIn("connect-src 'none'", csp)
        self.assertNotIn("unsafe-inline", csp)
        out = reports.csv_bytes(reports.predictions(x)).decode("utf-8-sig")
        self.assertIn("'=1+1", out)
        self.assertIn("'+1", out)

    def test_compare(self):
        r = analyze(table(SOURCE, "t.csv"), {"first": ""})
        self.assertNotEqual(r["methods"][0]["name"], self.fixture["methods"][0]["name"])
        pair = reports.compare(self.fixture, r)
        self.assertEqual(pair["methods"][1], r["methods"][0])
        for k, v in (
            ("dataset", "9" * 64),
            ("labels", ["A", "B"]),
            ("records", r["records"][::-1]),
        ):
            self.assertRaises(Problem, reports.compare, self.fixture, r | {k: v})

    def test_recalculate(self):
        self.fixture["methods"][0]["metrics"]["accuracy"] = 1
        self.assertEqual(
            reports.validate_report(self.fixture)["methods"][0]["metrics"]["accuracy"],
            0.5,
        )
        self.fixture["records"][0]["content"] = "changed"
        self.assertRaises(Problem, reports.validate_report, self.fixture)
        self.assertRaises(Problem, parse, b'{"a":1,"a":0}')
        self.assertRaises(Problem, parse, b'{"a":NaN}')

    def test_cli_default_redaction_and_no_overwrite(self):
        p = self.dest / "in.csv"
        p.write_bytes(SOURCE)
        loc = self.dest / "out"
        args = [
            "run",
            "--input-file",
            str(p),
            "--provider",
            "column",
            "--output-dir",
            str(loc),
        ]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(args), 0)
            before = [f.read_bytes() for f in sorted(loc.iterdir())]
            self.assertEqual(main(args), 2)
        self.assertEqual([f.read_bytes() for f in sorted(loc.iterdir())], before)
        for data in before:
            self.assertNotIn(b"Private-title", data)
            self.assertNotIn(b"Secret-body", data)
        self.assertIn(b"001,", (loc / "predictions.csv").read_bytes())


class Server(unittest.TestCase):
    def call(self, path="/api/evaluate", content=SOURCE, config=None, **kw):
        env = {
            "REQUEST_METHOD": "POST",
            "PATH_INFO": path,
            "HTTP_HOST": "127.0.0.1:8053",
            "HTTP_ORIGIN": "http://127.0.0.1:8053",
            "CONTENT_TYPE": "application/octet-stream",
            "HTTP_X_CLIPROOM_OPTIONS": quote_from_bytes(
                dump(config or {"type": "csv"})
            ),
            "CONTENT_LENGTH": str(len(content)),
            "wsgi.input": io.BytesIO(content),
        } | kw
        capture = []
        data = server.app(env, lambda *items: capture.append(items))[0]
        status, headers = capture[0]
        self.assertEqual(dict(headers)["Cache-Control"], "no-store")
        return int(status[:3]), data

    def test_local_only(self):
        for data in (
            {"HTTP_HOST": "elsewhere.example"},
            {"HTTP_ORIGIN": "https://other.example"},
            {"HTTP_SEC_FETCH_SITE": "cross-site"},
            {"CONTENT_TYPE": "text/plain"},
        ):
            self.assertEqual(self.call(**data)[0], 403)
        self.assertEqual(self.call("/api/share")[0], 405)
        self.assertEqual(self.call("/api/openai")[0], 405)

    def test_http_evaluation(self):
        self.assertEqual(self.call("/health", REQUEST_METHOD="GET")[0], 200)
        self.assertEqual(self.call("/", REQUEST_METHOD="GET")[0], 200)
        self.assertEqual(self.call("/api/sample", REQUEST_METHOD="GET")[0], 200)
        self.assertEqual(
            parse(self.call("/api/table")[1])["suggested"]["first"], "prediction"
        )
        code, data = self.call()
        self.assertEqual(code, 200)
        self.assertEqual(parse(data), analyze(table(SOURCE, "a.csv"), {}))

    def test_bounded_errors(self):
        self.assertEqual(self.call(CONTENT_LENGTH=str(8 * 1024**2))[0], 413)
        self.assertEqual(
            self.call("/api/table", config={"type": "xlsx", "sheet": 21})[0], 400
        )
        code, data = self.call(config={"type": "csv", "mapping": {"title": "wrong"}})
        self.assertEqual(code, 400)
        self.assertNotIn(b"Private-title", data)
        self.assertNotIn(b"Secret-body", data)

    def test_full_5000(self):
        data = (
            "title,content,label,prediction\n"
            + "초급속 충전소,전기차 3대 동시 충전,1,1\n" * 5000
        )
        r = parse(self.call(content=data.encode("cp949"))[1])
        self.assertEqual(len(r["records"]), 5000)
        self.assertEqual(r["methods"][0]["metrics"]["tp"], 5000)
