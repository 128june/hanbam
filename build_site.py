#!/usr/bin/env python3
"""한 밤 (HANBAM) v2 — 정적 사이트 빌드.

data/dramas.json · data/stats.json · data/excluded_entities.json · data/wiki_audit.json · data/sources/*.json 을 읽어
docs/ 아래에 다음을 만든다:
  - index.html                      (시계 + 장르별 밤샘률 + AI vs 위키 교차검증 + 목록 + 내 목록)
  - d/{slug}/index.html  ×262       (드라마 상세 SSR — 위키백과 표기 포함)
  - q/{slug}/index.html  ×8         (질문·AI 6곳 답변 원문)
  - 404.html · sitemap.xml · robots.txt · .nojekyll
  - og-image.png (1200×630)
  - assets/style.css · assets/app.js
  - submission-copy.md
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import html
import json
import math
import os
import re
import shutil
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SOURCES = DATA / "sources"
SITE_DIR = ROOT / "site"
DOCS = ROOT / "docs"

SITE = "https://128june.github.io/hanbam"
GENRANK_Q_BASE = "https://www.genrank.com/ko-kr/q/"
GENRANK_E_BASE = "https://www.genrank.com/ko-kr/e/"
PRIMARY_Q = "tv-kdramas-best-general"
WEEK = "2026-12-27"
WINDOW_FROM = "2026-12-06"
WINDOW_TO = "2026-12-27"
ATTRIBUTION = "출처: GenRank.com"
ASSET_V = hashlib.sha256((SITE_DIR / "app.js").read_bytes() + (SITE_DIR / "style.css").read_bytes()).hexdigest()[:8]
GR_LINK_LABEL = "GenRank 원문 보기 ↗"
SNAPSHOT_NOTE = "비동기 카탈로그(data/dramas.json) 로드 · 3초 지연 안내 · 오류 시 밤샘 가능 22편 비상 스냅샷 폴백 · 주간 갱신: pipeline/fetch_genrank.py"
WIKI_NOTE = "위키백과 표기: 한국어 위키백과 API(pipeline/fetch_wikipedia.py)로 방송 횟수·방송 분량을 읽어 캐시 .cache/wiki/ · 감사 로그 data/wiki_audit.json"
BUILD_DATE = "2026-12-30"

WAKE_ABS = 1860       # 시작한 날 다음 날 07:00
DEFAULT_START = 1380  # 23:00
DEFAULT_EP = 60
DEFAULT_BREAK = 0
DEFAULT_SLUG = "더-글로리"

KOREAN_MODELS = ["Claude Haiku 5.5", "Gemini 3.5 Flash-Lite", "GPT-6 Luna",
                 "Google AI Overviews", "Naver AI Tab", "Naver AI Briefing"]


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def esc(s) -> str:
    return html.escape(str(s), quote=True)


def q(slug: str) -> str:
    return urllib.parse.quote(slug, safe="")


def detail_url(slug: str) -> str:
    return f"{SITE}/d/{q(slug)}/"


def question_url(slug: str) -> str:
    return f"{SITE}/q/{slug}/"


def wrap_day(m) -> int:
    return ((int(round(m)) % 1440) + 1440) % 1440


def fmt_clock(abs_min) -> str:
    m = wrap_day(abs_min)
    return f"{m // 60:02d}:{m % 60:02d}"


def period_of(h: int) -> str:
    if h < 5:
        return "새벽"
    if h < 9:
        return "아침"
    if h < 12:
        return "오전"
    if h == 12:
        return "낮"
    if h < 18:
        return "오후"
    return "밤"


def korean_time(abs_min) -> str:
    m = wrap_day(abs_min)
    h, mm = divmod(m, 60)
    h12 = 12 if h % 12 == 0 else h % 12
    return f"{period_of(h)} {h12}:{mm:02d}"


def fmt_duration(mins: int) -> str:
    h, m = divmod(int(mins), 60)
    parts = []
    if h:
        parts.append(f"{h}시간")
    if m:
        parts.append(f"{m}분")
    return " ".join(parts) if parts else "0분"


def total_minutes(eps: int, ep_min: int, brk: int) -> int:
    return eps * ep_min + max(0, eps - 1) * brk


def day_word(start_abs: int, end_abs: int) -> str:
    sd, ed = start_abs // 1440, end_abs // 1440
    if ed == sd:
        return "같은 날"
    if ed == sd + 1:
        return "다음 날"
    return f"{ed - sd}일 뒤"


def compute_result(d: dict, start=DEFAULT_START, ep_min=None, brk=DEFAULT_BREAK, wiki_runtime=True):
    """site/app.js 의 computeResult 와 같은 규칙·같은 문구.
    wiki_runtime=True 면 위키 표기·수동 정정 분량이 있을 때 그 값을 쓴다(기본)."""
    if d.get("episodes") is None:
        return None
    use_wiki = bool(wiki_runtime and d.get("runtime_min"))
    ep_min = d["runtime_min"] if use_wiki else (ep_min if ep_min is not None else DEFAULT_EP)
    if use_wiki and d.get("runtime_total_min") is not None:
        total = d["runtime_total_min"] + max(0, d["episodes"] - 1) * brk
    else:
        total = total_minutes(d["episodes"], ep_min, brk)
    end_abs = start + total
    dw = day_word(start, end_abs)
    tt = korean_time(end_abs)
    overnight = end_abs <= WAKE_ABS
    if overnight:
        diff = WAKE_ABS - end_abs
        kind = "ok"
        verdict = ("밤샘 가능 — 딱 기상 시간 07:00에 끝나요" if diff == 0
                   else f"밤샘 가능 — 기상 07:00보다 {fmt_duration(diff)} 먼저 끝나요")
    else:
        kind = "fail"
        verdict = f"밤샘 실패 — 기상 07:00을 {fmt_duration(end_abs - WAKE_ABS)} 넘겨요"
    if use_wiki and d.get("runtime_source") == "manual_correction":
        rt_tag = "수동 정정"
    elif use_wiki:
        rt_tag = "위키 표기"
    elif d.get("runtime_min") and not wiki_runtime:
        rt_tag = "직접 선택"
    elif d.get("episodes_wiki") is not None:
        rt_tag = "분량 미확인·가정"
    else:
        rt_tag = "가정"
    if use_wiki and d.get("runtime_total_min") is not None:
        sub = (f"{d['episodes']}부작 · 회차별 분량 합계 {d['runtime_total_min']}분 ({rt_tag}) · "
               f"쉬는 시간 {brk}분 · 총 {fmt_duration(total)}")
    else:
        sub = f"{d['episodes']}부작 · 1화 {ep_min}분 ({rt_tag}) · 쉬는 시간 {brk}분 · 총 {fmt_duration(total)}"
    return {
        "total": total, "end_abs": end_abs, "day_word": dw, "time_text": tt,
        "overnight": overnight, "kind": kind, "verdict": verdict,
        "kicker": f"{fmt_clock(start)}에 시작하면",
        "main": f"{dw} {tt}에 끝납니다",
        "sub": sub,
        "note": d.get("episodes_note") or "",
        "start": start, "ep_min": ep_min, "use_wiki": use_wiki,
        "runtime_total_min": d.get("runtime_total_min") if use_wiki else None,
        "runtime_source": d.get("runtime_source") if use_wiki else None,
    }


def span_pcts(res: dict):
    span = max(res["end_abs"], WAKE_ABS) - res["start"]
    ok_min = min(res["end_abs"], WAKE_ABS) - res["start"]
    over_min = max(0, res["end_abs"] - WAKE_ABS)
    buf_min = max(0, WAKE_ABS - res["end_abs"])
    return (ok_min / span * 100, over_min / span * 100, buf_min / span * 100)


def jsonld(obj) -> str:
    s = json.dumps(obj, ensure_ascii=False)
    return s.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def qmeta(stats_by_q: dict, qslug: str) -> dict:
    return stats_by_q[qslug]


# --------------------------------------------------------------------------
# 공통 조각
# --------------------------------------------------------------------------
def icon(name: str) -> str:
    svgs = {
        "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        "moon": '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z"/>',
        "list": '<path d="M4 6h16M4 12h16M4 18h16"/>',
        "saved": '<path d="M6 4h12v16l-6-4-6 4z"/>',
    }
    return f'<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">{svgs[name]}</svg>'


def gr_links_html(entity_url: str, question_slug: str = PRIMARY_Q, entity_id: str = "", q_id: str = "", wrap_id: str = "") -> str:
    """판정 배지 바로 옆에 붙는 GenRank.com 직접 링크 (원문 근거 + 원 질문)."""
    wid = f' id="{wrap_id}"' if wrap_id else ""
    eid = f' id="{entity_id}"' if entity_id else ""
    qid = f' id="{q_id}"' if q_id else ""
    qurl = GENRANK_Q_BASE + question_slug
    return (f'<span class="gr-links"{wid}>'
            f'<a class="gr-link"{eid} href="{esc(entity_url)}" rel="noopener" target="_blank">{GR_LINK_LABEL}</a>'
            f'<a class="gr-link"{qid} href="{esc(qurl)}" rel="noopener" target="_blank">질문 원문</a>'
            f'</span>')


def source_badge_html(d: dict, as_link: bool = True, extra_cls: str = "") -> str:
    """위키 표기(문서 링크) / AI 원문만 / 미확인 배지."""
    lbl = d["badge_label"]
    cls = "src-badge " + ("wiki" if d["episodes_wiki"] is not None else ("ai" if d["badge"] == "ai_only" else "none"))
    if extra_cls:
        cls += " " + extra_cls
    if d["episodes_wiki"] is not None and d.get("wiki_url"):
        if d.get("manual_correction"):
            detail = f' · 총 {d["runtime_total_min"]}분 정정'
        else:
            detail = f' · 회당 {d["runtime_min"]}분' if d.get("runtime_min") else " · 분량 미확인"
        if as_link:
            return (f'<a class="{cls}" href="{esc(d["wiki_url"])}" rel="noopener" target="_blank" '
                    f'title="한국어 위키백과 「{esc(d["wiki_title"])}」 문서">{esc(lbl)}{esc(detail)}</a>')
        return f'<span class="{cls}">{esc(lbl)}{esc(detail)}</span>'
    detail = "" if d["badge"] == "ai_only" else ""
    if d["badge"] == "ai_only":
        detail = f' · {d["episodes_ai"]}부작'
    return f'<span class="{cls}">{esc(lbl)}{esc(detail)}</span>'


def poss_label(stats: dict) -> str:
    """밤샘 가능 표기: 위키 확인 + AI 원문만 (예: 22+2). 히어로 22편과 충돌 방지."""
    wiki = stats["wiki_overnight_possible"]
    ai = stats.get("overnight_possible_ai_only", 0)
    return f"{wiki}+{ai}" if ai else str(wiki)


def tabbar_html(prefix: str, stats: dict) -> str:
    """모바일 하단 고정 내비게이션 (시계 · 밤샘가능 · 전체 · 내 목록)."""
    poss = poss_label(stats)
    total = stats["dramas_total"]
    return f'''<nav class="tabbar" aria-label="주요 섹션">
  <a href="{prefix}#clock" data-nav="clock" class="is-active">{icon("clock")}<span>시계</span></a>
  <a href="{prefix}#list" data-nav="possible" data-tab-link="possible">{icon("moon")}<span>밤샘가능 <span id="nav-possible-count" title="위키 확인 {stats["wiki_overnight_possible"]}편 + AI 원문만 {stats.get("overnight_possible_ai_only", 0)}편">{poss}</span></span></a>
  <a href="{prefix}#list" data-nav="all" data-tab-link="all">{icon("list")}<span>전체 <span>{total}</span></span></a>
  <a href="{prefix}#saved" data-nav="saved">{icon("saved")}<span>내 목록</span></a>
</nav>'''


def masthead_html(home_href: str, stats: dict, topnav: bool = True) -> str:
    poss = poss_label(stats)
    total = stats["dramas_total"]
    nav = ""
    if topnav:
        nav = f'''<nav class="topnav" aria-label="섹션 이동">
      <a href="#clock" data-nav="clock" class="is-active">시계</a>
      <a href="#list" data-nav="possible" data-tab-link="possible">밤샘가능 {poss}</a>
      <a href="#list" data-nav="all" data-tab-link="all">전체 {total}</a>
      <a href="#saved" data-nav="saved">내 목록</a>
    </nav>'''
    logo_open = f'<a class="logo" href="{home_href}">' if home_href is not None else '<div class="logo">'
    logo_close = "</a>" if home_href is not None else "</div>"
    return f'''<header class="masthead">
  <div class="wrap masthead-in">
    {logo_open}<span class="logo-moon" aria-hidden="true"></span><span class="logo-han">한 밤</span><span class="logo-sub">밤새 정주행 시계</span>{logo_close}
    {nav}
    <div class="masthead-meta"><strong>측정 주 {WEEK}</strong><span class="meta-sub"><br>GenRank 한국어 인덱스 · 질문 8개</span></div>
  </div>
</header>'''


def footer_html(prefix: str, stats: dict) -> str:
    q1_href = f"{prefix}q/{PRIMARY_Q}/"
    w = stats["wiki"]
    eps_wiki = stats["episodes_known_wiki"]
    eps_ai = stats["episodes_known_ai_only"]
    eps_none = stats["episodes_unknown"]
    return f'''<footer class="foot">
  <p><strong>{ATTRIBUTION}</strong> — GenRank 한국어 인덱스 질문 8개(<a href="{q1_href}">‘밤새 정주행할 한국 드라마 추천해 줘’</a> 등) · <a href="https://www.genrank.com" rel="noopener" target="_blank">GenRank.com</a> · <a href="https://ko.wikipedia.org" rel="noopener" target="_blank">한국어 위키백과</a> 표기</p>
  <p>측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계, 방법론 7.3) · AI 6곳: {esc(" · ".join(KOREAN_MODELS))}</p>
  <p>회차 수는 한국어 위키백과 표기 {eps_wiki}편(수동 정정 {stats["manual_corrections"]["count"]}편 포함) → 없으면 AI 답변 원문 {eps_ai}편 → 둘 다 없으면 미확인 {eps_none}편. 확인된 분량 {stats["runtime_known"]}편은 기본값으로 쓰고, 나머지는 60분 가정입니다. 쉬는 시간·시작 시각은 사용자가 정합니다. · <a href="{prefix}#method">방법론</a> · <a href="{prefix}#list">전체 {stats["dramas_total"]}편</a></p>
  <p>검증: 정적 검사·단위 테스트·Playwright E2E (1440×900·390×844·360×740 · 지연/500 폴백/손상 URL/N박 분할) · <a href="https://github.com/128june/hanbam/actions/workflows/weekly-refresh.yml" rel="noopener" target="_blank">주간 자동 갱신 워크플로</a> (매주 월요일 06:00 KST) · 마지막 갱신 {BUILD_DATE}</p>
  <p>한 밤 (HANBAM) — 밤새 정주행 시계 · 128june.github.io/hanbam</p>
  <p class="snapshot-note">{SNAPSHOT_NOTE}</p>
</footer>'''


def page_shell(title: str, desc: str, canonical: str, css_href: str, body: str,
               ld=None, og_title: str | None = None, extra_head: str = "") -> str:
    og_title = og_title or title
    ld_script = ""
    if ld is not None:
        ld_script = f'<script type="application/ld+json">{jsonld(ld)}</script>\n'
    return f'''<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="theme-color" content="#070b18">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="한 밤 (HANBAM) — 밤새 정주행 시계">
<meta property="og:locale" content="ko_KR">
<meta property="og:title" content="{esc(og_title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:image" content="{SITE}/og-image.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="한 밤 — 밤새 정주행 시계 · 출처: GenRank.com">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(og_title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{SITE}/og-image.png">
<link rel="stylesheet" href="{css_href}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Ccircle cx='16' cy='16' r='14' fill='%230a1228' stroke='%23ffb057' stroke-width='2'/%3E%3Cpath d='M16 8v8l5 3' stroke='%23ffb057' stroke-width='2.4' fill='none' stroke-linecap='round'/%3E%3C/svg%3E">
{extra_head}{ld_script}</head>
<body>
{body}
</body>
</html>
'''


# --------------------------------------------------------------------------
# 홈 (시계 화면)
# --------------------------------------------------------------------------
def dial_svg(hour_deg: float = 330.0, minute_deg: float = 0.0) -> str:
    parts = ['<svg class="dial" viewBox="0 0 128 128" role="img" aria-label="아날로그 시계">']
    parts.append('<circle class="dial-face" cx="64" cy="64" r="60"/>')
    parts.append('<circle class="dial-ring" cx="64" cy="64" r="55"/>')
    for i in range(60):
        ang = math.radians(i * 6)
        major = (i % 5 == 0)
        r1 = 50 if major else 53
        r2 = 56
        x1 = 64 + r1 * math.sin(ang)
        y1 = 64 - r1 * math.cos(ang)
        x2 = 64 + r2 * math.sin(ang)
        y2 = 64 - r2 * math.cos(ang)
        cls = "dial-tick major" if major else "dial-tick"
        parts.append(f'<line class="{cls}" x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}"/>')
    parts.append(f'<line id="hour-hand" class="dial-hand hour" x1="64" y1="64" x2="64" y2="36" transform="rotate({hour_deg:.2f} 64 64)"/>')
    parts.append(f'<line id="minute-hand" class="dial-hand minute" x1="64" y1="64" x2="64" y2="22" transform="rotate({minute_deg:.2f} 64 64)"/>')
    parts.append('<circle class="dial-cap" cx="64" cy="64" r="4"/>')
    parts.append('</svg>')
    return "".join(parts)


HORIZON_SVG = ('<svg class="horizon" viewBox="0 0 400 34" preserveAspectRatio="none" aria-hidden="true">'
               '<path d="M0 34V20h18v-8h14v10h20V12h22v12h16V8h24v18h18V16h14v8h22V10h26v16h16V14h18v10h24V6h20v20h18V18h22v8h20V12h26v14h16V8h18v18h20V16h12v18Z" fill="#04070f"/>'
               '</svg>')


def option_label(d: dict) -> str:
    if d["episodes"] is not None:
        if d["episodes_wiki"] is not None:
            if d.get("manual_correction"):
                return f'{d["short_name"]} — {d["episodes"]}부작 · 정정 총 {d["runtime_total_min"]}분'
            if d.get("runtime_min"):
                return f'{d["short_name"]} — {d["episodes"]}부작 · 위키 {d["runtime_min"]}분'
            return f'{d["short_name"]} — {d["episodes"]}부작 · 위키 표기(분량 미확인)'
        return f'{d["short_name"]} — {d["episodes"]}부작 · AI 원문'
    return f'{d["short_name"]} — 회차 정보 미확인'


def select_options(dramas: list[dict], selected: str, genre: str = "all") -> str:
    pool = [d for d in dramas if genre == "all" or genre in d["questions"]]
    wiki = [d for d in pool if d["episodes_wiki"] is not None]
    ai = [d for d in pool if d["episodes_wiki"] is None and d["episodes_ai"] is not None]
    unk = [d for d in pool if d["episodes"] is None]
    out = []
    if wiki:
        out.append(f'<optgroup label="위키 표기 {len(wiki)}편">')
        for d in wiki:
            sel = " selected" if d["slug"] == selected else ""
            out.append(f'<option value="{esc(d["slug"])}"{sel}>{esc(option_label(d))}</option>')
        out.append("</optgroup>")
    if ai:
        out.append(f'<optgroup label="AI 원문만 {len(ai)}편">')
        for d in ai:
            sel = " selected" if d["slug"] == selected else ""
            out.append(f'<option value="{esc(d["slug"])}"{sel}>{esc(option_label(d))}</option>')
        out.append("</optgroup>")
    if unk:
        out.append(f'<optgroup label="미확인 {len(unk)}편">')
        for d in unk:
            sel = " selected" if d["slug"] == selected else ""
            out.append(f'<option value="{esc(d["slug"])}"{sel}>{esc(option_label(d))}</option>')
        out.append("</optgroup>")
    return "".join(out)


def pick_quick(dramas: list[dict], genre: str = "all", n: int = 5) -> list[dict]:
    """빠른 선택 칩 — site/app.js 의 pickQuick 과 같은 정렬.

    인기순 상위만 뽑으면 전부 밤샘 불가라, 밤샘 가능작이 있으면 최소 2개를
    인기순으로 먼저 확보한 뒤 나머지를 인기순으로 채운다(표시 순서는 인기순).
    """
    pool = [d for d in dramas if (genre == "all" or genre in d["questions"]) and d["episodes"] is not None]
    pool.sort(key=lambda d: (-d["models_count"], -d["ai_mention_count"], d["episodes"],
                             -(d["mentions_4w_total"] or 0), d["name"]))
    rank = {d["slug"]: i for i, d in enumerate(pool)}
    picks: list[dict] = []
    for d in pool:
        if d.get("overnight_default") and len(picks) < 2:
            picks.append(d)
    for d in pool:
        if len(picks) >= n:
            break
        if d not in picks:
            picks.append(d)
    picks.sort(key=lambda d: rank[d["slug"]])
    return picks[:n]


def quick_chips_html(dramas: list[dict], selected: str, genre: str = "all") -> str:
    out = []
    for d in pick_quick(dramas, genre):
        label = f'{d["short_name"]} {d["episodes"]}부작' + (' ●' if d.get('overnight_default') else '')
        pressed = "true" if d["slug"] == selected else "false"
        out.append(f'<button type="button" class="chip quick-chip" data-slug="{esc(d["slug"])}" aria-pressed="{pressed}">{esc(label)}</button>')
    return "".join(out)


def genre_chips_html(questions: list[dict], active: str = "all", total: int = 0) -> str:
    out = [f'<button type="button" class="chip genre-chip" data-genre="all" aria-pressed="{"true" if active == "all" else "false"}">전체 <span class="n">{total}</span></button>']
    for qq in questions:
        pr = "true" if active == qq["slug"] else "false"
        out.append(f'<button type="button" class="chip genre-chip" data-genre="{esc(qq["slug"])}" aria-pressed="{pr}">{esc(qq["chip"])} <span class="n">{qq["dramas_total"]}</span></button>')
    return "".join(out)


def card_html(d: dict, default_res) -> str:
    slug_q = q(d["slug"])
    prim_q = PRIMARY_Q if PRIMARY_Q in d["questions"] else d["questions"][0]
    if d["episodes"] is not None:
        _nights = (default_res["total"] / 480) if default_res else None
        badge = f'<span class="badge ep">{d["episodes"]}부작</span>' + (
            f'<span class="badge nights" title="한 밤 = 8시간, 쉬는 시간 0분 기준">{_nights:.2f}밤</span>' if _nights else '')
        res_txt = (f'{fmt_clock(DEFAULT_START)} → {default_res["day_word"]} {default_res["time_text"]} · '
                   + ("밤샘 가능" if default_res["overnight"] else "밤샘 불가"))
        data_ep = str(d["episodes"])
        data_overnight = "1" if default_res["overnight"] else "0"
    else:
        badge = '<span class="badge unknown">회차 미확인</span>'
        res_txt = "회차 정보 없음 — 계산할 수 없어요"
        data_ep = ""
        data_overnight = ""
    src = source_badge_html(d, as_link=True)
    ai_meta = f'AI 6곳 중 {d["models_count"]}곳' if d["models_count"] else '이번 주 답변엔 없음 · 4주 창 추천'
    meta = f'{ai_meta} · 질문 {len(d["questions"])}/8개 · 4주 멘션 {d["mentions_4w_total"]}회'
    tags = ""
    if d["ott"]:
        tags = '<div class="card-tags">' + ''.join(
            f'<span class="tag">{esc(o["label"])}</span>' for o in d["ott"]) + '</div>'
    genre_tags = '<div class="card-genres">' + ''.join(
        f'<span class="g-chip small">{esc(chip)}</span>' for chip in d["question_chips"]) + '</div>'
    ott_keys = " ".join(o["key"] for o in d["ott"])
    qs_attr = " ".join(d["questions"])
    cls = "card is-overnight" if data_overnight == "1" else "card"
    return f'''<article class="{cls}" data-slug="{esc(d["slug"])}" data-episodes="{data_ep}" data-models="{d["models_count"]}" data-models4w="{d["models_count_4w"]}" data-ott="{esc(ott_keys)}" data-overnight="{data_overnight}" data-questions="{esc(qs_attr)}" data-badge="{esc(d["badge"])}" data-models-names="{esc(' '.join(sorted({x['model_name'] for x in d['named_by']})))}">
  <div class="card-top">
    <h3><a href="d/{slug_q}/">{esc(d["name"])}</a></h3>
    <div class="card-badge-col">
      {badge}
      {src}
      {gr_links_html(d["genrank_entity_url"], prim_q)}
    </div>
  </div>
  <p class="card-result" data-role="card-result">{esc(res_txt)}</p>
  {genre_tags}
  {tags}
  <p class="card-meta">{esc(meta)}</p>
  <div class="card-links">
    <a class="mini-link" href="d/{slug_q}/">상세 보기</a>
    <a class="mini-link" href="{esc(d["genrank_entity_url"])}" rel="noopener" target="_blank">GenRank 엔티티</a>
    <a class="mini-link" href="{esc(GENRANK_Q_BASE + prim_q)}" rel="noopener" target="_blank">원 질문</a>
    <button type="button" class="save-btn" data-save="{esc(d["slug"])}" aria-pressed="false">내 목록에 담기</button>
  </div>
</article>'''


def build_home(questions: list[dict], dramas: list[dict], stats: dict):
    by_slug = {d["slug"]: d for d in dramas}
    stats_by_q = {x["slug"]: x for x in stats["questions"]}
    default = by_slug.get(DEFAULT_SLUG) or next(d for d in dramas if d["episodes"] is not None)
    res = compute_result(default, DEFAULT_START, None, DEFAULT_BREAK, True)
    okp, overp, bufp = span_pcts(res)
    hour_deg = ((DEFAULT_START / 60) % 12) * 30
    minute_deg = (DEFAULT_START % 60) * 6

    ticks = "".join(
        f'<span class="tick{" on is-current" if i == 1 else ""}" data-ep="{i}"></span>'
        for i in range(1, default["episodes"] + 1)
    )

    # OTT 칩 (8개 질문 합산, 0편인 것은 제외)
    ott_chips = []
    for key in ["netflix", "tving", "tvn", "mbc", "jtbc", "kbs2", "wavve", "sbs", "disney", "coupang", "ena", "watcha"]:
        c = stats["ott_counts"].get(key)
        if not c:
            continue
        ott_chips.append(
            f'<button type="button" class="chip ott ott-chip" data-ott="{key}" aria-pressed="false">'
            f'{esc(c["label"])} <span class="n">{c["dramas"]}</span></button>'
        )
    ott_chips_html = "".join(ott_chips)

    # 비동기 로드 전 CLS 0 유지용 경량 폴백 스냅샷 (기본작 더 글로리 + 위키 확인 밤샘 가능 22편)
    fallback_dramas = [default] + [
        d for d in dramas
        if d["slug"] != default["slug"] and d.get("episodes_wiki") is not None and d.get("overnight_default")
    ]

    # 장르별 밤샘률 행
    genre_rows = []
    for qq in stats["questions"]:
        rate = qq["overnight_rate_wiki_pct"]
        rate_txt = "—" if rate is None else f'{rate:.1f}%'
        bar_w = 0 if rate is None else max(2, min(100, rate))
        genre_rows.append(f'''<li class="genre-row">
      <span class="g-chip">{esc(qq["chip"])}</span>
      <span class="g-name">{esc(qq["label"])} <em>질문 {qq["dramas_total"]}편 · 위키 회차 확인 {qq["calculable_wiki"]}편</em></span>
      <span class="g-bar" aria-hidden="true"><span style="width:{bar_w:.1f}%"></span></span>
      <span class="g-rate"><strong>밤샘 가능 {qq["overnight_possible_wiki"]}편</strong> · {rate_txt}</span>
      <a class="g-link" href="q/{esc(qq["slug"])}/">AI 답변 원문 →</a>
    </li>''')
    genre_rows_html = "\n".join(genre_rows)

    # AI별 밤샘 성적표 (이번 주 답변에서 이름을 댄 작품 기준)
    from collections import defaultdict as _dd
    _ms = _dd(lambda: [0, 0])
    for _d in dramas:
        if _d["overnight_default"] is None:
            continue
        for _m in {_x["model_name"] for _x in _d["named_by"]}:
            _ms[_m][0] += 1
            _ms[_m][1] += 1 if _d["overnight_default"] else 0
    model_rows = sorted(_ms.items(), key=lambda kv: -(kv[1][1] / kv[1][0] if kv[1][0] else 0))
    _max_rate = max((v[1] / v[0] for _, v in model_rows if v[0]), default=0) or 1
    _rows = []
    for _name, (_n, _ok) in model_rows:
        _w = (_ok / _n / _max_rate * 100) if _n else 0
        _rows.append(
            '<li class="genre-row model-row"><button type="button" class="g-name g-model-btn" data-model="' + esc(_name) + '" title="이 AI가 꼽은 작품만 보기">' + esc(_name) + '</button>'
            '<span class="g-bar" aria-hidden="true"><span style="width:' + format(_w, '.1f') + '%"></span></span>'
            '<span class="g-rate"><strong>밤샘 가능 ' + str(_ok) + '편</strong> · '
            + str(_ok) + '/' + str(_n) + '편 (' + format(_ok / _n * 100, '.1f') + '%)</span></li>')
    model_rows_html = "\n".join(_rows)
    _best = model_rows[0]
    _worst = model_rows[-1]
    model_best_txt = _best[0] + ' ' + format(_best[1][1] / _best[1][0] * 100, '.1f') + '%'
    model_worst_txt = _worst[0] + ' ' + format(_worst[1][1] / _worst[1][0] * 100, '.1f') + '%'
    model_ratio_txt = format((_best[1][1] / _best[1][0]) / (_worst[1][1] / _worst[1][0]), '.1f')

    # AI vs 위키 교차검증
    aw = stats["ai_vs_wiki"]
    mismatch_cards = []
    for m in aw["mismatches"]:
        ev_html = ""
        if m["ai_evidence"]:
            ev = m["ai_evidence"][0]
            ev_html = (f'<blockquote class="quote">{esc(ev["quote"].replace("**", ""))}'
                       f'<cite>{esc(ev["model_name"])} 답변 원문 · ‘{ev["episodes"]}부작’</cite></blockquote>')
        mismatch_cards.append(f'''<article class="mismatch">
      <h3><a href="d/{q(m["slug"])}/">{esc(m["name"])}</a></h3>
      <div class="mm-cols">
        <div class="mm-side mm-ai">
          <span class="mm-label">AI 원문</span>
          <p class="mm-num"><strong>{m["ai_episodes"]}부작</strong></p>
          {ev_html}
        </div>
        <div class="mm-side mm-wiki">
          <span class="mm-label">위키백과 표기</span>
          <p class="mm-num"><strong>{m["wiki_episodes"]}부작</strong></p>
          <p class="mm-raw">방송 횟수 원문: ‘{esc(m["wiki_episodes_raw"] or "")}’</p>
          <a class="mm-link" href="{esc(m["wiki_url"])}" rel="noopener" target="_blank">한국어 위키백과 「{esc(m["wiki_title"])}」 →</a>
        </div>
      </div>
    </article>''')
    mismatch_html = "\n".join(mismatch_cards)
    match_chips = "".join(f'<span class="pill pin">{esc(x["name"])} {x["episodes"]}부작</span>' for x in aw["matches"])
    season_items = "".join(
        f'<li><strong>{esc(x["name"])}</strong> — AI {x["ai_episodes"]}부작(시즌 1 기준) vs 위키백과 전체 {x["wiki_episodes"]}부작. {esc(x["wiki_note"] or "")}</li>'
        for x in aw["season_notes"])
    season_html = f'<ul class="season-notes">{season_items}</ul>' if season_items else ""

    # noscript
    w = stats["wiki"]
    known_wiki_list = [d for d in dramas if d["episodes_wiki"] is not None]
    poss_list = [d for d in known_wiki_list if d["overnight_default"]]
    unk_list = [d for d in dramas if d["episodes"] is None]
    noscript = f'''<noscript>
<section class="noscript" aria-label="자바스크립트 없이 보는 요약">
  <h2>자바스크립트 없이 보는 요약</h2>
  <p>시계 시뮬레이션·필터·공유 카드·캘린더(.ics)·내 목록은 자바스크립트로 동작합니다. 아래 수치와 정적 목록은 스크립트 없이도 그대로 볼 수 있습니다.</p>
  <ul>
    <li><strong>GenRank 한국어 인덱스 질문 8개의 AI 6곳 추천 드라마 {stats["dramas_total"]}편</strong> — 측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계). {ATTRIBUTION}</li>
    <li>한국어 위키백과 표기: 문서 매칭 {w["verified"] + w["partial"]}편(회차+분량 {w["verified"]}편 · 부분 {w["partial"]}편) · 미매칭 {w["unmatched"]}편.</li>
    <li>회차 수: 위키백과 {stats["episodes_known_wiki"]}편 · AI 원문만 {stats["episodes_known_ai_only"]}편 · 미확인 {stats["episodes_unknown"]}편.</li>
    <li><strong>기본 기준(23:00 시작 · 확인된 분량 또는 1화 60분 · 쉬는 시간 0분 · 기상 07:00): 밤샘 가능 {stats["overnight_possible_default"]}편 / 밤샘 불가 {stats["overnight_impossible_default"]}편</strong> (위키 회차 확인 {stats["wiki_overnight_calculable"]}편 중 {stats["wiki_overnight_possible"]}편, {stats["wiki_overnight_rate_pct"]}%)</li>
    <li>장르별 밤샘률: {esc(" · ".join(f'{x["chip"]} {x["overnight_possible_wiki"]}/{x["calculable_wiki"]} ({x["overnight_rate_wiki_pct"]}%)' for x in stats["questions"]))}</li>
    <li>AI vs 위키백과 회차 비교: 비교 가능 {aw["comparable"]}편 중 일치 {aw["match"]} · 불일치 {aw["mismatch"]}편({esc(", ".join(f'{m["name"]} AI {m["ai_episodes"]} vs 위키 {m["wiki_episodes"]}' for m in aw["mismatches"]))}).</li>
    <li>밤샘 가능(위키 표기 기준) {len(poss_list)}편: {esc(", ".join(d["short_name"] + " " + str(d["episodes"]) + "부작" for d in poss_list))}</li>
    <li>미확인 {len(unk_list)}편: {esc(", ".join(d["short_name"] for d in unk_list))}</li>
  </ul>
  <p>전체 {stats["dramas_total"]}편 목록은 JavaScript로 <code>data/dramas.json</code>에서 불러오며, 스크립트 없이도 질문별 답변 원문(<a href="q/{PRIMARY_Q}/">정주행 질문</a> 외 7개)과 드라마별 개별 정적 페이지(<code>d/{{slug}}/</code>)를 바로 볼 수 있습니다.</p>
</section>
</noscript>'''

    # JSON-LD (홈 ItemList는 경량화를 위해 대표 25편 포함 + 전체 262편은 sitemap.xml 및 /d/<slug>/ 개별 페이지에 완비)
    ld_sample = []
    _seen_ld = set()
    for _cand in ([default] + [d for d in dramas if d.get("overnight_default")] + dramas):
        if _cand["slug"] not in _seen_ld:
            _seen_ld.add(_cand["slug"])
            ld_sample.append(_cand)
        if len(ld_sample) >= 25:
            break
    item_list = {
        "@context": "https://schema.org", "@type": "ItemList",
        "name": f"GenRank 한국어 인덱스 8개 질문에서 AI가 추천한 한국 드라마 {stats['dramas_total']}편",
        "numberOfItems": len(dramas),
        "itemListOrder": "https://schema.org/ItemListOrderDescending",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": d["name"], "url": detail_url(d["slug"])}
            for i, d in enumerate(ld_sample)
        ],
    }
    ld = [
        {"@context": "https://schema.org", "@type": "WebSite", "name": "한 밤 (HANBAM) — 밤새 정주행 시계",
         "url": SITE + "/", "inLanguage": "ko-KR",
         "description": f"GenRank 한국어 인덱스 질문 8개에서 AI 6곳이 추천한 한국 드라마 {stats['dramas_total']}편을 한국어 위키백과 표기 회차·분량으로 감사하고, 밤샘 불가 89.5% 작품의 안전 하차·N박 분할 완주 플랜을 제공합니다."},
        {"@context": "https://schema.org", "@type": "WebApplication", "name": "한 밤 — 밤새 정주행 시계",
         "url": SITE + "/", "applicationCategory": "EntertainmentApplication", "operatingSystem": "Web",
         "inLanguage": "ko-KR", "browserRequirements": "시계 시뮬레이션과 다회차 안전 하차 플랜에 JavaScript가 필요합니다.",
         "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"},
         "isBasedOn": GENRANK_Q_BASE + PRIMARY_Q, "citation": GENRANK_Q_BASE + PRIMARY_Q},
        {"@context": "https://schema.org", "@type": "Dataset",
         "name": f"GenRank 한국어 인덱스 한국 드라마 {stats['dramas_total']}편 밤샘 정주행 감사 데이터셋",
         "description": (
             f"GenRank 한국어 인덱스 질문 8개에서 AI 6곳이 추천한 한국 드라마 {stats['dramas_total']}편 중 "
             f"한국어 위키백과 회차 확인 {stats['wiki_overnight_calculable']}편, 밤샘 가능 {stats['wiki_overnight_possible']}편"
             f"({stats['wiki_overnight_rate_pct']}%), 회차별 분량 수동 정정 {stats['manual_corrections']['count']}편 실측 데이터셋. {ATTRIBUTION}"
         ),
         "url": SITE + "/",
         "creator": {"@type": "Organization", "name": "GenRank.com", "url": "https://www.genrank.com"},
         "temporalCoverage": f"{WINDOW_FROM}/{WINDOW_TO}",
         "dateModified": WEEK,
         "isBasedOn": GENRANK_Q_BASE + PRIMARY_Q,
         "license": "https://opensource.org/licenses/MIT",
         "variableMeasured": ["episodeCount", "runtimeMinutes", "overnightPossible", "nightsRequired"],
         "distribution": {
             "@type": "DataDownload",
             "encodingFormat": "application/json",
             "contentUrl": f"{SITE}/data/dramas.json",
         },
         "keywords": ["한국 드라마", "밤샘 정주행", "안전 하차", "N박 분할", "GenRank", "한 밤", "HANBAM", "위키백과"]},
        item_list,
    ]

    def _serialize_drama(d: dict, compact: bool = False) -> dict:
        row = {
            "slug": d["slug"], "name": d["name"], "short_name": d["short_name"],
            "episodes": d["episodes"], "episodes_wiki": d["episodes_wiki"], "episodes_ai": d["episodes_ai"],
            "episodes_source": d["episodes_source"], "episodes_note": d.get("episodes_note"),
            "runtime_min": d.get("runtime_min"),
            "runtime_total_min": d.get("runtime_total_min"),
            "runtime_episode_mins": d.get("runtime_episode_mins"),
            "runtime_source": d.get("runtime_source"),
            "manual_correction": bool(d.get("manual_correction")),
            "badge": d["badge"], "badge_label": d["badge_label"],
            "wiki_url": d.get("wiki_url"), "wiki_title": d.get("wiki_title"),
            "models_count": d["models_count"], "ai_mention_count": d["ai_mention_count"],
            "models_count_4w": d["models_count_4w"], "mentions_4w_total": d["mentions_4w_total"],
            "questions": d["questions"], "question_chips": d["question_chips"],
            "ott": [o["key"] for o in d["ott"]], "detail_path": d["detail_path"],
            "genrank_entity_url": d["genrank_entity_url"],
            "question_slug": PRIMARY_Q if PRIMARY_Q in d["questions"] else d["questions"][0],
            "question_url": GENRANK_Q_BASE + (PRIMARY_Q if PRIMARY_Q in d["questions"] else d["questions"][0]),
            "overnight_default": d.get("overnight_default"),
            "named_models": sorted({x["model_name"] for x in d["named_by"]}),
        }
        if not compact:
            row["aliases"] = sorted(set(list((d.get("aliases") or {}).keys()) + list((d.get("aliases") or {}).values())))
            row["runtime_raw"] = d.get("runtime_raw")
            row["runtime_source_label"] = d.get("runtime_source_label")
            row["runtime_source_url"] = d.get("runtime_source_url")
        return row

    data_js = {
        "constants": {
            "site": SITE, "question_url": GENRANK_Q_BASE + PRIMARY_Q, "attribution": ATTRIBUTION,
            "week_start": WEEK, "window_from": WINDOW_FROM, "window_to": WINDOW_TO,
            "wake_abs": WAKE_ABS, "default_start": DEFAULT_START, "default_ep": DEFAULT_EP, "default_break": DEFAULT_BREAK,
            "primary_question": PRIMARY_Q,
        },
        "default_slug": default["slug"],
        "total_catalog_count": len(dramas),
        "questions": [{"slug": x["slug"], "chip": x["chip"], "label": x["label"], "text": x["text"],
                       "url": GENRANK_Q_BASE + x["slug"], "page": x["page"], "dramas_total": x["dramas_total"]}
                      for x in stats["questions"]],
        "ott": [{"key": k, "label": stats["ott_counts"][k]["label"], "dramas": stats["ott_counts"][k]["dramas"]}
                for k in stats["ott_counts"]],
        "dramas": [_serialize_drama(d, compact=False) for d in dramas],
    }
    (DOCS / "data").mkdir(parents=True, exist_ok=True)
    (DOCS / "data" / "dramas.json").write_text(
        json.dumps(data_js, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    fallback_js = {
        "constants": data_js["constants"],
        "default_slug": default["slug"],
        "fallback": True,
        "total_catalog_count": len(dramas),
        "questions": data_js["questions"],
        "ott": data_js["ott"],
        "dramas": [_serialize_drama(d, compact=True) for d in fallback_dramas],
    }
    fallback_json = json.dumps(fallback_js, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    poss = poss_label(stats)
    over = stats["overnight_impossible_default"]
    wiki_poss = stats["wiki_overnight_possible"]
    assumed_poss = stats.get("wiki_overnight_possible_runtime_assumed", 0)
    known_poss = stats.get("wiki_overnight_possible_runtime_known", 0)
    if wiki_poss and assumed_poss == wiki_poss:
        assumed_txt = f"그 {wiki_poss}편도 분량이 확인되지 않아 1화 60분으로 가정한 값입니다."
    elif assumed_poss:
        assumed_txt = (f"그중 {assumed_poss}편은 분량이 확인되지 않아 1화 60분으로 가정한 값이고, "
                       f"{known_poss}편은 확인된 분량으로 계산했습니다.")
    else:
        assumed_txt = f"그 {wiki_poss}편은 전부 회차별 분량 합계로 확인했습니다."
    _qmap = {q["slug"]: q for q in stats["questions"]}
    thr = _qmap["tv-kdramas-best-general-3"]
    rom = _qmap["tv-kdramas-best-general-2"]
    aw = stats["ai_vs_wiki"]
    qs_json = json.dumps([{"slug": x["slug"], "chip": x["chip"], "label": x["label"]} for x in stats["questions"]], ensure_ascii=False)
    default_src_badge = source_badge_html(default, as_link=True, extra_cls="result-badge").replace('class="', 'id="result-source" class="', 1)

    # AI 4곳 이상 합의 추천작 역설 집계 (실측) + 위키 회차 확인 210편 N박 완주 분포(한 밤 8시간 기준)
    _consensus_wiki = [d for d in dramas if d["models_count"] >= 4 and d["episodes_wiki"] is not None]
    _consensus_ok = [d for d in _consensus_wiki if d.get("overnight_default")]
    _wiki_calc_dramas = [d for d in dramas if d["episodes_wiki"] is not None]
    _n_dist = {1: 0, 2: 0, 3: 0, 4: 0}
    for _d in _wiki_calc_dramas:
        _nb = math.ceil(_d["total_min_default"] / 480)
        _n_dist[min(4, max(1, _nb))] += 1
    _dist_caption = (
        f'전체 {len(_wiki_calc_dramas)}편(위키 회차 확인) N박 분포(한 밤 8시간 기준): '
        f'1박 {_n_dist[1]}편 · 2박 {_n_dist[2]}편 · 3박 {_n_dist[3]}편 · 4박+ {_n_dist[4]}편'
    )

    body = f'''<a class="sr-only" href="#list">오늘 밤 볼 목록으로 건너뛰기</a>
{masthead_html("./", stats, topnav=True)}
<main class="wrap">
  <div class="status-banner is-warn" id="corrupted-url-banner" data-testid="corrupted-url-banner" role="alert" hidden>
    <p class="status-text" id="corrupted-url-msg">공유 주소가 깨졌거나 목록에 없는 작품이에요. 기본 시계로 되돌릴 수 있어요.</p>
    <button type="button" class="banner-btn" id="reset-corrupted-btn" data-testid="reset-corrupted-btn">기본 화면으로 복구</button>
  </div>
  <div class="status-banner is-error" id="error-banner" data-testid="error-banner" role="alert" hidden>
    <p class="status-text" id="error-banner-msg">전체 {stats["dramas_total"]}편 목록을 못 불러왔어요. 내장된 밤샘 가능 {wiki_poss}편으로 먼저 시계를 띄웠어요.</p>
    <button type="button" class="banner-btn" id="retry-fetch-btn" data-testid="retry-fetch-btn">다시 시도</button>
  </div>

  <section class="hero" id="clock" aria-labelledby="hero-title">
    <div class="skywindow" id="sky" data-phase="night">
      <div class="sky" aria-hidden="true"></div>
      <div class="stars" aria-hidden="true"></div>
      <div class="moon" id="moon" aria-hidden="true"></div>
      <div class="sun" id="sun" aria-hidden="true"></div>
      {HORIZON_SVG}
      <div class="sky-readout" aria-hidden="true"><span class="phase" id="sky-phase">밤</span><span class="time" id="sky-time">23:00</span></div>
    </div>
    <div class="hero-body">
      <div class="hero-row">
        {dial_svg(hour_deg, minute_deg)}
        <div class="hero-col">
          <h1 class="hero-lede" id="hero-title">AI ‘밤새 정주행’ 추천 감사 — 밤 안에 끝날까, 몇 화서 하차할까?</h1>
          <p class="hero-fact">AI가 추천한 {stats["dramas_total"]}편 중 위키 회차 확인 {stats["wiki_overnight_calculable"]}편에서 밤새 끝나는 건 <strong>{wiki_poss}편({stats["wiki_overnight_rate_pct"]}%)</strong>뿐입니다. {assumed_txt}</p>
          <p class="hero-audit">AI 추천 감사 — 합의 추천(4곳+) {len(_consensus_ok)}/{len(_consensus_wiki)}편 · 로코 {rom["overnight_possible_wiki"]}/{rom["calculable_wiki"]}편 vs 스릴러 {thr["overnight_rate_wiki_pct"]:.1f}% · AI별 {model_worst_txt}~{model_best_txt}.</p>
          <p class="hero-meta">AI ‘밤새 정주행’ 추천 감사 · 다회차 안전 하차·N박 분할 플래너 · 측정 주 {WEEK} · 출처: GenRank.com</p>
          <p class="ep-line"><strong id="ep-now">1화</strong> / <span id="ep-total">{default["episodes"]}화</span> · <span id="ep-status">정주행 전</span></p>
          <div class="ep-strip" id="ep-strip" aria-hidden="true" style="grid-template-columns: repeat({default["episodes"]}, minmax(0, 1fr))">{ticks}</div>
        </div>
      </div>

      <div class="picker">
        <label class="picker-label" for="drama-select">드라마 고르기 <span>위키 표기 {stats["badge_histogram"]["wiki"] + stats["badge_histogram"]["wiki_partial"]}편 · AI 원문만 {stats["badge_histogram"]["ai_only"]}편 · 미확인 {stats["badge_histogram"]["unverified"]}편</span></label>
        <div class="picker-search">
          <input type="search" class="drama-search" id="drama-search" placeholder="제목으로 찾기" aria-label="드라마 제목 검색" autocomplete="off">
          <ul class="search-results" id="drama-search-results" hidden></ul>
        </div>
        <select class="drama-select" id="drama-select" aria-label="드라마 고르기">{select_options(fallback_dramas, default["slug"])}</select>
        <div class="quick">
          <span class="quick-label">빠른 선택 · ● = 23:00 시작·기상 07:00 밤샘 가능</span>
          <div class="chips" id="quick-picks">{quick_chips_html(dramas, default["slug"], "all")}</div>
        </div>
      </div>

      <button type="button" id="run-btn" class="run-btn" aria-label="밤새 정주행 시계 돌리기">
        <span class="run-label" id="run-label">밤새 ▶</span><span class="run-sub" id="run-sub">시계 돌리기</span>
      </button>

      <div class="result" id="result" data-known="true" data-verdict="{res["kind"]}">
        <p class="result-kicker" id="result-kicker">{esc(res["kicker"])}</p>
        <p class="result-main" id="result-main">{esc(res["main"])}</p>
        <p class="result-sub" id="result-sub">{esc(res["sub"])}</p>
        <div class="verdict-row">
          <p class="verdict {res["kind"]}" id="verdict">{esc(res["verdict"])}</p>
          {default_src_badge}
          {gr_links_html(default["genrank_entity_url"], PRIMARY_Q, entity_id="result-entity-link", q_id="result-question-link", wrap_id="result-genrank")}
        </div>
        <p class="result-note" id="result-note" hidden></p>
        <p class="now-line" id="now-line" aria-live="off"></p>
        <div class="spanbar-wrap" id="spanbar-wrap" aria-hidden="true">
          <div class="span-labels">
            <span class="l-start" id="span-start">{fmt_clock(DEFAULT_START)}</span>
            <span class="l-wake" id="span-wake" style="left:{okp:.2f}%">기상 07:00</span>
            <span class="l-end" id="span-end">{fmt_clock(res["end_abs"])}</span>
          </div>
          <div class="spanbar">
            <span class="ok" id="span-ok" style="width:{okp:.2f}%"></span>
            <span class="over" id="span-over" style="width:{overp:.2f}%"></span>
            <span class="buffer" id="span-buffer" style="width:{bufp:.2f}%"></span>
          </div>
        </div>
      </div>

      <section class="multinight-plan" id="multinight-plan" data-testid="multinight-plan" aria-label="오늘 밤 안전 하차 및 N박 분할 완주 플랜">
        <div class="mn-head">
          <span class="mn-eyebrow">오늘 밤 안전 하차표 · 89.5% 분할 완주</span>
          <span class="mn-badge" id="mn-nights-badge">4박 분할</span>
        </div>
        <p class="mn-safe" id="mn-safe-line">오늘 밤 <strong>4화 끝(03:00)</strong>에서 하차해야 07:00 기상 사수 (남은 수면 4시간)</p>
        <p class="mn-peak" id="mn-peak-line" data-testid="mn-peak-line" hidden></p>
        <p class="mn-continue" id="mn-continue-line" hidden></p>
        <ol class="mn-days" id="mn-days" aria-label="N박 분할 완주 일정표">
          <li class="mn-day is-today"><span class="mn-d-lbl">1일차</span><span class="mn-d-eps">1~4화</span><span class="mn-d-time">23:00→03:00</span></li>
          <li class="mn-day"><span class="mn-d-lbl">2일차</span><span class="mn-d-eps">5~8화</span><span class="mn-d-time">23:00→03:00</span></li>
          <li class="mn-day"><span class="mn-d-lbl">3일차</span><span class="mn-d-eps">9~12화</span><span class="mn-d-time">23:00→03:00</span></li>
          <li class="mn-day is-final"><span class="mn-d-lbl">4일차</span><span class="mn-d-eps">13~16화</span><span class="mn-d-time">23:00→03:00 · 완주</span></li>
        </ol>
        <p class="mn-dist" id="mn-dist-caption" data-testid="mn-dist-caption">{_dist_caption}</p>
        <div class="mn-actions">
          <button type="button" class="ghost-btn mn-btn is-accent" id="mark-day1-done" data-testid="mark-day1-done">1일차 4화 완료 표시</button>
          <button type="button" class="ghost-btn mn-btn" id="btn-safe-ics" data-testid="btn-safe-ics">안전 하차 알람 .ics</button>
          <button type="button" class="ghost-btn mn-btn mn-timer-btn" id="live-timer-btn" data-testid="live-timer-btn" aria-pressed="false">지금 1화 시작 · 하차 타이머</button>
        </div>
        <p class="live-timer-status" id="live-timer-status" data-testid="live-timer-status" role="status" aria-live="polite" hidden></p>
        <div class="mn-source" id="mn-source-links">
          <span class="mn-source-lbl">선택 작품 근거</span>
          <a class="gr-link" id="mn-entity-link" href="{esc(default["genrank_entity_url"])}" rel="noopener" target="_blank">GenRank 원문 ↗</a>
          <a class="gr-link" id="mn-question-link" href="{esc(GENRANK_Q_BASE + PRIMARY_Q)}" rel="noopener" target="_blank">원 질문 ↗</a>
        </div>
      </section>

      <div class="result-actions" role="group" aria-label="결과를 보고 바로 할 일">
        <p class="result-actions-label">결과를 보고 바로</p>
        <button type="button" class="ghost-btn is-primary" id="btn-card">밤의 영수증 PNG 저장</button>
        <button type="button" class="ghost-btn" id="btn-ics">캘린더에 추가 (.ics)</button>
        <button type="button" class="ghost-btn save-btn" id="btn-save-current" data-save="{esc(default["slug"])}" aria-pressed="false">내 목록에 넣기</button>
        <button type="button" class="ghost-btn" id="btn-possible">밤샘 가능작만 보기</button>
        <div class="contract" aria-label="수면 계약 프리셋">
          <span class="contract-label">수면 계약</span>
          <button type="button" class="chip contract-chip" data-wake="420" data-sleep="300" data-prep="60">내일 출근 09:00</button>
          <button type="button" class="chip contract-chip" data-wake="360" data-sleep="240" data-prep="30">시험 08:00</button>
          <button type="button" class="chip contract-chip" data-wake="300" data-sleep="180" data-prep="90">비행 07:00</button>
          <p class="contract-msg" id="contract-msg" aria-live="polite"></p>
        </div>
      </div>
      <div class="together-banner" id="together-banner" hidden></div>
      <p class="action-msg" id="action-msg" aria-live="polite"></p>
      <p class="snapshot-note" id="snapshot-note">{SNAPSHOT_NOTE}</p>
      <div class="err-box" id="card-error" hidden></div>
      <p class="sr-only" id="live-status" aria-live="polite"></p>
      <canvas id="share-canvas" width="1080" height="1920" hidden aria-hidden="true"></canvas>
    </div>
  </section>

  <section class="fact" aria-label="핵심 사실">
    <p class="fact-line">GenRank 8개 질문에서 AI 6곳이 추천한 한국 드라마 <strong>{stats["dramas_total"]}편</strong> — 한국어 위키백과에서 회차 수를 확인한 <strong>{stats["wiki_overnight_calculable"]}편</strong> 중 23:00 시작·기상 07:00에 밤새 끝나는 건 <strong>{stats["wiki_overnight_possible"]}편({stats["wiki_overnight_rate_pct"]}%)</strong>뿐입니다. {assumed_txt}</p>
    <p class="fact-src">기준: 23:00 시작 · 기상 07:00(8시간) · 쉬는 시간 0분 · 1화 길이는 위키백과 표기·수동 정정 분량(분량 미확인 {stats["wiki"]["episodes_only_effective"]}편은 60분 가정) · 측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · GenRank 한국어 인덱스 질문 8개 · 한국어 위키백과 표기 · <strong>{ATTRIBUTION}</strong> · <a href="{GENRANK_Q_BASE + PRIMARY_Q}" rel="noopener" target="_blank">원 질문 페이지</a></p>
  </section>

  <section class="panel" id="tonight" aria-labelledby="tonight-title">
    <p class="sec-eyebrow">오늘 밤의 한 편</p>
    <h2 class="sec-title" id="tonight-title">고민은 여기까지, 오늘 밤은 이거예요</h2>
    <p class="sec-sub">지금 설정(시작·기상·쉬는 시간)으로 밤 안에 끝나는 작품 중, 날짜와 장르로 하루 한 편을 골라 드립니다. 내 목록에 넣어 둔 작품은 빼고 고릅니다.</p>
    <div class="chip-row" id="tonight-genres" role="group" aria-label="장르 고르기"></div>
    <div id="tonight-card"></div>
  </section>

  <section class="panel" id="combo" aria-labelledby="combo-title">
    <p class="sec-eyebrow">밤 채우기 플랜</p>
    <h2 class="sec-title" id="combo-title">한 편 끝내고, 다음 편 몇 화까지</h2>
    <p class="sec-sub" id="combo-sub">밤샘 가능작 한 편을 끝내고 남은 시간에 다음 작품을 몇 화까지 볼 수 있는지, 기상 시각에 가장 가깝게 채우는 플랜입니다. 시작·기상·쉬는 시간을 바꾸면 다시 계산됩니다.</p>
    <ol class="genre-table" id="combo-list"></ol>
    <p class="tab-note">두 편을 다 끝내는 조합은 기본 기준(23:00~07:00)에 하나도 없습니다. 가장 짧은 두 편을 합쳐도 502분이라 밤(480분)을 넘기 때문입니다. 그래서 한 편 완주 + 다음 편 컷오프로 밤을 채웁니다. 작품 이름을 누르면 시계에서 그 작품을 봅니다.</p>
  </section>

  <section class="panel" id="criteria" aria-labelledby="criteria-title">
    <p class="sec-eyebrow">내 기준</p>
    <h2 class="sec-title" id="criteria-title">취침·기상 기준을 바꿔 보세요</h2>
    <p class="hint">시작 시각·기상 시각·쉬는 시간을 바꾸거나, 1화 길이를 확인된 분량에서 직접 고른 값으로 바꾸면 끝나는 시각과 목록의 ‘밤샘 가능’이 바로 다시 계산됩니다. 고른 기준은 이 브라우저에 저장돼 다음에 열 때도 그대로 적용됩니다(내 밤 프로필).</p>
    <div class="crit-grid">
      <div>
        <label class="field-label" for="start-range"><span>시작 시각</span> <output id="start-out" for="start-range">23:00</output></label>
        <input type="range" id="start-range" min="1200" max="1560" step="30" value="1380">
        <div class="range-ends" aria-hidden="true"><span>20:00</span><span>00:00</span><span>02:00</span></div>
      </div>
      <fieldset>
        <legend>1화 길이</legend>
        <button type="button" class="runtime-toggle" id="runtime-toggle" aria-pressed="true">확인된 분량 사용 <span id="runtime-toggle-val">—</span></button>
        <div class="seg" id="ep-min-seg">
          <label><input type="radio" name="ep-min" value="45"><span>45분</span></label>
          <label><input type="radio" name="ep-min" value="50"><span>50분</span></label>
          <label><input type="radio" name="ep-min" value="60" checked><span>60분</span></label>
          <label><input type="radio" name="ep-min" value="70"><span>70분</span></label>
        </div>
      </fieldset>
      <fieldset>
        <legend>기상 시각</legend>
        <div class="seg">
          <label><input type="radio" name="wake-min" value="360"><span>06:00</span></label>
          <label><input type="radio" name="wake-min" value="420" checked><span>07:00</span></label>
          <label><input type="radio" name="wake-min" value="480"><span>08:00</span></label>
        </div>
      </fieldset>
      <fieldset>
        <legend>쉬는 시간</legend>
        <div class="seg">
          <label><input type="radio" name="break-min" value="0" checked><span>0분</span></label>
          <label><input type="radio" name="break-min" value="5"><span>5분</span></label>
          <label><input type="radio" name="break-min" value="10"><span>10분</span></label>
        </div>
      </fieldset>
    </div>
    <p class="calc-note" id="calc-note">16화 × 60분 = 16시간</p>
  </section>

  <section class="panel" id="genres" aria-labelledby="genres-title">
    <p class="sec-eyebrow">장르별 밤샘률</p>
    <h2 class="sec-title" id="genres-title">8개 질문 — 어떤 장르가 밤 하나에 끝날까</h2>
    <p class="sec-sub">23:00 시작 · 기상 07:00 · 쉬는 시간 0분 · 1화 길이는 위키백과 표기·수동 정정 분량(없으면 60분) · 분모는 한국어 위키백과에서 회차 수를 확인한 드라마 수입니다. 위키에서 회차를 못 찾은 드라마는 분모에서 빠집니다.</p>
    <ol class="genre-table" id="genre-table">
{genre_rows_html}
    </ol>
  </section>

  <section class="panel" id="ai-scoreboard" aria-labelledby="ai-scoreboard-title">
    <p class="sec-eyebrow">AI별 밤샘 성적표</p>
    <h2 class="sec-title" id="ai-scoreboard-title">어느 AI의 추천이 밤새 끝날까</h2>
    <p class="sec-sub">측정 주 {WEEK} 답변에서 각 AI가 이름을 댄 드라마 중, 23:00 시작·기상 07:00에 밤새 끝나는 비율입니다. 분모는 회차 수를 확인해 계산할 수 있는 작품만 셉니다. 같은 작품을 여러 AI가 꼽으면 각각 셉니다.</p>
    <ol class="genre-table" id="model-table">
{model_rows_html}
    </ol>
    <p class="tab-note">가장 높은 {model_best_txt}와 가장 낮은 {model_worst_txt}는 약 {model_ratio_txt}배 차이입니다. 추천 목록의 길이가 아니라, 밤 안에 끝나는 작품을 얼마나 골라 주는지의 차이입니다. 분모 합 {sum(v[0] for _, v in model_rows)}편·분자 합 {sum(v[1] for _, v in model_rows)}편은 같은 작품을 여러 AI가 꼽으면 각각 세서 핵심 수치 210편 중 22편보다 큽니다. 목록이 4주 집계인 것과 달리 성적표는 측정 주({WEEK}) 답변만 셉니다. 표본이 28~64편으로 달라 한두 편 차이로 순위가 흔들릴 수 있습니다. AI 이름을 누르면 그 AI가 꼽은 작품만 보이는데, 회차 미확인 작품도 포함돼 분모보다 많을 수 있습니다.</p>
  </section>

  <section class="panel" id="crosscheck" aria-labelledby="crosscheck-title">
    <p class="sec-eyebrow">AI 원문 vs 위키백과</p>
    <h2 class="sec-title" id="crosscheck-title">AI가 말한 회차 수, 위키백과와 맞았을까</h2>
    <p class="sec-sub">AI 6곳의 답변 원문에 ‘N부작’으로 적힌 회차 수와 한국어 위키백과 방송 횟수를 비교했습니다. 단일 시즌·단일 값으로 양쪽이 모두 명확한 <strong>{aw["comparable"]}편</strong> 중 <strong>{aw["match"]}편 일치</strong> · <strong>{aw["mismatch"]}편 불일치</strong>였고, 다시즌·파트 표기 1편(킹덤)은 시즌 기준 차이로 따로 적었습니다.</p>
    <div class="mismatch-list">
{mismatch_html}
    </div>
    {season_html}
    <details class="match-details"><summary>일치한 {aw["match"]}편 보기</summary><div class="pill-row">{match_chips}</div></details>
  </section>

  <section class="panel" id="list" aria-labelledby="list-title">
    <div class="list-head">
      <p class="sec-eyebrow">오늘 밤 볼 목록</p>
      <h2 class="sec-title" id="list-title">GenRank 8개 질문 · AI가 추천한 한국 드라마 {stats["dramas_total"]}편</h2>
      <p class="sec-sub">측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · GenRank 한국어 인덱스 질문 8개에서 중복을 합친 고유 드라마 · AI 6곳 · 위키백과 표기 회차 {stats["episodes_known_wiki"]}편 · <strong>{ATTRIBUTION}</strong></p>
      <div class="genre-chips" id="genre-chips" role="group" aria-label="질문·장르 필터">{genre_chips_html(stats["questions"], "all", stats["dramas_total"])}</div>
      <div class="tabs" role="group" aria-label="목록 필터">
        <button type="button" class="tab" data-tab="all" aria-pressed="true">전체 <span class="n">{stats["dramas_total"]}</span></button>
        <button type="button" class="tab" data-tab="possible" aria-pressed="false">밤샘 가능 <span class="n" id="tab-possible-count">{poss}</span></button>
        <button type="button" class="tab" data-tab="over" aria-pressed="false">밤샘 불가 <span class="n" id="tab-over-count">{over}</span></button>
        <button type="button" class="tab" data-tab="unknown" aria-pressed="false">미확인 <span class="n" id="tab-unknown-count">{stats["episodes_unknown"]}</span></button>
      </div>
      <p class="tab-note">기본 기준 밤샘 가능 {poss}편 = 위키백과에서 회차를 확인한 {wiki_poss}편 + AI 원문만으로 계산한 {stats.get("overnight_possible_ai_only", 0)}편. 핵심 수치 22/210은 위키 확인 기준입니다. 목록은 밤샘 가능 먼저, 그 안에서 총시간 짧은 순으로 정렬됩니다.</p>
      <div class="filters">
        <p class="f-label">AI 답변에 언급된 플랫폼·채널 <span class="f-help">실제 시청 가능 여부가 아니라, AI 답변 원문 같은 문장에 이름이 나온 경우만 표시해요 · 언급 없음 {stats["dramas_without_ott"]}편</span></p>
        <div class="ott-chips" id="ott-chips">{ott_chips_html}<button type="button" class="chip chip-small" id="ott-clear" hidden>플랫폼·채널 필터 지우기</button></div>
        <div class="search-row">
          <label class="sr-only" for="search">드라마 제목 검색</label>
          <input class="search-input" type="search" id="search" placeholder="드라마 제목 검색" autocomplete="off">
        </div>
      </div>
    </div>
    <p class="list-status" id="list-status" aria-live="polite">전체 {stats["dramas_total"]}편 카탈로그를 불러오는 중…</p>
    <div class="slow-notice" id="slow-notice" data-testid="slow-notice" role="status" aria-live="polite" hidden>응답이 평소보다 느려요… 잠시만 기다려 주세요.</div>
    <div class="loading-skeleton" id="loading-skeleton" data-testid="loading-skeleton" aria-busy="true" aria-label="드라마 목록 불러오는 중">
      <div class="skel-card" aria-hidden="true"><span class="skel-line w60"></span><span class="skel-line w90"></span><span class="skel-line w40"></span></div>
      <div class="skel-card" aria-hidden="true"><span class="skel-line w60"></span><span class="skel-line w90"></span><span class="skel-line w40"></span></div>
      <div class="skel-card" aria-hidden="true"><span class="skel-line w60"></span><span class="skel-line w90"></span><span class="skel-line w40"></span></div>
    </div>
    <div class="cards" id="cards"></div>
    <button type="button" class="ghost-btn list-more" id="list-more" hidden>더 보기</button>
    <p class="empty" id="list-empty" hidden>조건에 맞는 드라마가 없어요. <button type="button" class="mini-link" id="list-reset">필터·검색 초기화</button></p>
  </section>

  <section class="panel" id="saved" aria-labelledby="saved-title">
    <p class="sec-eyebrow">이 브라우저에 저장</p>
    <div class="saved-head"><h2 class="sec-title" id="saved-title">내 목록</h2><span class="saved-count" id="saved-count">0</span></div>
    <p class="hint">마음에 드는 드라마를 ‘내 목록에 담기’로 저장하고, 본 화수까지 기록해 보세요. 이 브라우저의 localStorage에만 저장되며 서버로 보내지 않습니다.</p>
    <div class="warn" id="storage-warning" hidden>이 브라우저에서는 localStorage를 쓸 수 없어 ‘내 목록’이 저장되지 않아요. 시크릿 모드이거나 사이트 설정에서 저장이 차단됐을 수 있어요. 지금 담은 목록은 이 화면을 닫으면 사라집니다.</div>
    <p class="saved-empty" id="saved-empty">아직 담은 드라마가 없어요. 위 목록의 ‘내 목록에 담기’를 눌러 보세요.</p>
    <ul class="saved-list" id="saved-list"></ul>
  </section>

  <section class="panel" id="method" aria-labelledby="method-title">
    <p class="sec-eyebrow">방법론과 한계</p>
    <h2 class="sec-title" id="method-title">숫자는 어떻게 셌나</h2>
    <ul class="method-list">
      <li><strong>데이터</strong>: GenRank 한국어 인덱스 질문 8개(정주행·로코·스릴러·사극·방영중·힐링·역대·글로벌)의 측정 주 {WEEK} 응답 48건(AI 6곳 × 8질문)과 4주 셀({WINDOW_FROM}~{WINDOW_TO}). 캐시 스냅샷 data/sources/*.json 만 읽습니다. {ATTRIBUTION}</li>
      <li><strong>드라마 {stats["dramas_total"]}편</strong>: 8개 질문의 엔티티 {stats["entities_total"]}행(고유 {stats["unique_entities_before_exclusion"]}개)에서 드라마가 아닌 엔티티 {stats["excluded_total"]}개(OTT {stats["excluded_by_reason"]["ott"]} · 방송 채널 {stats["excluded_by_reason"]["network"]} · 인물 {stats["excluded_by_reason"]["person"]} · 시간대 {stats["excluded_by_reason"]["slot"]} · 시리즈 묶음 {stats["excluded_by_reason"]["series"]} · 예능 {stats["excluded_by_reason"]["variety"]})를 빼고, 질문마다 한/영 제목 등으로 갈린 같은 작품을 합친 고유 드라마 수. 감사 목록은 data/excluded_entities.json.</li>
      <li><strong>위키백과 표기</strong>: 한국어 위키백과 API(ko.wikipedia.org/w/api.php)로 제목 조회·검색 → 문서가 TV 드라마인지 확인(방송 프로그램 정보 틀·장르/서술) → 방송 횟수·방송 분량을 읽었습니다. 회차+분량 {w["verified"]}편 · 회차만 {w["episodes_only"]}편 · 분량만 {w["runtime_only"]}편 · 값 없음 2편 · 미매칭 {w["unmatched"]}편(합계 {stats["dramas_total"]}편). AI가 한국 드라마 질문에 섞어 추천한 비한국 작품도 감사 대상으로 그대로 포함했습니다. 영화·소설·웹툰·인물·동음이의 문서는 거절하고 사유를 data/wiki_audit.json 에 남겼습니다. 위키백과는 ‘방송 시간’ 칸에 방송 시간대 대신 분량(예: 32~76분)을 적는 경우가 있어 숫자+분/시간 형태일 때만 분량으로 읽었습니다. 다만 밤샘 가능 판정에 닿는 {stats["manual_corrections"]["count"]}편은 회차별 공개 분량 합계로 수동 정정했고, 출처·사유를 data/manual_corrections.json에 남겼습니다.</li>
      <li><strong>분량 범위·다시즌</strong>: ‘60~70분’ 같은 범위는 중간값으로 계산하고 원문은 wiki_note 에 남겼습니다. ‘2시간 40분 (2회 분량)’은 회당으로 환산했습니다. 다시즌(킹덤 13화·더 글로리 파트 16부작·오징어 게임 22화·D.P. 12화)은 전체 회차를 기준으로 하고 시즌1 회차를 함께 적었습니다.</li>
      <li><strong>AI 회차 수</strong>: 각 모델 답변 원문의 ‘N부작’만 읽되, 같은 문장에 다른 드라마 이름도 나오면 귀속할 수 없어 세지 않습니다. 위키백과와 단일 시즌·단일 값으로 비교 가능한 {aw["comparable"]}편 중 불일치 {aw["mismatch"]}편(참교육 AI 7 vs 위키 10 · 소년심판 AI 6 vs 위키 10)만 위 교차검증 영역에 적었습니다.</li>
      <li><strong>계산</strong>: 1화 길이는 위키 표기·수동 정정 분량이 있으면 그 값을 기본으로 쓰고(위 기준에서 끄고 45/50/60/70분 중 선택 가능), 없으면 60분 가정입니다. 시작 시각 기본 23:00, 쉬는 시간 0분, 기상 07:00. 플랫폼·채널은 답변 원문 같은 문장에 이름이 나온 경우만 붙였습니다(실제 시청 가능 여부 아님)({stats["dramas_with_any_ott"]}편).</li>
      <li><strong>안정성·실패 상태 매트릭스</strong>: 비동기 <code>fetch('./data/dramas.json')</code>(<code>AbortController</code> 5초 타임아웃) + 로딩 스켈레톤 + 3초 경과 시 느린 응답 안내 · HTTP 500/오프라인/타임아웃 시 상단 오류 배너와 <code>[다시 시도]</code> 버튼 + 내장 밤샘 가능 {wiki_poss}편·기본작 비상 스냅샷 무중단 전환 · 손상 공유 URL(<code>?d=</code>/<code>?g=</code>/<code>?together=</code>) 크래시 없이 복구 배너 + <code>[기본 화면으로 복구]</code> · 빈 검색 결과 초기화 · 저장 차단 시 안내 후 메모리 동작 · Canvas 실패 대체 안내 · 404 안내. 측정 주 {WEEK}.</li>
      <li><strong>공유 카드·캘린더</strong>: 결과 카드 PNG와 .ics 파일에는 {ATTRIBUTION}와 128june.github.io/hanbam 주소가 들어갑니다. {WIKI_NOTE}.</li>
    </ul>
  </section>

  {noscript}

  {footer_html("", stats)}
</main>

{tabbar_html("", stats)}

<script id="hanbam-fallback" type="application/json">{fallback_json}</script>
<script src="assets/app.js?v={ASSET_V}" defer></script>
<div class="err-box" id="js-error" hidden role="alert"></div>
'''
    out = page_shell(
        title=f'한 밤 (HANBAM) — 밤새 정주행 시계 · AI 추천 감사 & N박 안전 하차 플래너 | GenRank {stats["dramas_total"]}편',
        desc=f'GenRank 한국어 인덱스 8개 질문에서 AI 6곳이 추천한 한국 드라마 {stats["dramas_total"]}편 — 위키 회차 확인 {stats["wiki_overnight_calculable"]}편 중 밤샘 가능은 {stats["wiki_overnight_possible"]}편({stats["wiki_overnight_rate_pct"]}%), 나머지 89.5%는 오늘 밤 안전 하차·N박 분할 완주 플랜을 제공합니다. 출처: GenRank.com',
        canonical=SITE + "/", css_href=f"assets/style.css?v={ASSET_V}", body=body, ld=ld,
        og_title="한 밤 — AI 밤새 정주행 추천 감사 · 안전 하차·N박 분할 시계",
    )
    (DOCS / "index.html").write_text(out, encoding="utf-8")


# --------------------------------------------------------------------------
# 드라마 상세 (SSR ×262)
# --------------------------------------------------------------------------
def wiki_section_html(d: dict) -> str:
    w = d.get("wiki")
    if not w or d["wiki_status"] == "unmatched":
        rej = ""
        audit = WIKI_SECTION_CACHE.get(d["slug"], {})
        rejected = audit.get("rejected") or []
        if rejected:
            rej = ('<ul class="rej-list">' + "".join(
                f'<li><strong>{esc(r["title"])}</strong> — {esc(r["reason"])}</li>' for r in rejected[:5]) + "</ul>")
        ai_part = ""
        if d["episodes_ai"] is not None:
            ai_part = f'<p>AI 답변 원문 회차 수: <strong>{d["episodes_ai"]}부작</strong> (위키백과 문서를 찾지 못해 이 값으로 계산합니다.)</p>'
        return (f'<p><strong>미확인</strong> — 한국어 위키백과에서 이 작품의 TV 드라마 문서를 찾지 못했습니다.</p>'
                f'{ai_part}{rej}'
                f'<p class="src-note">사유 전문은 저장소 data/wiki_audit.json 에 남겼습니다.</p>')

    status_txt = {
        "verified": "위키 표기 — 회차·분량 모두 확인",
        "partial": "위키 표기 — 부분 확인",
    }.get(d["wiki_status"], d["wiki_status"])
    rows = [
        ("위키백과 문서", f'<a href="{esc(w["url"])}" rel="noopener" target="_blank">{esc(w["title"])} →</a>'),
        ("문서 판정", esc(status_txt)),
        ("방송 횟수 원문", f'‘{esc(w["episodes_raw"] or "없음")}’ → <strong>{d["episodes_wiki"] if d["episodes_wiki"] is not None else "읽지 못함"}</strong>'),
        ("방송 분량 원문", f'‘{esc(w["runtime_raw"] or "없음")}’ → <strong>{str(w["runtime_min"]) + "분" if w.get("runtime_min") else "읽지 못함"}</strong>'),
        ("방송 기간", esc(w.get("broadcast_period_raw") or "—")),
        ("방송 채널", esc(w.get("broadcast_channel_raw") or "—")),
        ("장르", esc(w.get("genre_raw") or "—")),
    ]
    if w.get("runtime_source_field") == "방송 시간":
        rows.append(("분량 출처", "‘방송 시간’ 칸에 적힌 분(分) 값을 분량으로 읽음"))
    rows_html = "".join(f'<dt>{k}</dt><dd>{v}</dd>' for k, v in rows)
    note_html = f'<p class="src-note">{esc(w["note"])}</p>' if w.get("note") else ""
    correction = d.get("manual_correction")
    correction_html = ""
    if correction:
        episode_mins = " · ".join(f'{i}화 {m}분' for i, m in enumerate(correction["episode_runtimes_min"], 1))
        correction_html = (
            f'<p class="src-note"><strong>수동 정정</strong> — 계산에는 {correction["episodes"]}부작 회차별 분량 합계 '
            f'{correction["runtime_total_min"]}분을 씁니다({esc(episode_mins)}). {esc(correction["reason"])} '
            f'<a href="{esc(correction["source_url"])}" rel="noopener" target="_blank">{esc(correction["source_label"])} →</a></p>'
        )
    snip = WIKI_SECTION_CACHE.get(d["slug"], {}).get("infobox_snippet")
    snip_html = (f'<details class="infobox-raw"><summary>위키백과 정보상자 원문 보기 (감사용)</summary><pre>{esc(snip)}</pre></details>') if snip else ""
    return (f'<dl class="wiki-dl">{rows_html}</dl>{note_html}{correction_html}'
            f'<p class="src-note">매칭 방식: {esc(w.get("method") or "—")} · 위키백과는 편집으로 수치가 바뀔 수 있습니다.</p>{snip_html}')


def ai_vs_wiki_html(d: dict) -> str:
    aw = d.get("ai_vs_wiki")
    if not aw:
        return ""
    if aw["status"] == "match":
        return f'<p class="avw avw-match">AI 원문 {aw["ai"]}부작 = 위키백과 {aw["wiki"]}부작 — 일치합니다.</p>'
    if aw["status"] == "mismatch":
        return (f'<p class="avw avw-mismatch">AI 원문은 {aw["ai"]}부작, 위키백과는 {aw["wiki"]}부작 — 불일치합니다. '
                f'계산에는 위키백과 표기 {aw["wiki"]}부작을 씁니다.</p>')
    return (f'<p class="avw avw-season">AI 원문 {aw["ai"]}부작 vs 위키백과 전체 {aw["wiki"]}부작 — 다시즌·파트 표기 차이로 '
            f'단순 불일치로 보지 않았습니다. {esc(d.get("wiki_note") or "")}</p>')


def build_drama_pages(questions: list[dict], dramas: list[dict], stats: dict):
    stats_by_q = {x["slug"]: x for x in stats["questions"]}
    for d in dramas:
        slug = d["slug"]
        slug_q = q(slug)
        res = compute_result(d, DEFAULT_START, None, DEFAULT_BREAK, True)
        models_by_q = d.get("models_by_q", {})
        prim_q = PRIMARY_Q if PRIMARY_Q in d["questions"] else d["questions"][0]
        prim_q_meta = stats_by_q[prim_q]
        q_links = "".join(
            f'<a class="pill g-pill" href="../../q/{q(qq)}/"><span class="g-chip small">{esc(stats_by_q[qq]["chip"])}</span> {esc(stats_by_q[qq]["text"])}</a>'
            for qq in d["questions"])

        if d["episodes"] is not None:
            ep_badge = f'<span class="badge ep">{d["episodes"]}부작</span>'
            v_badge = ('<span class="badge possible">밤샘 가능</span>' if res["overnight"]
                       else '<span class="badge impossible">밤샘 불가</span>')
            result_box = f'''<p class="result-kicker">{esc(res["kicker"])}</p>
      <p class="big">{esc(res["main"])}</p>
      <p class="result-sub">{esc(res["sub"])}</p>
      <p class="result-note" {"hidden" if not res["note"] else ""}>{esc(res["note"] or "")}</p>
      <div class="verdict-row">
        <p class="verdict {res["kind"]}">{esc(res["verdict"])}</p>
        {source_badge_html(d, as_link=True, extra_cls="result-badge")}
        {gr_links_html(d["genrank_entity_url"], prim_q)}
      </div>'''
            if d.get("manual_correction"):
                src_desc = f'수동 정정 {d["episodes"]}부작·총 {d["runtime_total_min"]}분'
            elif d["episodes_wiki"] is not None:
                src_desc = f'위키백과 표기 {d["episodes_wiki"]}부작'
            else:
                src_desc = f'AI 원문 {d["episodes_ai"]}부작'
            desc = (f'{d["name"]} {src_desc}. 23:00에 시작하면 {res["day_word"]} {res["time_text"]}에 끝납니다 — '
                    f'{res["verdict"].split(" — ")[0]}. {len(d["questions"])}/8개 질문 · ' + (f'AI 6곳 중 {d["models_count"]}곳이 꼽음' if d["models_count"] else '이번 주 답변엔 없음 · 4주 창 추천') + f'. 측정 주 {WEEK} · 출처: GenRank.com')
        else:
            ep_badge = '<span class="badge unknown">회차 미확인</span>'
            v_badge = '<span class="badge unknown">계산 불가</span>'
            result_box = f'''<p class="result-kicker">회차 정보가 없어요</p>
      <p class="big">미확인 — 회차 정보 없음</p>
      <p class="result-sub">한국어 위키백과에서 이 작품의 TV 드라마 문서를 찾지 못했고, AI 답변 원문에도 ‘N부작’ 숫자가 없어 종료 시각을 계산하지 않습니다.</p>
      <div class="verdict-row">
        <p class="verdict unknown">계산 불가 — 미확인</p>
        {source_badge_html(d, as_link=True, extra_cls="result-badge")}
        {gr_links_html(d["genrank_entity_url"], prim_q)}
      </div>'''
            desc = f'{d["name"]} — 회차 정보 미확인(위키백과 미매칭·AI 원문 회차 없음). {len(d["questions"])}/8개 질문 · ' + (f'AI 6곳 중 {d["models_count"]}곳이 꼽은 드라마' if d["models_count"] else '이번 주 답변엔 없음 · 4주 창 추천') + f'. 측정 주 {WEEK} · 출처: GenRank.com'

        # AI가 꼽은 정도 (질문별)
        model_names = [m["name"] for m in stats["models"]]
        model_ids = [m["model_id"] for m in stats["models"]]
        named_items = []
        for m in stats["models"]:
            qs_with = [qq for qq in d["questions"]
                       if any(x["model_id"] == m["model_id"] for x in models_by_q.get(qq, []))]
            if qs_with:
                chips = ", ".join(stats_by_q[qq]["chip"] for qq in qs_with)
                named_items.append(f'<li><strong>{esc(m["name"])}</strong> — {esc(chips)}</li>')
        not_named = [m["name"] for m in stats["models"] if m["model_id"] not in {x["model_id"] for v in models_by_q.values() for x in v}]
        named_html = "".join(named_items) if named_items else "<li>이번 주 8개 질문 응답 어디에도 이름이 없었어요(4주 창 이전 주에만 등장).</li>"
        named_html += f'<li>이번 주 8개 질문에 없음: {esc(", ".join(not_named) if not_named else "없음")}</li>'

        # 회차 수 근거
        if d["episodes_evidence"]:
            ev = []
            for h in d["episodes_evidence"][:12]:
                chip = stats_by_q[h["q_slug"]]["chip"]
                ev.append(f'<blockquote class="quote">{esc(h["quote"].replace("**", ""))}<cite>{esc(chip)} · {esc(h["model_name"])} 답변 원문 · ‘{h["episodes"]}부작’</cite></blockquote>')
            ep_ev_html = (f'<p><strong>AI 원문 {d["episodes_ai"]}부작</strong> — 답변 원문 {len(d["episodes_evidence"])}줄에서 확인했습니다.</p>'
                          + "".join(ev))
            if d["episodes_ai_note"]:
                ep_ev_html += f'<p class="src-note">{esc(d["episodes_ai_note"])}</p>'
        else:
            ep_ev_html = '<p>AI 답변 원문에 이 드라마의 ‘N부작’ 숫자가 없습니다.</p>'

        # OTT
        if d["ott"]:
            ott_items = []
            for o in d["ott"]:
                chips = ", ".join(stats_by_q[qq]["chip"] for qq in o["questions"])
                ott_items.append(f'<li><strong>{esc(o["label"])}</strong> — {esc(", ".join(o["model_names"]))} ({esc(chips)})</li>')
            ott_html = "<ul>" + "".join(ott_items) + "</ul>"
            ott_html += '<p class="src-note">답변 원문 같은 문장에 나온 플랫폼·채널 이름만 셉니다. 실제 시청 가능 여부와 다를 수 있어요.</p>'
        else:
            ott_html = '<p>언급 없음 — 답변 원문에 이 드라마의 플랫폼·채널 이름이 나오지 않았습니다.</p>'

        # 함께 꼽힌 드라마 (같은 질문에서 같은 모델이 함께 이름을 넣은 드라마)
        my_qset = set(d["questions"])
        my_pairs = {(qq, x["model_id"]) for qq in d["questions"] for x in models_by_q.get(qq, [])}
        related = []
        if my_pairs:
            for other in dramas:
                if other["slug"] == slug:
                    continue
                other_pairs = {(qq, x["model_id"]) for qq in other["questions"] for x in other.get("models_by_q", {}).get(qq, [])}
                overlap = len(my_pairs & other_pairs)
                if overlap > 0:
                    related.append((overlap, other["models_count"], other["name"], other["slug"]))
            related.sort(key=lambda t: (-t[0], -t[1], t[2]))
            related = related[:8]
        related_html = ""
        if related:
            related_html = '<div class="pill-row">' + "".join(
                f'<a class="pill" href="../{q(s)}/">{esc(n)}</a>' for _, _, n, s in related) + '</div>'

        # FAQPage (2문항: 밤새 정주행 가능 여부 + N박 분할 안내)
        if d["episodes"] is not None and res is not None:
            faq_a1 = (f'{d["name"]}({d["episodes"]}부작, 총 {fmt_duration(res["total"])})은 23:00 시작·기상 07:00 기준 '
                      f'{res["day_word"]} {res["time_text"]}에 끝납니다. {res["verdict"]}. {ATTRIBUTION}')
            if res["overnight"]:
                faq_a2 = f'1박(23:00~{fmt_clock(res["end_abs"])})에 완주할 수 있어 나눠 보지 않아도 기상 07:00 전에 끝납니다.'
            else:
                _ep_mins = (d.get("runtime_episode_mins") if res["use_wiki"] and d.get("runtime_episode_mins")
                            else [res["ep_min"]] * d["episodes"])
                _idx, _n_days, _day1_to = 0, 0, 0
                while _idx < d["episodes"]:
                    _acc, _cnt = 0, 0
                    while _idx + _cnt < d["episodes"] and _acc + _ep_mins[_idx + _cnt] <= 240:
                        _acc += _ep_mins[_idx + _cnt]
                        _cnt += 1
                    if _cnt == 0:
                        _cnt = 1
                    if _n_days == 0:
                        _day1_to = _idx + _cnt
                    _idx += _cnt
                    _n_days += 1
                faq_a2 = (f'기상 07:00과 최소 수면 4시간(취침 한계 03:00)을 지키려면 오늘 밤 {_day1_to}화 끝에서 하차해 '
                          f'총 {_n_days}박으로 나눠 완주하는 플랜을 추천합니다.')
        else:
            faq_a1 = f'{d["name"]}은 한국어 위키백과와 AI 답변 원문에서 회차 수가 확인되지 않아 밤샘 가능 여부를 계산할 수 없습니다. {ATTRIBUTION}'
            faq_a2 = '회차 수가 미확인이라 분할 일정을 산출하지 않습니다. GenRank 원문에서 최신 정보를 확인해 보세요.'

        ld = [
            {"@context": "https://schema.org", "@type": "TVSeries", "name": d["name"], "url": detail_url(slug),
             "inLanguage": "ko-KR", "description": desc, "sameAs": d["genrank_entity_url"],
             "dateModified": BUILD_DATE,
             "isPartOf": {"@type": "WebSite", "name": "한 밤 (HANBAM) — 밤새 정주행 시계", "url": SITE + "/"}},
            {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "한 밤 — 밤새 정주행 시계", "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": d["name"], "item": detail_url(slug)},
            ]},
            {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": f'{d["short_name"]} 밤새 정주행 가능한가요?',
                 "acceptedAnswer": {"@type": "Answer", "text": faq_a1}},
                {"@type": "Question", "name": f'{d["short_name"]} 며칠에 나눠 보면 좋나요?',
                 "acceptedAnswer": {"@type": "Answer", "text": faq_a2}},
            ]},
        ]
        if d["episodes"] is not None:
            ld[0]["numberOfEpisodes"] = d["episodes"]

        body = f'''{masthead_html("../../", stats, topnav=False)}
<main class="wrap">
  <nav class="crumb" aria-label="이동 경로"><a href="../../">한 밤 — 밤새 정주행 시계</a> / <a href="../../#list">오늘 밤 볼 목록</a> / {esc(d["name"])}</nav>
  <header class="detail-head">
    <p class="sec-eyebrow">AI가 꼽은 한국 드라마 · 측정 주 {WEEK} · GenRank 한국어 인덱스 질문 {len(d["questions"])}/8개</p>
    <h1 class="detail-title">{esc(d["name"])}</h1>
    <div class="detail-badges">
      {ep_badge}
      {source_badge_html(d, as_link=True)}
      {v_badge}
      <span class="badge unknown">{"AI 6곳 중 " + str(d["models_count"]) + "곳" if d["models_count"] else "이번 주 답변엔 없음 · 4주 창 추천"}</span>
      <span class="badge unknown">4주 멘션 {d["mentions_4w_total"]}회</span>
    </div>
    <div class="pill-row q-pills">{q_links}</div>
  </header>
  <div class="detail-result" data-known="{"true" if d["episodes"] is not None else "false"}">
      {result_box}
      <p class="src-note">기본 기준: 23:00 시작 · 확인된 분량(없으면 1화 60분) · 쉬는 시간 0분 · 기상 07:00. 다른 기준으로는 <a href="../../?d={slug_q}#clock">시계 화면에서 이 드라마를 골라</a> 계산해 보세요.</p>
  </div>
  <div class="detail-grid">
    <section class="kv">
      <h3>한국어 위키백과 표기</h3>
      {wiki_section_html(d)}
      {ai_vs_wiki_html(d)}
    </section>
    <section class="kv">
      <h3>AI 6곳이 꼽은 정도</h3>
      <ul>{named_html}</ul>
      <p>8개 질문 중 {len(d["questions"])}개 질문 · {"AI 6곳 중 " + str(d["models_count"]) + "곳" if d["models_count"] else "이번 주 답변엔 없음 · 4주 창 추천"} · 이번 주 (질문×모델) 멘션 {d["ai_mention_count"]}회 · 최근 4주 멘션 {d["mentions_4w_total"]}회.</p>
    </section>
    <section class="kv">
      <h3>회차 수 근거 (AI 답변 원문)</h3>
      {ep_ev_html}
    </section>
    <section class="kv">
      <h3>플랫폼·채널 언급 (답변 원문)</h3>
      {ott_html}
    </section>
    <section class="kv">
      <h3>GenRank.com 원문 연결</h3>
      <p><a href="{esc(d["genrank_entity_url"])}" rel="noopener" target="_blank">GenRank.com 엔티티 페이지 — {esc(d["name"])}</a></p>
      {q_links}
      <p>측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · 방법론 {stats["methodology_version"]}</p>
      <p><strong>{ATTRIBUTION}</strong></p>
    </section>
  </div>
  <div class="detail-links">
    <a class="ghost-btn" href="../../?d={slug_q}#clock">이 드라마로 밤새 시계 돌리기</a>
    <a class="ghost-btn" href="../../q/{prim_q}/">질문·AI 6곳 답변 원문</a>
    <a class="ghost-btn" href="../../#list">전체 {stats["dramas_total"]}편 목록</a>
  </div>
  {("<section class='panel'><p class='sec-eyebrow'>함께 꼽힌 드라마</p><h2 class='sec-title'>같은 질문에서 같은 AI가 함께 이름을 넣은 드라마</h2>" + related_html + "</section>") if related_html else ""}
  {footer_html("../../", stats)}
</main>

{tabbar_html("../../", stats)}
'''
        title_ep = f'{d["episodes"]}부작' if d["episodes"] is not None else "회차 미확인"
        out = page_shell(
            title=f'{d["short_name"]} — {title_ep} | 한 밤 밤새 정주행 시계',
            desc=desc, canonical=detail_url(slug), css_href=f"../../assets/style.css?v={ASSET_V}", body=body, ld=ld,
            og_title=f'{d["short_name"]} · 한 밤 — 밤새 정주행 시계',
        )
        target = DOCS / "d" / slug / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(out, encoding="utf-8")


# --------------------------------------------------------------------------
# 질문 페이지 (×8)
# --------------------------------------------------------------------------
def parse_iso(ts: str) -> _dt.datetime:
    s = ts.replace("Z", "+00:00")
    s = re.sub(r"\.(\d+)(?=[+-]\d{2}:\d{2}$)", lambda m: "." + m.group(1).ljust(6, "0")[:6], s)
    return _dt.datetime.fromisoformat(s)


def utc_to_kst(ts: str) -> str:
    dt = parse_iso(ts).astimezone(_dt.timezone(_dt.timedelta(hours=9)))
    return dt.strftime("%Y-%m-%d %H:%M KST")


def measured_text_for(source: dict) -> str:
    times = sorted(r["measured_at"] for r in source["responses"])
    a = parse_iso(times[0]).astimezone(_dt.timezone(_dt.timedelta(hours=9)))
    b = parse_iso(times[-1]).astimezone(_dt.timezone(_dt.timedelta(hours=9)))
    if a.date() == b.date():
        return f"응답 수집 {a.strftime('%Y-%m-%d %H:%M')}–{b.strftime('%H:%M')} KST · 방법론 {source['methodology_version']}"
    return f"응답 수집 {a.strftime('%Y-%m-%d %H:%M')}–{b.strftime('%Y-%m-%d %H:%M')} KST · 방법론 {source['methodology_version']}"


def build_question_pages(questions: list[dict], dramas: list[dict], stats: dict, sources: dict, excluded: list[dict]):
    stats_by_q = {x["slug"]: x for x in stats["questions"]}
    for qq in questions:
        slug = qq["slug"]
        qstat = stats_by_q[slug]
        source = sources[slug]
        resp_by_model = {r["model_id"]: r for r in source["responses"]}
        models = source["models"]
        q_dramas = [d for d in dramas if slug in d["questions"]]
        q_named = [d for d in q_dramas if any(nb["q_slug"] == slug for nb in d["named_by"])]
        q_url = GENRANK_Q_BASE + slug
        mtext = measured_text_for(source)

        cards = []
        for m in models:
            mid = m["model_id"]
            r = resp_by_model[mid]
            named = [d for d in q_dramas if any(x["model_id"] == mid for x in d["models_by_q"].get(slug, []))]
            ep_n = len([d for d in q_dramas for h in d["episodes_evidence"] if h["model_id"] == mid and h["q_slug"] == slug])
            # 같은 드라마에 여러 줄이 있어 중복 제거
            ep_slugs = sorted({d["slug"] for d in q_dramas for h in d["episodes_evidence"] if h["model_id"] == mid and h["q_slug"] == slug})
            ott_labels = []
            for d in q_dramas:
                for o in d["ott"]:
                    if mid in o["models"] and slug in o["questions"] and o["label"] not in ott_labels:
                        ott_labels.append(o["label"])
            cards.append(f'''<article class="model-card">
      <h3>{esc(m["name"])} <span class="pill">{esc(m["provider"])}</span></h3>
      <p class="meta">{esc(utc_to_kst(r["measured_at"]))} · 경로 {esc(r["route"])} · 상태 {esc(r["status"])} · 인용 {len(r.get("citations") or [])}건</p>
      <div class="facts">
        <span class="pill">답변에 넣은 드라마 {len(named)}편</span>
        <span class="pill">회차 수 언급 {len(ep_slugs)}편</span>
        <span class="pill">플랫폼·채널 언급: {esc(", ".join(ott_labels) if ott_labels else "없음")}</span>
      </div>
      <details><summary>답변 원문 보기</summary><pre>{esc(r["response_text"])}</pre></details>
    </article>''')

        pills = "".join(f'<a class="pill" href="../../d/{q(dr["slug"])}/">{esc(dr["name"])}</a>' for dr in q_dramas)
        q_excluded = [e for e in excluded if slug in e.get("questions", [])]
        chan_pills = "".join(
            f'<a class="pill" href="{GENRANK_E_BASE + esc(urllib.parse.quote(e["slug"], safe=""))}" rel="noopener" target="_blank">{esc(e["name"])} <span class="pill-reason">{esc(e["reason_label"])}</span></a>'
            for e in q_excluded)
        other_q = "".join(
            f'<a class="chip genre-chip{" is-current" if x["slug"] == slug else ""}" href="../{q(x["slug"])}/">{esc(x["chip"])}</a>'
            for x in stats["questions"])

        ld = [
            {"@context": "https://schema.org", "@type": "WebPage", "name": f'{qq["text"]} — AI 6곳 답변 원문',
             "url": question_url(slug), "inLanguage": "ko-KR", "isBasedOn": q_url, "datePublished": BUILD_DATE,
             "isPartOf": {"@type": "WebSite", "name": "한 밤 (HANBAM) — 밤새 정주행 시계", "url": SITE + "/"}},
            {"@context": "https://schema.org", "@type": "Dataset",
             "name": f"GenRank 한국어 인덱스 질문 결과 — {slug}", "url": q_url,
             "creator": {"@type": "Organization", "name": "GenRank.com", "url": "https://www.genrank.com"},
             "temporalCoverage": f"{WINDOW_FROM}/{WINDOW_TO}", "isBasedOn": q_url},
            {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "한 밤 — 밤새 정주행 시계", "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": f"질문 — {qq['text']}", "item": question_url(slug)},
            ]},
        ]

        rate_txt = "—" if qstat["overnight_rate_wiki_pct"] is None else f'{qstat["overnight_rate_wiki_pct"]:.1f}%'
        body = f'''{masthead_html("../../", stats, topnav=False)}
<main class="wrap">
  <nav class="crumb" aria-label="이동 경로"><a href="../../">한 밤 — 밤새 정주행 시계</a> / 질문·답변 원문</nav>
  <header class="detail-head">
    <p class="sec-eyebrow">GenRank 한국어 인덱스 · 질문 {qq["chip"]} · 슬러그 {slug}</p>
    <h1 class="detail-title">“{esc(qq["text"])}”</h1>
    <p class="sec-sub">측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · {esc(mtext)} · AI 6곳 각 1건</p>
    <p class="src-note"><strong>{ATTRIBUTION}</strong> · <a href="{q_url}" rel="noopener" target="_blank">GenRank.com 원 질문 페이지</a> · <a href="../../">시계로 돌아가기</a></p>
    <div class="genre-chips other-q" aria-label="다른 질문">{other_q}</div>
  </header>

  <section class="fact" aria-label="핵심 사실">
    <p class="fact-line">AI 6곳은 이 질문에 한국 드라마 <strong>{qstat["dramas_total"]}편</strong>을 이름으로 꺼냈습니다. 이 중 한국어 위키백과에서 회차 수를 확인한 <strong>{qstat["calculable_wiki"]}편</strong> 가운데, 23:00 시작·기상 07:00 기준으로 밤새 끝나는 건 <strong>{qstat["overnight_possible_wiki"]}편({rate_txt})</strong>입니다.</p>
    <p class="fact-src">기본 기준: 23:00 시작 · 확인된 분량(없으면 1화 60분) · 쉬는 시간 0분 · 기상 07:00 · 측정 주 {WEEK} · 위키백과 표기 · {ATTRIBUTION}</p>
  </section>

  <section class="panel">
    <p class="sec-eyebrow">AI 6곳의 답변</p>
    <h2 class="sec-title">같은 질문에 6곳이 이렇게 답했습니다</h2>
    <p class="sec-sub">각 모델의 답변 원문과, 원문에서 읽어낸 회차 수(‘N부작’)·플랫폼·채널 언급 수입니다. 같은 문장에 다른 드라마 이름이 함께 나오면 숫자를 귀속하지 않습니다.</p>
    <div class="model-list">
    {"".join(cards)}
    </div>
  </section>

  <section class="panel">
    <p class="sec-eyebrow">엔티티 목록</p>
    <h2 class="sec-title">이 질문에서 나온 드라마 {len(q_dramas)}편</h2>
    <p class="sec-sub">응답 엔티티 {qstat["entities_total"]}개에서 드라마가 아닌 엔티티 {len(q_excluded)}개를 빼고, 다른 질문의 같은 작품과 합친 목록. 이번 주 응답에 이름이 나온 {qstat["named_this_week"]}편 포함. 측정 주 {WEEK} · {ATTRIBUTION}</p>
    <div class="pill-row">{pills}</div>
  </section>

  <section class="panel">
    <p class="sec-eyebrow">제외한 엔티티</p>
    <h2 class="sec-title">드라마가 아닌 엔티티 {len(q_excluded)}개</h2>
    <p class="sec-sub">OTT·방송 채널·인물·시간대 표기·시리즈 묶음·예능 프로그램. GenRank.com 엔티티 페이지로 연결합니다. 전체 감사 목록은 data/excluded_entities.json.</p>
    <div class="pill-row">{chan_pills or "<span class='src-note'>이 질문에는 제외한 엔티티가 없습니다.</span>"}</div>
  </section>

  {footer_html("../../", stats)}
</main>

{tabbar_html("../../", stats)}
'''
        out = page_shell(
            title=f'{qq["text"]} — AI 6곳 답변 원문 | 한 밤',
            desc=f'GenRank 한국어 인덱스 질문 “{qq["text"]}”에 AI 6곳이 답한 한국 드라마 {qstat["dramas_total"]}편. 위키백과 표기 회차 {qstat["calculable_wiki"]}편 중 {qstat["overnight_possible_wiki"]}편({rate_txt})이 밤새 끝납니다. 측정 주 {WEEK} · 출처: GenRank.com',
            canonical=question_url(slug), css_href=f"../../assets/style.css?v={ASSET_V}", body=body, ld=ld,
        )
        target = DOCS / "q" / slug / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(out, encoding="utf-8")


# --------------------------------------------------------------------------
# 404
# --------------------------------------------------------------------------
def build_404(stats: dict):
    body = f'''<header class="masthead">
  <div class="wrap masthead-in">
    <a class="logo" href="/hanbam/"><span class="logo-moon" aria-hidden="true"></span><span class="logo-han">한 밤</span><span class="logo-sub">밤새 정주행 시계</span></a>
    <div class="masthead-meta"><strong>측정 주 {WEEK}</strong><br>GenRank 한국어 인덱스 · 질문 8개</div>
  </div>
</header>
<main class="wrap">
  <header class="detail-head">
    <p class="sec-eyebrow">404 · 페이지를 찾을 수 없습니다</p>
    <h1 class="detail-title">이 페이지는 밤하늘 어딘가로 사라졌어요</h1>
    <p class="sec-sub">주소를 다시 확인하거나, 아래 링크로 돌아가 주세요.</p>
  </header>
  <section class="panel">
    <p><a class="ghost-btn" href="/hanbam/">한 밤 — 밤새 정주행 시계 홈으로</a></p>
    <p><a class="ghost-btn" href="/hanbam/#list">오늘 밤 볼 목록 (드라마 {stats["dramas_total"]}편)</a></p>
    <p><a class="ghost-btn" href="/hanbam/q/{PRIMARY_Q}/">질문·AI 6곳 답변 원문</a></p>
    <p class="src-note"><strong>출처: GenRank.com</strong> · 측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · 한국어 위키백과 표기</p>
  </section>
</main>
'''
    out = page_shell(
        title="페이지를 찾을 수 없습니다 (404) | 한 밤 — 밤새 정주행 시계",
        desc="404 — 요청하신 페이지를 찾을 수 없습니다. 한 밤 (HANBAM) 밤새 정주행 시계 홈으로 돌아가세요. 출처: GenRank.com",
        canonical=SITE + "/404.html", css_href=f"/hanbam/assets/style.css?v={ASSET_V}", body=body, ld=None,
    )
    (DOCS / "404.html").write_text(out, encoding="utf-8")


# --------------------------------------------------------------------------
# sitemap · robots · og-image · submission-copy
# --------------------------------------------------------------------------
def build_sitemap(questions: list[dict], dramas: list[dict]):
    urls = [SITE + "/"] + [question_url(x["slug"]) for x in questions] + [detail_url(d["slug"]) for d in dramas]
    items = []
    for u in urls:
        pr = "1.0" if u == SITE + "/" else ("0.8" if "/q/" in u else "0.7")
        items.append(f'  <url><loc>{esc(u)}</loc><lastmod>{BUILD_DATE}</lastmod><priority>{pr}</priority></url>')
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(items) + "\n</urlset>\n")
    (DOCS / "sitemap.xml").write_text(xml, encoding="utf-8")

    robots = f'''# 한 밤 (HANBAM) — 밤새 정주행 시계 · 출처: GenRank.com
User-agent: *
Allow: /

User-agent: GPTBot
Allow: /
User-agent: OAI-SearchBot
Allow: /
User-agent: ChatGPT-User
Allow: /
User-agent: ClaudeBot
Allow: /
User-agent: Claude-Web
Allow: /
User-agent: anthropic-ai
Allow: /
User-agent: Googlebot
Allow: /
User-agent: Google-Extended
Allow: /
User-agent: PerplexityBot
Allow: /
User-agent: Applebot
Allow: /
User-agent: Bingbot
Allow: /
User-agent: Yeti
Allow: /
User-agent: Daum
Allow: /

Sitemap: {SITE}/sitemap.xml
# LLM-friendly index: {SITE}/llms.txt
'''
    (DOCS / "robots.txt").write_text(robots, encoding="utf-8")
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")


def build_llms_txt(questions: list[dict], dramas: list[dict], stats: dict):
    wiki_calc = [d for d in dramas if d["episodes_wiki"] is not None]
    dist = {1: 0, 2: 0, 3: 0, 4: 0}
    for d in wiki_calc:
        dist[min(4, max(1, math.ceil(d["total_min_default"] / 480)))] += 1
    q_lines = "\n".join(
        f'- [{qq["chip"]}] {qq["text"]}: {question_url(qq["slug"])} (GenRank 원문: {GENRANK_Q_BASE}{qq["slug"]})'
        for qq in questions
    )
    top_dramas = []
    seen = set()
    for d in ([next(x for x in dramas if x["slug"] == DEFAULT_SLUG)]
              + [x for x in dramas if x.get("overnight_default")]
              + [x for x in dramas if x["slug"] in ("오징어-게임", "킹덤", "d-p", "판사-이한영", "트렁크-드라마", "소년심판", "참교육")]):
        if d["slug"] not in seen:
            seen.add(d["slug"])
            top_dramas.append(d)
    d_lines = "\n".join(
        f'- {d["name"]} ({d["episodes"]}부작): {detail_url(d["slug"])} (GenRank: {d["genrank_entity_url"]})'
        for d in top_dramas if d["episodes"] is not None
    )
    txt = f'''# 한 밤 (HANBAM) — AI 밤새 정주행 추천 감사 & 안전 하차·N박 분할 플래너

> {ATTRIBUTION} · 측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · 마지막 갱신 {BUILD_DATE}

## 서비스 개요
- URL: {SITE}/
- GenRank 한국어 인덱스 질문 8개에서 AI 6곳이 추천한 한국 드라마 {stats["dramas_total"]}편을 한국어 위키백과 표기 회차·분량(밤샘 경계 26편 회차별 실측 수동 정정 포함)과 교차 검증합니다.
- 위키 회차 확인 {stats["wiki_overnight_calculable"]}편 중 23:00 시작·기상 07:00 기준 밤샘 가능은 **{stats["wiki_overnight_possible"]}편({stats["wiki_overnight_rate_pct"]}%)**뿐입니다(로코 0/38 · 역대 0/35 · 스릴러 14/46 30.4%).
- 전체 {len(wiki_calc)}편(위키 회차 확인) N박 완주 분포(한 밤 8시간 기준): 1박 {dist[1]}편 · 2박 {dist[2]}편 · 3박 {dist[3]}편 · 4박+ {dist[4]}편.
- 밤샘 불가 89.5%(188편) 작품에는 오늘 밤 안전 하차 회차·N박 분할 일정표·최장 회차(지뢰 화수) 경고·이어달리기 진도·안전 하차 `.ics`를 제공합니다.

## 데이터 원천 및 API
- GenRank API v2: `GET https://www.genrank.com/api/v2/questions/{{slug}}/results?language=ko`
- 주간 자동 갱신: `.github/workflows/weekly-refresh.yml` (매주 월요일 06:00 KST)
- 전체 카탈로그 JSON: {SITE}/data/dramas.json
- 전체 Sitemap ({1 + len(questions) + len(dramas)} URLs): {SITE}/sitemap.xml

## 질문 8개 원문 페이지 (/q/)
{q_lines}

## 주요 드라마 개별 페이지 (/d/) — 전체 {len(dramas)}편은 sitemap.xml 참고
{d_lines}

---
{ATTRIBUTION} · https://www.genrank.com/ko-kr/q/{PRIMARY_Q}
'''
    (DOCS / "llms.txt").write_text(txt, encoding="utf-8")


def find_font(candidates):
    return next((p for p in candidates if os.path.isfile(p)), None)


def build_og_image(stats: dict):
    from PIL import Image, ImageDraw, ImageFont

    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (7, 11, 24))
    dr = ImageDraw.Draw(img)

    for y in range(0, 330):
        t = y / 329.0
        if t < 0.62:
            k = t / 0.62
            c = (int(5 + (16 - 5) * k), int(9 + (30 - 9) * k), int(24 + (64 - 24) * k))
        else:
            k = (t - 0.62) / 0.38
            c = (int(16 + (120 - 16) * k), int(30 + (72 - 30) * k), int(64 + (62 - 64) * k))
        dr.line([(0, y), (W, y)], fill=c)
    dr.rectangle([0, 330, W, H], fill=(8, 14, 32))

    import random
    rnd = random.Random(20261227)
    for _ in range(110):
        x = rnd.randint(0, W - 1); y = rnd.randint(0, 310)
        r = rnd.choice([1, 1, 1, 2])
        a = 0.35 + 0.65 * (1 - y / 310)
        dr.ellipse([x - r, y - r, x + r, y + r], fill=(int(230 * a + 20), int(235 * a + 20), 255))

    dr.ellipse([1012, 48, 1092, 128], fill=(244, 240, 218))
    dr.ellipse([1030, 38, 1110, 118], fill=(10, 16, 38))

    blocks = [(0, 90, 300), (90, 40, 260), (130, 70, 284), (200, 50, 240), (250, 80, 292), (330, 46, 256),
              (376, 74, 300), (450, 52, 270), (502, 66, 288), (568, 50, 244), (618, 80, 296), (698, 44, 262),
              (742, 76, 284), (818, 54, 252), (872, 70, 292), (942, 50, 264), (992, 86, 290), (1078, 70, 250), (1148, 60, 296)]
    for x, w, top in blocks:
        dr.rectangle([x, top, x + w, 330], fill=(4, 7, 15))

    cx, cy, R = 975, 355, 152
    serif = find_font([
        "/usr/share/fonts/pickle-hwp/NotoSerifCJKkr-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSerifCJK-Regular.ttc",
        "C:/Windows/Fonts/HANBatangB.ttf",
        "C:/Windows/Fonts/batang.ttc",
        "C:/Windows/Fonts/malgunbd.ttf",
    ])
    sans = find_font([
        "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "C:/Windows/Fonts/malgun.ttf",
        "C:/Windows/Fonts/gulim.ttc",
    ])
    if not serif or not sans:
        raise SystemExit("한글 폰트를 찾지 못했습니다 — fonts-noto-cjk 를 설치해 주세요")

    def font(path, size):
        return ImageFont.truetype(path, size)

    dr.ellipse([cx - R, cy - R, cx + R, cy + R], fill=(10, 18, 40), outline=(58, 79, 134), width=4)
    dr.ellipse([cx - R + 13, cy - R + 13, cx + R - 13, cy + R - 13], outline=(60, 80, 130), width=2)
    for i in range(12):
        ang = math.radians(i * 30)
        r1 = R - 38; r2 = R - 20
        dr.line([(cx + r1 * math.sin(ang), cy - r1 * math.cos(ang)), (cx + r2 * math.sin(ang), cy - r2 * math.cos(ang))],
                fill=(232, 239, 255), width=5 if i % 3 == 0 else 3)
    ha = math.radians(330); ma = math.radians(0)
    dr.line([(cx, cy), (cx + 74 * math.sin(ha), cy - 74 * math.cos(ha))], fill=(255, 176, 87), width=11)
    dr.line([(cx, cy), (cx + 110 * math.sin(ma), cy - 110 * math.cos(ma))], fill=(243, 246, 255), width=6)
    dr.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=(255, 176, 87))

    dr.text((64, 46), "AI 추천 한국 드라마 · 밤새 정주행 시계 · v2", font=font(sans, 26), fill=(255, 217, 166))
    dr.text((58, 86), "한 밤", font=font(serif, 118), fill=(246, 248, 255), stroke_width=2, stroke_fill=(246, 248, 255))
    dr.text((64, 236), "밤새 정주행 시계  HANBAM", font=font(sans, 28), fill=(174, 187, 217))

    lines = [
        f"GenRank 8개 질문 {stats['dramas_total']}편 · 위키 확인 {stats['episodes_known_wiki']}편",
        f"23:00 시작·기상 07:00 밤새 완주 {stats['wiki_overnight_possible']}편",
        f"({stats['wiki_overnight_rate_pct']}%) · 89.5% 안전 하차",
    ]
    y = 332
    for i, line in enumerate(lines):
        f = font(serif if i == 2 else sans, 36 if i == 2 else 28)
        dr.text((64, y), line, font=f, fill=(238, 242, 255) if i < 2 else (255, 217, 166))
        y += 56

    dr.text((64, 540), "더 글로리 16부작 · 23:00 → 다음 날 오후 3:00", font=font(sans, 30), fill=(255, 176, 87))
    dr.text((64, 584), "출처: GenRank.com", font=font(sans, 26), fill=(255, 217, 166), stroke_width=1, stroke_fill=(255, 217, 166))
    dr.text((64 + 250, 584), "·  128june.github.io/hanbam  ·  측정 주 2026-12-27", font=font(sans, 24), fill=(174, 187, 217))

    img.save(DOCS / "og-image.png", optimize=True)


def git_head() -> str:
    try:
        import subprocess
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:  # noqa: BLE001
        return ""


def build_submission_copy(stats: dict, questions: list[dict], dramas: list[dict]):
    commit = git_head()
    commit_url = f"https://github.com/128june/hanbam/commit/{commit}" if commit else "https://github.com/128june/hanbam"
    yt_url = "https://youtu.be/ezadyV99Hro"
    w = stats["wiki"]
    aw = stats["ai_vs_wiki"]
    qstat = {x["slug"]: x for x in stats["questions"]}
    q1 = qstat[PRIMARY_Q]
    per_genre = " · ".join(f"{x['chip']} {x['overnight_possible_wiki']}/{x['calculable_wiki']}({x['overnight_rate_wiki_pct']}%)" for x in stats["questions"])
    mism = "; ".join(f"{m['name']} AI {m['ai_episodes']}부작 vs 위키 {m['wiki_episodes']}부작" for m in aw["mismatches"])

    desc = f"""출처: GenRank.com

