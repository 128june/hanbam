#!/usr/bin/env python3
"""한 밤 (HANBAM) v2 — Playwright 자동 검증 + 스크린샷.

로컬 HTTP 서버(docs/)를 띄우고
  - 데스크톱 1440×900
  - 모바일 390×844 / 360×740
에서 가로 넘침 0 · 콘솔 에러 0 · [밤새 ▶] 시뮬레이션 · 위키 표기 런타임/토글 · 장르 칩 필터 ·
필터 · 내 목록(localStorage) · 결과 카드 PNG · .ics · 상세/질문 8개/404 · 출처 표기 100% 를 확인한다.

스크린샷은 docs/screenshots/ 와 /workspace/tmp/hanbam/ 에 저장.
"""
import json
import os
import re
import socketserver
import http.server
import sys
import threading
import time
import functools
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SHOTS = DOCS / "screenshots"
TMP = Path("/workspace/tmp/hanbam") if Path("/workspace").exists() else ROOT / "tmp" / "hanbam"
ATTR = "출처: GenRank.com"
SLUG = "tv-kdramas-best-general"
Q_URL = "https://www.genrank.com/ko-kr/q/tv-kdramas-best-general"

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/work/pw")
sys.path.insert(0, "/workspace/work/pylibs")
# 이 실행 환경에서 Chromium 이 요구하는 공유 라이브러리 경로(있을 때만)
_lib_dirs = [d for d in ("/workspace/tmp/browserlibs/usr/lib/x86_64-linux-gnu",
                         "/workspace/work/sysroot/usr/lib/x86_64-linux-gnu") if os.path.isdir(d)]
if _lib_dirs:
    _cur = os.environ.get("LD_LIBRARY_PATH", "")
    os.environ["LD_LIBRARY_PATH"] = ":".join(_lib_dirs + ([_cur] if _cur else []))
try:
    from playwright.sync_api import sync_playwright
except Exception as e:  # noqa: BLE001
    print("playwright import 실패:", e)
    sys.exit(2)
try:
    from PIL import Image
except Exception:  # noqa: BLE001
    Image = None

SHOTS.mkdir(parents=True, exist_ok=True)
TMP.mkdir(parents=True, exist_ok=True)

results = []


def check(name, cond, detail=""):
    ok = bool(cond)
    results.append({"check": name, "ok": ok, "detail": str(detail)[:500] if detail and not ok else ""})
    print(("PASS" if ok else "FAIL"), "-", name, ("| " + str(detail)[:300]) if detail and not ok else "")
    return ok


class Handler(http.server.SimpleHTTPRequestHandler):
    """GitHub Pages 와 같은 /hanbam/ 하위 경로로 docs/ 를 서빙한다."""
    dramas_delay_sec = 0.0
    dramas_force_500 = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DOCS), **kwargs)

    def do_GET(self):
        pure = self.path.split("?", 1)[0]
        if pure.endswith("/data/dramas.json"):
            if Handler.dramas_delay_sec > 0:
                time.sleep(Handler.dramas_delay_sec)
            if Handler.dramas_force_500:
                body = b"Internal Server Error"
                self.send_response(500)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        return super().do_GET()

    def translate_path(self, path):
        pure = path.split("?", 1)[0]
        if pure in ("/hanbam", "/hanbam/"):
            pure = "/hanbam/index.html"
        if pure.startswith("/hanbam/"):
            path = pure[len("/hanbam"):]
        return super().translate_path(path)

    def log_message(self, *args):
        pass


class ReuseServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve():
    httpd = ReuseServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def attach(page, errors, failed):
    page.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("requestfailed", lambda r: failed.append(f"{r.url} :: {r.failure}"))


def no_overflow(page):
    return page.evaluate(
        "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1 "
        "&& document.body.scrollWidth <= document.documentElement.clientWidth + 1"
    )


def text_of(page, sel):
    return page.locator(sel).inner_text().strip()


def visible_cards(page):
    return page.locator(".card:not([hidden])").count()


def visible_slugs(page):
    return page.evaluate(
        "() => Array.from(document.querySelectorAll('.card')).filter(c => !c.hidden).map(c => c.dataset.slug)"
    )


CONTRAST_JS = """
(sel) => {
  const parse = (c) => { const m = c && c.match(/rgba?\\(([^)]+)\\)/); if (!m) return null;
    const p = m[1].split(',').map(x => parseFloat(x)); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const lum = ({r,g,b}) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const bgOf = (e) => { let x = e; while (x) { const c = parse(getComputedStyle(x).backgroundColor);
    if (c && c.a > 0.9) return c; x = x.parentElement; } return { r: 7, g: 11, b: 24, a: 1 }; };
  const out = [];
  for (const e of Array.from(document.querySelectorAll(sel))) {
    if (e.offsetParent === null) continue;
    const t = (e.textContent || '').trim(); if (!t) continue;
    const fg = parse(getComputedStyle(e).color); const bg = bgOf(e);
    const L1 = lum(fg), L2 = lum(bg); const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    out.push({ sel, text: t.slice(0, 18), ratio: Math.round(ratio * 100) / 100 });
  }
  return out;
}
"""

TAP_JS = """
() => {
  const sel = 'button, select, input[type="range"], .chip, .tab, .mini-link, .ghost-btn, .save-btn, .tabbar a, .si-name, .card h3 a, .seg label, .chk, .gr-link, a.src-badge, .g-link, .runtime-toggle, .match-details summary, .infobox-raw summary';
  const out = [];
  for (const e of Array.from(document.querySelectorAll(sel))) {
    if (e.offsetParent === null) continue;
    const cs = getComputedStyle(e); if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    const r = e.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (r.height < 43.5) out.push({ tag: e.tagName, cls: e.className && e.className.toString().slice(0, 40), text: (e.textContent || '').trim().slice(0, 16), w: Math.round(r.width), h: Math.round(r.height) });
  }
  return out;
}
"""


def launch_browser(p):
    """Bundled Chromium 우선, Windows 등에서 미설치 시 chrome/msedge 자동 폴백."""
    last_err = None
    for opts in [
        {"headless": True, "args": ["--no-sandbox"]},
        {"headless": True, "channel": "chrome"},
        {"headless": True, "channel": "msedge"},
    ]:
        try:
            return p.chromium.launch(**opts)
        except Exception as e:  # noqa: BLE001
            last_err = e
    raise last_err


