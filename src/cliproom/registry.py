"""게시한 프롬프트는 독립 사본에 고정하고 매 사용 시 전체 해시를 확인한다."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .common import Problem, default_resource, parse, private_write, read, sha

LIMIT = 32 * 1024
ID = r"[a-z][a-z0-9-]{0,39}"
REFERENCE = re.compile(rf"({ID})(?:@([1-9][0-9]{{0,5}}))?")


def validate_text(data):
    try:
        text = data.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeError:
        raise Problem("프롬프트는 UTF-8 텍스트로 저장하세요.") from None
    if (
        not text.strip()
        or len(data) > LIMIT
        or any(ord(c) < 32 and c not in "\n\t" for c in text)
    ):
        raise Problem("프롬프트는 제어 문자 없이 1~32,768바이트로 작성하세요.")
    return text


def reference(item):
    return f"{item['id']}@{item['version']}"


def entry_path(item):
    return f"versions/{item['id']}-{item['version']}.md"


def source_home():
    here = Path(__file__).resolve()
    return here.parents[2] / "prompts" if here.is_file() else None


class Registry:
    def __init__(self, directory=None):
        self.base = Path(directory).resolve() if directory else source_home()

    def get(self, relative):
        if self.base is None:
            return default_resource("prompts/" + relative)
        path = self.base / relative
        if path.is_symlink() or path.resolve().parent != (self.base / relative).parent:
            raise Problem("프롬프트 폴더 내부의 일반 파일을 사용하세요.")
        return read(path, MAX_MANIFEST if relative == "manifest.json" else LIMIT)

    def manifest(self):
        m = parse(self.get("manifest.json"))
        if (
            not isinstance(m, dict)
            or type(m.get("items")) is not list
            or len(m["items"]) > 1000
        ):
            raise Problem("프롬프트 색인 형식을 확인하세요.")
        seen = set()
        for e in m["items"]:
            if (
                not isinstance(e, dict)
                or not isinstance(e.get("id"), str)
                or not re.fullmatch(ID, e["id"])
                or e["id"] == "active"
                or type(e.get("version")) is not int
                or not 1 <= e["version"] < 1_000_000
                or not isinstance(e.get("sha"), str)
                or not re.fullmatch("[a-f0-9]{64}", e["sha"])
                or e.get("path") != entry_path(e)
                or reference(e) in seen
            ):
                raise Problem("프롬프트 색인 항목을 확인하세요.")
            seen.add(reference(e))
        if not isinstance(m.get("active"), str) or m["active"] not in seen:
            raise Problem("활성 프롬프트가 색인에 없습니다.")
        return m

    def resolve(self, ref="active", manifest=None):
        m = self.manifest() if manifest is None else manifest
        query = REFERENCE.fullmatch(m["active"] if ref == "active" else ref)
        if not query:
            raise Problem("프롬프트는 이름 또는 이름@버전 형식입니다.")
        name, num = query.groups()
        entries = [
            e
            for e in m["items"]
            if e["id"] == name and (not num or e["version"] == int(num))
        ]
        if not entries:
            raise Problem("프롬프트 또는 지정한 버전을 찾지 못했습니다.")
        item = max(entries, key=lambda e: e["version"])
        body = validate_text(self.get(item["path"]))
        if sha(body.encode()) != item["sha"]:
            raise Problem(
                "게시된 프롬프트의 SHA-256이 다릅니다. 등록 사본을 복구하세요."
            )
        return {"ref": reference(item), "sha": item["sha"], "text": body}

    def init(self):
        if self.base is None or self.base.exists():
            raise Problem("초기화할 새 경로를 --registry로 지정하세요.")
        self.base.mkdir(parents=True, mode=0o700)
        (self.base / "versions").mkdir(mode=0o700)
        m = parse(default_resource("prompts/distribution.json"))
        for e in m["items"]:
            name = entry_path(e)
            if not re.fullmatch(r"versions/[a-z0-9-]+-[1-9][0-9]*\.md", name):
                raise Problem("기본 색인을 확인하세요.")
            data = validate_text(default_resource("prompts/" + name)).encode()
            if sha(data) != e["sha"]:
                raise Problem("기본 색인의 SHA-256이 다릅니다.")
            private_write(self.base / name, data)
        self.save(m)
        return m["active"]

    @contextmanager
    def editing(self):
        if self.base is None:
            raise Problem(
                "내장 프롬프트는 읽기 전용입니다. --registry 폴더 init으로 복사하세요."
            )
        lock = self.base / ".write.lock"
        try:
            private_write(lock, str(os.getpid()).encode())
        except FileExistsError:
            raise Problem(
                "다른 변경이 진행 중입니다. 잠시 후 다시 시도하세요."
            ) from None
        try:
            yield self.manifest()
        finally:
            lock.unlink(missing_ok=True)

    def save(self, m):
        temp = self.base / f".{uuid.uuid4().hex}.tmp"
        data = (json.dumps(m, ensure_ascii=False, indent=2) + "\n").encode()
        if len(data) > MAX_MANIFEST:
            raise Problem("색인 크기 한도에 도달했습니다.")
        private_write(temp, data)
        try:
            os.replace(temp, self.base / "manifest.json")
        finally:
            temp.unlink(missing_ok=True)

    def publish(self, name, path, notes="", activate=False):
        if not re.fullmatch(ID, name) or name == "active":
            raise Problem(
                "이름은 소문자로 시작하는 소문자, 숫자, 하이픈 1~40자입니다. active는 예약어입니다."
            )
        if len(notes) > 200 or not (notes or " ").isprintable():
            raise Problem("설명은 줄바꿈 없이 200자 이내로 입력하세요.")
        data = validate_text(read(Path(path), LIMIT)).encode()
        with self.editing() as m:
            if len(m["items"]) >= 1000:
                raise Problem("등록 가능한 버전은 총 1,000개입니다.")
            version = 1 + max(
                (e["version"] for e in m["items"] if e["id"] == name), default=0
            )
            if version > 999999:
                raise Problem("새 이름으로 등록하세요.")
            item = {
                "id": name,
                "version": version,
                "sha": sha(data),
                "notes": notes,
                "created_at": int(time.time()),
            }
            item["path"] = entry_path(item)
            location = self.base / item["path"]
            if location.parent.resolve() != location.parent:
                raise Problem("버전 폴더는 실제 폴더여야 합니다.")
            private_write(location, data)
            m["items"].append(item)
            if activate:
                m["active"] = reference(item)
            try:
                self.save(m)
            except Exception:
                location.unlink()
                raise
            return reference(item)

    def activate(self, ref):
        with self.editing() as m:
            if ref is None:
                name, version = m["active"].split("@")
                if int(version) <= 1:
                    raise Problem("해당 프롬프트의 이전 버전이 없습니다.")
                ref = f"{name}@{int(version) - 1}"
            m["active"] = self.resolve(ref, m)["ref"]
            self.save(m)
            return m["active"]


MAX_MANIFEST = 512 * 1024


def control(args):
    parser = argparse.ArgumentParser(
        prog="cliproom prompts", description="프롬프트 버전 관리"
    )
    parser.add_argument("--registry", type=Path, help="별도의 프롬프트 폴더")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("list", "init", "rollback"):
        sub.add_parser(name)
    sub.add_parser("activate").add_argument("ref")
    pub = sub.add_parser("publish")
    pub.add_argument("--id", required=True)
    pub.add_argument("--path", type=Path, required=True)
    pub.add_argument("--notes", default="")
    pub.add_argument("--activate", action="store_true")
    opt = parser.parse_args(args)
    reg = Registry(opt.registry)
    if opt.cmd == "list":
        m = reg.manifest()
        for e in m["items"]:
            ref = reference(e)
            info = reg.resolve(ref, m)
            print(
                "*" if ref == m["active"] else " ",
                ref,
                info["sha"][:12],
                str(e.get("notes", ""))[:200].encode("unicode_escape").decode("ascii")
                if not str(e.get("notes", "")).isprintable()
                else e.get("notes", ""),
            )
    elif opt.cmd == "publish":
        print("등록", reg.publish(opt.id, opt.path, opt.notes, opt.activate))
    elif opt.cmd == "init":
        print("초기 버전", reg.init())
    else:
        print("활성 버전", reg.activate(getattr(opt, "ref", None)))
