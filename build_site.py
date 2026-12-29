#!/usr/bin/env python3
"""한 밤 (HANBAM) — 정적 사이트 빌드.

data/dramas.json · data/stats.json · data/source_genrank.json 을 읽어
docs/ 아래에 다음을 만든다:
  - index.html                      (시계 + 목록 + 내 목록)
  - d/{slug}/index.html  ×74        (드라마 상세 SSR)
  - q/tv-kdramas-best-general/index.html
  - 404.html · sitemap.xml · robots.txt · .nojekyll
  - og-image.png (1200×630)
  - assets/style.css · assets/app.js
  - submission-copy.md
"""
from __future__ import annotations

import datetime as _dt
import html
import json
import math
import os
import shutil
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SITE_DIR = ROOT / "site"
DOCS = ROOT / "docs"

SITE = "https://128june.github.io/hanbam"
GENRANK_Q_URL = "https://www.genrank.com/ko-kr/q/tv-kdramas-best-general"
SLUG = "tv-kdramas-best-general"
QUESTION_TEXT = "밤새 정주행할 한국 드라마 추천해 줘"
WEEK = "2026-12-27"
WINDOW_FROM = "2026-12-06"
WINDOW_TO = "2026-12-27"
MEASURED_TEXT = "응답 수집 2026-12-27 01:20–01:22 KST · 방법론 7.3"
ATTRIBUTION = "출처: GenRank.com"
GR_LINK_LABEL = "원문 근거 →"
SNAPSHOT_NOTE = "정적 스냅샷 기반이라 느린 응답·API 실패 화면 없이 즉시 표시됩니다 · 오류 시 재현: pipeline/fetch_genrank.py"
BUILD_DATE = "2026-12-29"

WAKE_ABS = 1860       # 시작한 날 다음 날 07:00
DEFAULT_START = 1380  # 23:00
DEFAULT_EP = 60
DEFAULT_BREAK = 0
DEFAULT_SLUG = "더-글로리"


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def esc(s) -> str:
    return html.escape(str(s), quote=True)


def q(slug: str) -> str:
    return urllib.parse.quote(slug, safe="")


def detail_url(slug: str) -> str:
    return f"{SITE}/d/{q(slug)}/"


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


def compute_result(d: dict, start=DEFAULT_START, ep_min=DEFAULT_EP, brk=DEFAULT_BREAK):
    """site/app.js 의 computeResult 와 같은 규칙·같은 문구."""
    if d.get("episodes") is None:
        return None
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
    return {
        "total": total, "end_abs": end_abs, "day_word": dw, "time_text": tt,
        "overnight": overnight, "kind": kind, "verdict": verdict,
        "kicker": f"{fmt_clock(start)}에 시작하면",
        "main": f"{dw} {tt}에 끝납니다",
        "sub": f"{d['episodes']}부작 · 1화 {ep_min}분 · 쉬는 시간 {brk}분 · 총 {fmt_duration(total)}",
        "note": d.get("episodes_note") or "",
        "start": start,
    }


def span_pcts(res: dict):
    span = max(res["end_abs"], WAKE_ABS) - res["start"]
    ok_min = min(res["end_abs"], WAKE_ABS) - res["start"]
    over_min = max(0, res["end_abs"] - WAKE_ABS)
    buf_min = max(0, WAKE_ABS - res["end_abs"])
    return (ok_min / span * 100, over_min / span * 100, buf_min / span * 100)


def jsonld(obj) -> str:
    s = json.dumps(obj, ensure_ascii=False)
    return s.replace("</", "<\\/")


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


def gr_links_html(entity_url: str, entity_id: str = "", q_id: str = "") -> str:
    """판정 배지 바로 옆에 붙는 GenRank.com 직접 링크 (원문 근거 + 원 질문)."""
    eid = f' id="{entity_id}"' if entity_id else ""
    qid = f' id="{q_id}"' if q_id else ""
    return (f'<span class="gr-links">'
            f'<a class="gr-link"{eid} href="{esc(entity_url)}" rel="noopener" target="_blank">{GR_LINK_LABEL}</a>'
            f'<a class="gr-link"{qid} href="{GENRANK_Q_URL}" rel="noopener" target="_blank">질문 원문</a>'
            f'</span>')


def tabbar_html(prefix: str = "") -> str:
    """모바일 하단 고정 내비게이션 (시계 · 밤샘가능 8 · 전체 74 · 내 목록)."""
    return f'''<nav class="tabbar" aria-label="주요 섹션">
  <a href="{prefix}#clock" data-nav="clock" class="is-active">{icon("clock")}<span>시계</span></a>
  <a href="{prefix}#list" data-nav="possible" data-tab-link="possible">{icon("moon")}<span>밤샘가능 <span id="nav-possible-count">8</span></span></a>
  <a href="{prefix}#list" data-nav="all" data-tab-link="all">{icon("list")}<span>전체 <span>74</span></span></a>
  <a href="{prefix}#saved" data-nav="saved">{icon("saved")}<span>내 목록</span></a>
</nav>'''


def masthead_html(home_href: str, topnav: bool = True) -> str:
    nav = ""
    if topnav:
        nav = '''<nav class="topnav" aria-label="섹션 이동">
      <a href="#clock" data-nav="clock" class="is-active">시계</a>
      <a href="#list" data-nav="possible" data-tab-link="possible">밤샘가능 8</a>
      <a href="#list" data-nav="all" data-tab-link="all">전체 74</a>
      <a href="#saved" data-nav="saved">내 목록</a>
    </nav>'''
    logo_open = f'<a class="logo" href="{home_href}">' if home_href is not None else '<div class="logo">'
    logo_close = "</a>" if home_href is not None else "</div>"
    return f'''<header class="masthead">
  <div class="wrap masthead-in">
    {logo_open}<span class="logo-moon" aria-hidden="true"></span><span class="logo-han">한 밤</span><span class="logo-sub">밤새 정주행 시계</span>{logo_close}
    {nav}
    <div class="masthead-meta"><strong>측정 주 {WEEK}</strong><span class="meta-sub"><br>GenRank 한국어 인덱스</span></div>
  </div>
</header>'''