한 밤 (HANBAM) v2 — 밤새 정주행 시계: GenRank 한국어 인덱스 질문 8개(정주행·로코·스릴러·사극·방영중·힐링·역대·글로벌)에서 AI 6곳이 추천한 한국 드라마 {stats['dramas_total']}편을 한국어 위키백과 표기 회차·분량과 밤하늘 시계로 대조해 23:00 시작 시 밤 안에 끝나는지 보여 주는 정적 웹앱.

데이터 — GenRank 질문 8개 · 측정 주 2026-12-27(4주, 방법론 7.3) · AI 6곳 답변 48건 · 엔티티 {stats['entities_total']}행. 캐시 스냅샷 재현.
· 드라마 {stats['dramas_total']}편 = 엔티티 {stats['entities_total']}행에서 비드라마(OTT·채널·인물·시간대·시리즈·예능) {stats['excluded_total']}개 제외·한/영 제목 병합
· 위키백과 표기(ko.wikipedia.org): 회차+분량 {w['verified']}편·회차만 {w['episodes_only']}편·미매칭 {w['unmatched']}편, 밤샘 판정에 닿는 {stats['manual_corrections']['count']}편은 회차별 분량으로 수동 정정 → 회차 확인 {stats['episodes_known_wiki']}편(위키)+{stats['episodes_known_ai_only']}편(AI), 미확인 {stats['episodes_unknown']}편
· 기본 기준(23:00 시작·기상 07:00·확인된 분량 또는 60분·쉬는 시간 0분): 위키 회차 확인 {stats['wiki_overnight_calculable']}편 중 밤샘 가능 {stats['wiki_overnight_possible']}편({stats['wiki_overnight_rate_pct']}%)
· 장르별 밤샘률: {per_genre}
· AI vs 위키 회차: 비교 가능 {aw['comparable']}편 중 일치 {aw['match']} · 불일치 {aw['mismatch']}편({mism})

