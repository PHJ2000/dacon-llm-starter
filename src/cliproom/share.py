"""승인 후에만 별도 실행. W&B에 기사, 프롬프트, 결과 파일을 전달하지 않는다."""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

from .common import Problem
from .reports import load_report, summary


def counters(report):
    fields = report["methods"][0]["metrics"]
    extra = summary(report)["primary_vs_reference"]
    return {
        **{k: v for k, v in fields.items() if v is not None},
        **{"compare/" + k: v for k, v in extra.items()},
    }


def share(report, workspace, online=False, approved=False, sdk=None):
    if online and (not approved or not os.getenv("WANDB_API_KEY")):
        raise Problem(
            "온라인 집계 전송에는 --confirm-wandb와 WANDB_API_KEY가 필요합니다."
        )
    project = os.getenv("WANDB_PROJECT") or "cliproom"
    entity = os.getenv("WANDB_ENTITY") or None
    if any(
        not re.fullmatch("[a-zA-Z0-9._-]{1,100}", v) for v in (project, entity) if v
    ):
        raise Problem("프로젝트와 계정 이름을 확인하세요.")
    if sdk is None:
        try:
            import wandb as sdk
        except ImportError:
            raise Problem(
                "W&B는 선택 기능입니다. 소스 환경에 requirements-wandb.txt를 설치하세요."
            ) from None
    workspace.mkdir(parents=True, exist_ok=True, mode=0o700)
    settings = sdk.Settings(
        disable_git=True,
        disable_code=True,
        save_code=False,
        disable_job_creation=True,
        console="off",
        x_disable_meta=True,
        x_disable_stats=True,
        x_disable_machine_info=True,
        silent=True,
    )
    values = counters(report)
    try:
        with sdk.init(
            project=project,
            entity=entity,
            dir=str(workspace.resolve()),
            mode="online" if online else "offline",
            settings=settings,
            config={"provider": report["methods"][0]["kind"], "contract": "cliproom/1"},
        ) as run:
            run.log(values)
    except Exception:  # noqa: BLE001 - 외부 형식·서버의 원문과 인증 정보를 사용자에게 노출하지 않는다.
        raise Problem(
            "W&B 실행을 마치지 못했습니다. 내보낸 로컬 결과에는 영향이 없습니다."
        ) from None
    return values


def command(args):
    parser = argparse.ArgumentParser(
        prog="cliproom share", description="기본은 W&B 오프라인 기록입니다."
    )
    parser.add_argument("result", type=Path)
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--confirm-wandb", action="store_true")
    parser.add_argument("--workspace", type=Path, default=Path("outputs/wandb-local"))
    opt = parser.parse_args(args)
    count = len(
        share(load_report(opt.result), opt.workspace, opt.online, opt.confirm_wandb)
    )
    print(f"W&B {'온라인' if opt.online else '오프라인'} · 집계 {count}개 기록")
