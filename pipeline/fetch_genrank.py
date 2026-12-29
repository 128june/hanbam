#!/usr/bin/env python3
"""GenRank API v2 — 한국 드라마 질문 8개 결과 수집/검증 (HANBAM v2).

  python3 pipeline/fetch_genrank.py              # API 호출 → data/sources/{slug}.json (8개)
  python3 pipeline/fetch_genrank.py --dry-run    # 요청 계획만 출력 (API 호출 안 함)
  python3 pipeline/fetch_genrank.py --check      # 로컬 스냅샷 8개 검증 (API 호출 안 함)
  python3 pipeline/fetch_genrank.py --slug tv-kdramas-best-general-2   # 한 질문만

키는 환경변수 GENRANK_API_KEY 로만 읽습니다. 저장소·코드·명령행 인자에 키를 적지 않습니다.
API 경로: GET https://www.genrank.com/api/v2/questions/{slug}/results?language=ko
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = ROOT / "data" / "sources"
API_BASE = "https://www.genrank.com/api/v2"
LANGUAGE = "ko"
TIMEOUT_SEC = 30
USER_AGENT = "hanbam-pipeline/2.0 (+https://128june.github.io/hanbam/)"

# 8개 질문 (build_data.py QUESTION_ORDER 와 같은 순서)
SLUGS = [
    "tv-kdramas-best-general",
    "tv-kdramas-best-general-2",
    "tv-kdramas-best-general-3",
    "tv-kdramas-best-general-4",
    "tv-kdramas-best-general-5",
    "tv-kdramas-best-general-6",
    "korean-dramas-all-time-ko",
    "k-dramas-popular-globally-ko",
]
SLUG = SLUGS[0]

KEY_ENV = "GENRANK_API_KEY"
KEY_PREFIX = "grk" + "_"  # 코드에 완성된 키 접두 문자열을 남기지 않는다
AUTH_SCHEME = "Bear" + "er"  # 인증 헤더 스킴 문자열도 분리해 둔다


class FetchError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, detail: str | None = None):
        super().__init__(message)
        self.status = status
        self.detail = detail


def results_url(slug: str = SLUG, language: str = LANGUAGE) -> str:
    return f"{API_BASE}/questions/{urllib.parse.quote(slug, safe='')}/results?language={urllib.parse.quote(language)}"


def build_headers(api_key: str | None) -> dict:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if api_key:
        headers["Authorization"] = AUTH_SCHEME + " " + api_key
    return headers


def mask_key(api_key: str | None) -> str:
    if not api_key:
        return "(없음)"
    return f"(설정됨 · 길이 {len(api_key)} · {api_key[:3]}…{api_key[-2:]}…)" if len(api_key) > 8 else "(설정됨)"


def validate_snapshot(data, slug: str | None = None) -> list[str]:
    """스냅샷 구조 검증 — 문제가 없으면 빈 리스트."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["최상위가 JSON 객체가 아닙니다"]
    for key in ("question", "week_start", "methodology_version", "models", "responses", "cells_4w", "entities"):
        if key not in data:
            errors.append(f"필수 키 없음: {key}")
    if errors:
        return errors
    qobj = data.get("question") or {}
    if slug is not None and qobj.get("slug") != slug:
        errors.append(f"question.slug 가 {qobj.get('slug')!r} 입니다 ({slug!r} 기대)")
    if not qobj.get("slug"):
        errors.append("question.slug 없음")
    models = data.get("models") or []
    responses = data.get("responses") or []
    entities = data.get("entities") or []
    if len(models) != 6:
        errors.append(f"models 가 {len(models)}개입니다 (6 기대)")
    if len(responses) != 6:
        errors.append(f"responses 가 {len(responses)}건입니다 (6 기대)")
    if len(entities) < 30:
        errors.append(f"entities 가 {len(entities)}개입니다 (30개 이상 기대)")
    if not isinstance(data.get("week_start"), str) or len(str(data.get("week_start"))) != 10:
        errors.append("week_start 가 YYYY-MM-DD 형식이 아닙니다")
    if not isinstance(data.get("cells_4w"), dict) or "cells" not in data["cells_4w"]:
        errors.append("cells_4w.cells 가 없습니다")

    resp_ids = {r.get("model_id") for r in responses if isinstance(r, dict)}
    model_ids = {m.get("model_id") for m in models if isinstance(m, dict)}
    if resp_ids != model_ids:
        errors.append("responses 와 models 의 model_id 집합이 다릅니다")
    for r in responses:
        if not isinstance(r, dict):
            errors.append("response 항목이 객체가 아닙니다")
            continue
        if r.get("status") != "ok":
            errors.append(f"response status 가 ok 가 아닙니다: {r.get('model_id')} → {r.get('status')}")
        if not isinstance(r.get("response_text"), str) or not r["response_text"].strip():
            errors.append(f"response_text 가 비어 있습니다: {r.get('model_id')}")
        if not isinstance(r.get("entities"), list):
            errors.append(f"response entities 가 배열이 아닙니다: {r.get('model_id')}")

    raw = json.dumps(data, ensure_ascii=False)
    if KEY_PREFIX in raw or (AUTH_SCHEME + " ") in raw:
        errors.append("스냅샷에 API 키/인증 헤더처럼 보이는 문자열이 있습니다")
    return errors


def summarize(data: dict) -> str:
    return (f"slug={data['question']['slug']} · week={data['week_start']} · method={data['methodology_version']} · "
            f"models={len(data['models'])} · responses={len(data['responses'])} · entities={len(data['entities'])} · "
            f"cells_4w={len(data['cells_4w'].get('cells', []))}")


