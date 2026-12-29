#!/usr/bin/env python3
"""GenRank API v2 — `tv-kdramas-best-general` 결과 수집/검증.

  python3 pipeline/fetch_genrank.py              # API 호출 → data/source_genrank.json
  python3 pipeline/fetch_genrank.py --dry-run    # 요청 계획만 출력 (API 호출 안 함)
  python3 pipeline/fetch_genrank.py --check      # 로컬 스냅샷 검증 (API 호출 안 함)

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
DEFAULT_OUT = ROOT / "data" / "source_genrank.json"
API_BASE = "https://www.genrank.com/api/v2"
SLUG = "tv-kdramas-best-general"
LANGUAGE = "ko"
TIMEOUT_SEC = 30
USER_AGENT = "hanbam-pipeline/1.0 (+https://128june.github.io/hanbam/)"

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


def validate_snapshot(data) -> list[str]:
    """스냅샷 구조 검증 — 문제가 없으면 빈 리스트."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["최상위가 JSON 객체가 아닙니다"]
    for key in ("question", "week_start", "methodology_version", "models", "responses", "cells_4w", "entities"):
        if key not in data:
            errors.append(f"필수 키 없음: {key}")
    if errors:
        return errors
    q = data.get("question") or {}
    if q.get("slug") != SLUG:
        errors.append(f"question.slug 가 {q.get('slug')!r} 입니다 ({SLUG!r} 기대)")
    models = data.get("models") or []
    responses = data.get("responses") or []
    entities = data.get("entities") or []
    if len(models) != 6:
        errors.append(f"models 가 {len(models)}개입니다 (6 기대)")
    if len(responses) != 6:
        errors.append(f"responses 가 {len(responses)}건입니다 (6 기대)")
    if len(entities) < 70:
        errors.append(f"entities 가 {len(entities)}개입니다 (74편+채널 7개 이상 기대)")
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

    # 비밀값으로 보이는 문자열이 스냅샷에 없는지
    raw = json.dumps(data, ensure_ascii=False)
    if KEY_PREFIX in raw or (AUTH_SCHEME + " ") in raw:
        errors.append("스냅샷에 API 키/인증 헤더처럼 보이는 문자열이 있습니다")
    return errors


def summarize(data: dict) -> str:
    dramas = [e for e in data["entities"] if isinstance(e, dict)]
    return (f"slug={data['question']['slug']} · week={data['week_start']} · method={data['methodology_version']} · "
            f"models={len(data['models'])} · responses={len(data['responses'])} · entities={len(dramas)} · "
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
    errors = validate_snapshot(data)
    if errors:
        raise FetchError("응답 스냅샷 검증 실패: " + "; ".join(errors[:4]), status=status)
    return data, f"HTTP {status}{quota}"


def cmd_check(path: Path) -> int:
    if not path.exists():
        print(f"FAIL — 스냅샷 파일이 없습니다: {path}")
        return 1
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"FAIL — JSON 을 읽지 못했습니다: {e}")
        return 1
    errors = validate_snapshot(data)
    if errors:
        print("FAIL — 스냅샷 검증 실패:")
        for e in errors:
            print("  -", e)
        return 1
    print("OK —", summarize(data))
    return 0


def cmd_dry_run(api_key: str | None, out: Path, slug: str, language: str) -> int:
    req = urllib.request.Request(results_url(slug, language), headers=build_headers(api_key), method="GET")
    print("[dry-run] GenRank API 호출은 하지 않습니다.")
    print("  요청: GET", req.full_url)
    print("  헤더: Accept=application/json · User-Agent=" + USER_AGENT)
    print("  Authorization:", AUTH_SCHEME, mask_key(api_key))
    print("  저장 대상:", out)
    print("  키 환경변수:", KEY_ENV, "→", "설정됨" if api_key else "없음 (실제 수집 시 필요)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="GenRank API v2 — tv-kdramas-best-general 결과 수집/검증")
    ap.add_argument("--dry-run", action="store_true", help="API 를 호출하지 않고 요청 계획만 출력")
    ap.add_argument("--check", action="store_true", help="로컬 스냅샷만 검증 (API 호출 없음)")
    ap.add_argument("--input", type=Path, default=None, help="--check 에서 검증할 스냅샷 경로 (기본 data/source_genrank.json)")
    ap.add_argument("--out", type=Path, default=None, help="저장 경로 (기본 data/source_genrank.json)")
    ap.add_argument("--slug", default=SLUG, help="질문 슬러그 (기본 tv-kdramas-best-general)")
    ap.add_argument("--language", default=LANGUAGE, help="인덱스 언어 (기본 ko)")
    args = ap.parse_args(argv)

    out = args.out or DEFAULT_OUT
    api_key = os.environ.get(KEY_ENV) or None

    if args.check:
        return cmd_check(args.input or out)
    if args.dry_run:
        return cmd_dry_run(api_key, out, args.slug, args.language)

    if not api_key:
        print(f"오류: 환경변수 {KEY_ENV} 가 없습니다. 키는 환경변수로만 받습니다.", file=sys.stderr)
        print("  예: GENRANK_API_KEY=... python3 pipeline/fetch_genrank.py", file=sys.stderr)
        return 2

    try:
        data, diag = fetch_results(api_key, slug=args.slug, language=args.language)
    except FetchError as e:
        print(f"오류: {e}", file=sys.stderr)
        if e.detail:
            print("  상세:", e.detail[:300], file=sys.stderr)
        return 1

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(out)
    print(f"저장 완료 — {out} ({diag})")
    print(" ", summarize(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