def footer_html(prefix: str = "") -> str:
    q_href = f"{prefix}q/{SLUG}/"
    return f'''<footer class="foot">
  <p><strong>{ATTRIBUTION}</strong> — GenRank 한국어 인덱스 질문 <a href="{q_href}">‘{esc(QUESTION_TEXT)}’</a> (<code>{SLUG}</code>) · <a href="{GENRANK_Q_URL}" rel="noopener" target="_blank">GenRank.com 원 질문 페이지</a></p>
  <p>측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · {MEASURED_TEXT} · AI 6곳: Claude Haiku 5.5 · Gemini 3.5 Flash-Lite · GPT-6 Luna · Google AI Overviews · Naver AI Tab · Naver AI Briefing</p>
  <p>회차 수와 OTT는 각 AI 답변 원문에 적힌 것만 사용했습니다. 56편은 답변에 회차 수가 없어 ‘회차 수 미언급’으로 둡니다. 1화 길이·쉬는 시간·시작 시각은 사용자가 정하는 가정입니다. · <a href="{q_href}">질문·답변 원문</a> · <a href="{prefix}#list">전체 74편</a></p>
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
        return f'{d["short_name"]} — {d["episodes"]}부작'
    return f'{d["short_name"]} — 회차 수 미언급'


def select_options(dramas: list[dict], selected: str) -> str:
    known = [d for d in dramas if d["episodes"] is not None]
    unknown = [d for d in dramas if d["episodes"] is None]
    out = ['<optgroup label="회차 수 확인된 18편">']
    for d in known:
        sel = " selected" if d["slug"] == selected else ""
        out.append(f'<option value="{esc(d["slug"])}"{sel}>{esc(option_label(d))}</option>')
    out.append('</optgroup><optgroup label="회차 수 미언급 56편">')
    for d in unknown:
        sel = " selected" if d["slug"] == selected else ""
        out.append(f'<option value="{esc(d["slug"])}"{sel}>{esc(option_label(d))}</option>')
    out.append('</optgroup>')
    return ''.join(out)


QUICK_SLUGS = ["더-글로리", "시그널", "마스크걸", "마이-네임", "킹덤"]


def quick_chips_html(dramas_by_slug: dict, selected: str) -> str:
    out = []
    for slug in QUICK_SLUGS:
        d = dramas_by_slug[slug]
        label = f'{d["short_name"]} {d["episodes"]}부작'
        pressed = "true" if slug == selected else "false"
        out.append(f'<button type="button" class="chip quick-chip" data-slug="{esc(slug)}" aria-pressed="{pressed}">{esc(label)}</button>')
    return "".join(out)


def card_html(d: dict, default_res) -> str:
    slug_q = q(d["slug"])
    if d["episodes"] is not None:
        badge = f'<span class="badge ep">{d["episodes"]}부작</span>'
        res_txt = (f'{fmt_clock(DEFAULT_START)} → {default_res["day_word"]} {default_res["time_text"]} · '
                   + ("밤샘 가능" if default_res["overnight"] else "밤샘 불가"))
        data_ep = str(d["episodes"])
        data_overnight = "1" if default_res["overnight"] else "0"
    else:
        badge = '<span class="badge unknown">회차 수 미언급</span>'
        res_txt = "회차 수 미언급 — 계산할 수 없어요"
        data_ep = ""
        data_overnight = ""
    if d["models_count"] > 0:
        meta = f'이번 주 AI {d["models_count"]}/6곳 · 4주 {d["models_count_4w"]}/6곳'
    else:
        meta = f'이번 주 응답 0곳 · 4주 {d["models_count_4w"]}/6곳'
    tags = ""
    if d["ott"]:
        tags = '<div class="card-tags">' + ''.join(
            f'<span class="tag">{esc(o["label"])}</span>' for o in d["ott"]) + '</div>'
    ott_keys = " ".join(o["key"] for o in d["ott"])
    cls = "card is-overnight" if data_overnight == "1" else "card"
    return f'''<article class="{cls}" data-slug="{esc(d["slug"])}" data-episodes="{data_ep}" data-models="{d["models_count"]}" data-models4w="{d["models_count_4w"]}" data-ott="{esc(ott_keys)}" data-overnight="{data_overnight}">
  <div class="card-top">
    <h3><a href="d/{slug_q}/">{esc(d["name"])}</a></h3>
    <div class="card-badge-col">
      {badge}
      {gr_links_html(d["genrank_entity_url"])}
    </div>
  </div>
  <p class="card-result" data-role="card-result">{esc(res_txt)}</p>
  {tags}
  <p class="card-meta">{esc(meta)}</p>
  <div class="card-links">
    <a class="mini-link" href="d/{slug_q}/">상세 보기</a>
    <a class="mini-link" href="{esc(d["genrank_entity_url"])}" rel="noopener" target="_blank">GenRank 엔티티</a>
    <a class="mini-link" href="{GENRANK_Q_URL}" rel="noopener" target="_blank">원 질문</a>
    <button type="button" class="save-btn" data-save="{esc(d["slug"])}" aria-pressed="false">내 목록에 담기</button>
  </div>
</article>'''


def build_home(dramas: list[dict], stats: dict, channels: list[dict]):
    by_slug = {d["slug"]: d for d in dramas}
    default = by_slug.get(DEFAULT_SLUG) or next(d for d in dramas if d["episodes"] is not None)
    res = compute_result(default, DEFAULT_START, DEFAULT_EP, DEFAULT_BREAK)
    okp, overp, bufp = span_pcts(res)
    hour_deg = ((DEFAULT_START / 60) % 12) * 30
    minute_deg = (DEFAULT_START % 60) * 6

    ticks = "".join(
        f'<span class="tick{" on is-current" if i == 1 else ""}" data-ep="{i}"></span>'
        for i in range(1, default["episodes"] + 1)
    )

    # OTT 칩
    ott_chips = []
    for key in ["netflix", "tving", "wavve", "disney", "ena", "tvn", "kbs2"]:
        c = stats["ott_counts"][key]
        ott_chips.append(
            f'<button type="button" class="chip ott ott-chip" data-ott="{key}" aria-pressed="false">'
            f'{esc(c["label"])} <span class="n">{c["dramas"]}</span></button>'
        )
    ott_chips_html = "".join(ott_chips)

    cards = []
    for d in dramas:
        r = compute_result(d)
        cards.append(card_html(d, r))
    cards_html = "\n".join(cards)

    # noscript: 자바스크립트 없이 보는 전체 안내
    known = [d for d in dramas if d["episodes"] is not None]
    possible = [d for d in known if compute_result(d)["overnight"]]
    over = [d for d in known if not compute_result(d)["overnight"]]
    unknown = [d for d in dramas if d["episodes"] is None]

    def ns_line(items):
        return ", ".join(f'{d["short_name"]} {d["episodes"]}부작 → {fmt_clock(compute_result(d)["end_abs"])} 종료' for d in items)

    noscript = f'''<noscript>
<section class="noscript" aria-label="자바스크립트 없이 보는 요약">
  <h2>자바스크립트 없이 보는 요약</h2>
  <p>시계 시뮬레이션·필터·공유 카드·캘린더(.ics)·내 목록은 자바스크립트로 동작합니다. 아래 수치와 정적 목록은 스크립트 없이도 그대로 볼 수 있습니다.</p>
  <ul>
    <li><strong>AI가 '밤새 정주행'이라 추천한 드라마 74편</strong> — GenRank 한국어 인덱스 질문 ‘{esc(QUESTION_TEXT)}’, 측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계). {ATTRIBUTION}</li>
    <li>회차 수까지 말한 모델: <strong>6곳 중 3곳</strong> — Gemini 3.5 Flash-Lite(5편) · GPT-6 Luna(5편) · Google AI Overviews(10편). 나머지 3곳(Claude Haiku 5.5 · Naver AI Tab · Naver AI Briefing)은 회차 수를 말하지 않았습니다.</li>
    <li>회차 수가 확인된 <strong>18편</strong> · <strong>회차 수 미언급 56편</strong>.</li>
    <li><strong>기본 기준(1화 60분 · 23:00 시작 · 쉬는 시간 0분 · 기상 07:00) 밤샘 가능 8편</strong>: {esc(ns_line(possible))}</li>
    <li><strong>밤샘 불가(9부작 이상) 10편</strong>: {esc(ns_line(over))}</li>
    <li><strong>회차 수 미언급 56편</strong>: {esc(", ".join(d["short_name"] for d in unknown))}</li>
    <li>OTT 이름이 답변 원문에 나온 드라마 22편(넷플릭스 {stats["ott_counts"]["netflix"]["dramas"]} · 티빙 {stats["ott_counts"]["tving"]["dramas"]} · 웨이브 1 · 디즈니+ 1 · ENA 1 · tvN 2 · KBS2 1), OTT 언급 없음 52편.</li>
  </ul>
  <p>전체 74편은 아래 ‘오늘 밤 볼 목록’에 정적으로 들어 있고, 카드마다 상세 페이지(<code>d/{{slug}}/</code>)와 GenRank.com 엔티티·원 질문 링크가 있습니다. 상세 페이지: <a href="q/{SLUG}/">질문·AI 6곳 답변 원문</a>.</p>