def main() -> int:
    stats = json.loads((ROOT / "data" / "stats.json").read_text(encoding="utf-8"))
    doc = json.loads((ROOT / "data" / "dramas.json").read_text(encoding="utf-8"))
    dramas = doc["dramas"]
    questions = doc["questions"]
    by_slug = {d["slug"]: d for d in dramas}
    qstats = {x["slug"]: x for x in stats["questions"]}
    n_dramas = len(dramas)
    netflix_set = set(stats["ott_counts"]["netflix"]["drama_slugs"])
    tving_set = set(stats["ott_counts"]["tving"]["drama_slugs"])
    unknown_slugs = [d["slug"] for d in dramas if d["episodes"] is None]

    def pick(genre, n=5):
        # build_site.py pick_quick / site/app.js pickQuick 과 같은 규칙:
        # 인기순 정렬에서 밤샘 가능작 최소 2개를 먼저 확보한 뒤 인기순으로 채운다.
        pool = [d for d in dramas if (genre == "all" or genre in d["questions"]) and d["episodes"] is not None]
        pool.sort(key=lambda d: (-d["models_count"], -d["ai_mention_count"], d["episodes"],
                                 -(d["mentions_4w_total"] or 0), d["name"]))
        rank = {d["slug"]: i for i, d in enumerate(pool)}
        picks = []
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

    httpd = serve()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/hanbam"
    print("local server:", base)

    with sync_playwright() as p:
        browser = launch_browser(p)

        # =====================================================================
        # DESKTOP 1440×900
        # =====================================================================
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", accept_downloads=True)
        page = ctx.new_page()
        errors, failed = [], []
        attach(page, errors, failed)
        page.goto(base + "/index.html", wait_until="networkidle", timeout=60000)
        page.wait_for_selector(".card", timeout=15000)
        page.wait_for_timeout(300)

        check("데스크톱 홈 title", "한 밤" in page.title() and "밤새 정주행 시계" in page.title(), page.title())
        check("데스크톱 홈 콘솔 에러 0", len(errors) == 0, errors[:5])
        check("데스크톱 홈 실패 요청 0", len(failed) == 0, failed[:5])
        check("데스크톱 1440 가로 넘침 0", no_overflow(page))
        html_text = page.content()
        check("데스크톱 홈 '출처: GenRank.com' (HTML 원문) 1회 이상", ATTR in html_text)
        check("데스크톱 홈 '출처: GenRank.com' (보이는 텍스트)", ATTR in page.inner_text("body"))
        check(f"홈 카드 {n_dramas}개", page.locator(".card").count() == n_dramas, page.locator(".card").count())
        check("홈 회차 배지 212개(위키 210 + AI 원문 2)", page.locator(".badge.ep").count() == 212, page.locator(".badge.ep").count())
        check("홈 회차 미확인 배지 50개", page.locator(".badge.unknown:has-text('회차 미확인')").count() == 50)
        check("홈 카드 위키 표기 배지 210개", page.locator(".card .src-badge.wiki").count() == 210, page.locator(".card .src-badge.wiki").count())
        check("홈 카드 AI 원문만 배지 2개", page.locator(".card .src-badge.ai").count() == 2, page.locator(".card .src-badge.ai").count())
        check("홈 카드 미확인 배지 50개", page.locator(".card .src-badge.none").count() == 50, page.locator(".card .src-badge.none").count())
        check("홈 카드 위키 표기 배지는 ko.wikipedia 문서로 링크",
              page.locator('.card .src-badge.wiki[href^="https://ko.wikipedia.org/wiki/"]').count() == 210)
        check("기본 선택 드라마 = 더 글로리", page.locator("#drama-select").input_value() == "더-글로리", page.locator("#drama-select").input_value())
        check("첫 화면: 시계·선택·[밤새 ▶]·끝나는 시각 모두 뷰포트 안",
              all(page.locator(s).bounding_box() and page.locator(s).bounding_box()["y"] + page.locator(s).bounding_box()["height"] <= 900
                  for s in ["#sky", "#drama-select", "#run-btn", "#result-main"]))
        check("초기 결과 문구", text_of(page, "#result-main") == "다음 날 오후 3:00에 끝납니다", text_of(page, "#result-main"))
        check("초기 kicker", text_of(page, "#result-kicker") == "23:00에 시작하면", text_of(page, "#result-kicker"))
        check("초기 부제(위키 회차 16·분량 미확인 → 60분 가정)",
              text_of(page, "#result-sub") == "16부작 · 1화 60분 (분량 미확인·가정) · 쉬는 시간 0분 · 총 16시간", text_of(page, "#result-sub"))
        check("초기 판정", text_of(page, "#verdict") == "23:00 시작 기준 · 밤샘 실패 — 기상 07:00을 8시간 넘겨요", text_of(page, "#verdict"))
        check("결과 출처 배지 = 위키 표기 · 분량 미확인 링크",
              text_of(page, "#result-source") == "위키 표기 · 분량 미확인"
              and "ko.wikipedia.org/wiki/" in (page.locator("#result-source").get_attribute("href") or ""),
              text_of(page, "#result-source"))
        check("홈: 결과 배지 옆 GenRank 직접 링크(원문 근거·원 질문)",
              page.locator('#result .verdict-row .gr-link[href="https://www.genrank.com/ko-kr/e/더-글로리"]').count() >= 1
              and page.locator(f'#result .verdict-row .gr-link[href="{Q_URL}"]').count() >= 1)
        home_ld_raw = page.locator('script[type="application/ld+json"]').all_inner_texts()
        has_dataset_ld = False
        for blk in home_ld_raw:
            try:
                parsed = json.loads(blk)
                arr = parsed if isinstance(parsed, list) else [parsed]
                if any(isinstance(o, dict) and o.get("@type") == "Dataset"
                       and isinstance(o.get("distribution"), dict)
                       and str(o["distribution"].get("contentUrl", "")).endswith("/data/dramas.json")
                       for o in arr):
                    has_dataset_ld = True
            except Exception:
                pass
        check("홈: JSON-LD Dataset 스키마 존재(variableMeasured · distribution)", has_dataset_ld)
        check(f"홈: 카드 배지 옆 GenRank 직접 링크 {n_dramas}×2",
              page.locator('.card .card-badge-col .gr-link').count() == n_dramas * 2,
              page.locator('.card .card-badge-col .gr-link').count())
        snap_note = "비동기 카탈로그(data/dramas.json) 로드 · 3초 지연 안내 · 오류 시 밤샘 가능 22편 비상 스냅샷 폴백 · 주간 갱신: pipeline/fetch_genrank.py"
        check("홈: 비동기 카탈로그·비상 폴백 안내 문구", snap_note in page.inner_text("#snapshot-note"))
        fact = page.inner_text(".fact-line")
        check("핵심 문장 배너(262편 · 위키 210편 · 22편 10.5%)",
              "한국 드라마 262편" in fact and "위키백과에서 회차 수를 확인한 210편" in fact and "22편(10.5%)" in fact, fact[:160])
        check("측정 주 표기", "측정 주 2026-12-27" in page.inner_text("body"))
        check("장르별 실측 밤샘률 8행", page.locator("#genre-table .genre-row").count() == 8, page.locator("#genre-table .genre-row").count())
        check("교차검증 불일치 2건 카드", page.locator("#crosscheck .mismatch").count() == 2, page.locator("#crosscheck .mismatch").count())
        check("교차검증 섹션 문구(31편 일치·2편 불일치·킹덤)",
              "31편 일치" in page.inner_text("#crosscheck") and "2편 불일치" in page.inner_text("#crosscheck") and "킹덤" in page.inner_text("#crosscheck"))
        check("장르 칩 9개(전체+8질문)", page.locator("#genre-chips .genre-chip").count() == 9)
        check("위키 표기 분량 토글: 더 글로리는 분량 미확인이라 비활성",
              page.locator("#runtime-toggle").is_disabled() and "확인된 분량 없음" in text_of(page, "#runtime-toggle"))
        check("분량 미확인 드라마는 1화 길이 라디오 활성", not page.locator('input[name="ep-min"][value="45"]').is_disabled())

        page.screenshot(path=str(SHOTS / "desktop_clock_1440.png"))
        page.screenshot(path=str(TMP / "desktop_clock_1440.png"))

        # --- 섹션 스크린샷(장르표·교차검증) ---
        page.evaluate("document.documentElement.style.scrollBehavior = 'auto'; document.getElementById('genres').scrollIntoView({ block: 'start' }); window.scrollBy(0, -8);")
        page.wait_for_timeout(200)
        page.screenshot(path=str(SHOTS / "desktop_genres_1440.png"))
        page.evaluate("document.getElementById('crosscheck').scrollIntoView({ block: 'start' }); window.scrollBy(0, -8);")
        page.wait_for_timeout(200)
        page.screenshot(path=str(SHOTS / "desktop_crosscheck_1440.png"))
        page.evaluate("window.scrollTo(0, 0);")
        page.wait_for_timeout(150)

        # --- [밤새 ▶] 시뮬레이션 ---
        page.evaluate("""() => { window.__phases = []; const sky = document.getElementById('sky');
          const push = () => { const ph = sky.dataset.phase; if (window.__phases[window.__phases.length - 1] !== ph) window.__phases.push(ph); };
          window.__obs = new MutationObserver(push); window.__obs.observe(sky, { attributes: true, attributeFilter: ['data-phase'] }); push(); }""")
        t0 = time.time()
        page.locator("#run-btn").click()
        page.wait_for_function("document.body.dataset.sim === 'done'", timeout=20000)
        dur = time.time() - t0
        phases = page.evaluate("window.__phases")
        check("[밤새 ▶] 시뮬레이션 완료(2~12초)", 2.0 <= dur <= 12.0, f"{dur:.2f}s")
        check("시뮬레이션 하늘 단계 변화: night→…→day", phases and phases[0] == "night" and phases[-1] == "day" and "sunrise" in phases, phases)
        check("시뮬레이션 후 결과 유지", text_of(page, "#result-main") == "다음 날 오후 3:00에 끝납니다", text_of(page, "#result-main"))
        check("시뮬레이션 후 16화·끝", text_of(page, "#ep-now") == "16화" and text_of(page, "#ep-status") == "끝", f'{text_of(page, "#ep-now")} {text_of(page, "#ep-status")}')
        check("시뮬레이션 후 하늘 낮 15:00", page.locator("#sky").get_attribute("data-phase") == "day" and text_of(page, "#sky-time") == "15:00",
              f'{page.locator("#sky").get_attribute("data-phase")} {text_of(page, "#sky-time")}')
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS / "desktop_result_1440.png"))
        page.screenshot(path=str(TMP / "desktop_result_1440.png"))

        # --- 위키 표기 런타임이 있는 드라마: 판사 이한영 (14부작 · 90분) ---
        page.select_option("#drama-select", "판사-이한영")
        page.wait_for_timeout(120)
        check("판사 이한영: 위키 표기 90분 기본 적용",
              text_of(page, "#result-sub") == "14부작 · 1화 90분 (위키 표기) · 쉬는 시간 0분 · 총 21시간", text_of(page, "#result-sub"))
        check("판사 이한영: 23:00 + 21시간 → 다음 날 밤 8:00",
              text_of(page, "#result-main") == "다음 날 밤 8:00에 끝납니다" and text_of(page, "#verdict") == "23:00 시작 기준 · 밤샘 실패 — 기상 07:00을 13시간 넘겨요",
              f'{text_of(page, "#result-main")} / {text_of(page, "#verdict")}')
        check("판사 이한영: 결과 출처 배지 '위키 표기 · 회당 90분' + 위키 문서 링크",
              text_of(page, "#result-source") == "위키 표기 · 회당 90분"
              and "ko.wikipedia.org/wiki/" in (page.locator("#result-source").get_attribute("href") or ""),
              text_of(page, "#result-source"))
        check("판사 이한영: 런타임 토글 활성·pressed=true, 1화 길이 라디오 비활성",
              (not page.locator("#runtime-toggle").is_disabled())
              and page.locator("#runtime-toggle").get_attribute("aria-pressed") == "true"
              and page.locator('input[name="ep-min"][value="45"]').is_disabled()
              and "회당 90분" in text_of(page, "#runtime-toggle"))
        check("판사 이한영: 엔티티 링크 갱신",
              "%ED%8C%90%EC%82%AC" in (page.locator("#result-entity-link").get_attribute("href") or "")
              or "판사" in (page.locator("#result-entity-link").get_attribute("href") or ""))

        # 토글로 수동 1화 길이 덮어쓰기
        page.locator("#runtime-toggle").click()
        page.wait_for_timeout(120)
        check("토글 끄기 → 수동 60분(직접 선택)",
              text_of(page, "#result-sub") == "14부작 · 1화 60분 (직접 선택) · 쉬는 시간 0분 · 총 14시간", text_of(page, "#result-sub"))
        check("토글 끄기 → 다음 날 오후 1:00", text_of(page, "#result-main") == "다음 날 오후 1:00에 끝납니다", text_of(page, "#result-main"))
        check("토글 끄기 → aria-pressed=false, 라디오 활성",
              page.locator("#runtime-toggle").get_attribute("aria-pressed") == "false"
              and not page.locator('input[name="ep-min"][value="45"]').is_disabled())
        page.locator('input[name="ep-min"][value="45"]').check(force=True)
        page.wait_for_timeout(120)
        check("45분 직접 선택 → 14화 × 45분 = 10시간 30분 → 다음 날 오전 9:30",
              text_of(page, "#result-sub") == "14부작 · 1화 45분 (직접 선택) · 쉬는 시간 0분 · 총 10시간 30분"
              and text_of(page, "#result-main") == "다음 날 오전 9:30에 끝납니다"
              and text_of(page, "#verdict") == "23:00 시작 기준 · 밤샘 실패 — 기상 07:00을 2시간 30분 넘겨요",
              f'{text_of(page, "#result-sub")} / {text_of(page, "#result-main")} / {text_of(page, "#verdict")}')
        check("계산식 표시(45분 수동)",
              text_of(page, "#calc-note") == "14화 × 45분 = 10시간 30분", text_of(page, "#calc-note"))
        page.locator("#runtime-toggle").click()
        page.wait_for_timeout(120)
        check("토글 다시 켜기 → 위키 표기 90분 복귀",
              page.locator("#runtime-toggle").get_attribute("aria-pressed") == "true"
              and text_of(page, "#result-main") == "다음 날 밤 8:00에 끝납니다"
              and page.locator('input[name="ep-min"][value="45"]').is_disabled(),
              text_of(page, "#result-main"))
        # 수동 60분으로 되돌려 두고 다시 위키 모드로
        page.locator("#runtime-toggle").click()
        page.wait_for_timeout(80)
        page.locator('input[name="ep-min"][value="60"]').check(force=True)
        page.wait_for_timeout(80)
        page.locator("#runtime-toggle").click()
        page.wait_for_timeout(80)
        check("수동 60분 후 토글 켜기 → 위키 표기 90분",
              page.locator("#runtime-toggle").get_attribute("aria-pressed") == "true"
              and text_of(page, "#result-main") == "다음 날 밤 8:00에 끝납니다")

        # --- 범위 분량 중간값: D.P. 12부작(시즌1·2) · 45~50분 → 48분 ---
        page.select_option("#drama-select", "d-p")
        page.wait_for_timeout(120)
        check("D.P.: 12부작(다시즌 합산) · 회당 48분(45~50 중간값)",
              text_of(page, "#result-sub") == "12부작 · 1화 48분 (위키 표기) · 쉬는 시간 0분 · 총 9시간 36분", text_of(page, "#result-sub"))
        check("D.P.: 23:00 + 9시간 36분 → 다음 날 아침 8:36 · 1시간 36분 초과",
              text_of(page, "#result-main") == "다음 날 아침 8:36에 끝납니다"
              and text_of(page, "#verdict") == "23:00 시작 기준 · 밤샘 실패 — 기상 07:00을 1시간 36분 넘겨요",
              f'{text_of(page, "#result-main")} / {text_of(page, "#verdict")}')
        check("D.P.: 결과 메모에 다시즌 안내", "다시즌" in text_of(page, "#result-note") and "시즌1 6부작" in text_of(page, "#result-note"), text_of(page, "#result-note"))

        page.select_option("#drama-select", "마스크걸")
        page.wait_for_timeout(120)
        check("마스크걸 7부작(회차별 합계 410분) → 다음 날 아침 5:50",
              text_of(page, "#result-main") == "다음 날 아침 5:50에 끝납니다"
              and text_of(page, "#verdict") == "23:00 시작 기준 · 밤샘 가능 — 기상 07:00보다 1시간 10분 먼저 끝나요", text_of(page, "#result-main"))
        check("마스크걸 출처 배지 '위키 표기·정정 · 총 410분 정정'", text_of(page, "#result-source") == "위키 표기·정정 · 총 410분 정정")
        page.select_option("#drama-select", "기리고")
        page.wait_for_timeout(120)
        check("기리고 8부작(회차별 합계 355분) → 새벽 4:55",
              text_of(page, "#result-main") == "다음 날 새벽 4:55에 끝납니다"
              and text_of(page, "#verdict") == "23:00 시작 기준 · 밤샘 가능 — 기상 07:00보다 2시간 5분 먼저 끝나요", text_of(page, "#result-main"))
        page.select_option("#drama-select", "킹덤")
        page.wait_for_timeout(120)
        check("킹덤 13화(다시즌 전체) → 다음 날 낮 12:00 · 5시간 초과",
              text_of(page, "#result-main") == "다음 날 낮 12:00에 끝납니다"
              and text_of(page, "#verdict") == "23:00 시작 기준 · 밤샘 실패 — 기상 07:00을 5시간 넘겨요", text_of(page, "#result-main"))
        page.select_option("#drama-select", "더-원더풀스")
        page.wait_for_timeout(120)
        check("더 원더풀스(AI 원문만 8부작) → 아침 7:00 · 배지 'AI 원문만 · 8부작'",
              text_of(page, "#result-main") == "다음 날 아침 7:00에 끝납니다"
              and text_of(page, "#result-source") == "AI 원문만 · 8부작"
              and "src-badge ai" in (page.locator("#result-source").get_attribute("class") or ""),
              f'{text_of(page, "#result-main")} / {text_of(page, "#result-source")}')
        check("AI 원문만 배지는 링크 없음", page.locator("#result-source").get_attribute("href") is None)

        page.select_option("#drama-select", "트렁크-드라마")
        page.wait_for_timeout(120)
        check("트렁크 수동 정정: 8부작 회차별 합계 503분 → 밤샘 불가",
              text_of(page, "#result-sub") == "8부작 · 회차별 분량 합계 503분 (수동 정정) · 쉬는 시간 0분 · 총 8시간 23분"
              and text_of(page, "#result-main") == "다음 날 아침 7:23에 끝납니다"
              and text_of(page, "#result-source") == "위키 표기·정정 · 총 503분 정정",
              f'{text_of(page, "#result-sub")} / {text_of(page, "#result-main")} / {text_of(page, "#result-source")}')
        page.select_option("#drama-select", "사냥개들-시즌-2")
        page.wait_for_timeout(120)
        check("사냥개들 시즌 2 수동 정정: 7부작 회차별 합계 414분 → 밤샘 가능",
              text_of(page, "#result-sub") == "7부작 · 회차별 분량 합계 414분 (수동 정정) · 쉬는 시간 0분 · 총 6시간 54분"
              and text_of(page, "#result-main") == "다음 날 아침 5:54에 끝납니다"
              and text_of(page, "#result-source") == "위키 표기·정정 · 총 414분 정정",
              f'{text_of(page, "#result-sub")} / {text_of(page, "#result-main")} / {text_of(page, "#result-source")}')

        page.select_option("#drama-select", "퍼펙트-크라운")
        page.wait_for_timeout(120)
        check("미확인 드라마 → '미확인 — 회차 정보 없음'·계산 불가·버튼 비활성",
              text_of(page, "#result-main") == "미확인 — 회차 정보 없음" and page.locator("#run-btn").is_disabled()
              and page.locator("#btn-card").is_disabled() and page.locator("#btn-ics").is_disabled(),
              text_of(page, "#result-main"))
        check("미확인 드라마 출처 배지 '미확인'", text_of(page, "#result-source") == "미확인")

        page.select_option("#drama-select", "더-글로리")
        page.wait_for_timeout(150)
        check("더 글로리 복귀 → 다음 날 오후 3:00", text_of(page, "#result-main") == "다음 날 오후 3:00에 끝납니다", text_of(page, "#result-main"))
        check("기본 기준 밤샘가능 22+2", text_of(page, "#tab-possible-count") == "22+2" and text_of(page, "#nav-possible-count") == "22+2",
              f'{text_of(page, "#tab-possible-count")} / {text_of(page, "#nav-possible-count")}')

        # --- 장르 칩 필터 (+ 빠른 선택·드롭다운 연동) ---
        page.locator('#genre-chips .genre-chip[data-genre="tv-kdramas-best-general-4"]').click()
        page.wait_for_timeout(150)
        check("장르 칩 '사극' → 카드 46편", visible_cards(page) == 46, visible_cards(page))
        check("장르 칩 '사극' → 목록 상태 문구", "사극" in text_of(page, "#list-status") and "46편 표시 중" in text_of(page, "#list-status"), text_of(page, "#list-status"))
        check("장르 칩 '사극' → aria-pressed", page.locator('#genre-chips .genre-chip[data-genre="tv-kdramas-best-general-4"]').get_attribute("aria-pressed") == "true")
        check("장르 칩 '사극' → 드롭다운 옵션 46개", page.locator("#drama-select option").count() == 46, page.locator("#drama-select option").count())
        qpick = [c.get_attribute("data-slug") for c in page.locator("#quick-picks .quick-chip").all()]
        check("장르 칩 '사극' → 빠른 선택이 사극 인기작으로 교체", qpick == [d["slug"] for d in pick("tv-kdramas-best-general-4")], qpick)
        check("장르 칩 '사극' → 선택 드라마가 사극 대표작(킹덤)으로 이동",
              page.locator("#drama-select").input_value() == "킹덤" and text_of(page, "#result-main") == "다음 날 낮 12:00에 끝납니다",
              page.locator("#drama-select").input_value())

        page.locator('#genre-chips .genre-chip[data-genre="tv-kdramas-best-general-3"]').click()
        page.wait_for_timeout(150)
        check("장르 칩 '스릴러' → 카드 47편", visible_cards(page) == 47, visible_cards(page))
        check("장르 칩 '스릴러' → 오징어 게임 22화 × 54분 → 다음 날 밤 6:48 · 11시간 48분 초과",
              page.locator("#drama-select").input_value() == "오징어-게임"
              and text_of(page, "#result-sub") == "22부작 · 1화 54분 (위키 표기) · 쉬는 시간 0분 · 총 19시간 48분"
              and text_of(page, "#result-main") == "다음 날 밤 6:48에 끝납니다"
              and text_of(page, "#verdict") == "23:00 시작 기준 · 밤샘 실패 — 기상 07:00을 11시간 48분 넘겨요",
              f'{page.locator("#drama-select").input_value()} / {text_of(page, "#result-main")} / {text_of(page, "#verdict")}')

        page.locator('#genre-chips .genre-chip[data-genre="all"]').click()
        page.wait_for_timeout(150)
        check("장르 칩 '전체' → 카드 262편", visible_cards(page) == n_dramas, visible_cards(page))
        check("장르 칩 '전체' → 드롭다운 옵션 262개", page.locator("#drama-select option").count() == n_dramas, page.locator("#drama-select option").count())
        qpick_all = [c.get_attribute("data-slug") for c in page.locator("#quick-picks .quick-chip").all()]
        check("장르 칩 '전체' → 빠른 선택 5개 복원", qpick_all == [d["slug"] for d in pick("all")], qpick_all)
        page.locator('.quick-chip[data-slug="더-글로리"]').click()
        page.wait_for_timeout(120)

        # --- 탭 ---
        page.locator('.tab[data-tab="possible"]').click()
        page.wait_for_timeout(150)
        check("탭: 밤샘 가능 = 24편", visible_cards(page) == 24, visible_cards(page))
        check("탭: 밤샘 가능 목록 = 스탯과 일치", set(visible_slugs(page)) == set(stats["overnight_possible_slugs"]))
        check("탭: aria-pressed", page.locator('.tab[data-tab="possible"]').get_attribute("aria-pressed") == "true")
        page.locator('.tab[data-tab="over"]').click()
        page.wait_for_timeout(120)
        check("탭: 밤샘 불가 = 188편", visible_cards(page) == 188, visible_cards(page))
        page.locator('.tab[data-tab="unknown"]').click()
        page.wait_for_timeout(120)
        check("탭: 미확인 = 50편", visible_cards(page) == 50, visible_cards(page))
        check("탭: 미확인 목록 = 스탯과 일치", set(visible_slugs(page)) == set(unknown_slugs))
        page.locator('.tab[data-tab="all"]').click()
        page.wait_for_timeout(120)
        check("탭: 전체 = 262편", visible_cards(page) == n_dramas, visible_cards(page))

        # --- 장르 + 탭 조합 ---
        page.locator('#genre-chips .genre-chip[data-genre="tv-kdramas-best-general-3"]').click()
        page.wait_for_timeout(100)
        page.locator('.tab[data-tab="possible"]').click()
        page.wait_for_timeout(120)
        check("조합: 스릴러 + 밤샘 가능 = 15편(위키 14 + AI 원문만 1)", visible_cards(page) == 15, visible_cards(page))
        page.locator('.tab[data-tab="all"]').click()
        page.locator('#genre-chips .genre-chip[data-genre="all"]').click()
        page.wait_for_timeout(150)

        # --- OTT 필터 ---
        page.locator('.ott-chip[data-ott="netflix"]').click()
        page.wait_for_timeout(150)
        check("OTT 넷플릭스 → 25편", visible_cards(page) == 25 and set(visible_slugs(page)) == netflix_set, visible_cards(page))
        page.locator('.ott-chip[data-ott="tving"]').click()
        page.wait_for_timeout(150)
        check("OTT 넷플릭스+티빙 → 합집합", set(visible_slugs(page)) == (netflix_set | tving_set), visible_cards(page))
        check("OTT 필터 지우기 버튼 표시", page.locator("#ott-clear").is_visible())
        page.locator("#ott-clear").click()
        page.wait_for_timeout(150)
        check("OTT 필터 지우기 → 262편", visible_cards(page) == n_dramas, visible_cards(page))

        # --- 검색·빈 결과 ---
        page.fill("#search", "킹덤")
        page.wait_for_timeout(150)
        check("검색 '킹덤' → 1편", visible_cards(page) == 1 and "킹덤" in visible_slugs(page)[0], visible_slugs(page)[:3])
        page.fill("#search", "zzzzzz")
        page.wait_for_timeout(150)
        check("검색 무매칭 → 빈 결과 안내", visible_cards(page) == 0 and page.locator("#list-empty").is_visible() and "0편 표시 중" in text_of(page, "#list-status"))
        page.locator("#list-reset").click()
        page.wait_for_timeout(150)
        check("빈 결과 [필터·검색 초기화] 클릭 → 262편 복원·빈 안내 숨김",
              visible_cards(page) == n_dramas and not page.locator("#list-empty").is_visible() and page.locator("#search").input_value() == "")
        page.fill("#search", "zzzzzz")
        page.wait_for_timeout(100)
        page.fill("#search", "")
        page.wait_for_timeout(150)
        check("검색 지우기 → 262편·빈 안내 숨김", visible_cards(page) == n_dramas and not page.locator("#list-empty").is_visible())

        # --- 내 목록(localStorage) + 진도 ---
        page.locator('.card .save-btn[data-save="더-글로리"]').click()
        page.locator('.card .save-btn[data-save="마스크걸"]').click()
        page.wait_for_timeout(120)
        check("저장 2편 → 내 목록 2", text_of(page, "#saved-count") == "2" and page.locator(".saved-item").count() == 2)
        check("저장 버튼 aria-pressed/라벨", page.locator('.card .save-btn[data-save="더-글로리"]').get_attribute("aria-pressed") == "true"
              and text_of(page, '.card .save-btn[data-save="더-글로리"]') == "담김")
        for _ in range(3):
            page.locator('.saved-item[data-slug="더-글로리"] [data-act="plus"]').click()
            page.wait_for_timeout(30)
        check("더 글로리 본 화수 3화", "3화 봄" in text_of(page, '.saved-item[data-slug="더-글로리"] .prog-val'))
        check("다음은 4화 안내", "다음은 4화" in text_of(page, '.saved-item[data-slug="더-글로리"] .si-note'))
        page.locator('.saved-item[data-slug="마스크걸"] input[data-act="watched"]').check(force=True)
        page.wait_for_timeout(80)
        check("마스크걸 '다 봤어요' → 7화·완주", "7화 봄" in text_of(page, '.saved-item[data-slug="마스크걸"] .prog-val')
              and "완주!" in text_of(page, '.saved-item[data-slug="마스크걸"] .si-note'))
        stored = page.evaluate("localStorage.getItem('hanbam.saved.v1')")
        check("localStorage 에 저장", stored and "더-글로리" in stored and '"progress":3' in stored, (stored or "")[:120])
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".card", timeout=15000)
        page.wait_for_timeout(300)
        check("새로고침 후 내 목록 유지(2편)", page.locator(".saved-item").count() == 2 and text_of(page, "#saved-count") == "2")
        check("새로고침 후 진도 유지(3화)", "3화 봄" in text_of(page, '.saved-item[data-slug="더-글로리"] .prog-val'))
        page.locator('.saved-item[data-slug="마스크걸"] [data-act="remove"]').click()
        page.wait_for_timeout(100)
        check("내 목록에서 빼기", page.locator(".saved-item").count() == 1 and text_of(page, "#saved-count") == "1")

        # --- 결과 카드 PNG ---
        page.select_option("#drama-select", "더-글로리")
        page.wait_for_timeout(120)
        with page.expect_download(timeout=15000) as dl:
            page.locator("#btn-card").click()
        d = dl.value
        png_path = TMP / "share-card-test.png"
        d.save_as(str(png_path))
        check("결과 카드 다운로드 파일명", d.suggested_filename == "hanbam-더-글로리.png", d.suggested_filename)
        card_size = None
        if Image and png_path.exists():
            card_size = Image.open(png_path).size
        check("밤의 영수증 PNG 1080×1920", card_size == (1080, 1920), card_size)
        alt = page.locator("#share-canvas").get_attribute("aria-label") or ""
        check("공유 카드 문구: 출처·주소·시각·화수·위키 표기",
              all(x in alt for x in [ATTR, "128june.github.io/hanbam", "23:00 → 다음 날 오후 3:00", "16부작", "더 글로리", "한국어 위키백과 표기 16부작"]), alt[:160])
        check("결과 카드 성공 메시지", "내려받았어요" in text_of(page, "#action-msg"))

        # --- .ics ---
        with page.expect_download(timeout=15000) as dl:
            page.locator("#btn-ics").click()
        d = dl.value
        ics_path = TMP / "share-ics-test.ics"
        d.save_as(str(ics_path))
        ics_bytes = ics_path.read_bytes()
        ics_raw = ics_bytes.decode("utf-8")
        ics = ics_raw.replace("\r\n ", "")
        check(".ics 파일명", d.suggested_filename == "hanbam-더-글로리.ics", d.suggested_filename)
        check(".ics VCALENDAR/VEVENT", ics.startswith("BEGIN:VCALENDAR") and "END:VCALENDAR" in ics and "BEGIN:VEVENT" in ics)
        check(".ics 요약 '밤샘 정주행: 더 글로리 16부작'", "SUMMARY:밤샘 정주행: 더 글로리 16부작" in ics, ics[:300])
        check(".ics 설명에 출처·원 질문·위키 표기", ATTR in ics and Q_URL in ics and "한국어 위키백과 표기 16부작" in ics)
        check(".ics URL 128june.github.io/hanbam", "URL:https://128june.github.io/hanbam/d/" in ics)
        m1 = re.search(r"DTSTART:(\d{8}T\d{6}Z)", ics)
        m2 = re.search(r"DTEND:(\d{8}T\d{6}Z)", ics)
        diff_ok = False
        if m1 and m2:
            import datetime as dt
            a = dt.datetime.strptime(m1.group(1), "%Y%m%dT%H%M%SZ")
            b = dt.datetime.strptime(m2.group(1), "%Y%m%dT%H%M%SZ")
            diff_ok = (b - a).total_seconds() == 16 * 3600
        check(".ics 종료-시작 = 16시간", diff_ok, f"{m1.group(1) if m1 else None} → {m2.group(1) if m2 else None}")
        ics_lines = ics_raw.split("\r\n")
        check(".ics 줄바꿈 CRLF·75옥텟 이하", "\r\n" in ics_raw and all(len(line.encode("utf-8")) <= 75 for line in ics_lines),
              max(len(l.encode("utf-8")) for l in ics_lines))

        # --- 대비(≥4.5:1) 샘플 ---
        page.wait_for_timeout(100)
        contrast_bad = []
        for sel in [".result-kicker", ".result-sub", ".verdict", ".fact-src", ".hint", ".card-meta", ".card-result", ".chip", ".tab",
                    ".list-status", ".foot p", ".src-badge", ".genre-row .g-name", ".g-rate", ".mm-raw", ".mm-link", ".wiki-dl dd", ".runtime-toggle",
                    ".mn-safe", ".mn-day", ".mn-btn", ".mn-dist", ".mn-source .gr-link"]:
            rows = page.evaluate(CONTRAST_JS, sel)
            for r in rows[:3]:
                if r["ratio"] < 4.5:
                    contrast_bad.append(r)
        check("주요 텍스트 대비 ≥ 4.5:1", not contrast_bad, contrast_bad[:4])

        # --- 상세 페이지 ---
        detail_slug = "더-글로리"
        page.goto(base + "/d/" + quote(detail_slug) + "/", wait_until="networkidle")
        page.wait_for_timeout(200)
        check("상세: title", "더 글로리" in page.title() and "16부작" in page.title(), page.title())
        check("상세: h1", text_of(page, "h1") == "더 글로리", text_of(page, "h1"))
        check("상세: 콘솔 에러 0", len(errors) == 0, errors[:3])
        check("상세: 가로 넘침 0", no_overflow(page))
        check("상세: 출처 표기", ATTR in page.content())
        check("상세: GenRank 엔티티 링크", page.locator('a[href="https://www.genrank.com/ko-kr/e/더-글로리"]').count() >= 1)
        check("상세: GenRank 질문 링크", page.locator(f'a[href="{Q_URL}"]').count() >= 1)
        check("상세: 판정 박스 옆 GenRank 직접 링크 2개",
              page.locator('.detail-result .verdict-row .gr-link').count() >= 2
              and page.locator('.detail-result .verdict-row .gr-link[href="https://www.genrank.com/ko-kr/e/더-글로리"]').count() >= 1)
        check("상세: 위키백과 표기 섹션·문서 링크", "한국어 위키백과 표기" in page.inner_text("body")
              and page.locator('.kv a[href^="https://ko.wikipedia.org/wiki/"]').count() >= 1)
        check("상세: 방송 횟수 원문 보존('총 16부작')", "방송 횟수 원문" in page.inner_text("body") and "총 16부작" in page.inner_text("body"))
        check("상세: 위키 표기 출처 배지(상세 배지 영역)", page.locator('.detail-badges .src-badge.wiki').count() == 1)
        check("상세: 질문 칩 4개(정주행·스릴러·역대·글로벌)", page.locator('.detail-head .q-pills .pill').count() == 4, page.locator('.detail-head .q-pills .pill').count())
        ld_blocks = page.locator('script[type="application/ld+json"]').all_inner_texts()
        ld_ok = False
        for b in ld_blocks:
            try:
                obj = json.loads(b)
                arr = obj if isinstance(obj, list) else [obj]
                for o in arr:
                    if o.get("@type") == "TVSeries" and o.get("numberOfEpisodes") == 16:
                        ld_ok = True
            except Exception:
                pass
        check("상세: JSON-LD TVSeries numberOfEpisodes=16", ld_ok)
        check("상세: 회차 근거 인용", page.locator("blockquote.quote").count() >= 1, page.locator("blockquote.quote").count())

        # 상세: 회차+분량 실측 (판사 이한영)
        page.goto(base + "/d/" + quote("판사-이한영") + "/", wait_until="networkidle")
        page.wait_for_timeout(150)
        t = page.inner_text("body")
        check("상세(판사 이한영): 회차·분량 모두 확인·1시간 30분·90분", "회차·분량 모두 확인" in t and "1시간 30분" in t and "90분" in t)
        check("상세(판사 이한영): AI vs 위키 일치 문구", "일치합니다" in t)
        check("상세(판사 이한영): 정보상자 원문 감사용 펼침", page.locator("details.infobox-raw").count() == 1)
        check("상세(판사 이한영): 콘솔 에러 0·가로 넘침 0", len(errors) == 0 and no_overflow(page), errors[:2])

        # 상세: AI vs 위키 불일치 (소년심판)
        page.goto(base + "/d/" + quote("소년심판") + "/", wait_until="networkidle")
        page.wait_for_timeout(150)
        t = page.inner_text("body")
        check("상세(소년심판): 불일치 문구(AI 6 vs 위키 10)", "AI 원문은 6부작, 위키백과는 10부작" in t and "불일치합니다" in t)
        check("상세(소년심판): 위키 10부작이 계산 기준", "10부작" in text_of(page, ".detail-badges .badge.ep"))

        # 상세: AI 원문만 (더 원더풀스)
        page.goto(base + "/d/" + quote("더-원더풀스") + "/", wait_until="networkidle")
        page.wait_for_timeout(150)
        t = page.inner_text("body")
        check("상세(더 원더풀스): AI 원문만 배지·회차 근거", "AI 원문만" in t and "AI 답변 원문 회차 수" in t)

        # 상세: 미확인 (퍼펙트 크라운)
        page.goto(base + "/d/" + quote("퍼펙트-크라운") + "/", wait_until="networkidle")
        page.wait_for_timeout(150)
        t = page.inner_text("body")
        check("상세(퍼펙트 크라운): '미확인 — 회차 정보 없음'·사유", "미확인 — 회차 정보 없음" in t and "위키백과에서 이 작품의 TV 드라마 문서를 찾지 못했습니다" in t)
        check("상세(퍼펙트 크라운): 출처·엔티티 링크·콘솔 에러 0", ATTR in page.content() and "genrank.com/ko-kr/e/" in page.content() and len(errors) == 0 and no_overflow(page))

        # --- 질문 페이지 8개 중 대표 2개 ---
        page.goto(base + f"/q/{SLUG}/", wait_until="networkidle")
        page.wait_for_timeout(200)
        check("질문 페이지: title", "밤새 정주행할 한국 드라마 추천해 줘" in page.title(), page.title())
        check("질문 페이지: 모델 카드 6개", page.locator(".model-card").count() == 6, page.locator(".model-card").count())
        check("질문 페이지: 출처·원 질문 링크", ATTR in page.content() and f'href="{Q_URL}"' in page.content())
        check("질문 페이지: 드라마 70 링크", page.locator('a.pill[href^="../../d/"]').count() == qstats[SLUG]["dramas_total"], page.locator('a.pill[href^="../../d/"]').count())
        check("질문 페이지: 다른 질문 칩 8개", page.locator(".other-q a").count() == 8, page.locator(".other-q a").count())
        check("질문 페이지: 콘솔 에러 0·가로 넘침 0", len(errors) == 0 and no_overflow(page), errors[:2])
        page.locator('a.pill[href^="../../d/"]').first.click()
        page.wait_for_load_state("networkidle")
        check("질문 → 드라마 상세 상대 링크 이동", "/d/" in page.url and "한 밤" in page.title(), page.url)

        page.goto(base + "/q/korean-dramas-all-time-ko/", wait_until="networkidle")
        page.wait_for_timeout(150)
        check("질문 페이지(역대): 질문 제목·드라마 36 링크",
              "역대 최고의 한국 드라마는?" in page.title()
              and page.locator('a.pill[href^="../../d/"]').count() == qstats["korean-dramas-all-time-ko"]["dramas_total"])
        check("질문 페이지(역대): 콘솔 에러 0·가로 넘침 0", len(errors) == 0 and no_overflow(page))

        # --- 404 ---
        page.goto(base + "/404.html", wait_until="networkidle")
        page.wait_for_timeout(120)
        check("404 페이지: 안내·출처", "404" in page.content() and ATTR in page.content() and "사라졌어요" in page.inner_text("body"))
        check("404 페이지: 콘솔 에러 0", len(errors) == 0, errors[:2])

        # =====================================================================
        # MOBILE 390×844
        # =====================================================================
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR", accept_downloads=True)
        mp = mctx.new_page()
        merrors, mfailed = [], []
        attach(mp, merrors, mfailed)
        mp.goto(base + "/index.html", wait_until="networkidle")
        mp.wait_for_selector(".card", timeout=15000)
        mp.wait_for_timeout(300)

        check("모바일 390: 콘솔 에러 0", len(merrors) == 0, merrors[:5])
        check("모바일 390: 가로 넘침 0", no_overflow(mp))
        check("모바일 390: 출처 표기", ATTR in mp.content())
        for sel, name in [("#sky", "시계(하늘)"), ("#drama-select", "드라마 선택"), ("#run-btn", "[밤새 ▶]"), ("#result-main", "끝나는 시각")]:
            bb = mp.locator(sel).bounding_box()
            check(f"모바일 390 above-the-fold: {name}", bb is not None and bb["y"] + bb["height"] <= 844, bb)
        check("모바일 390: 하단 내비 표시", mp.locator(".tabbar").is_visible())
        tb = mp.locator(".tabbar").bounding_box()
        check("모바일 390: 하단 내비 화면 하단 고정", tb is not None and abs((tb["y"] + tb["height"]) - 844) <= 1, tb)
        fold_limit = tb["y"] if tb else 786
        for sel, name in [("#result-main", "끝나는 시각"), ("#verdict", "판정 배지"), ("#result-genrank", "GenRank 직접 링크")]:
            bb = mp.locator(sel).bounding_box()
            check(f"모바일 390 첫 화면(탭바 위): {name} (bottom ≤ {fold_limit:.0f})",
                  bb is not None and bb["y"] + bb["height"] <= fold_limit + 1, bb)
        tab_texts = mp.locator(".tabbar a").all_inner_texts()
        tab_norm = [t.replace("\n", " ").strip() for t in tab_texts]
        check("모바일 390: 하단 내비 라벨 4종(밤샘가능 22+2·전체 262)", tab_norm == ["시계", "밤샘가능 22+2", "전체 262", "내 목록"], tab_norm)
        small_taps = mp.evaluate(TAP_JS)
        check("모바일 390: 터치 영역 ≥44px 위반 0 (첫 화면)", len(small_taps) == 0, small_taps[:5])
        mp.screenshot(path=str(SHOTS / "mobile_clock_390.png"))
        mp.screenshot(path=str(TMP / "mobile_clock_390.png"))

        # 실제 시뮬레이션
        mp.locator("#run-btn").click()
        mp.wait_for_function("document.body.dataset.sim === 'done'", timeout=20000)
        check("모바일 390: [밤새 ▶] 후 결과", text_of(mp, "#result-main") == "다음 날 오후 3:00에 끝납니다" and text_of(mp, "#ep-now") == "16화")
        check("모바일 390: 종료 하늘 day 15:00", mp.locator("#sky").get_attribute("data-phase") == "day" and text_of(mp, "#sky-time") == "15:00")

        ok_preview = mp.evaluate("window.__hanbam.previewAt(400, 6)")
        mp.wait_for_timeout(200)
        check("일출 장면 미리보기: 일출 06:40 · 6화", ok_preview and mp.locator("#sky").get_attribute("data-phase") == "sunrise"
              and text_of(mp, "#sky-phase") == "일출" and text_of(mp, "#sky-time") == "06:40" and text_of(mp, "#ep-now") == "6화",
              f'{mp.locator("#sky").get_attribute("data-phase")} {text_of(mp, "#sky-time")} {text_of(mp, "#ep-now")}')
        mp.screenshot(path=str(SHOTS / "mobile_sunrise_390.png"))
        mp.screenshot(path=str(TMP / "mobile_sunrise_390.png"))

        # 목록 화면
        mp.reload(wait_until="networkidle")
        mp.wait_for_selector(".card", timeout=15000)
        mp.wait_for_timeout(250)
        mp.evaluate("document.documentElement.style.scrollBehavior = 'auto'; document.getElementById('list').scrollIntoView({ block: 'start' }); window.scrollBy(0, -6);")
        mp.wait_for_timeout(300)
        mp.screenshot(path=str(SHOTS / "mobile_list_390.png"))
        mp.screenshot(path=str(TMP / "mobile_list_390.png"))
        check("모바일 390: 목록 화면 카드 보임", mp.locator(".card").first.is_visible())
        small_taps2 = mp.evaluate(TAP_JS)
        check("모바일 390: 터치 영역 ≥44px 위반 0 (목록·장르 칩)", len(small_taps2) == 0, small_taps2[:5])
        mp.evaluate("document.getElementById('genres').scrollIntoView({block:'start'}); window.scrollBy(0,-6);")
        mp.wait_for_timeout(250)
        mp.screenshot(path=str(SHOTS / "mobile_genres_390.png"))
        mp.evaluate("document.querySelector('.tab[data-tab=\"possible\"]').scrollIntoView({block:'center'})")
        mp.wait_for_timeout(150)
        mp.locator('.tab[data-tab="possible"]').click()
        mp.wait_for_timeout(150)
        check("모바일 390: 밤샘 가능 탭 24편", visible_cards(mp) == 24, visible_cards(mp))
        mp.locator('.tab[data-tab="all"]').click()
        mp.wait_for_timeout(100)

        # 내 목록 화면: 담기 + 진도
        for s_ in ["더-글로리", "마스크걸", "킹덤"]:
            mp.locator(f'.card .save-btn[data-save="{s_}"]').scroll_into_view_if_needed()
            mp.locator(f'.card .save-btn[data-save="{s_}"]').click()
        mp.wait_for_timeout(100)
        mp.locator('.saved-item[data-slug="더-글로리"]').scroll_into_view_if_needed()
        for _ in range(4):
            mp.locator('.saved-item[data-slug="더-글로리"] [data-act="plus"]').click()
            mp.wait_for_timeout(30)
        mp.locator('.saved-item[data-slug="마스크걸"] [data-act="plus"]').click()
        mp.wait_for_timeout(60)
        mp.evaluate("document.documentElement.style.scrollBehavior = 'auto'; document.getElementById('saved').scrollIntoView({ block: 'start' }); window.scrollBy(0, -6);")
        mp.wait_for_timeout(250)
        mp.screenshot(path=str(SHOTS / "mobile_saved_390.png"))
        mp.screenshot(path=str(TMP / "mobile_saved_390.png"))
        check("모바일 390: 내 목록 3편·진도", mp.locator(".saved-item").count() == 3 and "4화 봄" in text_of(mp, '.saved-item[data-slug="더-글로리"] .prog-val'))
        small_taps3 = mp.evaluate(TAP_JS)
        check("모바일 390: 터치 영역 ≥44px 위반 0 (내 목록)", len(small_taps3) == 0, small_taps3[:5])

        mp.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        mp.wait_for_timeout(200)
        fb = mp.locator(".foot").bounding_box()
        tb2 = mp.locator(".tabbar").bounding_box()
        check("모바일 390: 하단 내비가 본문(footer)을 가리지 않음", fb is not None and tb2 is not None and fb["y"] + fb["height"] <= tb2["y"] + 1,
              f"footer bottom={fb['y'] + fb['height'] if fb else None} tabbar top={tb2['y'] if tb2 else None}")
        mp.locator('.tabbar a[data-nav="possible"]').click()
        mp.wait_for_timeout(300)
        check("모바일 390: 하단 내비 '밤샘가능' → 탭 전환 24편",
              mp.locator('.tab[data-tab="possible"]').get_attribute("aria-pressed") == "true" and visible_cards(mp) == 24)
        mp.locator('.tabbar a[data-nav="saved"]').click()
        mp.wait_for_timeout(400)
        sb = mp.locator('#saved').bounding_box()
        check("모바일 390: 하단 내비 '내 목록' 클릭 → #saved 이동", mp.evaluate("location.hash") == "#saved" and sb is not None and sb["y"] < 120,
              f'hash={mp.evaluate("location.hash")} y={sb["y"] if sb else None}')
        check("모바일 390: 콘솔 에러 0 (전체)", len(merrors) == 0, merrors[:3])
        check("모바일 390: 실패 요청 0", len(mfailed) == 0, mfailed[:3])

        # =====================================================================
        # 360×740
        # =====================================================================
        sctx = browser.new_context(viewport={"width": 360, "height": 740}, locale="ko-KR")
        sp = sctx.new_page()
        serrors = []
        sp.on("console", lambda m: serrors.append(m.text) if m.type == "error" else None)
        sp.on("pageerror", lambda e: serrors.append(str(e)))
        sp.goto(base + "/index.html", wait_until="networkidle")
        sp.wait_for_selector(".card", timeout=15000)
        sp.wait_for_timeout(250)
        check("모바일 360: 가로 넘침 0", no_overflow(sp))
        check("모바일 360: 콘솔 에러 0", len(serrors) == 0, serrors[:3])
        boxes = {s: sp.locator(s).bounding_box() for s in ["#sky", "#drama-select", "#run-btn", "#result-main"]}
        check("모바일 360 above-the-fold: 시계·선택·버튼·결과 모두 740 안", all(b is not None and b["y"] + b["height"] <= 740 for b in boxes.values()), boxes)
        small360 = sp.evaluate(TAP_JS)
        check("모바일 360: 터치 영역 위반 0", len(small360) == 0, small360[:4])
        sp.screenshot(path=str(TMP / "mobile_360.png"))
        sp.goto(base + "/d/" + quote("더-글로리") + "/", wait_until="networkidle")
        check("모바일 360: 상세 가로 넘침 0", no_overflow(sp))
        sp.goto(base + f"/q/{SLUG}/", wait_until="networkidle")
        check("모바일 360: 질문 페이지 가로 넘침 0", no_overflow(sp))
        sp.goto(base + "/q/korean-dramas-all-time-ko/", wait_until="networkidle")
        check("모바일 360: 질문 페이지(역대) 가로 넘침 0", no_overflow(sp))
        check("모바일 360: 상세·질문 이동 후 콘솔/페이지 에러 0", len(serrors) == 0, serrors[:3])

        # =====================================================================
        # localStorage 차단 환경
        # =====================================================================
        bctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        bctx.add_init_script("""Object.defineProperty(window, 'localStorage', { configurable: true, get() { throw new DOMException('blocked', 'SecurityError'); } });""")
        bp = bctx.new_page()
        berr = []
        bp.on("pageerror", lambda e: berr.append(str(e)))
        bp.on("console", lambda m: berr.append(m.text) if m.type == "error" else None)
        bp.goto(base + "/index.html", wait_until="networkidle")
        bp.wait_for_selector(".card", timeout=15000)
        bp.wait_for_timeout(250)
        check("localStorage 차단: 안내 배너 표시", bp.locator("#storage-warning").is_visible())
        bp.evaluate("document.querySelectorAll('#list-more').forEach(b=>{for(let i=0;i<6;i++)b.click()})")
        bp.locator('.card .save-btn[data-save="더-글로리"]').scroll_into_view_if_needed()
        bp.locator('.card .save-btn[data-save="더-글로리"]').click()
        bp.wait_for_timeout(100)
        check("localStorage 차단: 화면 내 목록은 동작(메모리)", bp.locator(".saved-item").count() == 1)
        check("localStorage 차단: 콘솔 에러 0", len(berr) == 0, berr[:3])

        # =====================================================================
        # Canvas 실패 환경
        # =====================================================================
        cctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        cctx.add_init_script("""HTMLCanvasElement.prototype.toBlob = function (cb) { cb(null); };""")
        cp = cctx.new_page()
        cerr = []
        cp.on("pageerror", lambda e: cerr.append(str(e)))
        cp.on("console", lambda m: cerr.append(m.text) if m.type == "error" else None)
        cp.goto(base + "/index.html", wait_until="networkidle")
        cp.wait_for_selector(".card", timeout=15000)
        cp.wait_for_timeout(200)
        cp.locator("#btn-card").scroll_into_view_if_needed()
        cp.locator("#btn-card").click()
        cp.wait_for_timeout(200)
        check("Canvas 실패: 대체 안내 표시", cp.locator("#card-error").is_visible() and "캡처" in text_of(cp, "#card-error"), text_of(cp, "#card-error"))
        check("Canvas 실패: 오류 메시지 표시", "is-error" in (cp.locator("#action-msg").get_attribute("class") or ""))
        check("Canvas 실패: 콘솔/페이지 에러 0", len(cerr) == 0, cerr[:3])

        # =====================================================================
        # P0-1: 3초 지연 dramas.json → loading-skeleton + slow-notice 노출 후 정상 복구
        # =====================================================================
        dctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
        dp = dctx.new_page()
        derr = []
        dp.on("pageerror", lambda e: derr.append(str(e)))
        dp.on("console", lambda m: derr.append(m.text) if m.type == "error" else None)

        Handler.dramas_delay_sec = 3.5
        try:
            dp.goto(base + "/index.html", wait_until="domcontentloaded", timeout=60000)
            dp.wait_for_timeout(350)
            check("P0-1 지연 로드: 대기 중 loading-skeleton 표시", dp.locator('[data-testid="loading-skeleton"]').is_visible())
            dp.wait_for_selector('[data-testid="slow-notice"]:not([hidden])', timeout=6000)
            check("P0-1 지연 로드: 3초 경과 시 slow-notice 표시",
                  dp.locator('[data-testid="slow-notice"]').is_visible()
                  and "응답이 평소보다 느려요" in text_of(dp, '[data-testid="slow-notice"]'),
                  text_of(dp, '[data-testid="slow-notice"]'))
            dp.wait_for_selector(".card", timeout=10000)
            dp.wait_for_timeout(200)
            check("P0-1 지연 로드: 응답 완료 후 스켈레톤·느린 안내 숨김 + 262편 렌더",
                  (not dp.locator('[data-testid="loading-skeleton"]').is_visible())
                  and (not dp.locator('[data-testid="slow-notice"]').is_visible())
                  and dp.locator(".card").count() == n_dramas,
                  dp.locator(".card").count())
            check("P0-1 지연 로드: 콘솔/페이지 에러 0", len(derr) == 0, derr[:3])
        finally:
            Handler.dramas_delay_sec = 0.0

        # =====================================================================
        # P0-2: HTTP 500 dramas.json → error-banner + 22편 비상 폴백 + [다시 시도] 200 복구
        # =====================================================================
        ectx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        ep = ectx.new_page()
        epageerr = []
        ep.on("pageerror", lambda e: epageerr.append(str(e)))
        Handler.dramas_force_500 = True
        try:
            ep.goto(base + "/index.html", wait_until="networkidle", timeout=60000)
            ep.wait_for_selector('[data-testid="error-banner"]:not([hidden])', timeout=10000)
            ep.wait_for_timeout(200)
            check("P0-2 HTTP 500: error-banner 노출 + retry-fetch-btn 존재",
                  ep.locator('[data-testid="error-banner"]').is_visible()
                  and ep.locator('[data-testid="retry-fetch-btn"]').is_visible())
            check("P0-2 HTTP 500: 비상 스냅샷 23편(밤샘 가능 22편 + 기본작 더 글로리) 무중단 렌더",
                  ep.locator(".card").count() == stats["wiki_overnight_possible"] + 1
                  and text_of(ep, "#result-main") == "다음 날 오후 3:00에 끝납니다",
                  ep.locator(".card").count())
            check("P0-2 HTTP 500: 비상 스냅샷에서도 가로 넘침 0 · pageerror 0",
                  no_overflow(ep) and len(epageerr) == 0, epageerr[:3])
            Handler.dramas_force_500 = False
            e_post_err = []
            ep.on("console", lambda m: e_post_err.append(m.text) if m.type == "error" else None)
            ep.locator('[data-testid="retry-fetch-btn"]').click()
            ep.wait_for_function(f"document.querySelectorAll('.card').length === {n_dramas}", timeout=10000)
            ep.wait_for_timeout(150)
            check("P0-2 HTTP 500 → [다시 시도] 클릭 후 error-banner 숨김 + 전체 262편 복구 + 복구 구간 콘솔 에러 0",
                  (not ep.locator('[data-testid="error-banner"]').is_visible())
                  and ep.locator(".card").count() == n_dramas
                  and len(epageerr) == 0
                  and len(e_post_err) == 0,
                  {"cards": ep.locator(".card").count(), "post_err": e_post_err[:3]})
        finally:
            Handler.dramas_force_500 = False

        # =====================================================================
        # P0-3: 손상 URL(?d=!!!invalid!!! / 손상 together) 복구
        # =====================================================================
        uctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        up = uctx.new_page()
        uerr = []
        up.on("pageerror", lambda e: uerr.append(str(e)))
        up.on("console", lambda m: uerr.append(m.text) if m.type == "error" else None)
        up.goto(base + "/index.html?d=!!!invalid!!!", wait_until="networkidle", timeout=60000)
        up.wait_for_selector(".card", timeout=15000)
        up.wait_for_timeout(200)
        check("P0-3 손상 URL(?d=!!!invalid!!!): corrupted-url-banner 표시 + 크래시 0",
              up.locator('[data-testid="corrupted-url-banner"]').is_visible()
              and up.locator('[data-testid="reset-corrupted-btn"]').is_visible()
              and len(uerr) == 0,
              uerr[:3])
        up.locator('[data-testid="reset-corrupted-btn"]').click()
        up.wait_for_timeout(150)
        check("P0-3 손상 URL: [기본 화면으로 복구] 후 배너 숨김 · URL 정리 · 더 글로리 복원",
              (not up.locator('[data-testid="corrupted-url-banner"]').is_visible())
              and "invalid" not in up.url
              and up.locator("#drama-select").input_value() == "더-글로리",
              up.url)
        up.goto(base + "/index.html?d=" + quote("더-글로리") + "&together=broken", wait_until="networkidle", timeout=60000)
        up.wait_for_selector(".card", timeout=15000)
        up.wait_for_timeout(150)
        check("P0-3 손상 같이 밤새기 URL: corrupted-url-banner 표시 + 콘솔 에러 0",
              up.locator('[data-testid="corrupted-url-banner"]').is_visible() and len(uerr) == 0, uerr[:3])

        # =====================================================================
        # P1: 밤샘 불가 89.5% 전용 안전 하차 + N박 분할 + 이어달리기 + 안전 하차 .ics
        # =====================================================================
        pctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", accept_downloads=True)
        pp = pctx.new_page()
        perr = []
        pp.on("pageerror", lambda e: perr.append(str(e)))
        pp.on("console", lambda m: perr.append(m.text) if m.type == "error" else None)
        pp.goto(base + "/index.html", wait_until="networkidle", timeout=60000)
        pp.wait_for_selector(".card", timeout=15000)
        pp.wait_for_timeout(200)

        mn_txt = text_of(pp, '[data-testid="multinight-plan"]')
        check("P1 더 글로리: multinight-plan 노출 + 안전 하차 4화 끝(03:00) + 07:00 기상 사수",
              pp.locator('[data-testid="multinight-plan"]').is_visible()
              and "4화 끝(03:00)" in mn_txt
              and "07:00 기상 사수" in mn_txt
              and "남은 수면 4시간" in mn_txt,
              mn_txt[:220])
        check("P1 더 글로리: 4박 분할 일정표 (1일차~4일차 · 완주) + 210편 N박 분포 캡션 + GenRank 직접 링크",
              pp.locator("#mn-days .mn-day").count() == 4
              and "1~4화" in mn_txt and "13~16화" in mn_txt and "완주" in mn_txt
              and "전체 210편" in text_of(pp, '[data-testid="mn-dist-caption"]')
              and "1박 22편" in text_of(pp, '[data-testid="mn-dist-caption"]')
              and "genrank.com/ko-kr/e/더-글로리" in (pp.locator("#mn-entity-link").get_attribute("href") or "")
              and "genrank.com/ko-kr/q/" in (pp.locator("#mn-question-link").get_attribute("href") or ""),
              mn_txt[:220])
        pp.locator('[data-testid="mark-day1-done"]').click()
        pp.wait_for_timeout(150)
        cont_txt = text_of(pp, "#mn-continue-line")
        stored_p1 = pp.evaluate("localStorage.getItem('hanbam.saved.v1')") or ""
        check("P1 더 글로리: [1일차 4화 완료 표시] → localStorage 진도 4 + 내일 밤 남은 12화 재계산",
              '"progress":4' in stored_p1
              and pp.locator("#mn-continue-line").is_visible()
              and "남은 12화" in cont_txt,
              cont_txt)
        with pp.expect_download(timeout=15000) as sdl:
            pp.locator('[data-testid="btn-safe-ics"]').click()
        sd = sdl.value
        safe_ics_path = TMP / "safe-stop-test.ics"
        sd.save_as(str(safe_ics_path))
        safe_ics_raw = safe_ics_path.read_bytes().decode("utf-8")
        safe_ics = safe_ics_raw.replace("\r\n ", "")
        check("P1 안전 하차 알람 .ics 다운로드(파일명·VALARM·출처·75옥텟)",
              sd.suggested_filename == "hanbam-safe-stop-더-글로리.ics"
              and "BEGIN:VALARM" in safe_ics
              and ATTR in safe_ics
              and all(len(l.encode("utf-8")) <= 75 for l in safe_ics_raw.split("\r\n")),
              sd.suggested_filename)
        # 밤샘 가능작 선택 시 multinight-plan 숨김
        pp.select_option("#drama-select", "마스크걸")
        pp.wait_for_timeout(120)
        check("P1 밤샘 가능작(마스크걸): multinight-plan 숨김",
              not pp.locator('[data-testid="multinight-plan"]').is_visible())
        # 수동 정정 회차별 실측 분량 적용 확인 (트렁크 8부작 503분: 1~3화 실측 합 182분 → 3화 끝 02:02 하차 · 남은 수면 4시간 58분)
        pp.select_option("#drama-select", "트렁크-드라마")
        pp.wait_for_timeout(120)
        tr_txt = text_of(pp, '[data-testid="multinight-plan"]')
        tr_ep3_sum = sum(by_slug["트렁크-드라마"]["runtime_episode_mins"][:3])
        tr_end_h, tr_end_m = divmod((1380 + tr_ep3_sum) % 1440, 60)
        tr_sleep_h, tr_sleep_m = divmod(1860 - (1380 + tr_ep3_sum), 60)
        expected_end = f"{tr_end_h:02d}:{tr_end_m:02d}"
        expected_sleep = f"{tr_sleep_h}시간 {tr_sleep_m}분"
        check(f"P1 수동 정정(트렁크): 회차별 실측 분량 누적 → 3화 끝({expected_end}) 안전 하차 · 남은 수면 {expected_sleep} + 최장 회차 경고 + GenRank 링크 갱신",
              pp.locator('[data-testid="multinight-plan"]').is_visible()
              and f"3화 끝({expected_end})" in tr_txt
              and expected_sleep in tr_txt
              and pp.locator('[data-testid="mn-peak-line"]').is_visible()
              and "최장 회차: 8화 72분" in text_of(pp, '[data-testid="mn-peak-line"]')
              and "트렁크" in (pp.locator("#mn-entity-link").get_attribute("href") or ""),
              tr_txt[:260])
        pp.locator('[data-testid="mark-day1-done"]').click()
        pp.wait_for_timeout(120)
        check("P1 트렁크 1일차 3화 완료 → 내일 밤 남은 5화 1박 완주 가능",
              "남은 5화" in text_of(pp, "#mn-continue-line")
              and "1박 완주 가능" in text_of(pp, "#mn-continue-line"),
              text_of(pp, "#mn-continue-line"))

        # 실시간 안전 하차 카운트다운 타이머 (더 글로리: 시작 → 상태 노출 → 새로고침 복원 → 끄기)
        pp.select_option("#drama-select", "더-글로리")
        pp.wait_for_timeout(120)
        pp.locator('[data-testid="live-timer-btn"]').click()
        pp.wait_for_timeout(150)
        lt_txt = text_of(pp, '[data-testid="live-timer-status"]')
        lt_store = pp.evaluate("localStorage.getItem('hanbam_live_timer_v1')") or ""
        check("P1 실시간 하차 타이머: 클릭 시 live-timer-status 노출 + localStorage 저장 + 버튼 토글",
              pp.locator('[data-testid="live-timer-status"]').is_visible()
              and "지금 시청 중" in lt_txt
              and "남음" in lt_txt
              and "더-글로리" in lt_store
              and "하차 타이머 끄기" in text_of(pp, '[data-testid="live-timer-btn"]'),
              {"status": lt_txt, "store": lt_store[:120]})
        pp.reload(wait_until="networkidle")
        pp.wait_for_selector(".card", timeout=15000)
        pp.wait_for_timeout(200)
        check("P1 실시간 하차 타이머: 새로고침 후 자동 복원",
              pp.locator('[data-testid="live-timer-status"]').is_visible()
              and "지금 시청 중" in text_of(pp, '[data-testid="live-timer-status"]')
              and "하차 타이머 끄기" in text_of(pp, '[data-testid="live-timer-btn"]'),
              text_of(pp, '[data-testid="live-timer-status"]'))
        pp.locator('[data-testid="live-timer-btn"]').click()
        pp.wait_for_timeout(120)
        check("P1 실시간 하차 타이머: 끄기 토글 시 상태 숨김 + localStorage 정리",
              (not pp.locator('[data-testid="live-timer-status"]').is_visible())
              and (pp.evaluate("localStorage.getItem('hanbam_live_timer_v1')") is None)
              and "지금 1화 시작" in text_of(pp, '[data-testid="live-timer-btn"]'))
        check("P1 전체 시나리오 콘솔/페이지 에러 0", len(perr) == 0, perr[:3])

        browser.close()

    # ---------- 리포트 ----------
    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    report = {"passed": passed, "total": total, "failed": [r for r in results if not r["ok"]], "results": results}
    (ROOT / "tests" / "verify_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nPLAYWRIGHT {passed}/{total} passed")
    if passed != total:
        print("FAILED:")
        for r in report["failed"]:
            print(" -", r["check"], "|", r["detail"])
        return 1
    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