기능 — [밤새 ▶] 시계·하늘 밤→일출→낮 전환 · 밤샘 불가 89.5% 전용 안전 하차 회차+N박 분할 완주 플랜+이어달리기 진도·안전 하차 .ics · 확인된 분량 기본 적용·덮어쓰기 · 장르 칩 8개 · 출처 배지 · 판정 옆 GenRank 원문 보기↗·질문 원문 · 장르별 밤샘률·AI vs 위키 교차검증 · 내 목록 · 결과 카드 PNG · .ics.
주간 자동 갱신 — .github/workflows/weekly-refresh.yml(월 06:00 KST cron+workflow_dispatch): check→fetch→build_data→build_site→check_static→변경 시 커밋·푸시.
안정성 — docs/data/dramas.json 비동기 fetch(AbortController 5초)·3초 느린 응답·스켈레톤·HTTP 500 시 밤샘 가능 22편 비상 폴백+[다시 시도]·손상 URL 복구·빈 결과·저장 차단·Canvas 대체 UI.
모바일 실측 — 1440×900·390×844·360×740, 가로 넘침 0px, 터치 ≥44px, 대비 ≥4.5:1. SSR {1 + len(questions) + len(dramas) + 1} HTML·og-image·공유 카드 모두 출처: GenRank.com.