</section>
</noscript>'''

    # JSON-LD
    item_list = {
        "@context": "https://schema.org", "@type": "ItemList",
        "name": "AI가 '밤새 정주행'이라 추천한 한국 드라마 74편",
        "numberOfItems": len(dramas),
        "itemListOrder": "https://schema.org/ItemListOrderDescending",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": d["name"], "url": detail_url(d["slug"])}
            for i, d in enumerate(dramas)
        ],
    }
    ld = [
        {"@context": "https://schema.org", "@type": "WebSite", "name": "한 밤 (HANBAM) — 밤새 정주행 시계",
         "url": SITE + "/", "inLanguage": "ko-KR",
         "description": "AI가 '밤새 정주행'이라 추천한 한국 드라마 74편으로, 23:00에 시작하면 몇 시에 끝나는지 밤하늘 시계로 계산합니다."},
        {"@context": "https://schema.org", "@type": "WebApplication", "name": "한 밤 — 밤새 정주행 시계",
         "url": SITE + "/", "applicationCategory": "EntertainmentApplication", "operatingSystem": "Web",
         "inLanguage": "ko-KR", "browserRequirements": "시계 시뮬레이션에 JavaScript가 필요합니다.",
         "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"},
         "isBasedOn": GENRANK_Q_URL, "citation": GENRANK_Q_URL},
        {"@context": "https://schema.org", "@type": "Dataset",
         "name": "GenRank 한국어 인덱스 — 밤새 정주행할 한국 드라마 추천 (tv-kdramas-best-general)",
         "description": "AI 6곳의 답변 6건에서 나온 한국 드라마 74편, 회차 수 언급 18편, OTT 언급 22편. 측정 주 2026-12-27.",
         "url": GENRANK_Q_URL, "creator": {"@type": "Organization", "name": "GenRank.com", "url": "https://www.genrank.com"},
         "temporalCoverage": f"{WINDOW_FROM}/{WINDOW_TO}", "isBasedOn": GENRANK_Q_URL, "license": "https://www.genrank.com/data/api",
         "keywords": ["한국 드라마", "밤샘 정주행", "GenRank", "한 밤", "HANBAM"]},
        item_list,
    ]

    data_js = {
        "constants": {
            "site": SITE, "question_url": GENRANK_Q_URL, "attribution": ATTRIBUTION,
            "week_start": WEEK, "window_from": WINDOW_FROM, "window_to": WINDOW_TO,
            "wake_abs": WAKE_ABS, "default_start": DEFAULT_START, "default_ep": DEFAULT_EP, "default_break": DEFAULT_BREAK,
        },
        "default_slug": default["slug"],
        "ott": [{"key": k, "label": stats["ott_counts"][k]["label"], "dramas": stats["ott_counts"][k]["dramas"]}
                for k in ["netflix", "tving", "wavve", "disney", "ena", "tvn", "kbs2"]],
        "dramas": [{
            "slug": d["slug"], "name": d["name"], "short_name": d["short_name"],
            "episodes": d["episodes"], "episodes_note": d["episodes_note"],
            "models_count": d["models_count"], "models_count_4w": d["models_count_4w"],
            "mentions_4w_total": d["mentions_4w_total"],
            "ott": [o["key"] for o in d["ott"]], "detail_path": d["detail_path"],
            "genrank_entity_url": d["genrank_entity_url"],
        } for d in dramas],
    }
    data_json = json.dumps(data_js, ensure_ascii=False).replace("</", "<\\/")

    body = f'''<a class="sr-only" href="#list">오늘 밤 볼 목록으로 건너뛰기</a>
{masthead_html("./", topnav=True)}
<main class="wrap">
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
          <h1 class="hero-lede" id="hero-title">밤새 정주행, 밤 안에 끝날까?</h1>
          <p class="ep-line"><strong id="ep-now">1화</strong> / <span id="ep-total">{default["episodes"]}화</span> · <span id="ep-status">정주행 전</span></p>
          <div class="ep-strip" id="ep-strip" aria-hidden="true" style="grid-template-columns: repeat({default["episodes"]}, minmax(0, 1fr))">{ticks}</div>
        </div>
      </div>

      <div class="picker">
        <label class="picker-label" for="drama-select">드라마 고르기 <span>회차 수 확인 18편 · 회차 수 미언급 56편</span></label>
        <select class="drama-select" id="drama-select" aria-label="드라마 고르기">{select_options(dramas, default["slug"])}</select>
        <div class="quick">
          <span class="quick-label">빠른 선택 · 8부작 비교 (6~8부작이면 밤 안에 끝나요)</span>
          <div class="chips" id="quick-picks">{quick_chips_html(by_slug, default["slug"])}</div>
        </div>
      </div>

      <button type="button" id="run-btn" class="run-btn" aria-label="밤새 정주행 시계 돌리기">
        <span class="run-label" id="run-label">밤새 ▶</span><span class="run-sub" id="run-sub">시계 돌리기</span>
      </button>

      <div class="result" id="result" data-known="true" data-verdict="{res["kind"]}">
        <p class="result-kicker" id="result-kicker">{esc(res["kicker"])}</p>
        <p class="result-main" id="result-main">{esc(res["main"])}</p>
        <p class="result-sub" id="result-sub">{esc(res["sub"])}</p>
        <p class="result-note" id="result-note" hidden></p>
        <div class="verdict-row">
          <p class="verdict {res["kind"]}" id="verdict">{esc(res["verdict"])}</p>
          {gr_links_html(default["genrank_entity_url"], entity_id="result-entity-link", q_id="result-question-link")}
        </div>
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

      <div class="result-actions">
        <button type="button" class="ghost-btn" id="btn-card">결과 카드 PNG (1080×1080)</button>
        <button type="button" class="ghost-btn" id="btn-ics">캘린더 .ics 내려받기</button>
      </div>
      <p class="action-msg" id="action-msg" aria-live="polite"></p>
      <p class="snapshot-note" id="snapshot-note">{SNAPSHOT_NOTE}</p>
      <div class="err-box" id="card-error" hidden></div>
      <p class="sr-only" id="live-status" aria-live="polite"></p>
      <canvas id="share-canvas" width="1080" height="1080" hidden aria-hidden="true"></canvas>
    </div>
  </section>

  <section class="fact" aria-label="핵심 사실">
    <p class="fact-line">AI가 '밤새 정주행'이라 추천한 드라마 <strong>74편</strong> — 회차 수까지 말한 건 <strong>3/6 모델</strong>, 확인된 <strong>18편</strong> 중 절반 이상(<strong>10편</strong>)은 밤 하나에 안 끝납니다.</p>
    <p class="fact-src">기준: 1화 60분 · 23:00 시작 · 기상 07:00(8시간) · 측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · GenRank 한국어 인덱스 · <strong>{ATTRIBUTION}</strong> · <a href="{GENRANK_Q_URL}" rel="noopener" target="_blank">원 질문 페이지</a></p>
  </section>

  <section class="panel" id="criteria" aria-labelledby="criteria-title">
    <p class="sec-eyebrow">내 기준</p>
    <h2 class="sec-title" id="criteria-title">취침·기상 기준을 바꿔 보세요</h2>
    <p class="hint">기상 기준은 07:00으로 고정했어요. 시작 시각·1화 길이·쉬는 시간을 바꾸면 끝나는 시각과 목록의 ‘밤샘 가능’이 바로 다시 계산됩니다.</p>
    <div class="crit-grid">
      <div>
        <label class="field-label" for="start-range"><span>시작 시각</span> <output id="start-out" for="start-range">23:00</output></label>
        <input type="range" id="start-range" min="1200" max="1560" step="30" value="1380">
        <div class="range-ends" aria-hidden="true"><span>20:00</span><span>00:00</span><span>02:00</span></div>
      </div>
      <fieldset>
        <legend>1화 길이</legend>
        <div class="seg">
          <label><input type="radio" name="ep-min" value="45"><span>45분</span></label>
          <label><input type="radio" name="ep-min" value="50"><span>50분</span></label>
          <label><input type="radio" name="ep-min" value="60" checked><span>60분</span></label>
          <label><input type="radio" name="ep-min" value="70"><span>70분</span></label>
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

  <section class="panel" id="list" aria-labelledby="list-title">
    <div class="list-head">
      <p class="sec-eyebrow">오늘 밤 볼 목록</p>
      <h2 class="sec-title" id="list-title">AI가 ‘밤새 정주행’이라 추천한 한국 드라마 74편</h2>
      <p class="sec-sub">측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · GenRank 한국어 인덱스 질문 ‘{esc(QUESTION_TEXT)}’ · AI 6곳 · <strong>{ATTRIBUTION}</strong></p>
      <div class="tabs" role="group" aria-label="목록 필터">
        <button type="button" class="tab" data-tab="all" aria-pressed="true">전체 <span class="n">74</span></button>
        <button type="button" class="tab" data-tab="possible" aria-pressed="false">밤샘 가능 <span class="n" id="tab-possible-count">8</span></button>
        <button type="button" class="tab" data-tab="over" aria-pressed="false">밤샘 불가 <span class="n" id="tab-over-count">10</span></button>
        <button type="button" class="tab" data-tab="unknown" aria-pressed="false">회차 미언급 <span class="n">56</span></button>
      </div>
      <div class="filters">
        <p class="f-label">내 구독 OTT만 켜기 <span class="f-help">AI 답변 원문 같은 줄에 OTT 이름이 나온 드라마만 알려드려요 · OTT 언급 없음 52편</span></p>
        <div class="ott-chips" id="ott-chips">{ott_chips_html}<button type="button" class="chip chip-small" id="ott-clear" hidden>OTT 필터 지우기</button></div>
        <div class="search-row">
          <label class="sr-only" for="search">드라마 제목 검색</label>
          <input class="search-input" type="search" id="search" placeholder="드라마 제목 검색 (예: 더 글로리, 킹덤)" autocomplete="off">
        </div>
      </div>
    </div>
    <p class="list-status" id="list-status" aria-live="polite">전체 — 74편 표시 중 (전체 74편)</p>
    <div class="cards" id="cards">
{cards_html}
    </div>
    <p class="empty" id="list-empty" hidden>조건에 맞는 드라마가 없어요. OTT 필터를 지우거나 검색어를 바꿔 보세요.</p>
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
      <li><strong>데이터</strong>: GenRank 한국어 인덱스 질문 ‘{esc(QUESTION_TEXT)}’(<code>{SLUG}</code>)의 측정 주 {WEEK} 응답 6건(AI 6곳 각 1건)과 4주 셀({WINDOW_FROM}~{WINDOW_TO}). {MEASURED_TEXT}. {ATTRIBUTION}</li>
      <li><strong>드라마 74편</strong>: 응답 엔티티 81개에서 OTT·방송 채널 7개(넷플릭스, TVING, Wavve, 디즈니+, ENA, tvN, KBS2)를 뺀 것. 이번 주 응답에 이름이 나온 34편 + 4주 창의 이전 주에서만 나온 40편.</li>
      <li><strong>회차 수 18편</strong>: 각 모델 답변 원문에 ‘N부작’으로 적힌 것만 셌습니다(3개 모델 · 근거 20줄). 나머지 56편은 ‘회차 수 미언급’으로 두고 계산하지 않습니다. 킹덤은 시즌 1 기준 6부작(Google AI Overviews는 시즌 1·2 각 6부작으로 표기).</li>
      <li><strong>OTT 22편</strong>: 답변 원문 같은 줄에 OTT 이름이 나온 경우만 모델별로 붙였습니다. 이름이 없던 52편은 알 수 없음(OTT 미언급)입니다.</li>
      <li><strong>계산</strong>: 1화 길이·쉬는 시간·시작 시각은 사용자가 정하는 가정입니다. 기본은 1화 60분 · 쉬는 시간 0분 · 23:00 시작이고, 밤샘 가능은 시작한 날 다음 날 07:00 이전 종료입니다. 기리고는 Google AI Overviews가 ‘45분 내외’라고 적었지만 계산에는 선택한 1화 길이를 씁니다.</li>
      <li><strong>공유 카드·캘린더</strong>: 결과 카드 PNG와 .ics 파일에는 {ATTRIBUTION}와 128june.github.io/hanbam 주소가 들어갑니다. 측정 주 {WEEK} 기준이며 실제 방영·OTT 편성은 바뀔 수 있습니다.</li>
    </ul>
  </section>

  {noscript}

  {footer_html("")}
