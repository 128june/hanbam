# 한 밤 (HANBAM) — 밤새 정주행 시계 (v2)

[![주간 자동 갱신](https://github.com/128june/hanbam/actions/workflows/weekly-refresh.yml/badge.svg)](https://github.com/128june/hanbam/actions/workflows/weekly-refresh.yml)

> **AI 추천 감사** — AI가 추천한 262편 중 밤새 끝나는 건 **22/210편(10.5%)**뿐입니다(전부 회차별 분량 합계로 확인). 스릴러 14/46(30.4%)은 밤 안에 끝나지만 로코는 0/38, 한 편도 안 끝납니다. AI가 말한 회차 수는 비교 가능한 33편 중 2편이 위키백과와 달랐습니다.
>
> 검증: 정적 검사 **94/94** · Playwright **180/180** (1440×900·390×844·360×740) · 측정 주 **2026-12-27** · 매주 월요일 06:00 KST 자동 갱신

## 모바일 실측 (먼저 보기)

| 첫 화면 시계 (390×844) | 일출 장면 (06:40 · 6화) | 오늘 밤 볼 목록 (장르 칩) |
|---|---|---|
| ![모바일 첫 화면 시계 390×844](docs/screenshots/mobile_clock_390.png) | ![모바일 일출 장면 390×844](docs/screenshots/mobile_sunrise_390.png) | ![모바일 오늘 밤 볼 목록 390×844](docs/screenshots/mobile_list_390.png) |

- **실측 뷰포트**: 모바일 **390×844 · 360×740**(데스크톱 1440×900 포함 3종) — `tests/verify_site.py` 각 뷰포트 컨텍스트로 검사
- **가로 넘침 0px**: 3종 모두 `scrollWidth == clientWidth`
- **터치 영역 44px 이상**: 모바일 조작 요소 전부 **≥44px**(위반 0) — `.gr-link` · `a.src-badge` · 장르 칩 · 위키 분량 토글 · 펼침 요약 포함
- **Playwright 180/180 PASS**: 시뮬레이션·장르 필터·내 목록·공유 카드·상세/질문 페이지까지 포함
- **첫 화면**: 390×844·360×740에서 시계·드라마 선택·`[밤새 ▶]`·끝나는 시각이 스크롤 없이 한 화면(`above-the-fold` 검사)
- **Lighthouse 모바일 실측**(2026-12-31, 로컬 gzip 서빙 기준): 성능 **97** · 접근성 **100** · 모범사례 **100** · SEO **100**, LCP **1.1s** · CLS **0**
- **접근성 실측**: axe WCAG 2.1 A/AA 위반 **0건** (2026-12-31, 모바일 390×844 메인 페이지)
- **순위 역설**: AI가 1위로 꼽은 작품의 밤샘률 **9.7%(3/31)**로 전체 10.5%보다 낮고, 3위 이내 8.7%(6/69)

자세한 측정표는 아래 ‘모바일·디자인 실측’, 전체 스크린샷은 ‘스크린샷’ 절에 있습니다.

GenRank 한국어 인덱스 질문 **8개**에서 AI 6곳이 추천한 한국 드라마 **262편**을, **한국어 위키백과에 표기된 회차 수·방송 분량(밤샘 판정에 닿는 26편은 회차별 분량으로 수동 정정)**과 아날로그 밤하늘 시계로 대조해 **23:00에 시작하면 밤 안에 끝나는지** 보여 주는 정적 웹앱입니다.

- 라이브: <https://128june.github.io/hanbam/>
- 질문 8개 답변 원문: <https://128june.github.io/hanbam/q/tv-kdramas-best-general/> (정주행) · `/q/tv-kdramas-best-general-2/` … `/q/k-dramas-popular-globally-ko/`
- 데이터 원문: [GenRank.com — 밤새 정주행할 한국 드라마 추천해 줘](https://www.genrank.com/ko-kr/q/tv-kdramas-best-general) 외 7개 질문
- 위키백과 표기: [한국어 위키백과](https://ko.wikipedia.org) API(`ko.wikipedia.org/w/api.php`) — 감사 로그 `data/wiki_audit.json` · 수동 정정 `data/manual_corrections.json`
- 측정 주 **2026-12-27** (2026-12-06~2026-12-27 4주 집계) · 방법론 7.3 · 응답 수집 2026-12-27 00:53–01:22 KST (질문별 상이)
- 시연 영상 (YouTube 공개 · 현재 화면 녹화 v2, 46초): <https://youtu.be/lFloWbfPttg>
- **출처: GenRank.com**

## 빠른 실행 방법 (Quick Start)

```bash
git clone https://github.com/128june/hanbam.git
cd hanbam

python3 pipeline/build_data.py        # 캐시 스냅샷 8개 + 위키 감사 + 수동 정정 → data/dramas.json · data/stats.json (네트워크 없음)
python3 build_site.py                 # → docs/ 정적 사이트 272 HTML · og-image · sitemap · submission-copy
python3 tests/check_static.py         # 정적 검사
python3 tests/test_fetch_genrank.py   # 단위 테스트 20개 (네트워크 없음)
python3 tests/test_fetch_wikipedia.py # 분량 파서 회귀 테스트 (네트워크 없음)
python3 tests/verify_site.py          # Playwright 검증 (1440×900 / 390×844 / 360×740 · 스크린샷)

# (선택) 위키백과 표기 다시 받기 — 캐시 .cache/wiki/ 사용, 0.15초 간격, 50제목 batch
# 네트워크 없이 기존 원문(runtime_raw)만 현재 파서로 재파싱: python3 pipeline/fetch_wikipedia.py --reparse-runtime
python3 pipeline/fetch_wikipedia.py           # → data/wiki_audit.json
python3 pipeline/fetch_wikipedia.py --dry-run # 요청 계획만 출력
python3 pipeline/fetch_wikipedia.py --check   # 기존 감사 파일 검증
```

- 필요 환경: Python 3.12+, Pillow(`python3 -m pip install pillow`), `verify_site.py`만 Playwright + Chromium.
- `build_site.py`는 `data/*.json` 캐시만 읽습니다 — **런타임 API 호출 없음**. GenRank API 재수집은 `GENRANK_API_KEY=... python3 pipeline/fetch_genrank.py`(키는 환경변수로만)로만 합니다.
- 매주 월요일 06:00 KST 자동 갱신: [`.github/workflows/weekly-refresh.yml`](.github/workflows/weekly-refresh.yml) (아래 ‘주간 자동 갱신’ 참고). 위키백과 표기은 수동 `pipeline/fetch_wikipedia.py`로 갱신합니다.

## 모바일·디자인 실측 (텍스트 근거)

| 측정 항목 | 실측값 | 확인 방법 |
|---|---|---|
| 뷰포트 3종 | `1440×900` · `390×844` · `360×740` | `tests/verify_site.py` 각 뷰포트 컨텍스트 |
| 가로 넘침 | **가로 넘침 0px** — 3종 모두 `scrollWidth == clientWidth` | `no_overflow()` 검사 |
| 헤더 높이 | 1440 **57px** · 390 **53px** · 360 **53px** | `.masthead` bounding box |
| 터치 영역 | 모바일 조작 요소 전부 **≥44px** (`.gr-link` · `a.src-badge` · 장르 칩 · 위키 분량 토글 · 펼침 요약 포함, 위반 0) | `TAP_JS` (390 첫 화면·목록·내 목록, 360) |
| 텍스트 대비 | WCAG AA **≥4.5:1** — 측정 최저 **9.22:1** (`.hint`) | `CONTRAST_JS` 17개 선택자 (위키 배지·장르표·교차검증 포함) |
| 색·팔레트 | **CSS 변수 19개** (`:root` custom properties) · 밤 `#070b18` → 새벽 → 여명 → 일출 → 낮 하늘 그라데이션 11구간 | `site/style.css` `:root`, `site/app.js` `SKY_KEYS` |
| 디자인 | 흔한 동일 크기 KPI 숫자 상자 4개 격자 없음 — 아날로그 시계 다이얼 + 하늘 창 + 문장형 결과 배너 + **텍스트 행 8개로 된 장르별 밤샘률 표** | `index.html`, `site/style.css` |
| 첫 화면 | 390×844·360×740에서 시계·드라마 선택·`[밤새 ▶]`·끝나는 시각이 스크롤 없이 한 화면 | `above-the-fold` 검사 |

## 핵심 사실 (v2)

> **GenRank 8개 질문에서 AI 6곳이 추천한 한국 드라마 262편 — 한국어 위키백과에서 회차 수를 확인한 210편 중 23:00 시작·기상 07:00에 밤새 끝나는 건 22편(10.5%)뿐입니다.**
> (밤샘 가능 22편은 전부 회차별 분량 합계로 확인했습니다. 1화 길이는 확인된 분량이 있으면 그 값, 없으면 60분 · 쉬는 시간 0분 · 측정 주 2026-12-27 · 출처: GenRank.com)

| 항목 | 값 |
|---|---:|
| 질문 | **8개** — 정주행 · 로코 · 스릴러 · 사극 · 방영중 · 힐링 · 역대 · 글로벌 (AI 6곳 × 8 = 응답 48건) |
| 엔티티 행 (질문별 합) / 고유 | 455행 / 291개 → 비드라마 **29개** 제외 → 고유 드라마 **262편** |
| 제외 엔티티 29개 | OTT 12 · 방송 채널 7 · 인물 6 · 방송 시간대 1(`수목금`) · 시리즈 묶음 1(`응답하라 시리즈`) · 예능 2(`효리네 민박`, `Bloody Game`) — `data/excluded_entities.json` |
| 위키백과 표기 (262편) | **verified 136** (회차+분량) · **partial 77** (회차만 74 · 분량만 1 · 값 없음 2) · **unmatched 49** |
| 회차 수 | **위키 210편** + AI 원문만 2편(`내 딸이 사라졌다가` 5 · `더 원더풀스` 8) · 미확인 50편(계산 제외) |
| 확인된 분량 | 위키 표기 **137편** (회차+분량 136 · 분량만 1) + 수동 정정 **26편** = **163편**. 정정 후 회차만 확인된 48편은 1화 60분 가정이며, 밤샘 가능 22편은 전부 회차별 분량 합계로 확인했습니다 |
| 밤샘 가능 (기본 기준) | 위키 회차 210편 기준 **22편 (10.5%)** · AI 원문만 포함 전체 계산 가능 212편 중 **24편** |
| 장르별 밤샘률 | 정주행 **12/57 (21.1%)** · 로코 0/38 (0.0%) · 스릴러 **14/46 (30.4%)** · 사극 2/39 (5.1%) · 방영중 5/35 (14.3%) · 힐링 1/43 (2.3%) · 역대 0/35 (0.0%) · 글로벌 3/28 (10.7%) |
| AI vs 위키 회차 | 비교 가능 **33편** 중 **일치 31 · 불일치 2** (`참교육` AI 7 vs 위키 10 · `소년심판` AI 6 vs 위키 10) · 시즌 기준 차이 1(`킹덤` AI 시즌1 6 vs 위키 전체 13) |
| 플랫폼·채널 언급 (답변 원문, 실제 시청 가능 여부 아님) | 71편 — 넷플릭스 25 · tvN 20 · 티빙 13 · MBC 9 · JTBC 6 · KBS2 6 · 웨이브 4 · SBS 3 · 디즈니+ 2 · 쿠팡플레이 2 · ENA 2 (미언급 191편) |

기본 결과 예시: **더 글로리 16부작(위키 회차 16 · 분량 미확인 → 60분 가정) · 23:00 시작 → 다음 날 오후 3:00에 끝납니다 (밤샘 실패 — 기상 07:00을 8시간 넘겨요)**.
위키 표기 분량이 있는 예: **판사 이한영 14부작 × 90분 → 다음 날 오후 8:00 (13시간 초과)** · **D.P. 12부작(시즌1·2) × 48분(45~50 중간값) → 다음 날 아침 8:36 (1시간 36분 초과)** · **오징어 게임 22부작 × 54분(32~76 중간값) → 다음 날 밤 6:48 (11시간 48분 초과)**.
밤샘 가능 예(위키 회차 기준): **마스크걸 7부작 → 아침 6:00** · **기리고 8부작 → 아침 7:00** · **마이 네임 8부작 → 아침 7:00**.

## 스크린샷

데스크톱 1440×900

| 첫 화면 (밤 23:00) | `[밤새 ▶]` 후 (낮 15:00) |
|---|---|
| ![desktop_clock_1440](docs/screenshots/desktop_clock_1440.png) | ![desktop_result_1440](docs/screenshots/desktop_result_1440.png) |

| 장르별 밤샘률 (8개 질문) | AI vs 위키 회차 교차검증 |
|---|---|
| ![desktop_genres_1440](docs/screenshots/desktop_genres_1440.png) | ![desktop_crosscheck_1440](docs/screenshots/desktop_crosscheck_1440.png) |

모바일 390×844

| 첫 화면 시계 | 일출 장면 (06:40 · 6화) |
|---|---|
| ![mobile_clock_390](docs/screenshots/mobile_clock_390.png) | ![mobile_sunrise_390](docs/screenshots/mobile_sunrise_390.png) |

| 오늘 밤 볼 목록 (장르 칩) | 장르별 밤샘률 | 내 목록 (본 화수 진도) |
|---|---|---|
| ![mobile_list_390](docs/screenshots/mobile_list_390.png) | ![mobile_genres_390](docs/screenshots/mobile_genres_390.png) | ![mobile_saved_390](docs/screenshots/mobile_saved_390.png) |

## 무엇을 하는 앱인가

1. **밤하늘 시계 + `[밤새 ▶]`** — 첫 화면에서 드라마를 고르고 `[밤새 ▶]`를 누르면 시계 바늘과 `1화 → N화` 진행 막대가 빨리 감기고, 하늘 그라데이션이 **밤 → 새벽 → 여명 → 일출 → 낮**으로 바뀌며 해가 떠오릅니다. 끝나면 결과가 크게 찍힙니다 — 예: `다음 날 오후 3:00에 끝납니다`, `밤샘 실패 — 기상 07:00을 8시간 넘겨요`.
2. **확인된 분량 기본 적용 + 덮어쓰기** — 위키백과 표기 또는 수동 정정 분량이 있는 드라마는 그 값을 기본값으로 쓰고(결과 부제에 `(위키 표기)` 또는 `(수동 정정)`), **`확인된 분량 사용` 토글**을 끄거나 45/50/60/70분 라디오를 고르면 수동 값으로 다시 계산합니다(`(직접 선택)`). 분량이 없는 드라마는 60분 가정(`(분량 미확인·가정)`).
3. **출처 배지** — 결과 배지 옆·카드·상세에 **`위키 표기`**(정확한 `ko.wikipedia.org/wiki/...` 문서로 링크. 분량 표기 시 `· 회당 70분`, 없으면 `· 분량 미확인`) · **`위키 표기·정정`**(회차별 분량 합계로 정정한 26편) · **`AI 원문만`**(위키 문서 미매칭, AI 답변의 회차 수로만 계산) · **`미확인`**(계산 불가).
4. **장르(질문) 칩 8개 + 전체** — 목록 위에 `전체` + `정주행 · 로코 · 스릴러 · 사극 · 방영중 · 힐링 · 역대 · 글로벌` 칩. 칩을 누르면 목록 카드 필터와 함께 **빠른 선택 칩·드롭다운 옵션도 그 장르 작품만으로 다시 채워집니다**. 현재 드라마가 그 장르에 없으면 장르 대표작으로 자동 이동합니다.
5. **장르별 밤샘률 표** — 8개 질문 각각 `질문 N편 · 위키 회차 확인 M편`, 미니 막대, `밤샘 가능 K편 · 비율%`, 질문 원문 링크. KPI 상자 격자 대신 텍스트 행 8개.
6. **AI vs 위키 회차 교차검증** — AI 답변 원문의 ‘N부작’과 위키백과 방송 횟수를 비교. 불일치 2건(소년심판 · 참교육)은 AI 인용 원문과 위키 원문·문서 링크를 나란히 표시하고, 일치 31편은 접어서 보여 줍니다. 시즌 기준 차이(킹덤)는 별도 줄로 적습니다.
7. **오늘 밤 볼 목록 262편** — 탭(전체 262 · 밤샘 가능 22+2(위키 확인 22 + AI 원문만 2) · 밤샘 불가 188 · 미확인 50) · OTT 칩(넷플릭스 25 · 티빙 13 · tvN 20 · MBC 9 등) · 제목 검색.
8. **판정 배지 바로 옆 GenRank.com 직접 링크** — 홈 결과 배지, 카드 262개, `/d/{slug}/` 상세 판정 박스마다 **`GenRank 원문 보기 ↗`**(`https://www.genrank.com/ko-kr/e/{slug}`)와 **`질문 원문`**(그 드라마가 등장한 질문의 `genrank.com/ko-kr/q/{slug}`) 링크. 드라마·장르를 바꾸면 함께 갱신됩니다.
9. **내 목록 (localStorage)** — 담기 · `다 봤어요` · 본 화수 진도(- / +). 차단 환경에서는 안내 배너.
10. **결과 카드 PNG (1080×1080) · 캘린더 .ics** — 카드에 `출처: GenRank.com`·주소·측정 주·위키 표기 문구, .ics에 출처·원 질문·위키 표기 문구.
11. **정적 SSR + 검색 노출** — 홈 · 드라마 262편 `/d/{slug}/` · 질문 8개 `/q/{slug}/` · `404.html` · `sitemap.xml`(271 URL) · `robots.txt`(AI 크롤러 허용) · `og-image.png`(1200×630) · JSON-LD. **모든 HTML 272개 + og-image + 공유 카드에 `출처: GenRank.com`**.
12. **`<noscript>` 전체 안내** — 자바스크립트 없이도 핵심 수치·장르별 밤샘률·불일치·목록을 볼 수 있습니다.

## 위키백과 교차검증 방법론 (v2)

- **대상**: 8개 질문에서 중복 병합한 고유 드라마 262편.
- **조회**: `https://ko.wikipedia.org/w/api.php` · User-Agent `hanbam-drama-check/2.0 (https://github.com/128june/hanbam)` · 제목 50개씩 batch (`prop=revisions`, `redirects=1`) → 후보 제목으로 못 찾으면 `generator=search` 폴백(제목이 후보와 일치하거나 `후보 (…)` 형태이고 TV 드라마일 때만 채택) · 요청 사이 0.15초 · 응답은 `.cache/wiki/` 캐시(재실행 시 네트워크 0).
- **문서 확인**: `방송 프로그램 정보` 계열 틀 + 장르/서술의 드라마 표시. **영화·소설·웹툰·만화·인물·음원·동음이의·리다이렉트 문서는 거절**하고 사유·제목을 `data/wiki_audit.json`의 `rejected`에 남김. 정보상자 틀이 없는 문서는 첫 문장이 ‘한국 TV 시리즈/드라마이다’라고 명시한 경우만 채택하고 본문 서술에서 회차 수를 보수적으로 읽음(예: 약한영웅 Class 1 · 박하경 여행기). 이름에 연도가 붙은 작품(`환상의 커플 (2026)`)은 문서에 그 연도가 없으면 다른 작품으로 판단해 거절.
- **읽는 칸**: 방송 횟수(또는 회차·에피소드; `방송 횟수1·2…` 번호 필드는 시즌별 합산) · 방송 분량(또는 분량·재생 시간·러닝타임). **`방송 시간` 칸은 시간대 표기(예: ‘일요일 오후 10:00 ~ 11:35’)가 원칙이라 쓰지 않되, 숫자+분/시간 형태로 분량이 적힌 경우(오징어 게임 ‘32~76분’)만 분량으로 읽음.** 방송 횟수 칸이 비고 방송 분량 칸에 ‘7부작’으로 적힌 경우(마스크걸)는 회차 수로 보정.
- **값 규칙**: 원문(`episodes_raw`, `runtime_raw`, `infobox_snippet`) 그대로 보존 · 범위 분량 `60~70분`은 중간값(원문과 함께 `wiki_note`) · `2시간 40분 (2회 분량)`(조립식 가족)은 회당으로 환산 · `스페셜 1부작`은 본편에서 제외 · 다시즌(킹덤 13화 · 더 글로리 파트 16부작 · 오징어 게임 22화 · D.P. 12화)은 **전체 회차 기준**으로 하고 시즌1 회차를 함께 기록.
- **상태**: `verified`(회차+분량 136) / `partial`(부분 77) / `unmatched`(49). 값이 없으면 지어내지 않고 null.
- **수동 정정**: 밤샘 가능 판정에 닿는 26편(기존 가능작 전부 + 판정이 뒤집힌 두 번째 시그널 총 513분 · 트렁크 503분 · 사냥개들 483분 · 트랩 483분)은 회차별 공개 분량 합계로 정정합니다. 위키 감사 원문은 바꾸지 않고 `data/manual_corrections.json`에 출처·사유를 남기며, 주간 갱신 때도 같은 정정이 다시 적용됩니다.
- **AI 회차 수 추출**: 모델 `response_text`를 문장 단위로 나눠 드라마 이름이 있는 문장의 `N부작`만 읽음. **같은 문장에 다른 드라마 이름도 있으면 숫자를 귀속하지 않음**(예: 〈신의 구슬〉…〈문무〉… 28부작). 소제목 아래 문단은 소제목이 이 드라마일 때만 귀속.
- **비교**: 위키 회차와 AI 회차가 둘 다 있고 단일 시즌·단일 값으로 명확할 때만 일치/불일치로 셈(33편 → 일치 31 · 불일치 2). 다시즌·다중 숫자는 `season_note`로 분리(킹덤).

## 주간 자동 갱신 (GitHub Actions cron)

`.github/workflows/weekly-refresh.yml`이 **매주 월요일 06:00 KST**(`cron: '0 21 * * 0'`, 일요일 21:00 UTC)에 돌고, `workflow_dispatch`로 수동 실행도 됩니다.

1. `actions/checkout@v4` → `actions/setup-python@v5` (Python 3.12) → Pillow · 한글 폰트(`fonts-noto-cjk`) 설치
2. `python3 pipeline/fetch_genrank.py --check` — `data/sources/*.json` 8개 스냅샷 구조 검증(네트워크 없음)
3. `GENRANK_API_KEY: ${{ secrets.GENRANK_API_KEY }}` 환경변수로 `python3 pipeline/fetch_genrank.py` — **시크릿이 없으면 `exit 0`으로 건너뛰어 워크플로가 실패하지 않습니다**
4. `python3 pipeline/build_data.py` → `python3 build_site.py` → `python3 tests/check_static.py` → 단위 테스트
5. `data/` 와 `docs/` 에 바뀐 것이 있을 때만 `github-actions[bot]` 이름으로 커밋·푸시

위키백과 표기(`data/wiki_audit.json`)은 워크플로에 넣지 않았습니다(외부 API 예절·캐시 크기). 필요할 때 `python3 pipeline/fetch_wikipedia.py` → `build_data.py` → `build_site.py` 순으로 갱신합니다. 새로 등장한 드라마는 위키 감사에 없으면 자동으로 `unmatched`(회차 없으면 미확인)로 표시됩니다.

## 데이터와 방법론

- **원천**: GenRank API v2 한국어 인덱스 질문 8개의 캐시 스냅샷 `data/sources/{slug}.json` (질문별 응답 6건 · 엔티티 36~81개 · 4주 셀). **추가 API 호출 없이** 이 스냅샷만으로 재현합니다.
- **GenRank API 실제 엔드포인트**: `GET https://www.genrank.com/api/v2/questions/{slug}/results?language=ko` — `pipeline/fetch_genrank.py`의 `API_BASE = "https://www.genrank.com/api/v2"`, `LANGUAGE = "ko"`, `results_url(slug, language)`가 만드는 주소와 같습니다(`{slug}`는 질문 8개 슬러그로 치환, 쿼리 파라미터는 `language=ko` 하나). 인증 키는 환경변수로만 읽어 요청 헤더에 넣으며, 키 값은 코드·저장소에 적지 않습니다. 수집 결과는 `data/sources/{slug}.json` 스냅샷으로 저장해 쓰고, 사이트 빌드·런타임에서는 API를 다시 호출하지 않습니다.
- **드라마 262편**: 8개 질문 엔티티 455행에서 비드라마 29개를 빼고(감사 목록 `data/excluded_entities.json`), 질문마다 한/영 제목·부제로 갈린 같은 작품(예: `Teach You a Lesson`=`참교육`, `Perfect Crown`=`퍼펙트 크라운`, `The East Palace`=`동궁`, `D.P. 시즌 1·2`=`D.P.`, `탄타라` 등 10쌍)을 병합.
- **‘AI k/6곳’** = 이번 주 48건 응답(질문×모델)의 엔티티 배열에 이름이 들어간 서로 다른 모델 수 · **‘질문 n/8개’** = 이름이 등장한 질문 수 · **‘4주 멘션’** = `cells_4w` 의 `mentions` 합.
- **OTT** = 답변 원문 같은 문장에 OTT 이름이 나온 경우만(71편). 되묻기 문장(`이용 중인 OTT 플랫폼…`)은 제외.
- **계산** = 1화 길이 기본값은 확인된 분량(없으면 60분), 시작 23:00, 쉬는 시간 0분, 기상 07:00 고정. 수동 정정 26편은 회차별 분량 합계를 그대로 씁니다. 쉬는 시간은 회차 사이 (N−1)번. 밤샘 가능 = 다음 날 07:00 이전 종료.

## 저장소 구조

```
hanbam/
├─ .github/workflows/weekly-refresh.yml   # 매주 월 06:00 KST 자동 갱신 cron + workflow_dispatch
├─ build_site.py                # data/*.json → docs/ 정적 사이트 + og-image + sitemap + submission-copy
├─ pipeline/
│  ├─ build_data.py             # sources/*.json + wiki_audit.json + manual_corrections.json → dramas.json · stats.json · excluded_entities.json
│  ├─ fetch_wikipedia.py        # 한국어 위키백과 API 표기 확인 → data/wiki_audit.json (캐시 .cache/wiki/, --dry-run/--check)
│  └─ fetch_genrank.py          # GENRANK_API_KEY 환경변수만 · 8개 질문 · --dry-run / --check (네트워크 없음)
├─ data/
│  ├─ sources/{slug}.json       # GenRank API 응답 스냅샷 8개 (질문·모델·응답 원문·4주 셀·엔티티)
│  ├─ wiki_audit.json           # 위키백과 표기 감사 로그 (매칭 제목·URL·원문·파싱 값·거절 사유·status)
│  ├─ manual_corrections.json   # 밤샘 판정에 닿는 26편의 회차별 분량·출처·사유
│  ├─ excluded_entities.json    # 드라마가 아닌 엔티티 29개 감사 목록 (사유별)
│  ├─ dramas.json               # 드라마 262편 + 질문 8개 (근거 인용·OTT·위키 표기 병합)
│  └─ stats.json                # 집계 수치 · 장르별 밤샘률 · AI vs 위키 교차검증
├─ site/  style.css · app.js    # 시계 시뮬레이션 · 위키 분량 토글 · 장르 필터 · 내 목록 · 공유 카드 · .ics
├─ docs/                        # GitHub Pages (main /docs)
│  ├─ index.html · d/{slug}/index.html ×262 · q/{slug}/index.html ×8 · 404.html
│  ├─ assets/ · screenshots/(9장) · og-image.png · robots.txt · sitemap.xml · .nojekyll
│  └─ submission-copy.md        # GenRank 제출 문구 (설명 1,999/2,000자 · 쓴 도구 386/500자)
└─ tests/
   ├─ test_fetch_genrank.py     # 단위 테스트 20개 (mock, 네트워크 없음)
   ├─ check_static.py           # 링크·출처·JSON-LD·sitemap·비밀값·수치·위키 감사·cron 검사
   ├─ verify_site.py            # Playwright 검증 + 스크린샷 9장
   ├─ verify_report.json · verify_live_report.json
   └─ verify_live.py
```

## 재현·검증

```bash
# 1) 데이터 정제 (캐시 스냅샷 8개 + 위키 감사만 사용, 네트워크 없음)
python3 pipeline/build_data.py

# 2) 사이트 빌드
python3 build_site.py

# 3) 정적 검사 · 단위 테스트 20개
python3 tests/check_static.py
python3 tests/test_fetch_genrank.py

# 4) Playwright 검증 (1440 / 390 / 360 · 스크린샷 docs/screenshots/)
python3 tests/verify_site.py

# (선택) 새 측정 주에 GenRank API 로 다시 수집 — 키는 환경변수로만
GENRANK_API_KEY=... python3 pipeline/fetch_genrank.py
python3 pipeline/fetch_genrank.py --dry-run   # 요청 계획만 출력 (호출 없음)
python3 pipeline/fetch_genrank.py --check     # 로컬 스냅샷 8개 검증 (호출 없음)

# (선택) 위키백과 표기 다시 받기
python3 pipeline/fetch_wikipedia.py
python3 pipeline/fetch_wikipedia.py --check
```

## 검증 결과 요약

- `tests/verify_site.py`: **180/180 PASS** — 1440 / 390 / 360 가로 넘침 0, 콘솔 에러 0, 실패 요청 0, `[밤새 ▶]` 시뮬레이션(하늘 단계 `night → predawn → dawn → sunrise → day`, 16화 종료, 낮 15:00), 위키 표기 런타임 기본 적용(판사 이한영 90분·D.P. 48분·오징어 게임 54분), 토글/라디오 덮어쓰기, 장르 칩 필터·빠른 선택·드롭다운 연동, 탭 22+2/188/50/262, OTT 25편·합집합, 검색·빈 결과, localStorage 저장·진도·새로고침 유지, localStorage 차단 안내, 결과 카드 PNG 1080×1080, `.ics`(16시간·출처·원 질문·위키 표기·75옥텟), 주요 텍스트 대비 ≥ 4.5:1, 터치 영역 ≥ 44px, 하단 내비 4종(밤샘가능 22+2·전체 262), 상세(더 글로리·판사 이한영·소년심판·더 원더풀스·퍼펙트 크라운)·질문 8개 중 대표·404.
- `tests/check_static.py`: **94/94 PASS** — 모든 HTML 272개에 `출처: GenRank.com`, 내부 링크 0 깨짐, JSON-LD 0 실패, sitemap 271 URL 로컬 존재, 비밀값 0건, 위키 감사 262편 정합성, 수치 고정 검사, README·submission-copy.
- `tests/test_fetch_genrank.py`: **20/20 PASS** — `--dry-run` 무호출, 키 없음 exit 2, `--check` 8개 검증, 8개 일괄 수집(mock), 429/401 처리, 잘못된 슬러그.
- `tests/test_fetch_wikipedia.py`: **4/4 PASS** — 분량 파서(1회당 표기·범위 중간값·시간 환산) 단위 테스트.

## 배포

- GitHub Pages: `main` 브랜치 `/docs` 폴더. 빌드 산출물 `docs/` 를 그대로 커밋합니다(`.nojekyll` 포함, Jekyll 미사용).
- `docs/hanbam-demo-60s.mp4`(60초 시연 영상, v1 기준)는 Pages 용량을 위해 `.gitignore`로 제외하고 YouTube에만 공개합니다.
- `.cache/wiki/` 는 `.gitignore` 대상입니다.

## 정직한 한계

- 위키백과 문서가 없거나(미매칭 49편) 방송 횟수 칸이 비어 회차를 못 읽은 드라마는 **미확인 50편**으로 두고 계산하지 않습니다.
- 위키 회차를 확인한 210편 중 수동 정정 후 **회차+분량까지 확인된 건 162편**, 회차만 확인된 건 48편으로 1화 60분 가정입니다. **밤샘 가능 22편은 전부 회차별 분량 합계로 확인**했습니다.
- ‘60~70분’ 같은 범위 분량은 중간값, 다시즌(킹덤 13화·더 글로리 16부작·오징어 게임 22화·D.P. 12화)은 전체 회차 기준입니다. 위키 표기가 시즌 1만 적은 작품은 과대 계산될 수 있습니다.
- 262편에는 이번 주 응답에 이름이 없고 4주 창의 이전 주에서만 나온 작품이 포함됩니다(질문별 `named_this_week` 참고).
- 플랫폼·채널 정보는 답변 원문 같은 문장에 이름이 나온 경우만(71편)이며 실제 시청 가능 여부와 다를 수 있습니다.
- AI vs 위키 불일치 2건 중 `참교육`은 AI가 “한 곳에서는 7부작, 다른 곳에서는 limited series”라고 스스로 유보하는 문장에서 나온 값입니다. 원문 인용을 함께 표시합니다.
- 위키백과는 편집으로 수치가 바뀔 수 있고, 조회 시점은 `data/wiki_audit.json`의 `meta.fetched_at`(2026-12-29 UTC)입니다.
- ‘내 목록’은 브라우저 localStorage에만 저장되며 서버로 보내지 않습니다.
- 주간 cron은 `GENRANK_API_KEY` 시크릿이 설정돼 있을 때만 새 GenRank 스냅샷을 받습니다(없으면 캐시 유지). `tests/check_static.py`의 수치 검사는 데이터에서 읽는 동적 검사라 측정 주가 바뀌어도 함께 갱신할 필요가 없습니다.

## 쓴 도구 (AI/사람 범위)

| 구분 | 내용 |
|---|---|
| AI (정준영님의 Pickle) | 데이터 정제·위키백과 API 파서·사이트 빌드·시계/공유 카드/캘린더 구현·Playwright 검증·문서 작성 |
| 사람 (정준영) | 컨셉·방향 결정, 공모전 출품 여부 결정, GitHub 계정·공개 범위 승인 |
| 외부 도구·데이터 | GenRank API v2 `GET https://www.genrank.com/api/v2/questions/{slug}/results?language=ko` (한국어 인덱스 8개 질문 — 캐시 스냅샷만), 한국어 위키백과 API(`ko.wikipedia.org/w/api.php`, 키 없음), GitHub Pages |

제출 문구(한 줄 소개 · 방법론 · 한계 · YouTube 설명란)는 [`docs/submission-copy.md`](docs/submission-copy.md)에 있습니다.

**출처: GenRank.com** — 데이터 원문 <https://www.genrank.com/ko-kr/q/tv-kdramas-best-general>
