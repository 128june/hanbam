# 한 밤 (HANBAM) — 밤새 정주행 시계

AI가 "밤새 정주행할 한국 드라마 추천해 줘"에 답한 드라마 **74편**을, 밤하늘 시계로 23:00부터 빨리 감아 **몇 시에 끝나는지** 보여 주는 정적 웹앱입니다.

- 라이브: <https://128june.github.io/hanbam/>
- 질문·AI 6곳 답변 원문: <https://128june.github.io/hanbam/q/tv-kdramas-best-general/>
- 데이터 원문: [GenRank.com — 밤새 정주행할 한국 드라마 추천해 줘](https://www.genrank.com/ko-kr/q/tv-kdramas-best-general)
- 측정 주 **2026-12-27** (2026-12-06~2026-12-27 4주 집계) · 방법론 7.3 · 응답 수집 2026-12-27 01:20–01:22 KST
- 60초 시연 영상 (YouTube 공개): <https://youtu.be/ezadyV99Hro>
- **출처: GenRank.com**

## 빠른 실행 방법 (Quick Start)

```bash
git clone https://github.com/128june/hanbam.git
cd hanbam

python3 pipeline/build_data.py        # 캐시 스냅샷 → data/dramas.json · data/stats.json (네트워크 없음)
python3 build_site.py                 # → docs/ 정적 사이트 77 HTML · og-image · sitemap · submission-copy
python3 tests/check_static.py         # 정적 검사 52개
python3 tests/test_fetch_genrank.py   # 단위 테스트 15개 (네트워크 없음)
python3 tests/verify_site.py          # Playwright 검증 135개 (1440×900 / 390×844 / 360×740 · 스크린샷)
```

- 필요 환경: Python 3.12+, Pillow(`python3 -m pip install pillow`), `verify_site.py`만 Playwright + Chromium.
- `build_site.py`는 `data/*.json` 캐시만 읽습니다 — **런타임 API 호출 없음**. GenRank API 재수집은 `GENRANK_API_KEY=... python3 pipeline/fetch_genrank.py`(키는 환경변수로만)로만 합니다.
- 매주 월요일 06:00 KST 자동 갱신: [`.github/workflows/weekly-refresh.yml`](.github/workflows/weekly-refresh.yml) (아래 ‘주간 자동 갱신’ 참고).

## 모바일·디자인 실측 (텍스트 근거)

| 측정 항목 | 실측값 | 확인 방법 |
|---|---|---|
| 뷰포트 3종 | `1440×900` · `390×844` · `360×740` | `tests/verify_site.py` 각 뷰포트 컨텍스트 |
| 가로 넘침 | **가로 넘침 0px** — 3종 모두 `scrollWidth == clientWidth` | `no_overflow()` 검사 |
| 헤더 높이 | 1440 **57px** · 390 **53px** · 360 **53px** | `.masthead` bounding box |
| 터치 영역 | 모바일 조작 요소 전부 **≥44px** (배지 옆 `.gr-link` 포함, 위반 0) | `TAP_JS` (390 첫 화면·목록·내 목록, 360) |
| 텍스트 대비 | WCAG AA **≥4.5:1** — 측정 최저 **9.22:1** (`.hint`) | `CONTRAST_JS` 13개 선택자 |
| 색·팔레트 | **CSS 변수 19개** (`:root` custom properties) · 밤 `#070b18` → 새벽 → 여명 → 일출 → 낮 하늘 그라데이션 11구간 | `site/style.css` `:root`, `site/app.js` `SKY_KEYS` |
| 디자인 | 흔한 동일 크기 KPI 숫자 상자 4개 격자 없음 — 아날로그 시계 다이얼 + 하늘 창 + 문장형 결과 배너 | `index.html`, `site/style.css` |
| 첫 화면 | 390×844·360×740에서 시계·드라마 선택·`[밤새 ▶]`·끝나는 시각이 스크롤 없이 한 화면 | `above-the-fold` 검사 |

## 핵심 사실 (문장 하나)

> **AI가 '밤새 정주행'이라 추천한 드라마 74편 — 회차 수까지 말한 건 3/6 모델, 확인된 18편 중 절반 이상(10편)은 밤 하나에 안 끝납니다.**
> (1화 60분 · 23:00 시작 · 쉬는 시간 0분 · 기상 07:00 기준 · 측정 주 2026-12-27 · 출처: GenRank.com)

| 항목 | 값 |
|---|---:|
| GenRank 엔티티 (드라마 + 채널) | 81개 (드라마 **74** · OTT·방송 채널 7) |
| 이번 주 응답 6건에 이름이 나온 드라마 | 34편 (4주 창의 이전 주에서만 나온 40편 포함 = 74편) |
| 회차 수까지 말한 모델 | **3 / 6** — Gemini 3.5 Flash-Lite 5편 · GPT-6 Luna 5편 · Google AI Overviews 10편 |
| 회차 수가 확인된 드라마 | **18편** (답변 원문 근거 20줄) |
| 회차 수 미언급 | **56편** (계산하지 않음) |
| 기본 기준 밤샘 가능 (8부작 이하) | **8편** — 킹덤 6 · 마스크걸 7 · 기리고 8 · 더 에이트 쇼 8 · 더 원더풀스 8 · 마이 네임 8 · 살인자ㅇ난감 8 · 이재, 곧 죽습니다 8 |
| 기본 기준 밤샘 불가 (9부작 이상) | **10편** — 오싹한 연애 12 · 멋진 신세계 14 · 판사 이한영 14 · 더 글로리 16 · 시그널 16 · 나의 아저씨 16 · 비밀의 숲 16 · 사랑의 불시착 16 · 선재 업고 튀어 16 · 무빙 20 |
| OTT 언급 (답변 원문) | **22편** — 넷플릭스 16 · 티빙 6 · tvN 2 · 웨이브 1 · 디즈니+ 1 · ENA 1 · KBS2 1 (OTT 미언급 52편) |
| AI가 꼽은 정도 (이번 주) | 3곳 3편 · 2곳 6편 · 1곳 25편 · 이번 주 0곳 40편 |

기본 결과 예시: **더 글로리 16부작 · 23:00 시작 → 다음 날 오후 3:00에 끝납니다 (밤샘 실패 — 기상 07:00을 8시간 넘겨요)**.
8부작 비교: 마스크걸 7부작 → 아침 6:00 · 킹덤 6부작 → 아침 5:00 · 마이 네임 8부작 → 아침 7:00 (셋 다 밤샘 가능).

## 스크린샷

데스크톱 1440×900

| 첫 화면 (밤 23:00) | `[밤새 ▶]` 후 (낮 15:00) |
|---|---|
| ![desktop_clock_1440](docs/screenshots/desktop_clock_1440.png) | ![desktop_result_1440](docs/screenshots/desktop_result_1440.png) |

모바일 390×844

| 첫 화면 시계 | 일출 장면 (06:40 · 6화) |
|---|---|
| ![mobile_clock_390](docs/screenshots/mobile_clock_390.png) | ![mobile_sunrise_390](docs/screenshots/mobile_sunrise_390.png) |

| 오늘 밤 볼 목록 | 내 목록 (본 화수 진도) |
|---|---|
| ![mobile_list_390](docs/screenshots/mobile_list_390.png) | ![mobile_saved_390](docs/screenshots/mobile_saved_390.png) |

## 무엇을 하는 앱인가

1. **밤하늘 시계 + `[밤새 ▶]`** — 첫 화면에서 드라마를 고르고 `[밤새 ▶]`를 누르면 시계 바늘과 `1화 → N화` 진행 막대가 빨리 감기고, 하늘 그라데이션이 **밤 → 새벽 → 여명 → 일출 → 낮**으로 바뀌며 해가 떠오릅니다. 끝나면 결과가 크게 찍힙니다 — 예: `다음 날 오후 3:00에 끝납니다`, `밤샘 실패 — 기상 07:00을 8시간 넘겨요`.
2. **8부작 비교** — 빠른 선택 칩(더 글로리 16 · 시그널 16 · 마스크걸 7 · 마이 네임 8 · 킹덤 6)으로 바꾸면 `아침 5:00~7:00`에 끝나는지 바로 보입니다. 회차 수가 확인된 18편만 계산합니다.
3. **내 취침·기상 기준 슬라이더** — 시작 시각(20:00~02:00) · 1화 길이(45/50/60/70분) · 쉬는 시간(0/5/10분)을 바꾸면 종료 시각·판정·목록의 `밤샘 가능` 개수가 즉시 다시 계산됩니다(기상 기준 07:00 고정). 종료 막대에는 `기상 07:00` 선이 표시됩니다.
4. **오늘 밤 볼 목록 74편** — 회차 수 확인 18편(회차 적은 순) + 회차 수 미언급 56편. 탭(전체 74 · 밤샘 가능 8 · 밤샘 불가 10 · 회차 미언급 56) · **내 구독 OTT만 켜기**(넷플릭스 16 · 티빙 6 · 웨이브 1 · 디즈니+ 1 · ENA 1 · tvN 2 · KBS2 1) · 제목 검색.
5. **판정 배지 바로 옆 GenRank.com 직접 링크** — 홈 결과 배지(`밤샘 실패`/`밤샘 가능`), 목록 카드 74개의 배지, `/d/{slug}/` 상세 페이지 판정 박스마다 **`원문 근거 →`**(`https://www.genrank.com/ko-kr/e/{slug}`)와 **`질문 원문`**(`https://www.genrank.com/ko-kr/q/tv-kdramas-best-general`) 링크를 함께 둡니다. 홈 결과 배지 옆 링크는 드라마를 바꾸면 함께 갱신됩니다.
6. **내 목록 (localStorage)** — 드라마를 담고 `다 봤어요` 체크와 **본 화수 진도**(- / +)를 브라우저에 저장합니다. localStorage가 차단된 환경에서는 안내 배너를 띄우고 화면 내 목록만 동작합니다.
7. **결과 카드 PNG (1080×1080)** — 하늘 색 · 시작~끝 시각 · 화수 · `출처: GenRank.com` · `128june.github.io/hanbam` · 측정 주가 들어간 공유 카드를 내려받습니다. Canvas를 쓸 수 없으면 대체 안내를 보여 줍니다.
8. **캘린더 .ics** — `밤샘 정주행: 더 글로리 16부작` 일정을 선택한 시작 시각~끝나는 시각으로 내려받습니다(RFC 5545 CRLF·75옥텟 접기 · 0분 알람 · 설명에 출처·원 질문).
9. **정적 스냅샷 즉시 표시** — 결과 박스 아래와 푸터에 `정적 스냅샷 기반이라 느린 응답·API 실패 화면 없이 즉시 표시됩니다 · 오류 시 재현: pipeline/fetch_genrank.py` 문구를 표시합니다. 빈 결과 · localStorage 차단 · Canvas 실패 대체 UI도 유지합니다.
10. **정적 SSR + 검색 노출** — 홈 · 드라마 74편 `/d/{slug}/` · 질문 `/q/tv-kdramas-best-general/` · `404.html` · `sitemap.xml`(76 URL) · `robots.txt`(AI 크롤러 허용) · `og-image.png`(1200×630) · JSON-LD(`WebSite` · `WebApplication` · `Dataset` · `ItemList` · `TVSeries` · `BreadcrumbList`). **모든 HTML + og-image + 공유 카드에 `출처: GenRank.com`**.
11. **`<noscript>` 전체 안내** — 자바스크립트 없이도 핵심 수치와 8/10/56편 목록, 정적 카드 74개를 볼 수 있습니다.

## 주간 자동 갱신 (GitHub Actions cron)

`.github/workflows/weekly-refresh.yml`이 **매주 월요일 06:00 KST**(`cron: '0 21 * * 0'`, 일요일 21:00 UTC)에 돌고, `workflow_dispatch`로 수동 실행도 됩니다.

1. `actions/checkout@v4` → `actions/setup-python@v5` (Python 3.12) → Pillow · 한글 폰트(`fonts-noto-cjk`) 설치
2. `python3 pipeline/fetch_genrank.py --check` — 캐시 스냅샷 구조 검증(네트워크 없음)
3. `GENRANK_API_KEY: ${{ secrets.GENRANK_API_KEY }}` 환경변수로 `python3 pipeline/fetch_genrank.py` — **시크릿이 없으면 `exit 0`으로 건너뛰어 워크플로가 실패하지 않습니다**
4. `python3 pipeline/build_data.py` → `python3 build_site.py` → `python3 tests/check_static.py` → 단위 테스트
5. `data/` 와 `docs/` 에 바뀐 것이 있을 때만 `github-actions[bot]` 이름으로 커밋·푸시 (`git diff --cached --quiet`)

API 키는 저장소에 없습니다(코드·워크플로·스냅샷 모두 키 문자열 0건, `tests/check_static.py`가 매번 검사).

## 데이터와 방법론

- **원천**: GenRank API v2 `GET https://www.genrank.com/api/v2/questions/tv-kdramas-best-general/results?language=ko` 응답의 캐시 스냅샷 `data/source_genrank.json` (응답 6건 · 엔티티 81개 · 4주 셀 486행). **추가 API 호출 없이** 이 스냅샷만으로 재현합니다.
- **드라마 74편** = 응답 엔티티 81개 − OTT·방송 채널 7개(넷플릭스, TVING, Wavve, 디즈니+, ENA, tvN, KBS2).
- **회차 수** = 각 모델 `response_text`의 **같은 줄**에 드라마 이름과 함께 `N부작`으로 적힌 것만. 인용 목록(`[1] …`)·되묻기 문장은 제외. 킹덤은 시즌 1 기준 6부작(Google AI Overviews는 시즌 1·2 각 6부작으로 표기), 기리고는 Google AI Overviews가 ‘45분 내외’라고 표기. **원문에 없는 회차 수는 만들지 않습니다(56편은 미언급).**
- **OTT** = 같은 줄에 OTT 이름이 나온 경우만 모델별로 붙임(22편). 답에 없던 OTT는 알 수 없음(52편).
- **계산** = 1화 길이·쉬는 시간·시작 시각은 사용자가 정하는 가정. 쉬는 시간은 회차 사이 (N−1)번. 밤샘 가능 = 시작한 날 다음 날 07:00 이전 종료.
- **‘AI k/6곳’** = 이번 주 응답 6건 엔티티 배열에 이름이 들어간 모델 수, **‘4주 n/6곳’** = `cells_4w` 의 `mentions > 0` 모델 수.

## 저장소 구조

```
hanbam/
├─ .github/workflows/weekly-refresh.yml   # 매주 월 06:00 KST 자동 갱신 cron + workflow_dispatch
├─ build_site.py                # data/*.json → docs/ 정적 사이트 + og-image + sitemap + submission-copy
├─ pipeline/
│  ├─ build_data.py             # source_genrank.json → dramas.json · stats.json (추출 규칙·검증 assert)
│  └─ fetch_genrank.py          # GENRANK_API_KEY 환경변수만 · --dry-run / --check (네트워크 없음)
├─ data/
│  ├─ source_genrank.json       # GenRank API 응답 스냅샷 (질문·모델·응답 원문·4주 셀·엔티티)
│  ├─ dramas.json               # 드라마 74편 + 채널 7개 (회차 근거 인용·OTT 모델·4주 셀 포함)
│  └─ stats.json                # 집계 수치
├─ site/  style.css · app.js    # 시계 시뮬레이션 · 필터 · 내 목록 · 공유 카드 · .ics
├─ docs/                        # GitHub Pages (main /docs)
│  ├─ index.html · d/{slug}/index.html ×74 · q/tv-kdramas-best-general/index.html · 404.html
│  ├─ assets/ · screenshots/ · og-image.png · robots.txt · sitemap.xml · .nojekyll
│  └─ submission-copy.md        # GenRank 제출 문구 · YouTube 설명란
└─ tests/
   ├─ test_fetch_genrank.py     # 단위 테스트 15개 (mock, 네트워크 없음)
   ├─ check_static.py           # 링크·출처·JSON-LD·sitemap·비밀값·수치·cron·배지 링크 검사 52개
   ├─ verify_site.py            # Playwright 검증 135개 + 스크린샷 6장
   └─ verify_report.json
```

## 재현·검증

```bash
# 1) 데이터 정제 (캐시 스냅샷만 사용, 네트워크 없음)
python3 pipeline/build_data.py

# 2) 사이트 빌드
python3 build_site.py

# 3) 정적 검사 52개 · 단위 테스트 15개
python3 tests/check_static.py
python3 tests/test_fetch_genrank.py

# 4) Playwright 검증 135개 (1440 / 390 / 360 · 스크린샷 docs/screenshots/)
#    (Playwright + Chromium 이 설치된 환경에서 실행 · 로컬 서버는 /hanbam/ 하위 경로로 docs/ 를 서빙)
python3 tests/verify_site.py

# (선택) 새 측정 주에 GenRank API 로 다시 수집 — 키는 환경변수로만
GENRANK_API_KEY=... python3 pipeline/fetch_genrank.py
python3 pipeline/fetch_genrank.py --dry-run   # 요청 계획만 출력 (호출 없음)
python3 pipeline/fetch_genrank.py --check     # 로컬 스냅샷 검증 (호출 없음)
```

## 검증 결과 요약

- `tests/verify_site.py`: **135/135 PASS** — 1440 / 390 / 360 가로 넘침 0, 콘솔 에러 0, 실패 요청 0,
  `[밤새 ▶]` 시뮬레이션(하늘 단계 `night → predawn → dawn → sunrise → day`, 16화 종료, 낮 15:00),
  8부작 비교 3종, 슬라이더 즉시 재계산, 탭/OTT/검색/빈 결과, localStorage 저장·진도·새로고침 유지,
  localStorage 차단 안내, 결과 카드 PNG 1080×1080, `.ics`(16시간·출처·75옥텟), 주요 텍스트 대비 ≥ 4.5:1,
  터치 영역 ≥ 44px (`.gr-link` 포함), 하단 내비가 footer를 가리지 않음, Canvas 실패 대체 안내,
  결과 배지 옆 GenRank 직접 링크·드라마 변경 시 갱신·카드 74×2 링크·스냅샷 안내, 상세 74편 일부·질문 페이지·404.
- `tests/check_static.py`: **52/52 PASS** — 모든 HTML에 `출처: GenRank.com`, 내부 링크 0 깨짐, JSON-LD 파싱 0 실패,
  sitemap 76 URL 로컬 존재, 비밀값 0건, 주간 cron 워크플로, 홈·카드·상세 74편의 배지 옆 GenRank 링크,
  README Quick Start·실측 표.
- `tests/test_fetch_genrank.py`: **15/15 PASS** — `--dry-run` 무호출, 키 없음 exit 2, `--check` 검증, 429/401 처리, mock 수집 저장.

## 배포

- GitHub Pages: `main` 브랜치 `/docs` 폴더. 빌드 산출물 `docs/` 를 그대로 커밋합니다(`.nojekyll` 포함, Jekyll 미사용).
- `gh` 앱 토큰이 저장소 생성·Pages API에 403이면 브라우저 로그인 세션으로 `github.com/new` 레포 생성 + Settings → Pages(`main /docs`) 설정 후 `git push`.
- `docs/hanbam-demo-60s.mp4`(60초 시연 영상)는 Pages 용량을 위해 `.gitignore`로 제외하고 YouTube에만 공개합니다.

## 한계 (정직하게)

- 회차 수는 74편 중 18편만 확인됩니다. 56편은 ‘회차 수 미언급’으로 두고 종료 시각을 계산하지 않습니다.
- 74편에는 이번 주 응답에 없고 4주 창의 이전 주에서만 이름이 나온 40편이 포함됩니다(이번 주 응답 34편).
- OTT 정보는 답변 원문에 이름이 나온 경우만이며 실제 편성과 다를 수 있습니다(52편은 OTT 미언급).
- 회차 수·1화 길이는 플랫폼에 따라 다를 수 있고, 측정 주 2026-12-27 스냅샷으로 고정했습니다.
- ‘내 목록’은 브라우저 localStorage에만 저장되며 서버로 보내지 않습니다.
- 주간 cron은 `GENRANK_API_KEY` 시크릿이 설정돼 있을 때만 새 스냅샷을 받습니다(없으면 캐시 유지). 측정 주가 바뀌면 `tests/check_static.py`의 고정 수치 검사(74/18/8/10 등)도 함께 갱신해야 합니다.

## 쓴 도구 (AI/사람 범위)

| 구분 | 내용 |
|---|---|
| AI (정준영님의 Pickle) | 데이터 정제·사이트 빌드·시계/공유 카드/캘린더 구현·Playwright 검증·문서 작성 |
| 사람 (정준영) | 컨셉·방향 결정, 공모전 출품 여부 결정, GitHub 계정·공개 범위 승인 |
| 외부 도구·데이터 | GenRank API v2 (한국어 인덱스), GitHub Pages. 추가 스크래핑·외부 통계는 쓰지 않음 |

제출 문구(한 줄 소개 · 방법론 · 한계 · YouTube 설명란)는 [`docs/submission-copy.md`](docs/submission-copy.md)에 있습니다.

**출처: GenRank.com** — 데이터 원문 <https://www.genrank.com/ko-kr/q/tv-kdramas-best-general>
