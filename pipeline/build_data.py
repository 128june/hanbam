#!/usr/bin/env python3
"""HANBAM 데이터 정제 스크립트.

data/source_genrank.json (GenRank API v2 `/api/v2/questions/tv-kdramas-best-general/results?language=ko`
응답 원문 스냅샷)만 읽어서:
  - data/dramas.json  (드라마 74편 + 채널/OTT 7개 엔티티)
  - data/stats.json   (집계 수치)
를 만든다.

원칙
  - 외부 요청 없음. 원문(response_text)에 없는 회차 수는 절대 만들지 않는다.
  - 회차 수·OTT 언급은 각 모델의 response_text에서 같은 줄(문단) 안의 드라마 이름과 붙여서만 판정한다.
  - 추출 결과가 브리프의 알려진 수치(74편 / 회차 확인 18편 / 밤샘 가능 8편 / 3개 모델)와 다르면 빌드를 멈춘다.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "source_genrank.json"
OUT_DRAMAS = ROOT / "data" / "dramas.json"
OUT_STATS = ROOT / "data" / "stats.json"

QUESTION_SLUG = "tv-kdramas-best-general"
SITE_URL = "https://128june.github.io/hanbam"
GENRANK_ENTITY_BASE = "https://www.genrank.com/ko-kr/e/"
GENRANK_QUESTION_BASE = "https://www.genrank.com/ko-kr/q/"

# 엔티티 중 드라마(콘텐츠)가 아니라 OTT/방송 채널인 7개 (slug)
CHANNEL_SLUGS = {
    "ena-television-channel": "ENA",
    "디즈니": "디즈니+",
    "tving": "티빙",
    "kbs2": "KBS2",
    "tvn": "tvN",
    "wavve": "웨이브",
    "넷플릭스": "넷플릭스",
}

# 응답 원문에서 쓰는 다른 표기 (엔티티 이름과 원문 표기가 다른 것만; 근거는 각 주석)
NAME_ALIASES = {
    # Haiku·Naver AI Overview 원문은 '폭싹 속았수다'로 씀 (같은 작품의 다른 제목)
    "지금-이-순간을-살아요-when-life-gives-you-tangerines": ["지금 이 순간을 살아요", "폭싹 속았수다"],
    # Naver AI Tab·Naver AI Briefing 원문은 '악의 꽃'으로 씀
    "flower-of-evil-2": ["Flower of Evil", "악의 꽃"],
    # 엔티티 이름은 '더 에이트쇼', GPT-6 Luna 원문은 '더 에이트 쇼'
    "더-에이트쇼": ["더 에이트 쇼"],
}

# OTT/채널 판정 패턴 (원문 표기 → 키)
OTT_PATTERNS = [
    ("netflix", "넷플릭스", re.compile(r"넷플릭스|netflix\.com")),
    ("tving", "티빙", re.compile(r"티빙|TVING")),
    ("wavve", "웨이브", re.compile(r"웨이브|Wavve")),
    ("disney", "디즈니+", re.compile(r"디즈니\+")),
    ("ena", "ENA", re.compile(r"ENA")),
    ("tvn", "tvN", re.compile(r"tvN")),
    ("kbs2", "KBS2", re.compile(r"KBS ?2")),
]
OTT_ORDER = ["netflix", "tving", "wavve", "disney", "ena", "tvn", "kbs2"]
OTT_LABEL = {k: label for k, label, _ in OTT_PATTERNS}

# 문장이 아니라 '어떤 OTT를 쓰느냐'라고 되묻는 줄 — 판정에서 제외
ASK_LINE_HINT = "이용 중인 OTT 플랫폼"

EP_RE = re.compile(r"(\d+)\s*부작")
RUNTIME_RE = re.compile(r"(\d+)\s*분\s*내외")

# 브리프·캐시 분석에서 확인한 기준 수치 (추출이 달라지면 바로 실패)
EXPECTED = {
    "dramas": 74,
    "channels": 7,
    "episodes_known": 18,
    "models_with_episode_counts": 3,
}


def load_source(path: Path = SRC) -> dict:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for key in ("question", "week_start", "methodology_version", "models", "responses", "cells_4w", "entities"):
        if key not in data:
            raise KeyError(f"source_genrank.json 에 '{key}' 가 없습니다")
    return data


def base_name(name: str) -> str:
    """'멋진 신세계 (SBS ...)' → '멋진 신세계'."""
    return re.split(r"\s*\(", name)[0].strip()


def names_for(ent: dict) -> list[str]:
    vals = {ent["name"], base_name(ent["name"])}
    vals.update(NAME_ALIASES.get(ent["slug"], []))
    # 긴 이름부터 매칭
    return sorted((v for v in vals if v), key=len, reverse=True)


def model_display_names(source: dict) -> dict:
    return {m["model_id"]: m["name"] for m in source["models"]}


def extract(source: dict) -> tuple[list[dict], list[dict], dict]:
    models = source["models"]
    model_ids = [m["model_id"] for m in models]
    name_of = model_display_names(source)
    responses = {r["model_id"]: r for r in source["responses"]}
    if set(responses) != set(model_ids):
        raise ValueError("responses 와 models 의 model_id 집합이 다릅니다")

    entities = source["entities"]
    channels = [e for e in entities if e["slug"] in CHANNEL_SLUGS]
    dramas_raw = [e for e in entities if e["slug"] not in CHANNEL_SLUGS]
    if len(channels) != EXPECTED["channels"] or len(dramas_raw) != EXPECTED["dramas"]:
        raise AssertionError(f"엔티티 분류 실패: 드라마 {len(dramas_raw)} / 채널 {len(channels)}")

    # 4주 셀 집계 (entity_id × model_id → mentions)
    cells = source["cells_4w"]["cells"]
    cells_by_entity: dict[str, dict[str, int]] = {}
    for c in cells:
        cells_by_entity.setdefault(c["entity_id"], {})[c["model_id"]] = c.get("mentions") or 0

    dramas: list[dict] = []
    for ent in dramas_raw:
        slug, name = ent["slug"], ent["name"]
        names = names_for(ent)

        # 이번 주 응답에 이름을 넣은 모델 (엔티티 배열 = API가 뽑은 답변 엔티티)
        named_by = []
        for mid in model_ids:
            r = responses[mid]
            hit = next((x for x in r["entities"] if x.get("slug") == slug), None)
            if hit:
                named_by.append({
                    "model_id": mid,
                    "model_name": name_of[mid],
                    "rank": hit.get("rank"),
                })

        ep_hits: list[dict] = []
        runtime_hits: list[dict] = []
        ott_by_model: dict[str, set[str]] = {k: set() for k in OTT_ORDER}
        ott_evidence: list[dict] = []

        for mid in model_ids:
            r = responses[mid]
            # 이 응답의 엔티티에 들어 있는 드라마만 원문 매칭 대상으로 삼는다 (오탐 방지)
            response_slugs = {x.get("slug") for x in r["entities"]}
            if slug not in response_slugs:
                continue
            for line_idx, raw_line in enumerate(r["response_text"].split("\n")):
                line = raw_line.strip()
                if not line:
                    continue
                if not any(nm in line for nm in names):
                    continue
                # 인용 목록 줄([1] ...)은 본문이 아니므로 제외
                if re.match(r"^\[\d+\]", line):
                    continue

                for m in EP_RE.finditer(line):
                    quote = line if len(line) <= 180 else line[:177] + "…"
                    ep_hits.append({
                        "model_id": mid,
                        "model_name": name_of[mid],
                        "episodes": int(m.group(1)),
                        "line_index": line_idx,
                        "quote": quote,
                    })
                for m in RUNTIME_RE.finditer(line):
                    runtime_hits.append({
                        "model_id": mid,
                        "model_name": name_of[mid],
                        "minutes": int(m.group(1)),
                        "quote": line if len(line) <= 180 else line[:177] + "…",
                    })

                if ASK_LINE_HINT in line:
                    continue
                found_ott = [k for k, _, pat in OTT_PATTERNS if pat.search(line)]
                if found_ott:
                    for k in found_ott:
                        ott_by_model[k].add(mid)
                    ott_evidence.append({
                        "model_id": mid,
                        "model_name": name_of[mid],
                        "otts": found_ott,
                        "line_index": line_idx,
                        "quote": line if len(line) <= 180 else line[:177] + "…",
                    })

        # 회차 수: 모델 간 숫자가 다르면 conflict 로 남기고 대표값은 최빈값(동률이면 먼저 나온 값)
        episodes = None
        episodes_note = None
        if ep_hits:
            counts: dict[int, int] = {}
            for h in ep_hits:
                counts[h["episodes"]] = counts.get(h["episodes"], 0) + 1
            episodes = max(counts, key=lambda n: (counts[n], -next(i for i, h in enumerate(ep_hits) if h["episodes"] == n)))
            if len(counts) > 1:
                episodes_note = "모델별 회차 수가 다릅니다: " + ", ".join(f"{n}부작" for n in sorted(counts))

        if slug == "킹덤":
            episodes_note = "시즌 1 기준 6부작 · Google AI Overviews는 시즌 1·2 각 6부작으로 표기"
        if runtime_hits and slug == "기리고":
            episodes_note = (episodes_note + " · " if episodes_note else "") + "Google AI Overviews는 '45분 내외'라고 표기"

        ott_list = []
        for k in OTT_ORDER:
            mids = ott_by_model[k]
            if mids:
                ott_list.append({
                    "key": k,
                    "label": OTT_LABEL[k],
                    "models": [m for m in model_ids if m in mids],
                    "model_names": [name_of[m] for m in model_ids if m in mids],
                })

        cells4 = cells_by_entity.get(ent["id"], {})
        mentions_4w = {m: cells4.get(m, 0) for m in model_ids}

        models_4w = [m for m in model_ids if mentions_4w.get(m, 0) > 0]
        dramas.append({
            "id": ent["id"],
            "slug": slug,
            "name": name,
            "short_name": base_name(name),
            "genrank_entity_url": GENRANK_ENTITY_BASE + slug,
            "detail_path": f"/d/{slug}/",
            "named_by": named_by,
            "models_count": len(named_by),
            "episodes": episodes,
            "episodes_note": episodes_note,
            "episodes_evidence": ep_hits,
            "runtime_mentions": runtime_hits,
            "ott": ott_list,
            "mentions_4w": mentions_4w,
            "mentions_4w_total": sum(mentions_4w.values()),
            "models_4w": models_4w,
            "models_count_4w": len(models_4w),
        })

    # 기본 기준(23:00 시작 · 1화 60분 · 쉬는 시간 0분 · 기상 07:00)으로 밤샘 가능 판정
    DEFAULT_START = 23 * 60          # 1380
    DEFAULT_EP = 60
    DEFAULT_BREAK = 0
    WAKE = 24 * 60 + 7 * 60          # 다음 날 07:00 = 1860
    for d in dramas:
        if d["episodes"] is None:
            d["overnight_default"] = None
            d["end_abs_default"] = None
            continue
        total = d["episodes"] * DEFAULT_EP + (d["episodes"] - 1) * DEFAULT_BREAK
        end_abs = DEFAULT_START + total
        d["end_abs_default"] = end_abs
        d["overnight_default"] = end_abs <= WAKE

    # 정렬: 회차 확인 18편(회차 적은 순 → AI 추천 많은 순 → 이름) 뒤 회차 미언급 56편(AI 추천 많은 순 → 이름)
    def sort_key(d):
        return (
            0 if d["episodes"] is not None else 1,
            d["episodes"] if d["episodes"] is not None else 0,
            -d["models_count"],
            -d["models_count_4w"],
            -d["mentions_4w_total"],
            d["name"],
        )

    dramas.sort(key=sort_key)

    # ---------- 통계 ----------
    known = [d for d in dramas if d["episodes"] is not None]
    overnight = [d for d in known if d["overnight_default"]]
    over = [d for d in known if not d["overnight_default"]]

    ep_models = [m for m in model_ids if any(h["model_id"] == m for d in dramas for h in d["episodes_evidence"])]
    per_model_ep = {}
    for m in model_ids:
        slugs = sorted({d["slug"] for d in dramas for h in d["episodes_evidence"] if h["model_id"] == m})
        per_model_ep[m] = {"model_name": name_of[m], "dramas": len(slugs), "slugs": slugs}

    per_model_named = {}
    for m in model_ids:
        ds = [d for d in dramas if any(x["model_id"] == m for x in d["named_by"])]
        per_model_named[m] = {"model_name": name_of[m], "dramas": len(ds)}

    ott_counts = {}
    for k in OTT_ORDER:
        ds = [d for d in dramas if any(o["key"] == k for o in d["ott"])]
        ms = sorted({mm for d in ds for o in d["ott"] if o["key"] == k for mm in o["models"]})
        ott_counts[k] = {
            "key": k,
            "label": OTT_LABEL[k],
            "dramas": len(ds),
            "drama_slugs": [d["slug"] for d in ds],
            "models": ms,
            "model_names": [name_of[x] for x in ms],
        }
    any_ott = [d for d in dramas if d["ott"]]
    no_ott = [d for d in dramas if not d["ott"]]

    # 모델이 답변에 넣은 드라마 수 분포
    count_hist: dict[int, int] = {}
    for d in dramas:
        count_hist[d["models_count"]] = count_hist.get(d["models_count"], 0) + 1

    named_this_week = [d for d in dramas if d["models_count"] > 0]
    named_4w_only = [d for d in dramas if d["models_count"] == 0]

    stats = {
        "question": source["question"],
        "question_url": GENRANK_QUESTION_BASE + QUESTION_SLUG,
        "week_start": source["week_start"],
        "cells_4w_from": source["cells_4w"].get("from_week"),
        "cells_4w_to": source["cells_4w"].get("to_week"),
        "methodology_version": source["methodology_version"],
        "responses_measured_at_utc": {r["model_id"]: r["measured_at"] for r in source["responses"]},
        "models": [{"model_id": m["model_id"], "name": m["name"], "provider": m["provider"]} for m in models],
        "dramas_total": len(dramas),
        "channels_total": len(channels),
        "episodes_known": len(known),
        "episodes_unmentioned": len(dramas) - len(known),
        "overnight_possible_default": len(overnight),
        "overnight_impossible_default": len(over),
        "overnight_possible_slugs": [d["slug"] for d in overnight],
        "overnight_impossible_slugs": [d["slug"] for d in over],
        "models_stating_episode_counts": len(ep_models),
        "episode_model_names": [name_of[m] for m in ep_models],
        "per_model_episodes": per_model_ep,
        "per_model_named": per_model_named,
        "ott_counts": ott_counts,
        "dramas_with_any_ott": len(any_ott),
        "dramas_without_ott": len(no_ott),
        "models_count_histogram": {str(k): v for k, v in sorted(count_hist.items())},
        "named_this_week": len(named_this_week),
        "named_4w_only": len(named_4w_only),
        "defaults": {"start_min": DEFAULT_START, "episode_min": DEFAULT_EP, "break_min": DEFAULT_BREAK, "wake_abs_min": WAKE},
        "channels": [{"slug": c["slug"], "name": c["name"], "label": CHANNEL_SLUGS[c["slug"]]} for c in channels],
        "episodes_source_lines": sum(len(d["episodes_evidence"]) for d in dramas),
    }

    # 브리프의 검증 수치 확인
    checks = {
        "dramas": len(dramas),
        "channels": len(channels),
        "episodes_known": len(known),
        "models_with_episode_counts": len(ep_models),
    }
    for k, v in EXPECTED.items():
        if checks[k] != v:
            raise AssertionError(f"기대값 불일치: {k} 기대 {v} 실제 {checks[k]}")
    if len(overnight) != 8 or len(over) != 10:
        raise AssertionError(f"밤샘 가능/불가 기대 8/10 실제 {len(overnight)}/{len(over)}")

    return dramas, channels, stats


def main() -> int:
    source = load_source()
    dramas, channels, stats = extract(source)
    OUT_DRAMAS.write_text(json.dumps({"dramas": dramas, "channels": stats["channels"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_STATS.write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"dramas={stats['dramas_total']} channels={stats['channels_total']} "
          f"episodes_known={stats['episodes_known']} unmentioned={stats['episodes_unmentioned']} "
          f"overnight={stats['overnight_possible_default']} over={stats['overnight_impossible_default']} "
          f"models_with_episodes={stats['models_stating_episode_counts']} any_ott={stats['dramas_with_any_ott']}")
    for k, v in stats["ott_counts"].items():
        print(f"  OTT {v['label']}: {v['dramas']}편 · 모델 {len(v['models'])}곳")
    for m, v in stats["per_model_episodes"].items():
        print(f"  episodes by {v['model_name']}: {v['dramas']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
