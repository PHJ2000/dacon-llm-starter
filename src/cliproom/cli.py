from __future__ import annotations

import argparse
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path

from . import VERSION, remote
from .common import Problem, default_resource, read
from .evaluate import MATCHES, analyze
from .registry import Registry, control
from .reports import compare, load_report, prepare_files, save
from .server import serve
from .share import command as share
from .tables import table


def folder(opt):
    if getattr(opt, "resume", None):
        path = opt.resume
        if (
            not path.is_dir()
            or path.is_symlink()
            or not (path / "progress.jsonl").is_file()
        ):
            raise Problem("이전에 진행한 원격 실행 폴더가 필요합니다.")
        prepare_files(path)
        return path
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = opt.output_dir or Path("outputs") / f"run-{stamp}-{secrets.token_hex(4)}"
    path.mkdir(parents=True, mode=0o700)
    return path


def finish(report, dest):
    save(report, dest)
    scores = report["methods"][0]["metrics"]
    print(
        f"전체 {scores['rows']:,}건 · 정답 {scores['labeled']:,}건 · 판정 불가 {scores['invalid']:,}건"
    )
    print(
        "  ".join(
            k + "=" + ("—" if scores[k] is None else f"{scores[k]:.4f}")
            for k in ("accuracy", "precision", "recall", "f1")
        )
    )
    print("결과", dest / "report.html")


def run(args):
    parser = argparse.ArgumentParser(
        prog="cliproom run",
        description="기사 분류와 검증. 기본은 로컬 문맥 기준입니다.",
    )
    parser.add_argument(
        "--input-file", type=Path, help="CSV, TSV, XLSX. 생략하면 가상 기사 36건"
    )
    parser.add_argument(
        "--sheet-name", help="0부터의 순서 또는 시트 이름. 숫자 이름은 name:1"
    )
    for key in (
        "title-col",
        "input-col",
        "label-col",
        "id-col",
        "prediction-col",
        "compare-col",
        "negative",
        "positive",
    ):
        parser.add_argument("--" + key)
    parser.add_argument(
        "--provider", choices=("focus", "wide", "column", "openai"), default="focus"
    )
    parser.add_argument(
        "--match-mode", choices=MATCHES, default="exact", help="기존 예측 열에 적용"
    )
    parser.add_argument(
        "--include-text", action="store_true", help="제목과 본문을 결과에 포함"
    )
    parser.add_argument("--prompt", default="active")
    parser.add_argument("--model", default=remote.DEFAULT_MODEL)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--allow-send", action="store_true")
    parser.add_argument("--max-requests", type=int, default=0)
    parser.add_argument("--retry-uncertain", action="store_true")
    outputs = parser.add_mutually_exclusive_group()
    outputs.add_argument("--output-dir", type=Path)
    outputs.add_argument(
        "--resume", type=Path, help="신원을 확인한 미완료 원격 실행 폴더"
    )
    opt = parser.parse_args(args)
    if opt.provider != "openai" and (
        opt.allow_send
        or opt.max_requests
        or opt.retry_uncertain
        or opt.resume
        or opt.prompt != "active"
        or opt.model != remote.DEFAULT_MODEL
        or opt.registry
    ):
        raise Problem("원격 분류 설정은 --provider openai에서만 사용합니다.")
    if opt.provider == "openai" and (
        not opt.allow_send or not 1 <= opt.max_requests <= 5000
    ):
        raise Problem("원격 분류 시 --allow-send와 --max-requests 1~5000을 명시하세요.")
    path = opt.input_file
    content = read(path) if path else default_resource("data/samples.csv")
    t = table(content, path.name if path else "samples.csv", opt.sheet_name)
    mapping = {
        "title": opt.title_col,
        "content": opt.input_col,
        "label": opt.label_col,
        "id": opt.id_col,
        "first": opt.prediction_col,
        "second": opt.compare_col,
        "negative": opt.negative,
        "positive": opt.positive,
    }
    report = analyze(
        t, {k: v for k, v in mapping.items() if v is not None}, opt.match_mode
    )
    report["demo"] = not path
    methods = report["methods"]
    if opt.provider != "openai":
        primary = next((m for m in methods if m["kind"] == opt.provider), None)
        if not primary:
            raise Problem(
                "예측 열을 선택하세요. --provider column --prediction-col 이름"
            )
        methods.insert(0, methods.pop(methods.index(primary)))
        dest = folder(opt)
    else:
        prompt = Registry(opt.registry).resolve(opt.prompt)
        dest = folder(opt)
        print("실행 폴더", dest, flush=True)
        methods.insert(
            0,
            remote.run(
                report["records"],
                report["dataset"],
                prompt,
                opt.model,
                dest,
                allow=opt.allow_send,
                max_requests=opt.max_requests,
                retry=opt.retry_uncertain,
            ),
        )
    if path and not opt.include_text:
        report["text"] = False
        report["records"] = [dict(r, title="", content="") for r in report["records"]]
    finish(report, dest)


def comparison(args):
    parser = argparse.ArgumentParser(
        prog="cliproom compare", description="첫 결과의 주 평가를 두 번째 결과와 대조"
    )
    parser.add_argument("primary", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--output-dir", type=Path)
    opt = parser.parse_args(args)
    report = compare(load_report(opt.primary), load_report(opt.reference))
    finish(report, folder(opt))


def main(args=None):
    args = list(sys.argv[1:] if args is None else args)
    commands = {
        "web": serve,
        "run": run,
        "compare": comparison,
        "prompts": control,
        "share": share,
    }
    if not args:
        args = ["web"]
    parser = argparse.ArgumentParser(
        prog="cliproom", description="클립룸 · 뉴스 분류, 검수와 실험 비교"
    )
    parser.add_argument("command", choices=commands)
    parser.add_argument("--version", action="version", version=VERSION)
    cmd = parser.parse_args(args[:1]).command
    try:
        commands[cmd](args[1:])
        return 0
    except Problem as e:
        print("확인 필요 ·", e, file=sys.stderr)
    except FileExistsError:
        print(
            "기존 파일이나 폴더를 덮어쓰지 않습니다. 새 경로를 입력하세요.",
            file=sys.stderr,
        )
    except (OSError, ValueError):
        print("파일 경로, 권한, 저장 공간과 포트를 확인하세요.", file=sys.stderr)
    except KeyboardInterrupt:
        print(
            "중단했습니다. 진행 중이던 원격 요청은 처리되었을 수 있습니다.",
            file=sys.stderr,
        )
        return 130
    return 2
