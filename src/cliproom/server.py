"""읽기 전용 로컬 화면. 파일 내용과 결과는 요청이 끝나면 보관하지 않는다."""

from __future__ import annotations

import argparse
import os
import re
from functools import lru_cache
from urllib.parse import unquote_to_bytes

from .common import MAX_BYTES, MAX_JSON, Problem, default_resource, dump, parse
from .evaluate import analyze
from .reports import page
from .tables import table


@lru_cache(maxsize=1)
def example():
    sample = table(default_resource("data/samples.csv"), "samples.csv")
    return dump(analyze(sample, {}) | {"demo": True})


@lru_cache(maxsize=1)
def shell():
    return page()


def handle(env):
    host = env.get("HTTP_HOST", "")
    if not re.fullmatch(r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?", host):
        return 403, dump({"error": "컴퓨터의 로컬 주소를 사용하세요."})
    path = env.get("PATH_INFO")
    method = env.get("REQUEST_METHOD")
    if method == "GET":
        if path == "/":
            return 200, shell()[0]
        if path == "/health":
            return 200, b'{"ok":true}'
        if path == "/api/sample":
            return 200, example()
        return 404, b"{}"
    if method != "POST" or path not in ("/api/table", "/api/evaluate"):
        return 405, b"{}"
    if (
        env.get("HTTP_ORIGIN") != "http://" + host
        or env.get("HTTP_SEC_FETCH_SITE", "same-origin") != "same-origin"
        or env.get("CONTENT_TYPE") != "application/octet-stream"
    ):
        return 403, dump({"error": "클립룸 화면에서 직접 파일을 여세요."})
    settings = env.get("HTTP_X_CLIPROOM_OPTIONS", "")
    if not settings or len(settings) > 12000:
        raise Problem("열 설정 크기를 확인하세요.")
    options = parse(unquote_to_bytes(settings))
    if not isinstance(options, dict) or options.get("type") not in (
        "csv",
        "xlsx",
        "tsv",
    ):
        raise Problem("지원하는 파일 형식을 확인하세요.")
    sheet = options.get("sheet", 0)
    if type(sheet) is not int or not 0 <= sheet < 16:
        raise Problem("시트 선택을 확인하세요.")
    length = env.get("CONTENT_LENGTH", "")
    if (
        not length.isascii()
        or not length.isdigit()
        or len(length) > 9
        or not 1 <= int(length) <= MAX_BYTES
    ):
        return 413, dump({"error": "파일은 최대 6 MiB입니다."})
    data = env["wsgi.input"].read(int(length))
    if len(data) != int(length):
        raise Problem("전송 중 파일이 끊겼습니다. 다시 선택하세요.")
    t = table(data, "upload." + options["type"], sheet)
    if path == "/api/table":
        return 200, dump(t.preview())
    report = dump(analyze(t, options.get("mapping", {}), options.get("mode", "exact")))
    if len(report) > MAX_JSON:
        raise Problem("결과가 너무 큽니다. 입력 파일을 나눠 주세요.")
    return 200, report


def app(env, start_response):
    try:
        code, data = handle(env)
    except Problem as e:
        code, data = 400, dump({"error": str(e)})
    except Exception:  # noqa: BLE001 - 외부 형식·서버의 원문과 인증 정보를 사용자에게 노출하지 않는다.
        code, data = (
            500,
            dump({"error": "파일을 처리할 수 없습니다. 문서와 설정을 확인하세요."}),
        )
    status = {
        200: "OK",
        400: "Bad Request",
        403: "Forbidden",
        404: "Not Found",
        405: "Method Not Allowed",
        413: "Payload Too Large",
        500: "Internal Server Error",
    }
    html = env.get("PATH_INFO") == "/" and code == 200
    kind = "text/html" if html else "application/json"
    policy = shell()[1] if html else "default-src 'none'"
    start_response(
        f"{code} {status[code]}",
        [
            ("Content-Type", kind + "; charset=utf-8"),
            ("Content-Length", str(len(data))),
            ("Cache-Control", "no-store"),
            ("Referrer-Policy", "no-referrer"),
            ("X-Content-Type-Options", "nosniff"),
            ("X-Frame-Options", "DENY"),
            ("Cross-Origin-Resource-Policy", "same-origin"),
            ("Content-Security-Policy", policy + "; frame-ancestors 'none'"),
            ("Permissions-Policy", "camera=(),microphone=(),geolocation=()"),
        ],
    )
    return [data]


def serve(args):
    from waitress import serve as waitress

    parser = argparse.ArgumentParser(
        prog="cliproom web", description="자동차 기사 검토 화면"
    )
    parser.add_argument("--port", type=int, default=8053)
    port = parser.parse_args(args).port
    if not 1 <= port <= 65535:
        raise Problem("1~65535 범위의 포트 번호가 필요합니다.")
    host = "0.0.0.0" if os.getenv("CLIPROOM_CONTAINER") == "1" else "127.0.0.1"
    shell()
    example()
    print(f"클립룸 · http://127.0.0.1:{port} · Ctrl+C로 종료", flush=True)
    waitress(
        app,
        host=host,
        port=port,
        threads=3,
        connection_limit=40,
        channel_timeout=40,
        max_request_body_size=MAX_BYTES + 1024,
        inbuf_overflow=MAX_BYTES + 1024,
        expose_tracebacks=False,
    )
