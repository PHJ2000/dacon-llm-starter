"""실행별 파일과 결과 두 개를 같은 기사 순서에서만 비교하는 기능."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import os
import re
import tempfile
from pathlib import Path

from .common import (
    MAX_JSON,
    MAX_ROWS,
    Problem,
    asset,
    dump,
    parse,
    private_write,
    read,
    resource_info,
    sha,
)
from .evaluate import metrics, paired

FILES = (
    "result.json",
    "summary.json",
    "predictions.csv",
    "confusion_matrix.csv",
    "report.html",
)


def safe_cell(text):
    if not isinstance(text, str):
        return text
    value = text.lstrip("\ufeff \r\n\t")
    return (
        "'" + text
        if value.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
        or text.startswith(("\t", "\r", "\n"))
        else text
    )


def csv_bytes(rows):
    output = io.StringIO(newline="")
    w = csv.writer(output)
    for line in rows:
        w.writerow([safe_cell(i) for i in line])
    return output.getvalue().encode("utf-8-sig")


def predictions(report):
    a, b = report["methods"][:2]
    text = report["text"]
    yield ["id", "row", "label", "prediction", "correct", "reason", "comparison"] + (
        ["title", "content"] if text else []
    )
    for r, x, y in zip(report["records"], a["answers"], b["answers"], strict=True):
        label = r["label"]
        correct = int(x["value"] == label) if label is not None else ""
        yield [
            r["id"],
            r["row"],
            label,
            x["value"],
            correct,
            x["reason"],
            y["value"],
        ] + ([r["title"], r["content"]] if text else [])


def matrix(report):
    s = report["methods"][0]["metrics"]
    yield ["truth", "pred_0", "pred_1", "invalid"]
    yield [0, s["tn"], s["fp"], s["invalid_neg"]]
    yield [1, s["fn"], s["tp"], s["invalid_pos"]]


def binary(value):
    return value is None or type(value) is int and value in (0, 1)


def short(value, maxlen):
    return isinstance(value, str) and len(value) <= maxlen


def validate_report(report):
    try:
        records = report["records"]
        labels = report["labels"]
        if (
            report["schema"] != "cliproom/1"
            or not re.fullmatch(r"[a-f0-9]{64}", report["dataset"])
            or not isinstance(records, list)
            or not 1 <= len(records) <= MAX_ROWS
            or type(report["text"]) is not bool
            or not isinstance(labels, list)
            or len(labels) != 2
            or not all(short(v, 24) and v.strip() for v in labels)
            or labels[0] == labels[1]
            or not isinstance(report["methods"], list)
            or not 2 <= len(report["methods"]) <= 8
        ):
            raise ValueError
        seen = set()
        for row in records:
            if (
                set(row) != {"id", "row", "title", "content", "label"}
                or not short(row["id"], 96)
                or not row["id"]
                or row["id"] in seen
                or not short(row["title"], 600)
                or not short(row["content"], 12000)
                or not binary(row["label"])
                or type(row["row"]) is not int
                or not 2 <= row["row"] <= MAX_ROWS + 1
                or not report["text"]
                and (row["title"] or row["content"])
            ):
                raise ValueError
            seen.add(row["id"])
        if report["text"] and sha(dump(records)) != report["dataset"]:
            raise ValueError
        for m in report["methods"]:
            if (
                m["kind"] not in ("column", "openai", "wide", "focus")
                or not short(m["name"], 180)
                or not isinstance(m["options"], dict)
                or len(dump(m["options"])) > 4096
                or not isinstance(m["answers"], list)
                or len(m["answers"]) != len(records)
            ):
                raise ValueError
            for a in m["answers"]:
                if (
                    set(a) != {"value", "reason", "hits"}
                    or not binary(a["value"])
                    or not short(a["reason"], 160)
                    or type(a["hits"]) is not list
                    or len(a["hits"]) > 3
                    or not all(short(v, 60) for v in a["hits"])
                ):
                    raise ValueError
            m["metrics"] = metrics([r["label"] for r in records], m["answers"])
        return report
    except (TypeError, KeyError, IndexError, ValueError):
        raise Problem("완전한 클립룸 1.0 결과 JSON 파일을 선택하세요.") from None


def load_report(path):
    return validate_report(parse(read(Path(path), MAX_JSON)))


def compare(first, second):
    if (
        first["dataset"] != second["dataset"]
        or first["labels"] != second["labels"]
        or [(r["row"], r["id"], r["label"]) for r in first["records"]]
        != [(r["row"], r["id"], r["label"]) for r in second["records"]]
    ):
        raise Problem(
            "기사, 정답, 번호 또는 순서가 다릅니다. 같은 데이터로 실행한 결과만 비교할 수 있습니다."
        )
    return first | {"methods": [first["methods"][0], second["methods"][0]]}


def summary(report):
    a, b = report["methods"][:2]
    delta = paired(a["answers"], b["answers"], [r["label"] for r in report["records"]])
    return {
        **resource_info(),
        "dataset": report["dataset"],
        "skipped": report.get("skipped", 0),
        "methods": [
            {k: m[k] for k in ("name", "kind", "options", "metrics")}
            for m in report["methods"]
        ],
        "primary_vs_reference": delta,
    }


def hash_source(data):
    return "'sha256-" + base64.b64encode(hashlib.sha256(data).digest()).decode() + "'"


def page(report=None):
    """스크립트에 기사 내용을 삽입하지 않는다. 스타일과 스크립트에만 CSP 해시를 부여한다."""
    html = asset("web/index.html").decode()
    js = asset("web/app.js").decode().replace("\r\n", "\n")
    css = asset("web/app.css").decode().replace("\r\n", "\n")
    csp = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; img-src data:; "
        "object-src 'none'; connect-src "
        + ("'self'" if report is None else "'none'")
        + "; style-src "
        + hash_source(css.encode())
        + "; script-src "
        + hash_source(js.encode())
    )
    body = (
        ""
        if report is None
        else dump(report)
        .decode()
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    html = (
        html.replace("%%POLICY%%", csp)
        .replace("%%STYLE%%", css)
        .replace("%%SCRIPT%%", js)
        .replace("%%DATA%%", body)
    )
    return html.encode(), csp


def prepare_files(folder: Path):
    if any((folder / name).exists() or (folder / name).is_symlink() for name in FILES):
        raise Problem("같은 이름의 결과가 있습니다. 새 실행 폴더를 사용하세요.")


def save(report, directory: Path):
    validate_report(report)
    prepare_files(directory)
    with tempfile.TemporaryDirectory(prefix=".writing-", dir=directory) as temp:
        files = Path(temp)
        data = dump(report)
        if len(data) > MAX_JSON:
            raise Problem("결과가 30 MiB를 넘습니다. 입력 파일을 둘로 나눠 주세요.")
        private_write(files / "result.json", data)
        private_write(files / "summary.json", dump(summary(report)))
        private_write(files / "predictions.csv", csv_bytes(predictions(report)))
        private_write(files / "confusion_matrix.csv", csv_bytes(matrix(report)))
        private_write(files / "report.html", page(report)[0])
        linked = []
        try:
            for name in FILES:
                os.link(files / name, directory / name)
                linked.append(name)
        except OSError:
            for name in linked:
                if (directory / name).samefile(files / name):
                    (directory / name).unlink()
            raise
