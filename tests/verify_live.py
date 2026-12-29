#!/usr/bin/env python3
"""배포 후 라이브 검증 — sitemap 전체 200 OK · 출처 표기 · 핵심 화면 스모크."""
import json
import os
import re
import sys
import time
import urllib.request
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://128june.github.io/hanbam"
ATTR = "출처: GenRank.com"
SLUG = "tv-kdramas-best-general"

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/work/pw")
sys.path.insert(0, "/workspace/work/pylibs")

UA = {"User-Agent": "Mozilla/5.0 hanbam-verify"}


def get(url, tries=3, timeout=30):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 + i * 2)
    return "ERR", str(last).encode()


def main() -> int:
    fails = []

    def check(name, cond, detail=""):
        print(("PASS" if cond else "FAIL"), "-", name, ("| " + str(detail)[:200]) if detail and not cond else "")
        if not cond:
            fails.append(name)

    # 대기 (Pages 빌드가 끝날 때까지 최대 60초)
    home_status, home_body = "ERR", b""
    for _ in range(12):
        home_status, home_body = get(SITE + "/", tries=1, timeout=20)
        if home_status == 200 and ATTR in home_body.decode("utf-8", "replace"):
            break
        time.sleep(5)
    check("라이브 홈 200 OK", home_status == 200, home_status)
    home_text = home_body.decode("utf-8", "replace")
    check("라이브 홈 출처 표기", ATTR in home_text)
    check("라이브 홈 카드 74개", home_text.count('<article class="card') == 74, home_text.count('<article class="card'))

    # sitemap 전체 200
    sm_status, sm_body = get(SITE + "/sitemap.xml")
    check("라이브 sitemap 200", sm_status == 200, sm_status)
    locs = re.findall(r"<loc>([^<]+)</loc>", sm_body.decode("utf-8", "replace"))
    check("라이브 sitemap URL 76개", len(locs) == 76, len(locs))

    def fetch_loc(u):
        st, body = get(u, tries=2, timeout=25)
        return u, st, ATTR.encode("utf-8") in body

    bad = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for u, st, attr_ok in ex.map(fetch_loc, locs):
            if st != 200 or not attr_ok:
                bad.append((u, st, attr_ok))
    check("라이브 sitemap 76 URL 전부 200 + 출처 표기", not bad, bad[:5])

    for extra in ["/robots.txt", "/og-image.png", "/404.html", "/q/" + SLUG + "/"]:
        st, body = get(SITE + extra)
        check(f"라이브 {extra} 200", st == 200, st)
    st, body = get(SITE + "/404.html")
    check("라이브 404 출처", ATTR in body.decode("utf-8", "replace"))

    # Playwright 라이브 스모크
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
            pg = ctx.new_page()
            errs = []
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(SITE + "/", wait_until="networkidle", timeout=60000)
            pg.wait_for_timeout(400)
            check("라이브 Playwright: 콘솔 에러 0", len(errs) == 0, errs[:3])
            check("라이브 Playwright: 카드 74", pg.locator(".card").count() == 74, pg.locator(".card").count())
            check("라이브 Playwright: 초기 결과 문구", pg.locator("#result-main").inner_text().strip() == "다음 날 오후 3:00에 끝납니다",
                  pg.locator("#result-main").inner_text())
            pg.locator("#run-btn").click()
            pg.wait_for_function("document.body.dataset.sim === 'done'", timeout=20000)
            check("라이브 Playwright: [밤새 ▶] → 16화·낮 15:00",
                  pg.locator("#ep-now").inner_text().strip() == "16화" and pg.locator("#sky").get_attribute("data-phase") == "day")
            check("라이브 Playwright: 가로 넘침 0",
                  pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"))
            pg.goto(SITE + "/d/" + urllib.parse.quote("더-글로리", safe="") + "/", wait_until="networkidle")
            check("라이브 상세: 제목·출처", "더 글로리" in pg.title() and ATTR in pg.content())
            check("라이브 상세: GenRank 엔티티 링크", pg.locator('a[href="https://www.genrank.com/ko-kr/e/더-글로리"]').count() >= 1)
            ctx.close()
            b.close()
    except Exception as e:  # noqa: BLE001
        check("라이브 Playwright 스모크", False, repr(e))

    print("\nLIVE", "OK" if not fails else f"FAIL ({len(fails)})")
    (ROOT / "tests" / "verify_live_report.json").write_text(json.dumps({"ok": not fails, "fails": fails}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