def _quota_from_headers(headers) -> str:
    if headers is None:
        return ""
    parts = []
    for h in ("x-quota-remaining", "x-quota-limit", "x-ratelimit-remaining"):
        v = headers.get(h) if hasattr(headers, "get") else None
        if v:
            parts.append(f"{h}={v}")
    return (" · " + " ".join(parts)) if parts else ""


def fetch_results(api_key: str, slug: str = SLUG, language: str = LANGUAGE, opener=None) -> tuple[dict, str]:
    """API 호출 → (JSON dict, 진단 문자열). opener 는 테스트용 주입 지점."""
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(results_url(slug, language), headers=build_headers(api_key), method="GET")
    try:
        with opener(req, timeout=TIMEOUT_SEC) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            raw = resp.read().decode("utf-8")
            quota = _quota_from_headers(getattr(resp, "headers", None))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:400]
        except Exception:
            pass
        if e.code == 429:
            raise FetchError("GenRank API 429 — 할당량/속도 제한. 응답의 retry 안내를 확인하고 시간을 두고 다시 시도하세요.",
                             status=429, detail=body) from e
        if e.code in (401, 403):
            raise FetchError(f"GenRank API {e.code} — 키가 없거나 권한이 없습니다 (GENRANK_API_KEY 확인).",
                             status=e.code, detail=body) from e
        raise FetchError(f"GenRank API HTTP {e.code} 오류.", status=e.code, detail=body) from e
    except urllib.error.URLError as e:
        raise FetchError(f"GenRank API 에 연결하지 못했습니다: {e.reason}") from e

    if status != 200:
        raise FetchError(f"GenRank API 가 HTTP {status} 를 반환했습니다.", status=status)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise FetchError("응답이 JSON 이 아닙니다.", status=status, detail=str(e)) from e
    errors = validate_snapshot(data, slug)
    if errors:
        raise FetchError("응답 스냅샷 검증 실패: " + "; ".join(errors[:4]), status=status)
    return data, f"HTTP {status}{quota}"


def cmd_check(path: Path | None, slug: str | None) -> int:
    """path 가 있으면 그 파일 하나, 없으면 data/sources 8개 전체 검증."""
    if path is not None:
        targets = [(path, slug)]
    else:
        targets = [(DEFAULT_DIR / f"{s}.json", s) for s in SLUGS]
    failed = 0
    for fp, expected in targets:
        if not fp.exists():
            print(f"FAIL — 스냅샷 파일이 없습니다: {fp}")
            failed += 1
            continue
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"FAIL — JSON 을 읽지 못했습니다: {fp} ({e})")
            failed += 1
            continue
        errors = validate_snapshot(data, expected)
        if errors:
            print(f"FAIL — {fp.name} 검증 실패:")
            for e in errors:
                print("  -", e)
            failed += 1
        else:
            print("OK —", summarize(data))
    if failed:
        return 1
    print(f"OK — {len(targets)}개 스냅샷 검증 통과")
    return 0


def cmd_dry_run(api_key: str | None, out: Path | None, slugs: list[str], language: str) -> int:
    print("[dry-run] GenRank API 호출은 하지 않습니다.")
    for s in slugs:
        req = urllib.request.Request(results_url(s, language), headers=build_headers(api_key), method="GET")
        print("  요청: GET", req.full_url)
        print("    저장 대상:", (out if out is not None else DEFAULT_DIR / f"{s}.json"))
    print("  헤더: Accept=application/json · User-Agent=" + USER_AGENT)
    print("  Authorization:", AUTH_SCHEME, mask_key(api_key))
    print("  키 환경변수:", KEY_ENV, "→", "설정됨" if api_key else "없음 (실제 수집 시 필요)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="GenRank API v2 — 한국 드라마 질문 8개 결과 수집/검증 (HANBAM v2)")
    ap.add_argument("--dry-run", action="store_true", help="API 를 호출하지 않고 요청 계획만 출력")
    ap.add_argument("--check", action="store_true", help="로컬 스냅샷만 검증 (API 호출 없음)")
    ap.add_argument("--input", type=Path, default=None, help="--check 에서 검증할 스냅샷 경로 하나 (기본 data/sources/*.json 8개)")
    ap.add_argument("--out", type=Path, default=None, help="저장 경로 (한 질문만 저장할 때)")
    ap.add_argument("--slug", default=None, help="질문 슬러그 하나만 처리 (기본 8개 전체)")
    ap.add_argument("--language", default=LANGUAGE, help="인덱스 언어 (기본 ko)")
    args = ap.parse_args(argv)

    if args.slug and args.slug not in SLUGS:
        print(f"오류: 알 수 없는 슬러그 {args.slug!r} (허용: {', '.join(SLUGS)})", file=sys.stderr)
        return 2

    api_key = os.environ.get(KEY_ENV) or None

    if args.check:
        return cmd_check(args.input, args.slug)

    slugs = [args.slug] if args.slug else SLUGS
    if args.out is not None:
        slugs = [args.slug or SLUG]
    if args.dry_run:
        return cmd_dry_run(api_key, args.out, slugs, args.language)

    if not api_key:
        print(f"오류: 환경변수 {KEY_ENV} 가 없습니다. 키는 환경변수로만 받습니다.", file=sys.stderr)
        print("  예: GENRANK_API_KEY=... python3 pipeline/fetch_genrank.py", file=sys.stderr)
        return 2

    failed = 0
    for s in slugs:
        out = args.out if args.out is not None else DEFAULT_DIR / f"{s}.json"
        try:
            data, diag = fetch_results(api_key, slug=s, language=args.language)
        except FetchError as e:
            print(f"오류: {e} ({s})", file=sys.stderr)
            if e.detail:
                print("  상세:", e.detail[:300], file=sys.stderr)
            failed += 1
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(out.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(out)
        print(f"저장 완료 — {out} ({diag})")
        print(" ", summarize(data))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