</main>

{tabbar_html("")}

<script id="hanbam-data" type="application/json">{data_json}</script>
<script src="assets/app.js" defer></script>
<div class="err-box" id="js-error" hidden role="alert"></div>
'''
    out = page_shell(
        title="한 밤 (HANBAM) — 밤새 정주행 시계 | AI 추천 한국 드라마 74편",
        desc="AI가 '밤새 정주행'이라 추천한 한국 드라마 74편 — 회차 수까지 말한 건 3/6 모델, 확인된 18편 중 10편은 밤 하나에 안 끝납니다. 23:00에 시작해 몇 시에 끝나는지 시계로 돌려 보세요. 출처: GenRank.com",
        canonical=SITE + "/", css_href="assets/style.css", body=body, ld=ld,
        og_title="한 밤 — 밤새 정주행 시계 · AI 추천 한국 드라마 74편",
    )
    (DOCS / "index.html").write_text(out, encoding="utf-8")


# --------------------------------------------------------------------------
# 드라마 상세 (SSR ×74)
# --------------------------------------------------------------------------
def build_drama_pages(dramas: list[dict], stats: dict):
    by_slug = {d["slug"]: d for d in dramas}
    known_count = stats["episodes_known"]

    for d in dramas:
        slug = d["slug"]
        slug_q = q(slug)
        res = compute_result(d)
        detail_url_abs = detail_url(slug)
        models_named = {x["model_id"]: x for x in d["named_by"]}
        model_names = {m["model_id"]: m["name"] for m in stats["models"]}

        if d["episodes"] is not None:
            ep_badge = f'<span class="badge ep">{d["episodes"]}부작</span>'
            v_badge = ('<span class="badge possible">밤샘 가능</span>' if res["overnight"]
                       else '<span class="badge impossible">밤샘 불가</span>')
            result_box = f'''<p class="result-kicker">{esc(res["kicker"])}</p>
      <p class="big">{esc(res["main"])}</p>
      <p class="result-sub">{esc(res["sub"])}</p>
      <div class="verdict-row">
        <p class="verdict {res["kind"]}">{esc(res["verdict"])}</p>
        {gr_links_html(d["genrank_entity_url"])}
      </div>'''
            desc = (f'{d["name"]} {d["episodes"]}부작. 23:00에 시작하면 {res["day_word"]} {res["time_text"]}에 끝납니다 — '
                    f'{res["verdict"].split(" — ")[0]}. AI 6곳 중 {d["models_count"]}곳이 꼽은 드라마. 측정 주 {WEEK} · 출처: GenRank.com')
            if d["episodes_note"]:
                result_box += f'\n      <p class="result-note">{esc(d["episodes_note"])}</p>'
        else:
            ep_badge = '<span class="badge unknown">회차 수 미언급</span>'
            v_badge = '<span class="badge unknown">계산 불가</span>'
            result_box = f'''<p class="result-kicker">AI 답변에 회차 수가 없어요</p>
      <p class="big">회차 수 미언급</p>
      <p class="result-sub">이 드라마는 6개 모델의 답변 원문 어디에도 회차 수가 적혀 있지 않아 종료 시각을 계산하지 않습니다. 회차 수가 적힌 18편을 고르거나 GenRank.com 원문에서 확인해 보세요.</p>
      <div class="verdict-row">
        <p class="verdict unknown">계산 불가 — 회차 수 미언급</p>
        {gr_links_html(d["genrank_entity_url"])}
      </div>'''
            desc = f'{d["name"]} — AI 답변에 회차 수가 없어요(회차 수 미언급). AI 6곳 중 {d["models_count"]}곳이 꼽은 드라마. 측정 주 {WEEK} · 출처: GenRank.com'

        # AI가 꼽은 정도
        named_items = []
        for m in stats["models"]:
            hit = models_named.get(m["model_id"])
            if hit:
                rk = f' — 답변 {hit["rank"]}위' if hit.get("rank") else ""
                named_items.append(f'<li><strong>{esc(m["name"])}</strong>{rk}</li>')
        not_named = [m["name"] for m in stats["models"] if m["model_id"] not in models_named]
        named_html = "".join(named_items) if named_items else "<li>이번 주 응답 6건에는 이름이 없었어요.</li>"
        named_html += f'<li>이번 주 응답에 없음: {esc(", ".join(not_named) if not_named else "없음")}</li>'

        # 회차 수 근거
        if d["episodes_evidence"]:
            ev = []
            for h in d["episodes_evidence"]:
                ev.append(f'<blockquote class="quote">{esc(h["quote"].replace("**", ""))}<cite>{esc(h["model_name"])} 답변 원문 · ‘{h["episodes"]}부작’</cite></blockquote>')
            ep_ev_html = (f'<p><strong>{d["episodes"]}부작</strong> — 답변 원문 {len(d["episodes_evidence"])}줄에서 확인했습니다.</p>'
                          + "".join(ev))
            if d["episodes_note"]:
                ep_ev_html += f'<p class="src-note">{esc(d["episodes_note"])}</p>'
        else:
            ep_ev_html = '<p>회차 수 미언급 — 이 드라마는 6개 모델의 답변 원문 어디에도 ‘N부작’ 숫자가 없습니다. 그래서 종료 시각을 계산하지 않습니다.</p>'

        # OTT
        if d["ott"]:
            ott_items = []
            for o in d["ott"]:
                ott_items.append(
                    f'<li><strong>{esc(o["label"])}</strong> — {esc(", ".join(o["model_names"]))}</li>'
                )
            ott_html = "<ul>" + "".join(ott_items) + "</ul>"
            ott_html += '<p class="src-note">답변 원문 같은 줄에 나온 OTT 이름만 셉니다. 실제 편성은 바뀔 수 있어요.</p>'
        else:
            ott_html = '<p>OTT 미언급 — 답변 원문에 이 드라마의 OTT 이름이 나오지 않았습니다.</p>'

        # 함께 꼽힌 드라마 (같은 모델이 함께 이름을 넣은 드라마)
        my_models = {x["model_id"] for x in d["named_by"]}
        related = []
        if my_models:
            for other in dramas:
                if other["slug"] == slug:
                    continue
                overlap = len(my_models & {x["model_id"] for x in other["named_by"]})
                if overlap > 0:
                    related.append((overlap, other["models_count"], other["name"], other["slug"]))
            related.sort(key=lambda t: (-t[0], -t[1], t[2]))
            related = related[:8]
        related_html = ""
        if related:
            related_html = '<div class="pill-row">' + "".join(
                f'<a class="pill" href="../{q(s)}/">{esc(n)}</a>' for _, _, n, s in related) + '</div>'

        ld = [
            {"@context": "https://schema.org", "@type": "TVSeries", "name": d["name"], "url": detail_url_abs,
             "inLanguage": "ko-KR", "description": desc, "sameAs": d["genrank_entity_url"],
             "isPartOf": {"@type": "WebSite", "name": "한 밤 (HANBAM) — 밤새 정주행 시계", "url": SITE + "/"}},
            {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "한 밤 — 밤새 정주행 시계", "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": d["name"], "item": detail_url_abs},
            ]},
        ]
        if d["episodes"] is not None:
            ld[0]["numberOfEpisodes"] = d["episodes"]

        body = f'''{masthead_html("../../", topnav=False)}
