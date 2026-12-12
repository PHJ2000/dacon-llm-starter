import io
import sys
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def book_bytes(rows):
    out = io.BytesIO()
    book = Workbook()
    book.active.title = "2025"
    for r in rows:
        book.active.append(r)
    other = book.create_sheet("검증")
    other.append(["제목", "정답", "예측"])
    other.append(["2026년 자동차 축제", 1, 0])
    book.save(out)
    book.close()
    return out.getvalue()
