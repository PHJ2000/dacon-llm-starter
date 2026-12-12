"""오류를 음성으로 바꾸지 않는 이진 분류 평가와 로컬 기사 기준선."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from .common import Problem, dump, sha
from .tables import Table, articles, clean_mapping

RULE_NAMES = {"focus": "문맥 우선", "wide": "키워드 우선"}
MATCHES = ("exact", "strip", "casefold", "alnum")
DRIVE = (
    "자동차",
    "완성차",
    "전기차",
    "전기 차",
    "친환경차",
    "충전소",
    "수소차",
    "상용차",
    "승용차",
    "중고차",
    "신차",
    "트럭",
    "자율주행",
    "로보택시",
    "차량용",
    "차량",
    "자동주차",
    "내연기관",
    "레이싱카",
    "세단",
    "스포츠카",
    "카셰어링",
    "픽업트럭",
    "모터쇼",
    "차체",
    "차종",
    "운전자 보조",
    "하이브리드차",
    "전동화",
    "승합차",
    "경유차",
    "부품사",
    "전기버스",
    "차량세",
    "주행거리",
    "모빌리티카",
)
LATIN = ("BEV", "PHEV", "FCEV", "HEV", "SUV", "ADAS", "EV", "V2G", "NACS", "LFP")
BROAD = (
    "반도체",
    "배터리",
    "보험",
    "급속 충전",
    "운송",
    "출고",
    "판매량",
    "택시",
    "리콜",
    "정비",
    "교통",
    "모터",
    "버스",
    "주차",
    "타이어",
    "주행",
    "충전기",
    "모빌리티",
)
BRANDS = (
    "현대차",
    "기아",
    "테슬라",
    "제네시스",
    "도요타",
    "토요타",
    "포드",
    "벤츠",
    "폭스바겐",
    "현대자동차",
    "BMW",
    "BYD",
)
LINKS = (
    "리콜",
    "브레이크",
    "차종",
    "주행",
    "전시장",
    "딜러",
    "연비",
    "공장",
    "차량",
    "감속기",
    "판매량",
    "운전자",
    "생산량",
    "브랜드 신차",
    "차선",
    "바퀴",
)
OTHER = (
    "항공",
    "우주",
    "열차",
    "자전거",
    "도심항공",
    "관광선",
    "철도",
    "킥보드",
    "스마트폰",
    "드론",
    "가정용",
    "데이터센터",
    "자율비행",
    "노트북",
    "가전",
    "선박",
    "수상버스",
    "지하철",
    "친환경 선박",
    "도서관",
)
INCIDENTAL = (
    "기부",
    "주가",
    "공연",
    "후원",
    "증시",
    "마라톤",
    "장학금",
    "인사 발표",
    "배차 수수료",
    "승차 요금",
    "노동 조건",
    "도로 공사",
    "교통사고 통계",
    "음악 축제",
    "혼잡 통행료",
    "봉사활동",
)
LATIN_RE = re.compile(
    r"(?<![a-z0-9])(" + "|".join(LATIN) + r")(?![a-z0-9])", re.IGNORECASE
)


def terms(text, phrases):
    smaller = text.casefold()
    return tuple(p for p in phrases if p.casefold() in smaller)


def signals(text):
    clean = (
        unicodedata.normalize("NFKC", text)
        .replace("메타버스", "")
        .replace("수상버스", "")
    )
    hits = terms(clean, DRIVE) + tuple(
        dict.fromkeys(k.upper() for k in LATIN_RE.findall(clean))
    )
    return hits, terms(clean, BRANDS), terms(clean, LINKS), terms(clean, BROAD)


def result(value, why, hits=()):
    keys = list(hits[:3])
    return {"value": value, "reason": why, "hits": keys}


def rules(article):
    title = article["title"]
    lead = title or article["content"][:90]
    body = article["content"] if title else article["content"][90:]
    strong, brand, context, weak = signals(lead)
    rest, other_brand, other_context, other_weak = signals(body)
    hits = strong + brand + weak + rest + other_brand + other_weak
    wide = result(1, "관련 단어 포함", hits) if hits else result(0, "관련 단어 없음")
    outside = terms(lead, OTHER + INCIDENTAL)
    if outside and not (strong and context and not terms(lead, INCIDENTAL)):
        focus = result(0, "다른 주제가 중심", outside)
    elif strong:
        focus = result(1, "제목·첫 문장의 차량 신호", strong)
    elif (brand or other_brand) and (context or other_context):
        focus = result(
            1,
            "제조사와 차량 맥락",
            (brand or other_brand)[:1] + (context or other_context)[:2],
        )
    elif (weak and rest) or len(set(rest)) >= 2 or rest and other_context:
        focus = result(1, "본문에서 차량 맥락 확인", rest + other_context)
    elif hits:
        focus = result(0, "차량 중심 기사인지 불명확", hits)
    else:
        focus = result(0, "관련 신호 부족")
    return {"wide": wide, "focus": focus}


def normalize(text, mode):
    if mode not in MATCHES:
        raise Problem("사용할 수 없는 예측 비교 방식입니다.")
    if mode == "exact":
        return text
    clean = " ".join(text.split())
    if mode == "strip":
        return clean
    if mode == "casefold":
        return clean.casefold()
    return "".join(x for x in clean.casefold() if x.isalnum())


def output_codes(fields, mode):
    keys = [normalize(fields[side], mode) for side in ("negative", "positive")]
    if not all(keys) or keys[0] == keys[1]:
        raise Problem("비교 방식 적용 후 두 예측 표기를 구분할 수 없습니다.")
    codes = {v: i for i, v in enumerate(keys)}
    if not ({"0", "1"} & set(codes)):
        codes.update({"0": 0, "1": 1})
    return codes


def projected(value, codes, mode):
    label = codes.get(normalize(value, mode))
    if label is None:
        return result(
            None, "값 없음" if not value.strip() else "허용된 예측 표기와 다름"
        )
    return result(label, "파일의 예측값")


def ratio(n, d):
    return n / d if d else None


def metrics(truth, answers):
    stats = Counter()
    for label, answer in zip(truth, answers, strict=True):
        key = answer["value"]
        stats["rows"] += 1
        if key is None:
            stats["invalid"] += 1
        if key == 1:
            stats["positive"] += 1
        if label is None:
            stats["unlabeled"] += 1
            continue
        stats["labeled"] += 1
        if key is None:
            stats["invalid_pos" if label else "invalid_neg"] += 1
        elif label == 1:
            stats["tp" if key else "fn"] += 1
        else:
            stats["fp" if key else "tn"] += 1
    tp, tn, fp, fn, miss = (stats[k] for k in ("tp", "tn", "fp", "fn", "invalid_pos"))
    integer_keys = [
        "rows",
        "invalid",
        "positive",
        "unlabeled",
        "labeled",
        "invalid_pos",
        "invalid_neg",
        "tp",
        "tn",
        "fp",
        "fn",
    ]
    return {
        **{k: stats[k] for k in integer_keys},
        "accuracy": ratio(tp + tn, stats["labeled"]),
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn + miss),
        "f1": ratio(2 * tp, 2 * tp + fp + fn + miss),
        "coverage": ratio(stats["rows"] - stats["invalid"], stats["rows"]),
    }


def series(name, kind, answers, records, **options):
    return {
        "name": name,
        "kind": kind,
        "answers": answers,
        "metrics": metrics([r["label"] for r in records], answers),
        "options": options,
    }


def local_series(t: Table, records, mapping, mode="exact"):
    computed = [rules(r) for r in records]
    methods = []
    for side in ("first", "second"):
        col = mapping[side]
        if col:
            codes = output_codes(mapping, mode)
            answers = [projected(row[col], codes, mode) for _, row in t.rows]
            methods.append(series(col, "column", answers, records, match=mode))
    for key, name in RULE_NAMES.items():
        methods.append(
            series(name, key, [c[key] for c in computed], records, rules="1.0")
        )
    return methods


def analyze(t, mapping, mode="exact", include_text=True):
    fields = clean_mapping(t, mapping)
    records, key = articles(t, fields)
    methods = local_series(t, records, fields, mode)
    visible = (
        records if include_text else [dict(r, title="", content="") for r in records]
    )
    return {
        "schema": "cliproom/1",
        "dataset": key,
        "records": visible,
        "text": include_text,
        "labels": [fields["negative"], fields["positive"]],
        "methods": methods,
        "skipped": t.skipped,
    }


def signature(report, idx):
    method = report["methods"][idx]
    return sha(
        dump(
            [
                report["dataset"],
                method["kind"],
                method["name"],
                method["options"],
                [r["value"] for r in method["answers"]],
            ]
        )
    )


def paired(a, b, truth):
    result = {"same": 0, "changed": 0, "improved": 0, "regressed": 0, "other": 0}
    for x, y, label in zip(a, b, truth, strict=True):
        if x["value"] == y["value"]:
            result["same"] += 1
        else:
            result["changed"] += 1
            if label is not None and label == x["value"]:
                result["improved"] += 1
            elif label is not None and label == y["value"]:
                result["regressed"] += 1
            else:
                result["other"] += 1
    return result