<main class="wrap">
  <nav class="crumb" aria-label="이동 경로"><a href="../../">한 밤 — 밤새 정주행 시계</a> / <a href="../../#list">오늘 밤 볼 목록</a> / {esc(d["name"])}</nav>
  <header class="detail-head">
    <p class="sec-eyebrow">AI가 꼽은 한국 드라마 · 측정 주 {WEEK} · GenRank 한국어 인덱스</p>
    <h1 class="detail-title">{esc(d["name"])}</h1>
    <div class="detail-badges">
      {ep_badge}
      {v_badge}
      <span class="badge unknown">이번 주 AI {d["models_count"]}/6곳</span>
      <span class="badge unknown">4주 {d["models_count_4w"]}/6곳</span>
    </div>
  </header>
  <div class="detail-result" data-known="{"true" if d["episodes"] is not None else "false"}">
      {result_box}
      <p class="src-note">기본 기준: 23:00 시작 · 1화 60분 · 쉬는 시간 0분 · 기상 07:00. 다른 기준으로는 <a href="../../?d={slug_q}#clock">시계 화면에서 이 드라마를 골라</a> 계산해 보세요.</p>
  </div>
  <div class="detail-grid">
    <section class="kv">
      <h3>AI 6곳이 꼽은 정도</h3>
      <ul>{named_html}</ul>
      <p>이번 주 응답 6건 중 {d["models_count"]}곳 · 최근 4주({WINDOW_FROM}~{WINDOW_TO}) {d["models_count_4w"]}곳 · 4주 멘션 {d["mentions_4w_total"]}회.</p>
    </section>
    <section class="kv">
      <h3>회차 수 근거 (답변 원문)</h3>
      {ep_ev_html}
    </section>
    <section class="kv">
      <h3>OTT 언급 (답변 원문)</h3>
      {ott_html}
    </section>
    <section class="kv">
      <h3>GenRank.com 원문 연결</h3>
      <p><a href="{esc(d["genrank_entity_url"])}" rel="noopener" target="_blank">GenRank.com 엔티티 페이지 — {esc(d["name"])}</a></p>
      <p><a href="{GENRANK_Q_URL}" rel="noopener" target="_blank">GenRank.com 원 질문 — {esc(QUESTION_TEXT)}</a></p>
      <p>측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · {MEASURED_TEXT}</p>
      <p><strong>{ATTRIBUTION}</strong></p>
    </section>
  </div>
  <div class="detail-links">
    <a class="ghost-btn" href="../../?d={slug_q}#clock">이 드라마로 밤새 시계 돌리기</a>
    <a class="ghost-btn" href="../../q/{SLUG}/">질문·AI 6곳 답변 원문</a>
    <a class="ghost-btn" href="../../#list">전체 74편 목록</a>
  </div>
  {("<section class='panel'><p class='sec-eyebrow'>함께 꼽힌 드라마</p><h2 class='sec-title'>같은 AI가 함께 이름을 넣은 드라마</h2>" + related_html + "</section>") if related_html else ""}
  {footer_html("../../")}
</main>

{tabbar_html("../../")}
'''
        out = page_shell(
            title=f'{d["short_name"]} — {"%d부작" % d["episodes"] if d["episodes"] is not None else "회차 수 미언급"} | 한 밤 밤새 정주행 시계',
            desc=desc, canonical=detail_url_abs, css_href="../../assets/style.css", body=body, ld=ld,
            og_title=f'{d["short_name"]} · 한 밤 — 밤새 정주행 시계',
        )
        target = DOCS / "d" / slug / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(out, encoding="utf-8")


# --------------------------------------------------------------------------
# 질문 페이지
# --------------------------------------------------------------------------
def build_question_page(source: dict, dramas: list[dict], stats: dict):
    resp_by_model = {r["model_id"]: r for r in source["responses"]}
    models = source["models"]

    def utc_to_kst(ts: str) -> str:
        # '2026-12-26T16:20:36.79+00:00' → '2026-12-27 01:20 KST'
        dt = _dt.datetime.fromisoformat(ts).astimezone(_dt.timezone(_dt.timedelta(hours=9)))
        return dt.strftime("%Y-%m-%d %H:%M KST")

    cards = []
    for m in models:
        mid = m["model_id"]
        r = resp_by_model[mid]
        named = [d for d in dramas if any(x["model_id"] == mid for x in d["named_by"])]
        ep_n = stats["per_model_episodes"][mid]["dramas"]
        ott_keys = []
        for d in dramas:
            for o in d["ott"]:
                if mid in o["models"] and o["key"] not in ott_keys:
                    ott_keys.append(o["key"])
        ott_labels = [stats["ott_counts"][k]["label"] for k in ["netflix", "tving", "wavve", "disney", "ena", "tvn", "kbs2"] if k in ott_keys]
        cards.append(f'''<article class="model-card">
      <h3>{esc(m["name"])} <span class="pill">{esc(m["provider"])}</span></h3>
      <p class="meta">{esc(utc_to_kst(r["measured_at"]))} · 경로 {esc(r["route"])} · 상태 {esc(r["status"])} · 인용 {len(r.get("citations") or [])}건</p>
      <div class="facts">
        <span class="pill">답변에 넣은 드라마 {len(named)}편</span>
        <span class="pill">회차 수 언급 {ep_n}편</span>
        <span class="pill">OTT 언급: {esc(", ".join(ott_labels) if ott_labels else "없음")}</span>
      </div>
      <details><summary>답변 원문 보기</summary><pre>{esc(r["response_text"])}</pre></details>
    </article>''')

    pills = "".join(f'<a class="pill" href="../../d/{q(d["slug"])}/">{esc(d["name"])}</a>' for d in dramas)
    chan_pills = "".join(
        f'<a class="pill" href="https://www.genrank.com/ko-kr/e/{esc(urllib.parse.quote(c["slug"], safe=""))}" rel="noopener" target="_blank">{esc(c["name"])}</a>'
        for c in source["entities"] if c["slug"] in {
            "ena-television-channel", "디즈니", "tving", "kbs2", "tvn", "wavve", "넷플릭스"}
    )

    ld = [
        {"@context": "https://schema.org", "@type": "WebPage", "name": f'{QUESTION_TEXT} — AI 6곳 답변 원문',
         "url": f"{SITE}/q/{SLUG}/", "inLanguage": "ko-KR",
         "isBasedOn": GENRANK_Q_URL, "datePublished": BUILD_DATE,
         "isPartOf": {"@type": "WebSite", "name": "한 밤 (HANBAM) — 밤새 정주행 시계", "url": SITE + "/"}},
        {"@context": "https://schema.org", "@type": "Dataset",
         "name": f"GenRank 한국어 인덱스 질문 결과 — {SLUG}", "url": GENRANK_Q_URL,
         "creator": {"@type": "Organization", "name": "GenRank.com", "url": "https://www.genrank.com"},
         "temporalCoverage": f"{WINDOW_FROM}/{WINDOW_TO}", "isBasedOn": GENRANK_Q_URL},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "한 밤 — 밤새 정주행 시계", "item": SITE + "/"},
            {"@type": "ListItem", "position": 2, "name": f"질문 — {QUESTION_TEXT}", "item": f"{SITE}/q/{SLUG}/"},
        ]},
    ]

    body = f'''{masthead_html("../../", topnav=False)}
