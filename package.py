"""검증한 네 순수 Python 의존성과 클립룸을 재현 가능한 ZIP 실행 파일로 묶는다."""

from __future__ import annotations

import hashlib
import importlib.metadata as md
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "dist" / "Cliproom-1.0.0.pyz"
ROOTS = {"waitress", "defusedxml", "openpyxl", "et_xmlfile"}


def include(files):
    pinned = {}
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        if match := re.fullmatch(r"([a-z0-9-]+)==([.0-9]+)", line):
            pinned[match[1].replace("-", "_")] = match[2]
    if set(pinned) != ROOTS:
        raise RuntimeError("실행 의존성 목록과 패키지 구성을 확인하세요.")
    for name in sorted(ROOTS):
        pkg = md.distribution(name)
        if pkg.version != pinned[name]:
            raise RuntimeError("requirements.txt와 설치 버전이 다릅니다.")
        for entry in pkg.files or ():
            src = entry.as_posix()
            if ".." in entry.parts or entry.is_absolute():
                continue
            if (entry.parts[0] == name and entry.suffix == ".py") or (
                ".dist-info" in entry.parts[0]
                and (
                    entry.name in ("METADATA", "AUTHORS.txt")
                    or "licen" in src.lower()
                )
            ):
                files[src] = Path(pkg.locate_file(entry)).read_bytes()


def package():
    files = {
        "__main__.py": b"from cliproom.cli import main\nraise SystemExit(main())\n"
    }
    include(files)
    for pattern in ("*.py", "web/index.html", "web/app.css", "web/app.js"):
        for p in (ROOT / "src/cliproom").glob(pattern):
            files[p.relative_to(ROOT / "src").as_posix()] = p.read_bytes()
    for rel in (
        "data/samples.csv",
        "prompts/distribution.json",
        "prompts/versions/auto-binary-1.md",
        "prompts/versions/auto-binary-2.md",
        "prompts/versions/ko-baseline-1.md",
        "README.md",
        "requirements.txt",
    ):
        files["cliproom/bundle/" + rel] = (ROOT / rel).read_bytes()
    files["cliproom/bundle/prompts/manifest.json"] = files[
        "cliproom/bundle/prompts/distribution.json"
    ]
    TARGET.parent.mkdir(exist_ok=True)
    with TARGET.open("wb") as handle:
        handle.write(b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(handle, "w") as z:
            for name, data in sorted(files.items()):
                item = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                item.create_system = 3
                item.external_attr = 0o100644 << 16
                z.writestr(
                    item, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9
                )
    TARGET.chmod(0o755)
    print(TARGET.name, hashlib.sha256(TARGET.read_bytes()).hexdigest())


if __name__ == "__main__":
    package()