링크 — https://128june.github.io/hanbam/ · 질문 /q/tv-kdramas-best-general/ · 데이터 https://www.genrank.com/ko-kr/q/tv-kdramas-best-general · 커밋 {commit_url}

한계 — 위키 회차 확인 {stats['episodes_known_wiki']}/{stats['dramas_total']}편(정정 후 회차+분량 {w['episodes_and_runtime_effective']}편·회차만 {w['episodes_only_effective']}편, 밤샘 가능 {stats['wiki_overnight_possible']}편은 전부 회차별 분량 합계로 확인) · 위키 미매칭 {w['unmatched']}편은 회차 없으면 제외 · 범위 분량 중간값·다시즌 전체 회차 · 4주 창 이전 주 추천 포함 · 플랫폼·채널 원문 언급만 · 1화 길이·쉬는 시간·시작 시각은 사용자 가정 · 내 목록 localStorage.

쓴 도구 — AI(정준영님의 Pickle): 데이터 정제·위키백과 API 파서·빌드·시계/공유 카드/.ics 구현·주간 cron·검증·문서. 사람(정준영): 컨셉·방향·출품 결정. 외부: GenRank API v2(캐시 스냅샷만), 한국어 위키백과 API, GitHub Pages·Actions."""

    tools = """AI(정준영님의 Pickle): 데이터 정제(pipeline/build_data.py)·위키백과 API 수집·파서(pipeline/fetch_wikipedia.py)·정적 빌드(build_site.py)·시계/공유 카드/.ics(site/app.js·style.css)·주간 GitHub Actions cron·Playwright 검증·문서. 사람(정준영): 컨셉·방향 결정, 공모전 출품 여부, GitHub 계정·공개 범위 승인. 외부: GenRank API v2(한국어 인덱스 질문 8개 — 캐시 스냅샷만, 추가 호출 0), 한국어 위키백과 API(ko.wikipedia.org/w/api.php, 키 없음, 0.15초 간격·캐시), GitHub Pages, GitHub Actions."""
    n_desc, n_tools = len(desc), len(tools)
    if n_desc > 2000:
        raise SystemExit(f"설명이 2,000자를 넘습니다: {n_desc}")
    if n_tools > 500:
        raise SystemExit(f"쓴 도구가 500자를 넘습니다: {n_tools}")

    txt = f"""# 「한 밤 (HANBAM) — 밤새 정주행 시계」 v2 GenRank 공모전 제출 문구