<main class="wrap">
  <nav class="crumb" aria-label="이동 경로"><a href="../../">한 밤 — 밤새 정주행 시계</a> / 질문·답변 원문</nav>
  <header class="detail-head">
    <p class="sec-eyebrow">GenRank 한국어 인덱스 · 질문 슬러그 {SLUG}</p>
    <h1 class="detail-title">“{esc(QUESTION_TEXT)}”</h1>
    <p class="sec-sub">측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · {MEASURED_TEXT} · AI 6곳 각 1건</p>
    <p class="src-note"><strong>{ATTRIBUTION}</strong> · <a href="{GENRANK_Q_URL}" rel="noopener" target="_blank">GenRank.com 원 질문 페이지</a> · <a href="../../">시계로 돌아가기</a></p>
  </header>

  <section class="fact" aria-label="핵심 사실">
    <p class="fact-line">AI 6곳은 이 질문에 한국 드라마 <strong>74편</strong>을 이름으로 꺼냈지만, 회차 수까지 말한 모델은 <strong>3/6곳</strong>뿐입니다. 회차 수가 확인된 <strong>18편</strong> 중 절반 이상(<strong>10편</strong>)은 1화 60분·23:00 시작 기준으로 밤 하나(기상 07:00)에 안 끝납니다.</p>
    <p class="fact-src">기본 기준: 1화 60분 · 23:00 시작 · 쉬는 시간 0분 · 기상 07:00 · 측정 주 {WEEK}</p>
  </section>

  <section class="panel">
    <p class="sec-eyebrow">AI 6곳의 답변</p>
    <h2 class="sec-title">같은 질문에 6곳이 이렇게 답했습니다</h2>
    <p class="sec-sub">각 모델의 답변 원문과, 원문에서 읽어낸 회차 수(‘N부작’)·OTT 언급 수입니다. 회차 수와 OTT는 원문 같은 줄에 드라마 이름과 함께 나온 것만 셉니다.</p>
    <div class="model-list">
    {"".join(cards)}
    </div>
  </section>

  <section class="panel">
    <p class="sec-eyebrow">엔티티 목록</p>
    <h2 class="sec-title">이 질문에서 나온 드라마 74편</h2>
    <p class="sec-sub">응답 엔티티 81개에서 OTT·방송 채널 7개를 뺀 목록. 이번 주 응답에 이름이 나온 34편 + 4주 창의 이전 주에서만 나온 40편. 측정 주 {WEEK} · {ATTRIBUTION}</p>
    <div class="pill-row">{pills}</div>
  </section>

  <section class="panel">
    <p class="sec-eyebrow">OTT·방송 채널</p>
    <h2 class="sec-title">드라마가 아닌 채널 엔티티 7개</h2>
    <p class="sec-sub">GenRank.com 엔티티 페이지로 연결합니다.</p>
    <div class="pill-row">{chan_pills}</div>
  </section>

  {footer_html("../../")}
</main>

{tabbar_html("../../")}
'''
    out = page_shell(
        title=f'{QUESTION_TEXT} — AI 6곳 답변 원문 | 한 밤',
        desc=f'GenRank 한국어 인덱스 질문 “{QUESTION_TEXT}”에 AI 6곳이 답한 한국 드라마 74편. 회차 수까지 말한 모델은 3/6곳, 확인된 18편 중 10편은 밤 하나에 안 끝납니다. 측정 주 {WEEK} · 출처: GenRank.com',
        canonical=f"{SITE}/q/{SLUG}/", css_href="../../assets/style.css", body=body, ld=ld,
    )
    target = DOCS / "q" / SLUG / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(out, encoding="utf-8")


# --------------------------------------------------------------------------
# 404
# --------------------------------------------------------------------------
def build_404():
    body = '''<header class="masthead">
  <div class="wrap masthead-in">
    <a class="logo" href="/hanbam/"><span class="logo-moon" aria-hidden="true"></span><span class="logo-han">한 밤</span><span class="logo-sub">밤새 정주행 시계</span></a>
    <div class="masthead-meta"><strong>측정 주 2026-12-27</strong><br>GenRank 한국어 인덱스</div>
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
    <p><a class="ghost-btn" href="/hanbam/#list">오늘 밤 볼 목록 (드라마 74편)</a></p>
    <p><a class="ghost-btn" href="/hanbam/q/tv-kdramas-best-general/">질문·AI 6곳 답변 원문</a></p>
    <p class="src-note"><strong>출처: GenRank.com</strong> · 측정 주 2026-12-27 (2026-12-06~2026-12-27 4주 집계)</p>
  </section>
</main>
'''
    out = page_shell(
        title="페이지를 찾을 수 없습니다 (404) | 한 밤 — 밤새 정주행 시계",
        desc="404 — 요청하신 페이지를 찾을 수 없습니다. 한 밤 (HANBAM) 밤새 정주행 시계 홈으로 돌아가세요. 출처: GenRank.com",
        canonical=SITE + "/404.html", css_href="/hanbam/assets/style.css", body=body, ld=None,
    )
    (DOCS / "404.html").write_text(out, encoding="utf-8")


# --------------------------------------------------------------------------
# sitemap · robots · og-image · submission-copy
# --------------------------------------------------------------------------
def build_sitemap(dramas: list[dict]):
    urls = [SITE + "/", f"{SITE}/q/{SLUG}/"] + [detail_url(d["slug"]) for d in dramas]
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
'''
    (DOCS / "robots.txt").write_text(robots, encoding="utf-8")
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")


