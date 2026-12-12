from __future__ import annotations

import hashlib
import json
import os
from importlib import resources
from pathlib import Path

from . import VERSION

MAX_BYTES = 6 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLS = 64
MAX_CELLS = 150_000
MAX_CHARS = 12000
MAX_JSON = 30 * 1024 * 1024


class Problem(ValueError):
    """내용에 원본, 키, 경로 등 민감한 값을 포함하지 않는 사용자용 오류."""


def read(path: Path, limit=MAX_BYTES):
    if not path.is_file():
        raise Problem("입력 파일을 확인하세요.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise Problem(f"비어 있지 않은 {limit:,}바이트 이하의 파일이 필요합니다.")
    return data


def asset(name):
    return resources.files("cliproom").joinpath(name).read_bytes()


def default_resource(name):
    root = Path(__file__).resolve().parents[2]
    if Path(__file__).is_file():
        return read(root / name)
    return asset("bundle/" + name)


def dump(value) -> bytes:
    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise Problem("JSON 안에 중복된 속성이 있습니다.")
    return fields


def invalid_number(_):
    raise Problem("올바른 JSON 숫자가 아닙니다.")


def parse(data):
    try:
        result = json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=unique,
            parse_constant=invalid_number,
        )
        dump(result)
    except (UnicodeError, ValueError, RecursionError):
        raise Problem("UTF-8 JSON 형식을 확인하세요.") from None
    return result


def private_write(path: Path, data: bytes):
    """기존 파일은 유지하고 새 출력만 소유자 읽기/쓰기 권한으로 만든다."""
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
    ) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def resource_info():
    return {"app": "Cliproom", "version": VERSION}