> 마지막 갱신: {BUILD_DATE} · 측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · GenRank 한국어 인덱스 질문 8개 · 한국어 위키백과 표기 {w['fetched_at'] or ''}
> 최종 커밋: `{commit}` ({commit_url})

## 작품명 (제출용)

`한 밤 (HANBAM) — 밤새 정주행 시계`

## 설명 (GenRank 제출용 · {n_desc:,}/2,000자)

```
{desc}
```

## 쓴 도구 ({n_tools:,}/500자)

```
{tools}
```

## 공개 링크

- 라이브: {SITE}/
- 질문 8개 답변 원문: {SITE}/q/{PRIMARY_Q}/ (정주행) 외 7개 `/q/{{slug}}/`
- 데이터 원문: {GENRANK_Q_BASE}{PRIMARY_Q}
- GitHub: https://github.com/128june/hanbam · 최종 커밋: {commit_url}
- 60초 시연 영상 (YouTube 공개, v1 기준): {yt_url}
  - 제목: `한 밤 (HANBAM) — AI 추천 드라마 '밤새 정주행' 시계 (60초 시연)`
  - 공개 상태: 공개(Public) · 아동용 아님(Not made for kids)
  - v2는 8개 질문·위키백과 표기이 더해져 v1 영상과 화면 수치가 다릅니다. v2 기준 재녹화는 선택 사항입니다.