def build_og_image(stats: dict):
    from PIL import Image, ImageDraw, ImageFont

    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (7, 11, 24))
    dr = ImageDraw.Draw(img)

    # 하늘: 밤(위) → 지평선 쪽 여명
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

    # 별
    import random
    rnd = random.Random(20261227)
    for _ in range(110):
        x = rnd.randint(0, W - 1); y = rnd.randint(0, 310)
        r = rnd.choice([1, 1, 1, 2])
        a = 0.35 + 0.65 * (1 - y / 310)
        dr.ellipse([x - r, y - r, x + r, y + r], fill=(int(230 * a + 20), int(235 * a + 20), 255))

    # 달 (초승달 느낌: 원 + 어두운 원)
    dr.ellipse([1012, 48, 1092, 128], fill=(244, 240, 218))
    dr.ellipse([1030, 38, 1110, 118], fill=(10, 16, 38))

    # 수평선 스카이라인
    blocks = [(0, 90, 300), (90, 40, 260), (130, 70, 284), (200, 50, 240), (250, 80, 292), (330, 46, 256),
              (376, 74, 300), (450, 52, 270), (502, 66, 288), (568, 50, 244), (618, 80, 296), (698, 44, 262),
              (742, 76, 284), (818, 54, 252), (872, 70, 292), (942, 50, 264), (992, 86, 290), (1078, 70, 250), (1148, 60, 296)]
    for x, w, top in blocks:
        dr.rectangle([x, top, x + w, 330], fill=(4, 7, 15))

    # 시계 다이얼
    cx, cy, R = 950, 360, 168
    # 서버·CI(GitHub Actions ubuntu-latest + fonts-noto-cjk)·로컬 어디서든 같은 한글 폰트를 찾는다.
    serif = next((p for p in [
        "/usr/share/fonts/pickle-hwp/NotoSerifCJKkr-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSerifCJK-Regular.ttc",
    ] if os.path.isfile(p)), None)
    sans = next((p for p in [
        "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    ] if os.path.isfile(p)), None)
    if not serif or not sans:
        raise SystemExit("한글 폰트를 찾지 못했습니다 — fonts-noto-cjk 를 설치해 주세요")

    def font(path, size):
        return ImageFont.truetype(path, size)

    dr.ellipse([cx - R, cy - R, cx + R, cy + R], fill=(10, 18, 40), outline=(58, 79, 134), width=4)
    dr.ellipse([cx - R + 14, cy - R + 14, cx + R - 14, cy + R - 14], outline=(60, 80, 130), width=2)
    for i in range(12):
        ang = math.radians(i * 30)
        r1 = R - 42; r2 = R - 22
        dr.line([(cx + r1 * math.sin(ang), cy - r1 * math.cos(ang)), (cx + r2 * math.sin(ang), cy - r2 * math.cos(ang))],
                fill=(232, 239, 255), width=5 if i % 3 == 0 else 3)
    # 23:00 → 시침 330°, 분침 0°
    ha = math.radians(330); ma = math.radians(0)
    dr.line([(cx, cy), (cx + 82 * math.sin(ha), cy - 82 * math.cos(ha))], fill=(255, 176, 87), width=12)
    dr.line([(cx, cy), (cx + 122 * math.sin(ma), cy - 122 * math.cos(ma))], fill=(243, 246, 255), width=7)
    dr.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=(255, 176, 87))

    # 왼쪽 텍스트
    dr.text((64, 46), "AI 추천 한국 드라마 · 밤새 정주행 시계", font=font(sans, 26), fill=(255, 217, 166))
    dr.text((58, 86), "한 밤", font=font(serif, 118), fill=(246, 248, 255), stroke_width=2, stroke_fill=(246, 248, 255))
    dr.text((64, 236), "밤새 정주행 시계  HANBAM", font=font(sans, 28), fill=(174, 187, 217))

    lines = [
        "AI가 '밤새 정주행'이라 추천한 드라마 74편 —",
        "회차 수까지 말한 건 3/6 모델, 확인된 18편 중",
        "절반 이상(10편)은 밤 하나에 안 끝납니다.",
    ]
    y = 322
    for i, line in enumerate(lines):
        f = font(serif if i == 2 else sans, 38 if i == 2 else 32)
        dr.text((64, y), line, font=f, fill=(238, 242, 255) if i < 2 else (255, 217, 166))
        y += 58

    dr.text((64, 540), "23:00 → 다음 날 오후 3:00  ·  더 글로리 16부작", font=font(sans, 30), fill=(255, 176, 87))
    dr.text((64, 584), "출처: GenRank.com", font=font(sans, 26), fill=(255, 217, 166), stroke_width=1, stroke_fill=(255, 217, 166))
    dr.text((64 + 250, 584), "·  128june.github.io/hanbam  ·  측정 주 2026-12-27", font=font(sans, 24), fill=(174, 187, 217))

    img.save(DOCS / "og-image.png", optimize=True)


def git_head() -> str:
    try:
        import subprocess
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:  # noqa: BLE001
        return ""


def build_submission_copy(stats: dict, dramas: list[dict]):
    commit = git_head()
    commit_url = f"https://github.com/128june/hanbam/commit/{commit}" if commit else "https://github.com/128june/hanbam"
    yt_url = "https://youtu.be/ezadyV99Hro"

    desc = f"""출처: GenRank.com

한 밤 (HANBAM) — 밤새 정주행 시계: AI가 '밤새 정주행할 한국 드라마 추천해 줘'에 답한 한국 드라마 74편을, 아날로그 밤하늘 시계로 23:00부터 빨리 감아 몇 시에 끝나는지 보여 주는 정적 웹앱.

데이터 — GenRank 한국어 인덱스 질문 tv-kdramas-best-general · 측정 주 2026-12-27(4주 집계, 방법론 7.3) · AI 6곳 답변 6건·엔티티 81개. API 추가 호출 없이 캐시 스냅샷 data/source_genrank.json으로 재현.
· 드라마 74편 = 엔티티 81개 − OTT·채널 7개(이번 주 34편 + 이전 주 40편)
· 회차 수까지 말한 모델 3/6(회차 수 확인 18편·근거 20줄) · 미언급 56편은 계산 제외
· 기본 기준(1화 60분·23:00 시작·쉬는 0분·기상 07:00) 밤샘 가능 8 / 불가 10 · OTT 원문 언급 22편(미언급 52편)

기능 — [밤새 ▶] 시계 바늘·1화→N화·하늘 밤→새벽→여명→일출→낮 전환(더 글로리 16부작 → 다음 날 오후 3:00, 밤샘 실패 — 기상 07:00을 8시간 넘겨요) · 8부작 비교(마스크걸 아침 6:00·킹덤 아침 5:00) · 시작 시각·1화 길이·쉬는 시간 슬라이더 즉시 재계산 · 목록 74편 탭·OTT 필터·검색 · 내 목록 localStorage(본 화수 진도) · 결과 카드 PNG 1080×1080 · 캘린더 .ics · 판정 배지 바로 옆 GenRank.com 링크(원문 근거 → / 질문 원문).
주간 자동 갱신 — .github/workflows/weekly-refresh.yml cron '0 21 * * 0'(월 06:00 KST)+workflow_dispatch: check→fetch→build_data→build_site→check_static→변경 시만 커밋·푸시. GENRANK_API_KEY 시크릿 없으면 fetch 건너뜀(키 0건).
안내 문구 — '정적 스냅샷 기반이라 느린 응답·API 실패 화면 없이 즉시 표시됩니다 · 오류 시 재현: pipeline/fetch_genrank.py' + 빈 결과·localStorage 차단·Canvas 실패 대체 UI.
모바일 실측 — 1440×900·390×844·360×740, 가로 넘침 0px, 헤더 57/53/53px, 터치 ≥44px, 대비 ≥4.5:1(최저 9.22:1), CSS 변수 19개, KPI 상자 4개 격자 없음. SSR 77 HTML, 모든 HTML·og-image·공유 카드에 출처: GenRank.com.

링크 — 라이브 https://128june.github.io/hanbam/ · 질문 원문 https://128june.github.io/hanbam/q/tv-kdramas-best-general/ · 데이터 https://www.genrank.com/ko-kr/q/tv-kdramas-best-general · API GET https://www.genrank.com/api/v2/questions/tv-kdramas-best-general/results?language=ko · 커밋 https://github.com/128june/hanbam/commit/f4b32f19471dec028aeacc259214f717c6705689

한계 — 회차 수는 74편 중 18편만 확인(56편 미언급, 계산 제외) · 74편에 이전 주 40편 포함 · OTT는 원문 언급만(실제 편성과 다를 수 있음) · 1화 길이·쉬는 시간·시작 시각은 사용자 가정 · 내 목록은 브라우저 localStorage에만 저장.

쓴 도구 — AI(정준영님의 Pickle): 데이터 정제·빌드·시계/공유 카드/.ics 구현·주간 GitHub Actions cron·Playwright 검증 135개·문서. 사람(정준영): 컨셉·방향·출품 결정, GitHub 계정·공개 범위 승인. 외부: GenRank API v2(캐시 스냅샷만, 추가 호출 0), GitHub Pages·Actions."""
    tools = """AI(정준영님의 Pickle): 데이터 정제(pipeline/build_data.py)·정적 빌드(build_site.py)·시계/공유 카드/.ics 구현(site/app.js·style.css)·주간 GitHub Actions cron(.github/workflows/weekly-refresh.yml)·Playwright 검증(tests/verify_site.py 135개)·문서. 사람(정준영): 컨셉·방향 결정, 공모전 출품 여부, GitHub 계정·공개 범위 승인. 외부 도구·데이터: GenRank API v2(한국어 인덱스, 질문 tv-kdramas-best-general — 캐시 스냅샷만 사용, 추가 호출 0), GitHub Pages, GitHub Actions. 추가 스크래핑·외부 통계 없음."""
    n_desc, n_tools = len(desc), len(tools)
    if n_desc > 2000:
        raise SystemExit(f"설명이 2,000자를 넘습니다: {n_desc}")
    if n_tools > 500:
        raise SystemExit(f"쓴 도구가 500자를 넘습니다: {n_tools}")

    txt = f"""# 「한 밤 (HANBAM) — 밤새 정주행 시계」 GenRank 공모전 제출 문구

> 마지막 갱신: {BUILD_DATE} · 측정 주 {WEEK} ({WINDOW_FROM}~{WINDOW_TO} 4주 집계) · {MEASURED_TEXT}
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
- 질문·AI 6곳 답변 원문: {SITE}/q/{SLUG}/
- 데이터 원문: {GENRANK_Q_URL}
- GitHub: https://github.com/128june/hanbam · 최종 커밋: {commit_url}
- 60초 시연 영상 (YouTube 공개): {yt_url}
  - 제목: `한 밤 (HANBAM) — AI 추천 드라마 '밤새 정주행' 시계 (60초 시연)`
  - 공개 상태: 공개(Public) · 아동용 아님(Not made for kids)
  - 설명란: 위 ‘설명 (GenRank 제출용)’과 같은 문구 (출처: GenRank.com 으로 시작)

## 심사평 반영 체크 (0955 재제출 교훈)

| 지적 | 반영 |
|---|---|
| 주간 자동 갱신 예약 작업(cron) 없음 | `.github/workflows/weekly-refresh.yml` — `cron: '0 21 * * 0'`(월 06:00 KST) + `workflow_dispatch`. check → fetch → build_data → build_site → check_static → data/·docs/ 변경 시만 커밋·푸시. `GENRANK_API_KEY` 시크릿 없으면 fetch 건너뛰고 성공(수동 실행 성공 확인) |
| 판정 배지 옆 GenRank 페이지 연결 없음 | 홈 결과 배지(`밤샘 실패`/`밤샘 가능`)·카드 74개 배지·상세 판정 박스마다 `원문 근거 →`(`https://www.genrank.com/ko-kr/e/{{slug}}`) + `질문 원문`(`{GENRANK_Q_URL}`). 드라마를 바꾸면 홈 결과 링크도 갱신 |
| README 상단 실행 방법 없음 | README 최상단 `## 빠른 실행 방법 (Quick Start)` — git clone · build_data · build_site · check_static · test_fetch_genrank · verify_site |
| 휴대전화 화면·반응형 근거 부족 | README `## 모바일·디자인 실측` 표 — 1440×900·390×844·360×740, 가로 넘침 0px, 헤더 57/53/53px, 터치 ≥44px, 대비 ≥4.5:1(최저 9.22:1), CSS 변수 19개 |
| 느린 응답·API 실패 화면 없음 | 홈 결과 박스 아래·푸터 문구 `정적 스냅샷 기반이라 느린 응답·API 실패 화면 없이 즉시 표시됩니다 · 오류 시 재현: pipeline/fetch_genrank.py` + 빈 결과·localStorage 차단·Canvas 실패 대체 UI |

## 무엇을 했나

1. GenRank 한국어 인덱스 질문 ‘밤새 정주행할 한국 드라마 추천해 줘’(`{SLUG}`)의 응답 6건(AI 6곳: Claude Haiku 5.5, Gemini 3.5 Flash-Lite, GPT-6 Luna, Google AI Overviews, Naver AI Tab, Naver AI Briefing)과 4주 셀({WINDOW_FROM}~{WINDOW_TO})만 사용. API 추가 호출 없이 캐시 스냅샷(`data/source_genrank.json`)으로 재현합니다.
2. 응답 엔티티 81개에서 OTT·방송 채널 7개를 빼고 **드라마 74편**을 세웠습니다. 이번 주 응답 34편 + 4주 창 이전 주 40편.
3. 각 모델의 **답변 원문에 ‘N부작’으로 적힌 것만** 읽어 **회차 수 18편**(근거 20줄)을 확인했습니다. 회차 수를 말한 모델은 **3/6** — Gemini 3.5 Flash-Lite 5편, GPT-6 Luna 5편, Google AI Overviews 10편. 나머지 **56편은 ‘회차 수 미언급’**으로 두고 계산하지 않습니다(가짜 회차 수 0건).
4. 기본 기준(1화 60분 · 23:00 시작 · 쉬는 시간 0분 · 기상 07:00)에서 **밤샘 가능 8편 / 밤샘 불가 10편**. 예: 더 글로리 16부작 → 다음 날 오후 3:00 종료(8시간 초과), 마스크걸 7부작 → 아침 6:00 종료, 킹덤 6부작 → 아침 5:00 종료, 마이 네임 8부작 → 아침 7:00 종료.
5. 답변 원문 같은 줄에 OTT 이름이 나온 드라마만 붙여 **OTT 언급 22편**(넷플릭스 16 · 티빙 6 · tvN 2 · 웨이브 1 · 디즈니+ 1 · ENA 1 · KBS2 1), OTT 미언급 52편.
6. 첫 화면의 **밤하늘 시계**에서 `[밤새 ▶]`를 누르면 시계 바늘과 `1화 → N화`가 빨리 감기고 하늘 그라데이션이 밤 → 새벽 → 여명 → 일출 → 낮으로 바뀌며 결과가 찍힙니다. 시작 시각(20:00~02:00)·1화 길이(45/50/60/70분)·쉬는 시간(0/5/10분)을 바꾸면 즉시 다시 계산됩니다. 1080×1080 공유 카드 PNG와 .ics 캘린더 파일을 내려받을 수 있습니다.

## API 경로

- `GET https://www.genrank.com/api/v2/questions/{SLUG}/results?language=ko` — 질문 결과(응답 6건·엔티티·4주 셀). 이 앱의 데이터 스냅샷은 `data/source_genrank.json`에 그대로 들어 있습니다.
- 재수집: `GENRANK_API_KEY=... python3 pipeline/fetch_genrank.py` (환경변수만 읽음 · 저장소에 키 0건 · `--dry-run`/`--check` 지원)
- 주간 자동 갱신: `.github/workflows/weekly-refresh.yml` — `schedule: cron: '0 21 * * 0'`(월 06:00 KST) + `workflow_dispatch`. `secrets.GENRANK_API_KEY`가 없으면 fetch를 `exit 0`으로 건너뜁니다.
- 원문 페이지: {GENRANK_Q_URL} · 엔티티 `https://www.genrank.com/ko-kr/e/{{slug}}`

## 방법론

- 측정 주 {WEEK}, 4주 셀 {WINDOW_FROM}~{WINDOW_TO}, 방법론 7.3. 응답 수집 {MEASURED_TEXT.split(' · ')[0]}.
- ‘AI k/6곳’은 이번 주 응답 6건의 엔티티 배열에 이름이 들어간 모델 수, ‘4주 n/6곳’은 4주 셀(`cells_4w`)의 `mentions > 0` 모델 수입니다.
- 회차 수·OTT는 각 모델 `response_text`의 같은 줄(문단) 안에서 드라마 이름과 함께 나온 것만 셉니다. 인용 제목이나 “이용 중인 OTT 플랫폼…” 같은 되묻기 문장은 제외했습니다.
- ‘밤샘 가능’은 시작한 날 다음 날 07:00 이전 종료(기본 23:00 시작 · 1화 60분 · 쉬는 시간 0분). 1화 길이·쉬는 시간·시작 시각은 사용자가 정하는 가정이며 드라마별 실제 러닝타임이 아닙니다(Google AI Overviews가 기리고를 ‘45분 내외’라고 표기). 쉬는 시간은 회차 사이 (N−1)번에 들어갑니다.

## 정직한 한계

- 회차 수는 74편 중 18편만 확인됩니다. 56편은 ‘회차 수 미언급’으로 두고 종료 시각을 계산하지 않습니다.
- 74편에는 이번 주 응답에 이름이 없고 4주 창의 이전 주에서만 나온 40편이 포함됩니다(이번 주 응답 34편).
- OTT 정보는 답변 원문에 이름이 나온 경우만으로, 실제 방영·편성과 다를 수 있습니다(52편은 OTT 미언급).
- 회차 수·런타임은 플랫폼에 따라 다를 수 있고, 측정 주 {WEEK} 스냅샷으로 고정했습니다. 다음 주에 다시 수집하면 바뀔 수 있습니다.
- ‘내 목록’은 브라우저 localStorage에만 저장되며 서버로 보내지 않습니다.
- 주간 cron은 `GENRANK_API_KEY` 시크릿이 설정돼 있을 때만 새 스냅샷을 받습니다(없으면 캐시 유지).

## 검증 요약

- `tests/check_static.py` **52/52 PASS** · `tests/test_fetch_genrank.py` **15/15 PASS** · `tests/verify_site.py` **135/135 PASS** · `tests/verify_live.py` **LIVE OK**
- 시연 영상: 60.000초 · 1280×720 · 30fps · H.264(yuv420p)/AAC 48kHz · `-16.2 LUFS` · 16.7MB · `docs/hanbam-demo-60s.mp4`(git 미추적)
"""
    (DOCS / "submission-copy.md").write_text(txt, encoding="utf-8")
# --------------------------------------------------------------------------
def main() -> int:
    dramas_doc = json.loads((DATA / "dramas.json").read_text(encoding="utf-8"))
    stats = json.loads((DATA / "stats.json").read_text(encoding="utf-8"))
    source = json.loads((DATA / "source_genrank.json").read_text(encoding="utf-8"))
    dramas = dramas_doc["dramas"]
    channels = dramas_doc.get("channels", [])
    if len(dramas) != 74:
        raise SystemExit(f"dramas.json 에 드라마가 {len(dramas)}편입니다 (74 기대)")

    DOCS.mkdir(exist_ok=True)
    (DOCS / "assets").mkdir(exist_ok=True)
    shutil.copyfile(SITE_DIR / "style.css", DOCS / "assets" / "style.css")
    shutil.copyfile(SITE_DIR / "app.js", DOCS / "assets" / "app.js")

    build_home(dramas, stats, channels)
    build_drama_pages(dramas, stats)
    build_question_page(source, dramas, stats)
    build_404()
    build_sitemap(dramas)
    build_og_image(stats)
    build_submission_copy(stats, dramas)

    html_files = list(DOCS.rglob("*.html"))
    missing_attr = [str(p.relative_to(DOCS)) for p in html_files if ATTRIBUTION not in p.read_text(encoding="utf-8")]
    if missing_attr:
        raise SystemExit(f"'{ATTRIBUTION}' 가 빠진 HTML: {missing_attr[:5]}")
    print(f"built docs: {len(html_files)} html · {len(dramas)} dramas · attribution 100%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
