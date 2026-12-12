"""한 번에 한 파일만 읽는다. 서버와 명령행이 같은 조건을 적용한다."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .common import (
    MAX_BYTES,
    MAX_CELLS,
    MAX_CHARS,
    MAX_COLS,
    MAX_ROWS,
    Problem,
    dump,
    sha,
)

BAD_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


def field(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = unicodedata.normalize("NFC", str(value))
    if BAD_CONTROL.search(text):
        raise Problem("제어 문자를 제거한 파일을 사용하세요.")
    if len(text) > MAX_CHARS:
        raise Problem(f"한 셀에 {MAX_CHARS:,}자까지 입력할 수 있습니다.")
    return text


def check_size(data):
    if not data or len(data) > MAX_BYTES:
        raise Problem("파일은 6 MiB까지이며 비어 있을 수 없습니다.")


def csv_data(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError:
        try:
            text = data.decode("cp949")
        except UnicodeError:
            raise Problem("UTF-8 또는 CP949로 저장한 CSV가 필요합니다.") from None
    if "\x00" in text:
        raise Problem("CSV 파일의 문자 인코딩을 확인하세요.")
    first = text.split("\n", 1)[0]
    delimiter = "\t" if "\t" in first and "," not in first else ","
    try:
        yield from enumerate(
            csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True),
            start=1,
        )
    except csv.Error:
        raise Problem("CSV의 따옴표와 열 길이를 확인하세요.") from None


def xlsx_guard(data):
    """워크시트 크기 메타값만으로는 빈 셀 확장을 막을 수 없어 실제 주소도 확인한다."""
    from defusedxml import ElementTree as xml
    from openpyxl.utils.cell import coordinate_to_tuple

    with zipfile.ZipFile(io.BytesIO(data)) as z:
        items = z.infolist()
        if len(items) > 240 or sum(i.file_size for i in items) > 22 * 1024 * 1024:
            raise Problem(
                "압축을 푼 문서가 너무 큽니다. 사용할 시트만 CSV로 저장하세요."
            )
        if (
            len(set(z.namelist())) != len(items)
            or "xl/workbook.xml" not in z.namelist()
        ):
            raise Problem("정상적인 Excel 통합 문서가 필요합니다.")
        total = 0
        for item in items:
            name = item.filename
            if item.flag_bits & 1 or name.lower().endswith((".bin", ".vba")):
                raise Problem("암호화되었거나 매크로가 있는 문서는 사용할 수 없습니다.")
            if not name.endswith((".xml", ".rels")):
                continue
            sheet = name.startswith("xl/worksheets/") and name.endswith(".xml")
            with z.open(item) as stream:
                for _, node in xml.iterparse(stream, events=("end",), forbid_dtd=True):
                    tag = node.tag.split("}")[-1]
                    if sheet:
                        if tag == "f":
                            raise Problem(
                                "수식 셀이 있습니다. 값을 붙여넣어 새 파일로 저장하세요."
                            )
                        if tag == "c":
                            row, col = coordinate_to_tuple(node.attrib["r"])
                            total += 1
                            if (
                                not 1 <= col <= MAX_COLS
                                or not 1 <= row <= MAX_ROWS + 1
                                or total > MAX_CELLS
                            ):
                                raise Problem(
                                    "문서의 셀 수 또는 범위가 한도를 넘습니다. 빈 서식 행도 지워 주세요."
                                )
                        if (
                            tag == "row"
                            and not 1 <= int(node.attrib.get("r", "1")) <= MAX_ROWS + 1
                        ):
                            raise Problem("시트의 행 범위를 줄여 주세요.")
                    node.clear()


def xlsx_data(data, select):
    from openpyxl import load_workbook

    book = None
    try:
        xlsx_guard(data)
        book = load_workbook(
            io.BytesIO(data), read_only=True, data_only=False, keep_links=False
        )
        names = [ws.title for ws in book.worksheets]
        if not names or len(names) > 16:
            raise Problem("워크시트가 1~16개인 파일을 사용하세요.")
        if select in (None, ""):
            sel = 0
        elif isinstance(select, int) or str(select).isdigit():
            sel = int(select)
        else:
            requested = str(select).removeprefix("name:")
            if requested not in names:
                raise Problem("시트 이름을 찾을 수 없습니다.")
            sel = names.index(requested)
        if not 0 <= sel < len(names):
            raise Problem("시트 번호는 0부터 시작합니다. 시트 순서를 확인하세요.")
        ws = book.worksheets[sel]
        ws.reset_dimensions()

        def lines():
            for i, row in enumerate(ws.iter_rows(), start=1):
                if any(c.data_type in ("f", "e") for c in row):
                    raise Problem(f"{i}행의 수식이나 오류 셀을 값으로 바꾸세요.")
                values = [c.value for c in row]
                while values and values[-1] is None:
                    values.pop()
                yield i, values

        return collect(lines(), names, sel)
    except Problem:
        raise
    except Exception:  # noqa: BLE001 - 외부 형식·서버의 원문과 인증 정보를 사용자에게 노출하지 않는다.
        raise Problem(
            "엑셀 문서를 읽지 못했습니다. 매크로 없는 XLSX나 CSV를 사용하세요."
        ) from None
    finally:
        if book is not None:
            book.close()


@dataclass
class Table:
    columns: list[str]
    rows: list[tuple[int, dict[str, str]]]
    sheets: list[str]
    sheet: int
    skipped: int

    def default(self, *candidates):
        for wanted in candidates:
            for col in self.columns:
                if wanted.casefold() == col.casefold():
                    return col
        return ""

    def suggested(self):
        label = self.default("label", "answer", "정답", "target", "y_true")
        values = {r[label].strip() for _, r in self.rows if label and r[label].strip()}
        pairs = [
            ("0", "1"),
            ("A", "B"),
            ("N", "Y"),
            ("제외", "관련"),
            ("무관", "관련"),
            ("false", "true"),
        ]
        neg, pos = next((p for p in pairs if values and values <= set(p)), ("0", "1"))
        return {
            "title": self.default("title", "제목", "headline"),
            "content": self.default(
                "content", "내용", "본문", "text", "article", "question", "질문", "body"
            ),
            "label": label,
            "negative": neg,
            "positive": pos,
            "id": self.default("id", "article_id", "번호", "아이디"),
            "first": self.default("prediction", "pred", "예측", "y_pred", "pred_a"),
            "second": self.default("pred_b", "prediction_b", "예측B"),
        }

    def preview(self):
        return {
            "columns": self.columns,
            "records": len(self.rows),
            "skipped": self.skipped,
            "sheets": self.sheets,
            "sheet": self.sheet,
            "suggested": self.suggested(),
            "sample": [
                [row[col][:80] for col in self.columns] for _, row in self.rows[:3]
            ],
        }


def collect(lines, sheets=None, sheet=0):
    columns = []
    skipped = 0
    data = []
    bytes_read = 0
    for i, values in lines:
        if i > MAX_ROWS + 1 or len(values) > MAX_COLS:
            raise Problem("첫 행 열 이름과 데이터 5,000행, 64열까지 지원합니다.")
        if i == 1:
            columns = [field(v).strip() for v in values]
            if not columns or any(not c or len(c) > 80 for c in columns):
                raise Problem("첫 줄에 1~80자의 열 이름을 빠짐없이 적어 주세요.")
            if len({c.casefold() for c in columns}) != len(columns):
                raise Problem(
                    "대소문자만 다른 열을 포함해 중복된 열 이름을 수정하세요."
                )
            continue
        if i * len(columns) > MAX_CELLS:
            raise Problem("셀을 15만 개 이내로 줄여 주세요.")
        if sheets and len(values) < len(columns):
            values.extend([None] * (len(columns) - len(values)))
        if not values or not any(v is not None and str(v).strip() for v in values):
            skipped += 1
            continue
        if len(values) != len(columns):
            raise Problem(f"{i}행의 열 수가 첫 줄과 다릅니다.")
        cells = [field(v) for v in values]
        bytes_read += sum(len(v.encode("utf-8")) for v in cells)
        if bytes_read > 2 * MAX_BYTES:
            raise Problem("읽은 글자 수가 많습니다. 파일을 나눠 주세요.")
        data.append((i, dict(zip(columns, cells, strict=True))))
    if not data:
        raise Problem("열 이름 아래에 데이터가 한 행 이상 필요합니다.")
    return Table(columns, data, sheets or [], sheet, skipped)


def table(data: bytes, name: str, sheet=None):
    check_size(data)
    suffix = Path(name).suffix.lower()
    if suffix in (".csv", ".tsv"):
        if sheet not in ("", None, 0, "0"):
            raise Problem("시트 선택은 XLSX에서만 사용할 수 있습니다.")
        return collect(csv_data(data))
    if suffix == ".xlsx":
        return xlsx_data(data, sheet)
    raise Problem("CSV, TSV, XLSX 파일만 지원합니다.")


def clean_mapping(t: Table, mapping):
    if (
        not isinstance(mapping, dict)
        or set(mapping) - set(t.suggested())
        or not all(isinstance(v, str) for v in mapping.values())
    ):
        raise Problem("열 설정을 다시 확인하세요.")
    fields = t.suggested() | mapping
    for k, v in fields.items():
        if k in ("negative", "positive"):
            if (
                not v
                or v != v.strip()
                or len(v) > 24
                or BAD_CONTROL.search(v)
                or "\n" in v
                or "\r" in v
            ):
                raise Problem("정답 표기는 공백 없이 1~24자로 입력하세요.")
        elif v and v not in t.columns:
            raise Problem("선택한 열이 없습니다. 파일을 다시 확인하세요.")
    if fields["negative"] == fields["positive"]:
        raise Problem("포함과 제외 표기는 서로 다른 값으로 입력하세요.")
    cols = [v for k, v in fields.items() if k not in ("negative", "positive") and v]
    if len(set(cols)) != len(cols):
        raise Problem("입력, 정답과 각 예측에는 서로 다른 열을 선택하세요.")
    if not fields["title"] and not fields["content"]:
        raise Problem("기사 제목이나 본문 열을 선택하세요.")
    return fields


def articles(t: Table, fields: dict):
    records = []
    seen = set()
    errors = []
    codes = {fields["negative"]: 0, fields["positive"]: 1}
    for i, row in t.rows:
        title = row.get(fields["title"], "").strip()
        content = row.get(fields["content"], "").strip()
        if not title and not content:
            raise Problem(f"{i}행에 기사가 없습니다. 제목과 본문 열을 확인하세요.")
        if len(title) > 600 or len(content) + len(title) > MAX_CHARS:
            raise Problem(
                f"{i}행이 너무 깁니다. 제목 600자, 기사 전체 12,000자까지입니다."
            )
        key = row[fields["id"]].strip() if fields["id"] else str(i - 1)
        if not key or len(key) > 96 or key in seen or "\n" in key or "\r" in key:
            raise Problem(
                f"{i}행의 번호가 비었거나 중복되었거나 너무 깁니다. 번호는 최대 96자입니다."
            )
        seen.add(key)
        label = row.get(fields["label"], "").strip()
        if label and label not in codes:
            errors.append(i)
        records.append(
            {
                "id": key,
                "row": i,
                "title": title,
                "content": content,
                "label": codes.get(label),
            }
        )
    if errors:
        lines = ", ".join(map(str, errors[:4]))
        raise Problem(
            f"정답 표기와 맞지 않는 행이 {len(errors):,}개입니다. {lines}행부터 확인하세요."
        )
    # 예측 열은 비교에 들어가지 않는다. 순서, ID, 기사 원문과 정답은 같아야 한다.
    return records, sha(dump(records))
