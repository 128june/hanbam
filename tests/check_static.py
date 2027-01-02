#!/usr/bin/env python3
"""정적 검사 (v2) — 링크 무결성 · 출처 표기 · JSON-LD · sitemap · 비밀값 · 수치 일치 · 위키 감사."""
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SITE = "https://128june.github.io/hanbam"
SLUG = "tv-kdramas-best-general"
Q_URL = "https://www.genrank.com/ko-kr/q/tv-kdramas-best-general"
ATTR = "출처: GenRank.com"
EXTERNAL_OK = ("128june.github.io/hanbam", "genrank.com", "ko.wikipedia.org", "github.com/128june/hanbam")

failures: list[str] = []
checks = 0


def check(name, cond, detail=""):
    global checks
    checks += 1
    if not cond:
        failures.append(f"{name}: {detail}")
        print("FAIL -", name, ("| " + str(detail)) if detail else "")
    return bool(cond)


def main() -> int:
    stats = json.loads((ROOT / "data" / "stats.json").read_text(encoding="utf-8"))
    doc = json.loads((ROOT / "data" / "dramas.json").read_text(encoding="utf-8"))
    dramas = doc["dramas"]
    questions = doc["questions"]
    excluded = json.loads((ROOT / "data" / "excluded_entities.json").read_text(encoding="utf-8"))
    audit = json.loads((ROOT / "data" / "wiki_audit.json").read_text(encoding="utf-8"))
    corrections = json.loads((ROOT / "data" / "manual_corrections.json").read_text(encoding="utf-8"))
    correction_source_urls = {x["source_url"] for x in corrections["items"].values()}
    qstats = {x["slug"]: x for x in stats["questions"]}

    n_dramas = len(dramas)
    n_q = len(questions)
    expected_html = 1 + n_dramas + n_q + 1
    html_files = sorted(DOCS.rglob("*.html"))
    check(f"html file count = {expected_html} (home + {n_dramas} drama + {n_q} q + 404)", len(html_files) == expected_html, len(html_files))

    broken = []
    attr_missing = []
    jsonld_bad = []
    meta_missing = []
    ext_deps = []

    for fp in html_files:
        rel = str(fp.relative_to(DOCS))
        s = fp.read_text(encoding="utf-8")
        if ATTR not in s:
            attr_missing.append(rel)

        for m in re.finditer(r'(?:href|src)="([^"]+)"', s):
            u = m.group(1)
            if u.startswith(("http://", "https://", "#", "mailto:", "data:", "javascript:")):
                if u.startswith(("http://", "https://")) and u not in correction_source_urls and not any(ok in u for ok in EXTERNAL_OK):
                    ext_deps.append((rel, u))
                continue
            pure = u.split("#")[0].split("?")[0]
            if not pure:
                continue
            pure = unquote(pure)
            if pure.startswith("/hanbam/"):
                target = DOCS / pure[len("/hanbam/"):]
            elif pure.startswith("/"):
                target = DOCS / pure.lstrip("/")
            else:
                target = (fp.parent / pure)
            target = Path(os.path.normpath(str(target)))
            if not (target.is_file() or (target / "index.html").is_file()):
                broken.append((rel, u))

        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', s, re.S):
            try:
                obj = json.loads(m.group(1))
                if not isinstance(obj, (dict, list)) or not obj:
                    raise ValueError("empty json-ld")
            except Exception as e:  # noqa: BLE001
                jsonld_bad.append((rel, str(e)))

        for need, label in [
            ('<meta name="viewport"', "viewport"),
            ('<meta name="description"', "description"),
            ('<link rel="canonical"', "canonical"),
            ('property="og:image"', "og:image"),
            ('<html lang="ko">', "lang"),
        ]:
            if need not in s:
                meta_missing.append((rel, label))

    check("모든 HTML 에 '출처: GenRank.com' 포함", not attr_missing, attr_missing[:5])
    check("내부 링크 깨짐 0", not broken, broken[:8])
    check("JSON-LD 파싱 실패 0", not jsonld_bad, jsonld_bad[:3])
    check("필수 메타 0 누락", not meta_missing, meta_missing[:5])
    check("외부 링크는 genrank.com·ko.wikipedia.org·128june.github.io/hanbam·수동 정정 출처만", not ext_deps, ext_deps[:5])

    # ---------- 홈 & 비동기 카탈로그(docs/data/dramas.json) ----------
    home_path = DOCS / "index.html"
    home_bytes = home_path.stat().st_size
    home = home_path.read_text(encoding="utf-8")
    check("홈 docs/index.html 크기 < 100 KB (100,000 bytes)", home_bytes < 100_000, f"{home_bytes} bytes")
    check("홈 JSON-LD·폴백 JSON에 미이스케이프 </script> 없음",
          all("</script>" not in m.group(1).lower()
              for m in re.finditer(r'<script[^>]+type="application/(?:ld\+)?json"[^>]*>(.*?)</script>', home, re.S)))

    catalog_path = DOCS / "data" / "dramas.json"
    check("비동기 카탈로그 docs/data/dramas.json 존재", catalog_path.is_file(), str(catalog_path))
    catalog = json.loads(catalog_path.read_text(encoding="utf-8")) if catalog_path.is_file() else {}
    cat_dramas = catalog.get("dramas") or []
    check(f"docs/data/dramas.json 드라마 {n_dramas}편 완비", len(cat_dramas) == n_dramas, len(cat_dramas))
    check("docs/data/dramas.json 모든 항목에 GenRank 엔티티·질문 원문 URL 완비",
          all(str(x.get("genrank_entity_url", "")).startswith("https://www.genrank.com/ko-kr/e/")
              and str(x.get("question_url", "")).startswith("https://www.genrank.com/ko-kr/q/")
              for x in cat_dramas))
    check("docs/data/dramas.json 위키 210 · AI 원문만 2 · 미확인 50 일치",
          sum(1 for x in cat_dramas if x.get("episodes_wiki") is not None) == stats["episodes_known_wiki"]
          and sum(1 for x in cat_dramas if x.get("badge") == "ai_only") == stats["episodes_known_ai_only"]
          and sum(1 for x in cat_dramas if x.get("episodes") is None) == stats["episodes_unknown"])
    check("docs/data/dramas.json 위키 표기 항목 모두 ko.wikipedia 문서 링크 포함",
          sum(1 for x in cat_dramas if x.get("episodes_wiki") is not None and str(x.get("wiki_url") or "").startswith("https://ko.wikipedia.org/wiki/")) == stats["episodes_known_wiki"])

    fb_match = re.search(r'<script id="hanbam-fallback" type="application/json">(.*?)</script>', home, re.S)
    fb_obj = json.loads(fb_match.group(1)) if fb_match else {}
    fb_dramas = fb_obj.get("dramas") or []
    fb_slugs = {x["slug"] for x in fb_dramas}
    check("홈 경량 비상 폴백 JSON 유효(기본작 더 글로리 + 밤샘 가능 22편 = 23편)",
          bool(fb_match) and "더-글로리" in fb_slugs and len(fb_dramas) == stats["wiki_overnight_possible"] + 1,
          len(fb_dramas))

    check("홈 핵심 문장 — 데이터 수치와 일치",
          f"한국 드라마 <strong>{n_dramas}편</strong>" in home
          and f"<strong>{stats['wiki_overnight_calculable']}편</strong> 중" in home
          and f"<strong>{stats['wiki_overnight_possible']}편({stats['wiki_overnight_rate_pct']}%)</strong>" in home)
    check("홈 히어로에 핵심 발견 + 회차별 분량 확인 명시",
          'class="hero-fact"' in home
          and f"{stats['wiki_overnight_possible']}편({stats['wiki_overnight_rate_pct']}%)" in home.split('class="hero-fact"')[1].split("</p>")[0]
          and "회차별 분량 합계로 확인" in home.split('class="hero-fact"')[1].split("</p>")[0])
    check("홈 목록 탭 숫자 차이 설명(AI 원문만 포함)",
          f"밤샘 가능 {stats['wiki_overnight_possible']}+{stats['overnight_possible_ai_only']}편 = 위키백과에서 회차를 확인한 {stats['wiki_overnight_possible']}편"
          f" + AI 원문만으로 계산한 {stats['overnight_possible_ai_only']}편" in home)
    check("홈 플랫폼·채널 라벨 정직화(실제 시청 가능 여부 아님)",
          "AI 답변에 언급된 플랫폼·채널" in home and "실제 시청 가능 여부가 아니라" in home
          and "내 구독 OTT만 켜기" not in home)
    check("홈 장르 행 내부 링크는 'AI 답변 원문'",
          home.count("AI 답변 원문 →") == n_q)
    check("홈 측정 주 2026-12-27 표기", "측정 주 2026-12-27" in home)
    check("홈 GenRank 원 질문 링크", Q_URL in home)
    check("홈 P0 안정성 4대 상태 testid 완비(로딩·느린응답·오류배너·재시도·손상URL)",
          all(f'data-testid="{tid}"' in home for tid in [
              "loading-skeleton", "slow-notice", "error-banner", "retry-fetch-btn",
              "corrupted-url-banner", "reset-corrupted-btn"]))
    check("홈 P1 안전 하차·N박 분할 플랜 testid·지뢰 회차·210편 분포·실시간 하차 타이머·GenRank 직접 링크 완비",
          all(f'data-testid="{tid}"' in home for tid in [
              "multinight-plan", "mark-day1-done", "btn-safe-ics", "mn-peak-line", "mn-dist-caption",
              "live-timer-btn", "live-timer-status"])
          and 'id="mn-entity-link"' in home and 'id="mn-question-link"' in home
          and 'id="result-genrank"' in home
          and "전체 210편(위키 회차 확인) N박 분포" in home)
    home_ld_blocks = [json.loads(m.group(1)) for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)]
    home_ld_items = [o for blk in home_ld_blocks for o in (blk if isinstance(blk, list) else [blk])]
    ds_obj = next((o for o in home_ld_items if isinstance(o, dict) and o.get("@type") == "Dataset"), None)
    check("홈 JSON-LD Dataset 스키마 완비(variableMeasured · distribution · license · dateModified)",
          isinstance(ds_obj, dict)
          and ds_obj.get("url") == SITE + "/"
          and ds_obj.get("isBasedOn") == Q_URL
          and ds_obj.get("license") == "https://opensource.org/licenses/MIT"
          and ds_obj.get("dateModified") == stats["week_start"]
          and ds_obj.get("variableMeasured") == ["episodeCount", "runtimeMinutes", "overnightPossible", "nightsRequired"]
          and isinstance(ds_obj.get("distribution"), dict)
          and ds_obj["distribution"].get("contentUrl") == f"{SITE}/data/dramas.json",
          ds_obj)
    app_js = (DOCS / "assets" / "app.js").read_text(encoding="utf-8")
    check("app.js 비동기 fetch · AbortController · localStorage · safeHttpUrl · 카드 배지 옆 GenRank 링크 포함",
          all(pat in app_js for pat in ["fetch(", "AbortController", "localStorage", "safeHttpUrl", "gr-link", "GenRank 원문 보기 ↗", "createCardEl"]))
    style_css = (DOCS / "assets" / "style.css").read_text(encoding="utf-8")
    check("style.css 보라·라벤더 잔재 0건 & backdrop-filter blur 0건",
          all(bad not in style_css.lower() for bad in ["#2a2440", "#d9c8ff", "#57488a", "#b98a9c", "#a98fb4", "backdrop-filter"]))
    check("홈 장르 칩 9개(전체+8질문)", home.count('class="chip genre-chip"') == 9, home.count('class="chip genre-chip"'))
    for chip in ["정주행", "로코", "스릴러", "사극", "방영중", "힐링", "역대", "글로벌"]:
        check(f"홈 장르 칩 '{chip}' 존재", f">{chip} <span class=\"n\">" in home)
    check("홈 장르별 밤샘률 행 수 = 질문 수", home.count('class="genre-row"') == n_q, home.count('class="genre-row"'))
    q1 = qstats[SLUG]
    check("홈 장르표 첫 질문 수치가 통계와 일치",
          f"밤샘 가능 {q1['overnight_possible_wiki']}편" in home and f"{q1['overnight_rate_wiki_pct']:.1f}%" in home)
    check("홈 AI vs 위키 불일치 카드 수 = 통계와 일치",
          home.count('<article class="mismatch">') == stats["ai_vs_wiki"]["mismatch"]
          and all(m["name"] in home for m in stats["ai_vs_wiki"]["mismatches"]))
    check("홈 교차검증 요약이 통계와 일치",
          f"{stats['ai_vs_wiki']['match']}편 일치" in home
          and f"{stats['ai_vs_wiki']['mismatch']}편 불일치" in home)
    check("홈 하단 내비 4항목", all(x in home for x in ['data-nav="clock"', 'data-nav="possible"', 'data-nav="all"', 'data-nav="saved"']))
    check("홈 noscript 안내 존재", "<noscript>" in home and "자바스크립트 없이 보는 요약" in home)
    check("홈 og:image 1200×630 지정", 'og:image:width" content="1200"' in home and 'og:image:height" content="630"' in home)
    check("홈 공유 카드 출처 문구(app.js)", ATTR in app_js)
    check("홈 app.js·style.css 상대 경로", 'href="assets/style.css?v=' in home and 'src="assets/app.js?v=' in home)
    check("홈 빠른 선택 5개", home.count('class="chip quick-chip"') == 5, home.count('class="chip quick-chip"'))
    by_slug = {d["slug"]: d for d in dramas}
    quick_slugs = re.findall(r'class="chip quick-chip" data-slug="([^"]+)"', home)
    check("홈 빠른 선택에 밤샘 가능작 최소 2개",
          len([x for x in quick_slugs if by_slug.get(x, {}).get("overnight_default")]) >= 2, quick_slugs)
    card_slugs = [x["slug"] for x in cat_dramas]
    def _group(d):
        return 2 if d["episodes"] is None else (0 if d["overnight_default"] else 1)
    def _total(d):
        return d["total_min_default"] if d["episodes"] is not None else 0
    card_keys = [(_group(by_slug[x]), _total(by_slug[x])) for x in card_slugs]
    check("카탈로그 기본 순서 = 밤샘 가능 먼저 + 총시간 짧은 순, 미확인 뒤로",
          card_keys == sorted(card_keys) and len(card_slugs) == n_dramas, card_keys[:5])
    check("홈 플랫폼·채널 칩 수 = 언급 있는 항목 수(0편 제외)",
          home.count('class="chip ott ott-chip"') == len(stats["ott_counts"]),
          home.count('class="chip ott ott-chip"'))
    check("홈 밤샘가능·전체 기본 라벨이 통계와 일치",
          f'밤샘가능 <span id="nav-possible-count" title="위키 확인 {stats["wiki_overnight_possible"]}편 + AI 원문만 {stats["overnight_possible_ai_only"]}편">{stats["wiki_overnight_possible"]}+{stats["overnight_possible_ai_only"]}</span>' in home
          and f'<span>전체 <span>{n_dramas}</span></span>' in home)
    check("홈 초기 결과 문구(더 글로리 16부작·60분 가정)", "다음 날 오후 3:00에 끝납니다" in home and "밤샘 실패 — 기상 07:00을 8시간 넘겨요" in home and "1화 60분 (분량 미확인·가정)" in home)
    check("홈 확인된 분량 토글 존재", 'id="runtime-toggle"' in home and 'id="runtime-toggle-val"' in home)
    check("홈 결과 배지 옆 GenRank 원문 근거·질문 원문 + 결과 출처 배지",
          'id="result-entity-link"' in home and 'id="result-question-link"' in home and 'id="result-source"' in home)
    snap_text = "비동기 카탈로그(data/dramas.json) 로드 · 3초 지연 안내 · 오류 시 밤샘 가능 22편 비상 스냅샷 폴백 · 주간 갱신: pipeline/fetch_genrank.py"
    check("홈 비동기 카탈로그·비상 폴백 안내", snap_text in home)
    check("홈 방법론에 위키백과 API·감사·수동 정정 파일 언급", "ko.wikipedia.org/w/api.php" in home and "data/wiki_audit.json" in home and "data/manual_corrections.json" in home and "data/excluded_entities.json" in home)

    # ---------- 드라마 상세 ----------
    detail_missing = []
    wiki_missing = []
    for d in dramas:
        p = DOCS / "d" / d["slug"] / "index.html"
        if not p.is_file():
            detail_missing.append(d["slug"]); continue
        s = p.read_text(encoding="utf-8")
        if d["genrank_entity_url"] not in s: detail_missing.append(d["slug"] + ":entity")
        if ATTR not in s: detail_missing.append(d["slug"] + ":attr")
        if "측정 주 2026-12-27" not in s: detail_missing.append(d["slug"] + ":week")
        if Q_URL not in s and all(qq + "/" not in s for qq in d["questions"]): detail_missing.append(d["slug"] + ":q")
        if '\"@type\": \"TVSeries\"' not in s and '\"@type\":\"TVSeries\"' not in s: detail_missing.append(d["slug"] + ":ld")
        if '\"@type\": \"FAQPage\"' not in s and '\"@type\":\"FAQPage\"' not in s: detail_missing.append(d["slug"] + ":faq")
        if '\"dateModified\"' not in s: detail_missing.append(d["slug"] + ":dateModified")
        if d["episodes_wiki"] is not None:
            if "한국어 위키백과 표기" not in s or "ko.wikipedia.org/wiki/" not in s: wiki_missing.append(d["slug"] + ":wiki")
            if d.get("wiki_url", "").replace(" ", "_") not in s and "ko.wikipedia.org/wiki/" not in s: wiki_missing.append(d["slug"] + ":wikilink")
        elif d["badge"] == "ai_only":
            if "AI 원문만" not in s: wiki_missing.append(d["slug"] + ":ai_only")
        else:
            if "미확인 — 회차 정보 없음" not in s: wiki_missing.append(d["slug"] + ":unverified")
        if "verdict-row" not in s or 'class="gr-link"' not in s:
            detail_missing.append(d["slug"] + ":gr")
    check(f"드라마 상세 {n_dramas}페이지 완비(엔티티·출처·측정주·JSON-LD·GenRank 링크)", not detail_missing, detail_missing[:8])
    check("드라마 상세 위키 표기 섹션·출처 배지 완비", not wiki_missing, wiki_missing[:8])

    # ---------- 질문 페이지 8 ----------
    q_missing = []
    for qm in questions:
        s_slug = qm["slug"]
        qp = DOCS / "q" / s_slug / "index.html"
        if not qp.is_file():
            q_missing.append(s_slug + ":file"); continue
        s = qp.read_text(encoding="utf-8")
        if qm["text"] not in s: q_missing.append(s_slug + ":text")
        if f"https://www.genrank.com/ko-kr/q/{s_slug}" not in s: q_missing.append(s_slug + ":qurl")
        if ATTR not in s: q_missing.append(s_slug + ":attr")
        if s.count('class="model-card"') != 6: q_missing.append(s_slug + ":models")
        if s.count('a class="pill" href="../../d/') != qstats[s_slug]["dramas_total"]: q_missing.append(s_slug + ":pills")
        for mn in ["Claude Haiku 5.5", "Gemini 3.5 Flash-Lite", "GPT-6 Luna", "Google AI Overviews", "Naver AI Tab", "Naver AI Briefing"]:
            if mn not in s: q_missing.append(s_slug + ":model:" + mn)
    check("질문 페이지 8개 완비(질문 원문·모델 6곳·드라마 수·출처)", not q_missing, q_missing[:8])

    # ---------- 404 ----------
    p404 = (DOCS / "404.html").read_text(encoding="utf-8")
    check("404 페이지 출처·루트 상대 경로(/hanbam/assets/style.css · /hanbam/)",
          ATTR in p404 and 'href="/hanbam/assets/style.css' in p404 and 'href="/hanbam/"' in p404 and f"{n_dramas}편" in p404)

    # ---------- llms.txt ----------
    llms_path = DOCS / "llms.txt"
    llms_txt = llms_path.read_text(encoding="utf-8") if llms_path.is_file() else ""
    check("docs/llms.txt 존재 · 출처 · API v2 · 22/210 · 질문 8개 URL 완비",
          llms_path.is_file()
          and ATTR in llms_txt
          and "https://www.genrank.com/api/v2/questions/" in llms_txt
          and "22편(10.5%)" in llms_txt
          and all(f"/q/{qm['slug']}/" in llms_txt for qm in questions))

    # ---------- sitemap / robots ----------
    sm = (DOCS / "sitemap.xml").read_text(encoding="utf-8")
    locs = re.findall(r"<loc>([^<]+)</loc>", sm)
    check(f"sitemap URL {1 + n_q + n_dramas}개", len(locs) == 1 + n_q + n_dramas, len(locs))
    missing_loc = []
    for u in locs:
        if not u.startswith(SITE + "/"):
            missing_loc.append(u); continue
        rel = unquote(u[len(SITE) + 1:])
        target = DOCS / rel
        if rel and not (target / "index.html").is_file():
            missing_loc.append(u)
    check("sitemap 모든 URL 이 로컬 파일로 존재", not missing_loc, missing_loc[:5])
    check("sitemap 질문 8개 URL 포함", all(f"{SITE}/q/{qm['slug']}/" in locs for qm in questions))
    rb = (DOCS / "robots.txt").read_text(encoding="utf-8")
    check("robots.txt AI 크롤러 허용 + sitemap + llms.txt 안내",
          all(b in rb for b in ["GPTBot", "ClaudeBot", "Googlebot", "PerplexityBot", "OAI-SearchBot",
                                "Sitemap: https://128june.github.io/hanbam/sitemap.xml", "llms.txt"]))
    check(".nojekyll 존재", (DOCS / ".nojekyll").exists())

    # ---------- og-image ----------
    og = DOCS / "og-image.png"
    try:
        from PIL import Image
        im = Image.open(og)
        check("og-image.png 1200×630", im.size == (1200, 630), im.size)
    except Exception as e:  # noqa: BLE001
        check("og-image.png 읽기", False, str(e))

    # ---------- 수치 (데이터에서 읽는 동적 정합성 검사) ----------
    w = stats["wiki"]
    check("통계: 질문 수·드라마+제외=고유 엔티티",
          stats["questions_count"] == n_q
          and stats["dramas_total"] == n_dramas
          and stats["dramas_total"] + stats["excluded_total"] == stats["unique_entities_before_exclusion"])
    check("통계: 위키 verified+partial+unmatched = 드라마 수",
          w["verified"] + w["partial"] + w["unmatched"] == n_dramas, w)
    check("통계: 위키 회차+분량 + 회차만 = 위키 회차 확인 / 위키 분량 표기 = 회차+분량 + 분량만",
          w["episodes_and_runtime"] + w["episodes_only"] == stats["episodes_known_wiki"]
          and w["episodes_and_runtime"] + w["runtime_only"] == w["runtime_verified"], w)
    check("통계: 수동 정정 후 회차+분량 + 회차만 = 위키 회차 확인 / 확인된 분량 = 정정 후 회차+분량 + 분량만",
          w["episodes_and_runtime_effective"] + w["episodes_only_effective"] == stats["episodes_known_wiki"]
          and w["episodes_and_runtime_effective"] + w["runtime_only"] == stats["runtime_known"]
          and w["manual_corrections"] == stats["manual_corrections"]["count"] == len(corrections["items"]), w)
    check("통계: 회차 확인 위키 + AI 원문만 + 미확인 = 드라마 수",
          stats["episodes_known_wiki"] + stats["episodes_known_ai_only"] + stats["episodes_unknown"] == n_dramas)
    check("통계: 위키 기준 밤샘 가능+불가 = 분모, 비율 재계산 일치",
          stats["wiki_overnight_possible"] + stats["wiki_overnight_impossible"] == stats["wiki_overnight_calculable"]
          and stats["wiki_overnight_rate_pct"] == round(
              stats["wiki_overnight_possible"] / stats["wiki_overnight_calculable"] * 100, 1))
    check("통계: 밤샘 가능 분량 확인/가정 분해 합 = 위키 기준 가능 수",
          stats["wiki_overnight_possible_runtime_known"]
          + stats["wiki_overnight_possible_runtime_assumed"] == stats["wiki_overnight_possible"])
    check("통계: 기본 밤샘 가능 = 위키 기준 + AI 원문만, 가능+불가 = 계산 가능",
          stats["overnight_possible_default"]
          == stats["wiki_overnight_possible"] + stats["overnight_possible_ai_only"]
          and stats["overnight_possible_default"] + stats["overnight_impossible_default"]
          == stats["overnight_calculable_default"])
    check("통계: AI vs 위키 일치+불일치 = 비교 가능",
          stats["ai_vs_wiki"]["match"] + stats["ai_vs_wiki"]["mismatch"] == stats["ai_vs_wiki"]["comparable"])
    check("장르별 밤샘률 재계산 일치",
          all(x["overnight_rate_wiki_pct"] == round(
              x["overnight_possible_wiki"] / x["calculable_wiki"] * 100, 1)
              for x in stats["questions"] if x["calculable_wiki"]),
          {x["chip"]: x["overnight_rate_wiki_pct"] for x in stats["questions"]})
    check("통계: 제외 사유별 합 = 제외 총수",
          sum(stats["excluded_by_reason"].values()) == stats["excluded_total"], stats["excluded_by_reason"])
    correction_bad = []
    for slug, correction in corrections["items"].items():
        d = by_slug.get(slug)
        if not d:
            correction_bad.append(slug + ":missing")
            continue
        if d["episodes"] != correction["episodes"]:
            correction_bad.append(slug + ":episodes")
        if d["runtime_episode_mins"] != correction["episode_runtimes_min"]:
            correction_bad.append(slug + ":episode_runtimes")
        if d["runtime_total_min"] != correction["runtime_total_min"] != sum(correction["episode_runtimes_min"]):
            correction_bad.append(slug + ":total")
        if d["total_min_default"] != correction["runtime_total_min"]:
            correction_bad.append(slug + ":default_total")
        if d["overnight_default"] != (correction["runtime_total_min"] <= 480):
            correction_bad.append(slug + ":overnight")
        detail = (DOCS / "d" / slug / "index.html").read_text(encoding="utf-8")
        if "수동 정정" not in detail or correction["source_url"] not in detail:
            correction_bad.append(slug + ":detail_source")
    check("수동 정정 26편: 회차·회차별 분량 합계·판정·상세 출처 일치", not correction_bad, correction_bad)

    # ---------- 위키 감사 ----------
    items = audit["items"]
    check("wiki_audit: 드라마 전부 기록", len(items) == n_dramas, len(items))
    st = {}
    for it in items.values():
        st[it["status"]] = st.get(it["status"], 0) + 1
    check("wiki_audit: status 합이 통계와 일치",
          st == {"verified": w["verified"], "partial": w["partial"], "unmatched": w["unmatched"]}, st)
    bad_wiki = []
    for k, it in items.items():
        if it["status"] == "unmatched":
            if it.get("matched_title") or it.get("episodes") is not None or it.get("runtime_min") is not None:
                bad_wiki.append(k + ":unmatched-clean")
            continue
        if not it.get("matched_title") or not it.get("url", "").startswith("https://ko.wikipedia.org/wiki/"):
            bad_wiki.append(k + ":title/url")
        if it.get("is_tv_drama") is not True:
            bad_wiki.append(k + ":is_tv_drama")
        if it.get("episodes") is not None and not isinstance(it["episodes"], int):
            bad_wiki.append(k + ":ep-type")
        if it.get("runtime_min") is not None and not isinstance(it["runtime_min"], int):
            bad_wiki.append(k + ":rt-type")
        if it["status"] == "verified" and (it.get("episodes") is None or it.get("runtime_min") is None):
            bad_wiki.append(k + ":verified-missing")
        if it["status"] == "partial" and it.get("episodes") is not None and it.get("runtime_min") is not None:
            bad_wiki.append(k + ":partial-both")
        if it.get("episodes") is not None and it.get("episodes_raw") is None:
            bad_wiki.append(k + ":ep-no-raw")
        if it.get("runtime_min") is not None and it.get("runtime_raw") is None:
            bad_wiki.append(k + ":rt-no-raw")
    check("wiki_audit: 매칭 항목마다 제목·URL·TV드라마 확인·정수 값·원문 보존", not bad_wiki, bad_wiki[:8])
    check("wiki_audit: 값이 있으면 원문(episodes_raw·runtime_raw)도 함께 보존",
          all((it.get("episodes") is None or it.get("episodes_raw")) and (it.get("runtime_min") is None or it.get("runtime_raw"))
              for it in items.values()))
    check("wiki_audit: 매칭은 됐지만 회차·분량 칸이 비어 값이 없는 문서 2편(무브 투 헤븐·키드냅 게임)",
          sorted(k for k, it in items.items() if it["status"] != "unmatched" and it.get("episodes") is None and it.get("runtime_min") is None)
          == ["무브-투-헤븐", "키드냅-게임-채널a-드라마"])
    check("wiki_audit: 비TV 문서 거절 사유 기록 (환상의 커플 (2026) 연도 불일치)",
          any("환상의 커플 (2026)" == it["name"] or it["slug"] == "환상의-커플-2026" for it in items.values())
          and items["환상의-커플-2026"]["status"] == "unmatched"
          and any("다른 연도" in r["reason"] for r in items["환상의-커플-2026"].get("rejected", [])))
    check("wiki_audit: 영화·비드라마 문서를 TV드라마로 채택한 사례 0",
          all(it.get("is_tv_drama") for it in items.values() if it["status"] != "unmatched"))
    check("wiki_audit: 킹덤 다시즌 원문 보존", items["킹덤"]["seasons"] == 3 and "시즌 1 6회" in (items["킹덤"]["episodes_raw"] or ""))
    check("wiki_audit: 오징어 게임 22화·32~76분 원문", items["오징어-게임"]["episodes"] == 22 and items["오징어-게임"]["runtime_raw"] == "32~76분")
    check("wiki_audit: 더 글로리 16부작·파트 원문", items["더-글로리"]["episodes"] == 16 and "총 16부작" in (items["더-글로리"]["episodes_raw"] or ""))

    # ---------- 제외 엔티티 ----------
    check("excluded_entities.json 총수·사유별 합이 통계와 일치",
          excluded["total"] == stats["excluded_total"]
          and sum(excluded["by_reason"].values()) == stats["excluded_total"])
    ex_slugs = {e["slug"] for e in excluded["items"]}
    check("제외 목록에 OTT·채널·인물·예능 포함", all(s_ in ex_slugs for s_ in ["넷플릭스", "tvn", "kbs2", "이효리", "효리네-민박", "bloody-game", "수목금", "응답하라-시리즈"]))

    # ---------- 심사평 보강: 주간 cron · 스냅샷 안내 · README ----------
    wf = ROOT / ".github" / "workflows" / "weekly-refresh.yml"
    wf_text = wf.read_text(encoding="utf-8") if wf.is_file() else ""
    check("주간 자동 갱신 workflow 존재 (.github/workflows/weekly-refresh.yml)", wf.is_file(), str(wf))
    check("workflow: cron '0 21 * * 0' (월 06:00 KST) + workflow_dispatch",
          "cron: '0 21 * * 0'" in wf_text and "workflow_dispatch:" in wf_text)
    check("workflow: fetch → build_data → build_site → check_static → 커밋·푸시",
          all(x in wf_text for x in ["pipeline/fetch_genrank.py", "pipeline/build_data.py", "build_site.py",
                                      "tests/check_static.py", "secrets.GENRANK_API_KEY", "git push"]))
    check("workflow: 비밀값 없으면 fetch 건너뛰기 (하드 실패 방지)", "GENRANK_API_KEY secret is not set" in wf_text)

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    readme_lines = readme.splitlines()
    top20 = "\n".join(readme_lines[:20])
    top38 = "\n".join(readme_lines[:38])
    check("README: 상단 20줄 이내에 실제 GenRank API v2 경로 명시",
          "https://www.genrank.com/api/v2/questions/" in top20)
    check("README: 변명 문구('느린 응답·API 오류 화면이 발생할 수 없고') 제거",
          "느린 응답·API 오류 화면이 발생할 수 없고" not in readme)
    check("README: 빠른 실행 방법 (Quick Start) 상단 38줄 이내 + 명령 6개",
          "## 빠른 실행 방법 (Quick Start)" in top38
          and all(cmd in top38 for cmd in ["git clone", "python3 pipeline/build_data.py", "python3 build_site.py",
                                           "python3 tests/check_static.py", "python3 tests/test_fetch_genrank.py",
                                           "python3 tests/verify_site.py"]))
    check("README: 모바일·디자인 실측 표 (390×844 · 360×740 · 1440×900 · 0px · 44px · 4.5:1)",
          all(x in readme for x in ["390×844", "360×740", "1440×900", "가로 넘침 0px", "44px", "4.5:1", "CSS 변수"]))
    check("README: 위키백과 교차검증 방법론·한계·스크린샷 언급",
          all(x in readme for x in ["한국어 위키백과", "위키백과 교차검증", "정직한 한계", "docs/screenshots/", "fetch_wikipedia.py"]))

    # ---------- 제출 문구 ----------
    copy = (DOCS / "submission-copy.md").read_text(encoding="utf-8")
    check("submission-copy: 중복 표현 '응답 수집 응답 수집' 없음", "응답 수집 응답 수집" not in copy)
    m = re.search(r"## 설명 \(GenRank 제출용 · ([\d,]+)/2,000자\)", copy)
    check("submission-copy: 설명 ≤2,000자 표기", bool(m) and int(m.group(1).replace(",", "")) <= 2000, m.group(1) if m else None)
    m2 = re.search(r"## 쓴 도구 \(([\d,]+)/500자\)", copy)
    check("submission-copy: 쓴 도구 ≤500자 표기", bool(m2) and int(m2.group(1).replace(",", "")) <= 500, m2.group(1) if m2 else None)
    check("submission-copy: 출처: GenRank.com 시작·위키백과 API·최종 커밋 SHA",
          "```\n출처: GenRank.com" in copy and "ko.wikipedia.org" in copy and re.search(r"최종 커밋: `[0-9a-f]{40}`", copy) is not None)

    # ---------- 비밀값 ----------
    secret_like = []
    skip_dirs = {".git", "__pycache__", "tmp", ".cache"}
    prefix = "grk" + "_"
    scheme = "Bear" + "er" + " "
    secret_re = re.compile(
        r"(?:" + "gr_" + "live_[A-Za-z0-9_-]{8,}"
        + r"|" + "sk" + r"-[A-Za-z0-9_-]{20,}"
        + r"|" + "AI" + r"za[0-9A-Za-z_-]{20,}"
        + r"|" + "gh" + r"p_[A-Za-z0-9]{20,})"
    )
    for p in ROOT.rglob("*"):
        if not p.is_file() or any(part in skip_dirs for part in p.parts):
            continue
        if p.suffix.lower() in {".png", ".jpg", ".gz", ".zip"}:
            continue
        if p.stat().st_size > 4_000_000:
            continue
        try:
            t = p.read_text(encoding="utf-8")
        except Exception:
            continue
        if prefix in t or scheme in t or secret_re.search(t):
            secret_like.append(str(p.relative_to(ROOT)))
    check("저장소 내 API 키/인증 문자열 0건", not secret_like, secret_like[:5])

    print(f"\nstatic checks: {checks - len(failures)}/{checks} passed")
    if failures:
        print("FAILURES:")
        for f in failures:
            print(" -", f)
        return 1
    print("STATIC_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