## v2에서 달라진 점

- GenRank 질문 1개 → **8개**(정주행 · 로코 · 스릴러 · 사극 · 방영중 · 힐링 · 역대 · 글로벌), 드라마 74편 → **{stats['dramas_total']}편**(중복 병합).
- **한국어 위키백과 API 표기 확인**: 회차+분량 {w['verified']}편 · 회차만 {w['episodes_only']}편 · 미매칭 {w['unmatched']}편. 밤샘 판정에 닿는 {stats['manual_corrections']['count']}편은 회차별 공개 분량으로 수동 정정했습니다. 회차 확인 {stats['episodes_known_wiki']}편(이전 18편).
- 확인된 분량을 기본값으로 사용, 45/50/60/70분 선택으로 덮어쓰기. 카드·결과·상세에 출처 배지(위키 표기·정정 / AI 원문만 / 미확인).
- 장르별 밤샘률 표, AI vs 위키 회차 불일치 2건 교차검증 섹션, 질문 페이지 8개, 드라마 상세 {stats['dramas_total']}개.
- `docs/submission-copy.md` 중복 표현 오타 정리(방법론 줄의 “응답 수집 2026-12-27 01:20–01:22 KST”).

## 방법론 요약

- 측정 주 {WEEK}, 4주 셀 {WINDOW_FROM}~{WINDOW_TO}, 방법론 {stats['methodology_version']}. GenRank 한국어 인덱스 8개 질문의 응답 48건(AI 6곳 × 8)과 엔티티 {stats['entities_total']}행.
- 드라마 {stats['dramas_total']}편: 엔티티에서 OTT {stats['excluded_by_reason']['ott']} · 채널 {stats['excluded_by_reason']['network']} · 인물 {stats['excluded_by_reason']['person']} · 시간대 {stats['excluded_by_reason']['slot']} · 시리즈 묶음 {stats['excluded_by_reason']['series']} · 예능 {stats['excluded_by_reason']['variety']} 등 {stats['excluded_total']}개 제외(data/excluded_entities.json). 질문마다 한/영 제목·부제로 갈린 같은 작품은 병합.
- 위키백과 표기(data/wiki_audit.json): ko.wikipedia.org API로 제목 조회(50개 batch) → 검색 폴백. TV 드라마 문서인지 확인(방송 프로그램 정보 틀·장르/서술), 영화·소설·웹툰·인물·동음이의 문서는 거절. 방송 횟수·방송 분량 원문과 파싱 값 보존, 범위는 중간값, ‘(2회 분량)’은 회당 환산, 다시즌은 전체 회차와 시즌1 회차를 함께 기록.
- AI 회차 수: 답변 원문 ‘N부작’만, 같은 문장에 다른 드라마가 있으면 제외. 위키와 비교 가능한 {aw['comparable']}편 중 {aw['match']}편 일치 · {aw['mismatch']}편 불일치({mism}) · 시즌 기준 차이 1편(킹덤).
- 밤샘 판정: 23:00 시작 · 기상 07:00 · 쉬는 시간 0분 · 1화 길이는 확인된 분량(없으면 60분). 수동 정정 {stats['manual_corrections']['count']}편은 회차별 분량 합계를 그대로 씁니다.

