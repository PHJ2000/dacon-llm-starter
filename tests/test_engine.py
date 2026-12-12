import itertools
import unittest

from common import ROOT, book_bytes

from cliproom.common import MAX_BYTES, Problem, default_resource
from cliproom.evaluate import analyze, metrics, paired, rules
from cliproom.tables import table


def fixture(text):
    return table(text.encode(), "news.csv")


class Tables(unittest.TestCase):
    def test_demo_reproducible(self):
        source = table(default_resource("data/samples.csv"), "input.csv")
        r = analyze(source, {})
        self.assertEqual(len(r["records"]), 36)
        self.assertEqual(r["dataset"], analyze(source, {"first": ""})["dataset"])
        x, y = r["methods"]
        self.assertEqual(x["metrics"]["tp"], 16)
        self.assertEqual(y["metrics"]["fp"], 14)
        delta = paired(
            x["answers"], y["answers"], [row["label"] for row in r["records"]]
        )
        self.assertEqual(
            delta,
            {"same": 22, "changed": 14, "improved": 13, "regressed": 1, "other": 0},
        )

    def test_original_workbook(self):
        sheet = table((ROOT / "data/test.xlsx").read_bytes(), "input.xlsx", "0")
        self.assertEqual(len(sheet.rows), 3)
        self.assertEqual(
            (sheet.suggested()["content"], sheet.suggested()["label"]),
            ("question", "answer"),
        )
        report = analyze(sheet, {})
        self.assertEqual([r["label"] for r in report["records"]], [0, 1, 0])

    def test_sheets_and_ragged_cells(self):
        src = book_bytes(
            [["title", "label", "prediction"], ["a", 0, None], ["b", 1, 1]]
        )
        gen = table(src, "input.XLSX", "name:2025")
        self.assertEqual(gen.preview()["sheets"], ["2025", "검증"])
        self.assertEqual(gen.rows[0][1]["prediction"], "")
        self.assertEqual(analyze(gen, {})["methods"][0]["metrics"]["invalid_neg"], 1)
        for sel in ["검증", 1, "1"]:
            self.assertEqual(table(src, "input.xlsx", sel).rows[0][1]["정답"], "1")
        for sel in [2, "내역", "-1"]:
            self.assertRaises(Problem, table, src, "input.xlsx", sel)

    def test_formula_and_inconsistent_file(self):
        self.assertRaises(
            Problem, table, book_bytes([["title", "label"], ["abc", "=1+1"]]), "a.xlsx"
        )
        self.assertRaises(Problem, table, b"wrong", "a.xlsx")
        self.assertRaises(Problem, table, b"x", "a.xls")
        self.assertRaises(Problem, table, b"x" * (MAX_BYTES + 1), "a.csv")

    def test_encoding_and_linebreaks(self):
        raw = '번호,제목,정답\r\n001,"시승, 예약\n점심 시간",1\r\n\r\n'
        for enc in ("cp949", "utf-8-sig"):
            src = table(raw.encode(enc), "x.csv")
            self.assertEqual(src.skipped, 1)
            r = analyze(src, {})["records"][0]
            self.assertEqual(r["id"], "001")
            self.assertIn("\n", r["title"])
        self.assertEqual(fixture("title\tlabel\nx\t1").columns, ["title", "label"])

    def test_columns_and_size(self):
        for raw in (
            "",
            "title\n",
            "title,Title\na,b",
            "id,,title\n1,2,3",
            "title,label\nabc",
            "title,label\nabc,0,x",
            'title\n"abc',
            "title\nc\x00de",
            "title\n" + "a" * 12001,
            "title\n" + "a\n" * 5001,
            ",".join(map(str, range(65))) + "\nfoo",
        ):
            with self.subTest(size=len(raw)):
                self.assertRaises(Problem, fixture, raw)

    def test_mapping(self):
        t = fixture("no,head,tag,out\n0001,article,C,C\n0002,b,X,C")
        self.assertRaises(Problem, analyze, t, {})
        mapping = {
            "id": "no",
            "title": "head",
            "label": "tag",
            "first": "out",
            "negative": "X",
            "positive": "C",
        }
        self.assertEqual(analyze(t, mapping)["methods"][0]["metrics"]["fp"], 1)
        for bad in (
            {"first": "tag"},
            {"id": "tag"},
            {"label": "head"},
            {"label": "unknown"},
            {"positive": "X"},
            {"unknown": ""},
        ):
            self.assertRaises(Problem, analyze, t, mapping | bad)

    def test_invalid_label_blank_text_duplicate_id(self):
        for src in (
            "title,label\na,b",
            "title,id\na,r\nb,r",
            "title,id\na,",
            "title,label\n,1",
            "title\n" + "x" * 601,
            "title,id\na," + "i" * 97,
        ):
            self.assertRaises(Problem, analyze, fixture(src), {})

    def test_ambiguous_values(self):
        t = fixture("title,label,prediction\n건,1,yes\n건,0,0")
        self.assertRaises(
            Problem,
            analyze,
            t,
            {"positive": "y", "negative": "Y", "label": ""},
            "casefold",
        )
        self.assertRaises(Problem, analyze, t, {"positive": "!", "label": ""}, "alnum")
        scores = analyze(t, {"negative": "1", "positive": "0"})["methods"][0]["metrics"]
        self.assertEqual((scores["tp"], scores["invalid_neg"]), (1, 1))

    def test_no_labels(self):
        r = analyze(fixture("title\n철도 소식\n전기차 발표"), {})["methods"][0][
            "metrics"
        ]
        self.assertEqual((r["positive"], r["unlabeled"], r["labeled"]), (1, 2, 0))
        for key in ("precision", "recall", "accuracy", "f1"):
            self.assertIsNone(r[key])

    def test_modes(self):
        t = fixture("title,label,prediction\nx,1, 1 \ny,0,'0'")
        for mode, n in [("exact", 0), ("strip", 1), ("casefold", 1), ("alnum", 2)]:
            self.assertEqual(
                analyze(t, {}, mode)["methods"][0]["metrics"]["accuracy"], n / 2
            )

    def test_rule_context(self):
        for title, expected in [
            ("항공 택시 도입", 0),
            ("BEV 국내 첫 출시", 1),
            ("EVery time", 0),
            ("메타버스 패션 행사", 0),
            ("차량용 반도체 국산화", 1),
            ("현대차 실적 주가에 반영", 0),
        ]:
            self.assertEqual(
                rules({"title": title, "content": ""})["focus"]["value"], expected
            )

    def test_exhaustive_small_cases(self):
        pairs = list(itertools.product((0, 1, None), repeat=2))
        for rows in itertools.product(pairs, repeat=4):
            score = metrics([t for t, _ in rows], [{"value": p} for _, p in rows])
            valid = [(t, p) for t, p in rows if t is not None]
            n = len(valid)
            self.assertEqual(
                n,
                sum(
                    score[k]
                    for k in ("tp", "tn", "fp", "fn", "invalid_neg", "invalid_pos")
                ),
            )
            self.assertEqual(
                score["accuracy"], sum(t == p for t, p in valid) / n if n else None
            )
            possible = sum((t == 1) + (p == 1) for t, p in valid)
            self.assertEqual(
                score["f1"],
                2 * sum(t == p == 1 for t, p in valid) / possible if possible else None,
            )

    def test_invalid_never_counts_as_negative(self):
        r = analyze(
            fixture("title,label,prediction\nx,0,\ny,0,No\nz,1,sorry\nk,,1"), {}
        )
        score = r["methods"][0]["metrics"]
        self.assertEqual(
            (score["invalid_neg"], score["invalid_pos"], score["tn"]), (2, 1, 0)
        )
        self.assertEqual(
            (score["accuracy"], score["coverage"], score["positive"]), (0, 0.25, 1)
        )
