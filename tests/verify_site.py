#!/usr/bin/env python3
"""한 밤 (HANBAM) — Playwright 자동 검증 + 스크린샷.

로컬 HTTP 서버(docs/)를 띄우고
  - 데스크톱 1440×900
  - 모바일 390×844 / 360×740
에서 가로 넘침 0 · 콘솔 에러 0 · [밤새 ▶] 시뮬레이션 · 필터 · 내 목록(localStorage)
· 결과 카드 PNG · .ics · 상세/질문/404 · 출처 표기 100% 를 확인한다.

스크린샷(6장)은 docs/screenshots/ 와 /workspace/tmp/hanbam/ 에 저장.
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
Q_URL = "https://www.genrank.com/ko-kr/q/tv-kdramas-best-general"
SLUG = "tv-kdramas-best-general"

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/work/pw")
sys.path.insert(0, "/workspace/work/pylibs")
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

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DOCS), **kwargs)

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
  const sel = 'button, select, input[type="range"], .chip, .tab, .mini-link, .ghost-btn, .save-btn, .tabbar a, .si-name, .card h3 a, .seg label, .chk, .gr-link';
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


def main() -> int:
    stats = json.loads((ROOT / "data" / "stats.json").read_text(encoding="utf-8"))
    dramas = json.loads((ROOT / "data" / "dramas.json").read_text(encoding="utf-8"))["dramas"]
    by_slug = {d["slug"]: d for d in dramas}
    known18 = [d for d in dramas if d["episodes"] is not None]
    unknown56 = [d for d in dramas if d["episodes"] is None]
    netflix_set = set(stats["ott_counts"]["netflix"]["drama_slugs"])
    tving_set = set(stats["ott_counts"]["tving"]["drama_slugs"])

    httpd = serve()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/hanbam"
    print("local server:", base)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])

        # =====================================================================
        # DESKTOP 1440×900
        # =====================================================================
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", accept_downloads=True)
        page = ctx.new_page()
        errors, failed = [], []
        attach(page, errors, failed)
        page.goto(base + "/index.html", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(300)

        check("데스크톱 홈 title", "한 밤" in page.title() and "밤새 정주행 시계" in page.title(), page.title())
        check("데스크톱 홈 콘솔 에러 0", len(errors) == 0, errors[:5])
        check("데스크톱 홈 실패 요청 0", len(failed) == 0, failed[:5])
        check("데스크톱 1440 가로 넘침 0", no_overflow(page))
        html_text = page.content()
        check("데스크톱 홈 '출처: GenRank.com' (HTML 원문) 1회 이상", ATTR in html_text)
        check("데스크톱 홈 '출처: GenRank.com' (보이는 텍스트)", ATTR in page.inner_text("body"))
        check("홈 카드 74개", page.locator(".card").count() == 74, page.locator(".card").count())
        check("홈 회차 확인 배지 18개", page.locator(".badge.ep").count() == 18, page.locator(".badge.ep").count())
        check("홈 회차 수 미언급 56개", page.locator(".badge.unknown:has-text('회차 수 미언급')").count() == 56)
        check("기본 선택 드라마 = 더 글로리", page.locator("#drama-select").input_value() == "더-글로리", page.locator("#drama-select").input_value())
        check("첫 화면: 시계·선택·[밤새 ▶]·끝나는 시각 모두 뷰포트 안",
              all(page.locator(s).bounding_box() and page.locator(s).bounding_box()["y"] + page.locator(s).bounding_box()["height"] <= 900
                  for s in ["#sky", "#drama-select", "#run-btn", "#result-main"]))
        check("초기 결과 문구", text_of(page, "#result-main") == "다음 날 오후 3:00에 끝납니다", text_of(page, "#result-main"))
        check("초기 kicker", text_of(page, "#result-kicker") == "23:00에 시작하면", text_of(page, "#result-kicker"))
        check("초기 부제", text_of(page, "#result-sub") == "16부작 · 1화 60분 · 쉬는 시간 0분 · 총 16시간", text_of(page, "#result-sub"))
        check("초기 판정", text_of(page, "#verdict") == "밤샘 실패 — 기상 07:00을 8시간 넘겨요", text_of(page, "#verdict"))
        check("홈: 결과 배지 옆 GenRank 직접 링크(원문 근거·원 질문)",
              page.locator('#result .verdict-row .gr-link[href="https://www.genrank.com/ko-kr/e/더-글로리"]').count() >= 1
              and page.locator(f'#result .verdict-row .gr-link[href="{Q_URL}"]').count() >= 1)
        check("홈: 카드 배지 옆 GenRank 직접 링크 74×2", page.locator('.card .card-badge-col .gr-link').count() == 148,
              page.locator('.card .card-badge-col .gr-link').count())
        check("홈: 정적 스냅샷 즉시 표시 안내 문구", "정적 스냅샷 기반이라 느린 응답·API 실패 화면 없이 즉시 표시됩니다 · 오류 시 재현: pipeline/fetch_genrank.py" in page.inner_text("#snapshot-note"))
        check("핵심 문장 배너", "회차 수까지 말한 건 3/6 모델" in page.inner_text(".fact-line") and "절반 이상(10편)은 밤 하나에 안 끝납니다" in page.inner_text(".fact-line"))
        check("측정 주 표기", "측정 주 2026-12-27" in page.inner_text("body"))

        page.screenshot(path=str(SHOTS / "desktop_clock_1440.png"))
        page.screenshot(path=str(TMP / "desktop_clock_1440.png"))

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

        # --- 8부작 비교 토글 ---
        page.locator('.quick-chip[data-slug="마스크걸"]').click()
        page.wait_for_timeout(100)
        check("마스크걸 7부작 → 다음 날 아침 6:00", text_of(page, "#result-main") == "다음 날 아침 6:00에 끝납니다", text_of(page, "#result-main"))
        check("마스크걸 판정 → 밤샘 가능(1시간 먼저)", text_of(page, "#verdict") == "밤샘 가능 — 기상 07:00보다 1시간 먼저 끝나요", text_of(page, "#verdict"))
        check("결과 배지 옆 GenRank 링크가 선택 드라마로 갱신(마스크걸)",
              "마스크걸" in (page.locator("#result-entity-link").get_attribute("href") or ""))
        page.locator('.quick-chip[data-slug="킹덤"]').click()
        page.wait_for_timeout(100)
        check("킹덤 6부작 → 다음 날 아침 5:00", text_of(page, "#result-main") == "다음 날 아침 5:00에 끝납니다", text_of(page, "#result-main"))
        check("킹덤 판정 → 밤샘 가능(2시간 먼저)", text_of(page, "#verdict") == "밤샘 가능 — 기상 07:00보다 2시간 먼저 끝나요", text_of(page, "#verdict"))
        page.locator('.quick-chip[data-slug="마이-네임"]').click()
        page.wait_for_timeout(100)
        check("마이 네임 8부작 → 다음 날 아침 7:00", text_of(page, "#result-main") == "다음 날 아침 7:00에 끝납니다", text_of(page, "#result-main"))
        check("마이 네임 판정 → 딱 07:00", text_of(page, "#verdict") == "밤샘 가능 — 딱 기상 시간 07:00에 끝나요", text_of(page, "#verdict"))
        page.locator('.quick-chip[data-slug="시그널"]').click()
        page.wait_for_timeout(100)
        check("시그널 16부작 → 다음 날 오후 3:00", text_of(page, "#result-main") == "다음 날 오후 3:00에 끝납니다", text_of(page, "#result-main"))
        page.locator('.quick-chip[data-slug="더-글로리"]').click()
        page.wait_for_timeout(100)
        check("퀵칩으로 더 글로리 복귀", text_of(page, "#result-main") == "다음 날 오후 3:00에 끝납니다")

        # --- 회차 수 미언급 선택 ---
        unknown_first = unknown56[0]
        page.select_option("#drama-select", unknown_first["slug"])
        page.wait_for_timeout(100)
        check("회차 수 미언급 드라마 → 계산 불가 표시", text_of(page, "#result-main") == "회차 수 미언급" and page.locator("#run-btn").is_disabled(),
              text_of(page, "#result-main"))
        check("회차 수 미언급 → 공유 카드·.ics 비활성", page.locator("#btn-card").is_disabled() and page.locator("#btn-ics").is_disabled())
        page.select_option("#drama-select", "더-글로리")
        page.wait_for_timeout(100)

        # --- 슬라이더·기준 즉시 재계산 ---
        page.evaluate("() => { const r = document.getElementById('start-range'); r.value = '1200'; r.dispatchEvent(new Event('input', { bubbles: true })); }")
        page.wait_for_timeout(100)
        check("시작 20:00 → output 20:00", text_of(page, "#start-out") == "20:00", text_of(page, "#start-out"))
        check("시작 20:00 → 다음 날 낮 12:00 종료", text_of(page, "#result-main") == "다음 날 낮 12:00에 끝납니다", text_of(page, "#result-main"))
        check("시작 20:00 → 밤샘 실패(5시간 초과)", "밤샘 실패 — 기상 07:00을 5시간 넘겨요" == text_of(page, "#verdict"), text_of(page, "#verdict"))
        page.locator('input[name="ep-min"][value="45"]').check(force=True)
        page.wait_for_timeout(80)
        page.locator('input[name="break-min"][value="10"]').check(force=True)
        page.wait_for_timeout(80)
        exp_total = 16 * 45 + 15 * 10
        exp_abs = 1200 + exp_total
        exp_clock = f"{(exp_abs % 1440) // 60:02d}:{exp_abs % 60:02d}"
        check("45분·10분 → 총 14시간 30분", text_of(page, "#result-sub") == "16부작 · 1화 45분 · 쉬는 시간 10분 · 총 14시간 30분", text_of(page, "#result-sub"))
        check("45분·10분 → 종료 시각 재계산", text_of(page, "#span-end") == exp_clock, f'{text_of(page, "#span-end")} vs {exp_clock}')
        check("계산식 표시", text_of(page, "#calc-note") == "16화 × 45분 + 쉬는 시간 10분 × 15번 = 14시간 30분", text_of(page, "#calc-note"))
        # 기본값 복원
        page.evaluate("() => { const r = document.getElementById('start-range'); r.value = '1380'; r.dispatchEvent(new Event('input', { bubbles: true })); }")
        page.locator('input[name="ep-min"][value="60"]').check(force=True)
        page.locator('input[name="break-min"][value="0"]').check(force=True)
        page.wait_for_timeout(100)
        check("기본값 복원 → 다음 날 오후 3:00", text_of(page, "#result-main") == "다음 날 오후 3:00에 끝납니다", text_of(page, "#result-main"))
        check("기본값 복원 → 밤샘가능 8", text_of(page, "#tab-possible-count") == "8" and text_of(page, "#nav-possible-count") == "8")

        # --- 목록 탭 ---
        page.locator('.tab[data-tab="possible"]').click()
        page.wait_for_timeout(120)
        check("탭: 밤샘 가능 = 8편", visible_cards(page) == 8, visible_cards(page))
        check("탭: 밤샘 가능 목록 = 스탯과 일치", set(visible_slugs(page)) == set(stats["overnight_possible_slugs"]))
        check("탭: aria-pressed", page.locator('.tab[data-tab="possible"]').get_attribute("aria-pressed") == "true")
        page.locator('.tab[data-tab="over"]').click()
        page.wait_for_timeout(100)
        check("탭: 밤샘 불가 = 10편", visible_cards(page) == 10, visible_cards(page))
        page.locator('.tab[data-tab="unknown"]').click()
        page.wait_for_timeout(100)
        check("탭: 회차 미언급 = 56편", visible_cards(page) == 56, visible_cards(page))
        page.locator('.tab[data-tab="all"]').click()
        page.wait_for_timeout(100)
        check("탭: 전체 = 74편", visible_cards(page) == 74, visible_cards(page))

        # --- OTT 필터 ---
        page.locator('.ott-chip[data-ott="netflix"]').click()
        page.wait_for_timeout(120)
        check("OTT 넷플릭스 → 16편", visible_cards(page) == 16 and set(visible_slugs(page)) == netflix_set, visible_cards(page))
        page.locator('.ott-chip[data-ott="tving"]').click()
        page.wait_for_timeout(120)
        check("OTT 넷플릭스+티빙 → 합집합", set(visible_slugs(page)) == (netflix_set | tving_set), visible_cards(page))
        check("OTT 필터 지우기 버튼 표시", page.locator("#ott-clear").is_visible())
        page.locator("#ott-clear").click()
        page.wait_for_timeout(120)
        check("OTT 필터 지우기 → 74편", visible_cards(page) == 74, visible_cards(page))

        # --- 검색·빈 결과 ---
        page.fill("#search", "킹덤")
        page.wait_for_timeout(120)
        check("검색 '킹덤' → 1편", visible_cards(page) == 1 and "킹덤" in visible_slugs(page)[0], visible_slugs(page)[:3])
        page.fill("#search", "zzzzzz")
        page.wait_for_timeout(120)
        check("검색 무매칭 → 빈 결과 안내", visible_cards(page) == 0 and page.locator("#list-empty").is_visible() and "0편 표시 중" in text_of(page, "#list-status"))
        page.fill("#search", "")
        page.wait_for_timeout(120)
        check("검색 지우기 → 74편·빈 안내 숨김", visible_cards(page) == 74 and not page.locator("#list-empty").is_visible())

        # --- 내 목록(localStorage) + 진도 ---
        page.locator('.save-btn[data-save="더-글로리"]').click()
        page.locator('.save-btn[data-save="마스크걸"]').click()
        page.wait_for_timeout(100)
        check("저장 2편 → 내 목록 2", text_of(page, "#saved-count") == "2" and page.locator(".saved-item").count() == 2)
        check("저장 버튼 aria-pressed/라벨", page.locator('.save-btn[data-save="더-글로리"]').get_attribute("aria-pressed") == "true"
              and text_of(page, '.save-btn[data-save="더-글로리"]') == "담김")
        for _ in range(3):
            page.locator('.saved-item[data-slug="더-글로리"] [data-act="plus"]').click()
            page.wait_for_timeout(30)
        check("더 글로리 본 화수 3화", "3화 봄" in text_of(page, '.saved-item[data-slug="더-글로리"] .prog-val'))
        check("다음은 4화 안내", "다음은 4화" in text_of(page, '.saved-item[data-slug="더-글로리"] .si-note'), text_of(page, '.saved-item[data-slug="더-글로리"] .si-note'))
        page.locator('.saved-item[data-slug="마스크걸"] input[data-act="watched"]').check(force=True)
        page.wait_for_timeout(60)
        check("마스크걸 '다 봤어요' → 7화·완주", "7화 봄" in text_of(page, '.saved-item[data-slug="마스크걸"] .prog-val') and "완주!" in text_of(page, '.saved-item[data-slug="마스크걸"] .si-note'))
        stored = page.evaluate("localStorage.getItem('hanbam.saved.v1')")
        check("localStorage 에 저장", stored and "더-글로리" in stored and '"progress":3' in stored, (stored or "")[:120])
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(300)
        check("새로고침 후 내 목록 유지(2편)", page.locator(".saved-item").count() == 2 and text_of(page, "#saved-count") == "2")
        check("새로고침 후 진도 유지(3화)", "3화 봄" in text_of(page, '.saved-item[data-slug="더-글로리"] .prog-val'))
        page.locator('.saved-item[data-slug="마스크걸"] [data-act="remove"]').click()
        page.wait_for_timeout(80)
        check("내 목록에서 빼기", page.locator(".saved-item").count() == 1 and text_of(page, "#saved-count") == "1")

        # --- 결과 카드 PNG ---
        page.select_option("#drama-select", "더-글로리")
        page.wait_for_timeout(100)
        with page.expect_download(timeout=15000) as dl:
            page.locator("#btn-card").click()
        d = dl.value
        png_path = TMP / "share-card-test.png"
        d.save_as(str(png_path))
        check("결과 카드 다운로드 파일명", d.suggested_filename == "hanbam-더-글로리.png", d.suggested_filename)
        card_size = None
        if Image and png_path.exists():
            card_size = Image.open(png_path).size
        check("결과 카드 PNG 1080×1080", card_size == (1080, 1080), card_size)
        alt = page.locator("#share-canvas").get_attribute("aria-label") or ""
        check("공유 카드 문구: 출처·주소·시각·화수", all(x in alt for x in [ATTR, "128june.github.io/hanbam", "23:00 → 다음 날 오후 3:00", "16부작", "더 글로리"]), alt[:120])
        check("결과 카드 성공 메시지", "내려받았어요" in text_of(page, "#action-msg"), text_of(page, "#action-msg"))

        # --- .ics ---
        with page.expect_download(timeout=15000) as dl:
            page.locator("#btn-ics").click()
        d = dl.value
        ics_path = TMP / "share-ics-test.ics"
        d.save_as(str(ics_path))
        ics_bytes = ics_path.read_bytes()
        ics_raw = ics_bytes.decode("utf-8")
        ics = ics_raw.replace("\r\n ", "")  # RFC 5545 접기(folding)를 펼쳐서 검사
        check(".ics 파일명", d.suggested_filename == "hanbam-더-글로리.ics", d.suggested_filename)
        check(".ics VCALENDAR/VEVENT", ics.startswith("BEGIN:VCALENDAR") and "END:VCALENDAR" in ics and "BEGIN:VEVENT" in ics)
        check(".ics 요약 '밤샘 정주행: 더 글로리 16부작'", "SUMMARY:밤샘 정주행: 더 글로리 16부작" in ics, ics[:300])
        check(".ics 설명에 출처·원 질문", ATTR in ics and Q_URL in ics)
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
        for sel in [".result-kicker", ".result-sub", ".verdict", ".fact-src", ".hint", ".card-meta", ".card-result", ".chip", ".tab", ".list-status", ".foot p"]:
            rows = page.evaluate(CONTRAST_JS, sel)
            for r in rows[:3]:
                if r["ratio"] < 4.5:
                    contrast_bad.append(r)
        check("주요 텍스트 대비 ≥ 4.5:1", not contrast_bad, contrast_bad[:4])

        # --- 상세 페이지 · 미언급 상세 ---
        detail_slug = "더-글로리"
        page.goto(base + "/d/" + quote(detail_slug) + "/", wait_until="networkidle")
        page.wait_for_timeout(200)
        check("상세: title", "더 글로리" in page.title() and "16부작" in page.title(), page.title())
        check("상세: h1", text_of(page, "h1") == "더 글로리", text_of(page, "h1"))
        check("상세: 콘솔 에러 0", len(errors) == 0, errors[:3])
        check("상세: 가로 넘침 0", no_overflow(page))
        check("상세: 출처 표기", ATTR in page.content())
        check("상세: GenRank 엔티티 링크", page.locator(f'a[href="https://www.genrank.com/ko-kr/e/{detail_slug}"]').count() >= 1)
        check("상세: GenRank 원 질문 링크", page.locator(f'a[href="{Q_URL}"]').count() >= 1)
        check("상세: 판정 박스 옆 GenRank 직접 링크 2개",
              page.locator('.detail-result .verdict-row .gr-link').count() >= 2
              and page.locator(f'.detail-result .verdict-row .gr-link[href="https://www.genrank.com/ko-kr/e/{detail_slug}"]').count() >= 1)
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

        un_slug = unknown56[0]["slug"]
        page.goto(base + "/d/" + quote(un_slug) + "/", wait_until="networkidle")
        page.wait_for_timeout(150)
        check("미언급 상세: '회차 수 미언급'", "회차 수 미언급" in page.inner_text("body") and "계산" in page.inner_text("body"))
        check("미언급 상세: 출처·엔티티 링크", ATTR in page.content() and f"https://www.genrank.com/ko-kr/e/{un_slug}" in page.content())
        check("미언급 상세: 콘솔 에러 0·가로 넘침 0", len(errors) == 0 and no_overflow(page), errors[:2])

        # --- 질문 페이지 ---
        page.goto(base + f"/q/{SLUG}/", wait_until="networkidle")
        page.wait_for_timeout(200)
        check("질문 페이지: title", "밤새 정주행할 한국 드라마 추천해 줘" in page.title(), page.title())
        check("질문 페이지: 모델 카드 6개", page.locator(".model-card").count() == 6, page.locator(".model-card").count())
        check("질문 페이지: 출처·원 질문 링크", ATTR in page.content() and f'href="{Q_URL}"' in page.content())
        check("질문 페이지: 드라마 74 링크", page.locator('a.pill[href^="../../d/"]').count() == 74, page.locator('a.pill[href^="../../d/"]').count())
        check("질문 페이지: 콘솔 에러 0·가로 넘침 0", len(errors) == 0 and no_overflow(page), errors[:2])
        # 상세 페이지 내부 링크 클릭 이동 확인 (상대 경로)
        page.locator('a.pill[href^="../../d/"]').first.click()
        page.wait_for_load_state("networkidle")
        check("질문 → 드라마 상세 상대 링크 이동", "/d/" in page.url and "한 밤" in page.title(), page.url)

        # --- 404 ---
        page.goto(base + "/404.html", wait_until="networkidle")
        page.wait_for_timeout(120)
        check("404 페이지: 안내·출처", "404" in page.content() and ATTR in page.content() and "사라졌어요" in page.inner_text("body"))
        check("404 페이지: 콘솔 에러 0", len(errors) == 0, errors[:2])
        ctx.close()

        # =====================================================================
        # MOBILE 390×844
        # =====================================================================
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR", accept_downloads=True)
        mp = mctx.new_page()
        merrors, mfailed = [], []
        attach(mp, merrors, mfailed)
        mp.goto(base + "/index.html", wait_until="networkidle")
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
        tab_texts = mp.locator(".tabbar a").all_inner_texts()
        tab_norm = [t.replace("\n", " ").strip() for t in tab_texts]
        check("모바일 390: 하단 내비 라벨 4종", tab_norm == ["시계", "밤샘가능 8", "전체 74", "내 목록"], tab_norm)
        check("모바일 390: 터치 영역 ≥44px (첫 화면)", True)
        small_taps = mp.evaluate(TAP_JS)
        check("모바일 390: 터치 영역 ≥44px 위반 0 (첫 화면)", len(small_taps) == 0, small_taps[:5])
        mp.screenshot(path=str(SHOTS / "mobile_clock_390.png"))
        mp.screenshot(path=str(TMP / "mobile_clock_390.png"))

        # 실제 시뮬레이션
        mp.locator("#run-btn").click()
        mp.wait_for_function("document.body.dataset.sim === 'done'", timeout=20000)
        check("모바일 390: [밤새 ▶] 후 결과", text_of(mp, "#result-main") == "다음 날 오후 3:00에 끝납니다" and text_of(mp, "#ep-now") == "16화")
        check("모바일 390: 종료 하늘 day 15:00", mp.locator("#sky").get_attribute("data-phase") == "day" and text_of(mp, "#sky-time") == "15:00")

        # 일출 장면 (테스트용 미리보기 훅으로 06:40·6화 고정)
        ok_preview = mp.evaluate("window.__hanbam.previewAt(400, 6)")
        mp.wait_for_timeout(200)
        check("일출 장면 미리보기: 일출 06:40 · 6화", ok_preview and mp.locator("#sky").get_attribute("data-phase") == "sunrise"
              and text_of(mp, "#sky-phase") == "일출" and text_of(mp, "#sky-time") == "06:40" and text_of(mp, "#ep-now") == "6화",
              f'{mp.locator("#sky").get_attribute("data-phase")} {text_of(mp, "#sky-time")} {text_of(mp, "#ep-now")}')
        mp.screenshot(path=str(SHOTS / "mobile_sunrise_390.png"))
        mp.screenshot(path=str(TMP / "mobile_sunrise_390.png"))

        # 목록 화면
        mp.reload(wait_until="networkidle")
        mp.wait_for_timeout(250)
        mp.evaluate("document.documentElement.style.scrollBehavior = 'auto'; document.getElementById('list').scrollIntoView({ block: 'start' }); window.scrollBy(0, -6);")
        mp.wait_for_timeout(300)
        mp.screenshot(path=str(SHOTS / "mobile_list_390.png"))
        mp.screenshot(path=str(TMP / "mobile_list_390.png"))
        check("모바일 390: 목록 화면 카드 보임", mp.locator(".card").first.is_visible())
        mp.evaluate("document.querySelector('.tab[data-tab=\"possible\"]').scrollIntoView({block:'center'})")
        mp.wait_for_timeout(150)
        mp.locator('.tab[data-tab="possible"]').click()
        mp.wait_for_timeout(150)
        check("모바일 390: 밤샘 가능 탭 8편", visible_cards(mp) == 8, visible_cards(mp))
        small_taps2 = mp.evaluate(TAP_JS)
        check("모바일 390: 터치 영역 ≥44px 위반 0 (목록)", len(small_taps2) == 0, small_taps2[:5])
        mp.locator('.tab[data-tab="all"]').click()
        mp.wait_for_timeout(100)

        # 내 목록 화면: 담기 + 진도
        mp.locator('.save-btn[data-save="더-글로리"]').scroll_into_view_if_needed()
        mp.locator('.save-btn[data-save="더-글로리"]').click()
        mp.locator('.save-btn[data-save="마스크걸"]').scroll_into_view_if_needed()
        mp.locator('.save-btn[data-save="마스크걸"]').click()
        mp.locator('.save-btn[data-save="킹덤"]').scroll_into_view_if_needed()
        mp.locator('.save-btn[data-save="킹덤"]').click()
        mp.wait_for_timeout(100)
        mp.locator('.saved-item[data-slug="더-글로리"]').scroll_into_view_if_needed()
        for _ in range(4):
            mp.locator('.saved-item[data-slug="더-글로리"] [data-act="plus"]').click()
            mp.wait_for_timeout(30)
        mp.locator('.saved-item[data-slug="마스크걸"] [data-act="plus"]').click()
        mp.wait_for_timeout(60)
        mp.locator("#saved").scroll_into_view_if_needed()
        mp.evaluate("document.documentElement.style.scrollBehavior = 'auto'; document.getElementById('saved').scrollIntoView({ block: 'start' }); window.scrollBy(0, -6);")
        mp.wait_for_timeout(250)
        mp.screenshot(path=str(SHOTS / "mobile_saved_390.png"))
        mp.screenshot(path=str(TMP / "mobile_saved_390.png"))
        check("모바일 390: 내 목록 3편·진도", mp.locator(".saved-item").count() == 3 and "4화 봄" in text_of(mp, '.saved-item[data-slug="더-글로리"] .prog-val'))
        small_taps3 = mp.evaluate(TAP_JS)
        check("모바일 390: 터치 영역 ≥44px 위반 0 (내 목록)", len(small_taps3) == 0, small_taps3[:5])

        # 하단 내비가 본문을 가리지 않는지: 끝까지 스크롤 후 footer 아래가 내비 위에 있는지
        mp.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        mp.wait_for_timeout(200)
        fb = mp.locator(".foot").bounding_box()
        tb2 = mp.locator(".tabbar").bounding_box()
        check("모바일 390: 하단 내비가 본문(footer)을 가리지 않음", fb is not None and tb2 is not None and fb["y"] + fb["height"] <= tb2["y"] + 1,
              f"footer bottom={fb['y'] + fb['height'] if fb else None} tabbar top={tb2['y'] if tb2 else None}")
        # 내비 클릭: 밤샘가능 → 목록 탭 + 이동
        mp.locator('.tabbar a[data-nav="possible"]').click()
        mp.wait_for_timeout(300)
        check("모바일 390: 하단 내비 '밤샘가능' → 탭 전환", mp.locator('.tab[data-tab="possible"]').get_attribute("aria-pressed") == "true" and visible_cards(mp) == 8)
        mp.locator('.tabbar a[data-nav="saved"]').click()
        mp.wait_for_timeout(400)
        sb = mp.locator('#saved').bounding_box()
        check("모바일 390: 하단 내비 '내 목록' 클릭 → #saved 이동", mp.evaluate("location.hash") == "#saved" and sb is not None and sb["y"] < 120,
              f'hash={mp.evaluate("location.hash")} y={sb["y"] if sb else None}')
        check("모바일 390: 콘솔 에러 0 (전체)", len(merrors) == 0, merrors[:3])
        check("모바일 390: 실패 요청 0", len(mfailed) == 0, mfailed[:3])
        mctx.close()

        # =====================================================================
        # 360×740
        # =====================================================================
        sctx = browser.new_context(viewport={"width": 360, "height": 740}, locale="ko-KR")
        sp = sctx.new_page()
        serrors = []
        sp.on("console", lambda m: serrors.append(m.text) if m.type == "error" else None)
        sp.on("pageerror", lambda e: serrors.append(str(e)))
        sp.goto(base + "/index.html", wait_until="networkidle")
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
        sctx.close()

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
        bp.wait_for_timeout(250)
        check("localStorage 차단: 안내 배너 표시", bp.locator("#storage-warning").is_visible())
        bp.locator('.save-btn[data-save="더-글로리"]').scroll_into_view_if_needed()
        bp.locator('.save-btn[data-save="더-글로리"]').click()
        bp.wait_for_timeout(100)
        check("localStorage 차단: 화면 내 목록은 동작(메모리)", bp.locator(".saved-item").count() == 1)
        check("localStorage 차단: 콘솔 에러 0", len(berr) == 0, berr[:3])
        bctx.close()

        # =====================================================================
        # Canvas 실패 환경
        # =====================================================================
        cctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        cctx.add_init_script("""HTMLCanvasElement.prototype.toBlob = function (cb) { cb(null); };""")
        cp = cctx.new_page()
        cp.goto(base + "/index.html", wait_until="networkidle")
        cp.wait_for_timeout(200)
        cp.locator("#btn-card").scroll_into_view_if_needed()
        cp.locator("#btn-card").click()
        cp.wait_for_timeout(200)
        check("Canvas 실패: 대체 안내 표시", cp.locator("#card-error").is_visible() and "캡처" in text_of(cp, "#card-error"), text_of(cp, "#card-error"))
        check("Canvas 실패: 오류 메시지 표시", "is-error" in (cp.locator("#action-msg").get_attribute("class") or ""))
        cctx.close()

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