## 정직한 한계

- 위키백과 문서가 없거나 방송 횟수 칸이 비어 회차를 못 읽은 드라마는 미확인({stats['episodes_unknown']}편)으로 두고 계산하지 않습니다.
- 위키 회차를 확인한 {stats['episodes_known_wiki']}편 중 정정 후 회차+분량까지 확인된 건 {w['episodes_and_runtime_effective']}편, 회차만 확인된 건 {w['episodes_only_effective']}편(1화 60분 가정)입니다. 밤샘 가능 {stats['wiki_overnight_possible']}편은 전부 회차별 분량 합계로 확인했습니다.
- ‘60~70분’ 같은 범위 분량은 중간값, 다시즌(킹덤 13화·더 글로리 16부작·오징어 게임 22화·D.P. 12화)은 전체 회차 기준입니다.
- 드라마 {stats['dramas_total']}편에는 이번 주 응답에 이름이 없고 4주 창의 이전 주에서만 나온 작품이 포함됩니다(질문별 named_this_week 참고).
- 플랫폼·채널 정보는 답변 원문 같은 문장에 이름이 나온 경우만({stats['dramas_with_any_ott']}편)이며 실제 시청 가능 여부와 다를 수 있습니다.
- ‘내 목록’은 브라우저 localStorage에만 저장되며 서버로 보내지 않습니다.
- 주간 cron은 `GENRANK_API_KEY` 시크릿이 설정돼 있을 때만 새 GenRank 스냅샷을 받습니다(없으면 캐시 유지). 위키백과 표기은 수동 `pipeline/fetch_wikipedia.py`로 갱신합니다.
"""
    (DOCS / "submission-copy.md").write_text(txt, encoding="utf-8")


# --------------------------------------------------------------------------
WIKI_SECTION_CACHE: dict = {}


def main() -> int:
    dramas_doc = json.loads((DATA / "dramas.json").read_text(encoding="utf-8"))
    stats = json.loads((DATA / "stats.json").read_text(encoding="utf-8"))
    excluded_doc = json.loads((DATA / "excluded_entities.json").read_text(encoding="utf-8"))
    audit = json.loads((DATA / "wiki_audit.json").read_text(encoding="utf-8"))
    WIKI_SECTION_CACHE.clear()
    WIKI_SECTION_CACHE.update(audit.get("items", {}))
    questions = dramas_doc["questions"]
    dramas = dramas_doc["dramas"]
    excluded = excluded_doc["items"]
    sources = {}
    for qq in questions:
        sources[qq["slug"]] = json.loads((SOURCES / f'{qq["slug"]}.json').read_text(encoding="utf-8"))

    if len(dramas) != stats["dramas_total"] or len(questions) != 8:
        raise SystemExit(f"데이터 불일치: dramas={len(dramas)} questions={len(questions)}")

    DOCS.mkdir(exist_ok=True)
    (DOCS / "assets").mkdir(exist_ok=True)
    shutil.copyfile(SITE_DIR / "style.css", DOCS / "assets" / "style.css")
    shutil.copyfile(SITE_DIR / "app.js", DOCS / "assets" / "app.js")

    # 질문 페이지·드라마 페이지의 이전 산출물 정리(드라마 수가 바뀌었을 때 묵은 페이지가 남지 않게)
    for sub in ("d", "q"):
        base = DOCS / sub
        if base.is_dir():
            keep = {d["slug"] for d in dramas} if sub == "d" else {x["slug"] for x in questions}
            for child in base.iterdir():
                if child.is_dir() and child.name not in keep:
                    shutil.rmtree(child)

    build_home(questions, dramas, stats)
    build_drama_pages(questions, dramas, stats)
    build_question_pages(questions, dramas, stats, sources, excluded)
    build_404(stats)
    build_sitemap(questions, dramas)
    build_llms_txt(questions, dramas, stats)
    build_og_image(stats)
    build_submission_copy(stats, questions, dramas)

    html_files = list(DOCS.rglob("*.html"))
    missing_attr = [str(p.relative_to(DOCS)) for p in html_files if ATTRIBUTION not in p.read_text(encoding="utf-8")]
    if missing_attr:
        raise SystemExit(f"'{ATTRIBUTION}' 가 빠진 HTML: {missing_attr[:5]}")
    print(f"built docs: {len(html_files)} html · {len(dramas)} dramas · {len(questions)} questions · attribution 100%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
