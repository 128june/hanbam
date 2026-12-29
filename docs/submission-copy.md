# 「한 밤 (HANBAM) — 밤새 정주행 시계」 GenRank 공모전 제출 문구

> 마지막 갱신: 2026-12-29 · 측정 주 2026-12-27 (2026-12-06~2026-12-27 4주 집계) · 응답 수집 2026-12-27 01:20–01:22 KST · 방법론 7.3
> 최종 커밋: `f4b32f19471dec028aeacc259214f717c6705689` (https://github.com/128june/hanbam/commit/f4b32f19471dec028aeacc259214f717c6705689)

## 작품명 (제출용)

`한 밤 (HANBAM) — 밤새 정주행 시계`

## 설명 (GenRank 제출용 · 1,987/2,000자)

```
출처: GenRank.com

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

쓴 도구 — AI(정준영님의 Pickle): 데이터 정제·빌드·시계/공유 카드/.ics 구현·주간 GitHub Actions cron·Playwright 검증 135개·문서. 사람(정준영): 컨셉·방향·출품 결정, GitHub 계정·공개 범위 승인. 외부: GenRank API v2(캐시 스냅샷만, 추가 호출 0), GitHub Pages·Actions.
```

## 쓴 도구 (399/500자)

```
AI(정준영님의 Pickle): 데이터 정제(pipeline/build_data.py)·정적 빌드(build_site.py)·시계/공유 카드/.ics 구현(site/app.js·style.css)·주간 GitHub Actions cron(.github/workflows/weekly-refresh.yml)·Playwright 검증(tests/verify_site.py 135개)·문서. 사람(정준영): 컨셉·방향 결정, 공모전 출품 여부, GitHub 계정·공개 범위 승인. 외부 도구·데이터: GenRank API v2(한국어 인덱스, 질문 tv-kdramas-best-general — 캐시 스냅샷만 사용, 추가 호출 0), GitHub Pages, GitHub Actions. 추가 스크래핑·외부 통계 없음.
```

## 공개 링크

- 라이브: https://128june.github.io/hanbam/
- 질문·AI 6곳 답변 원문: https://128june.github.io/hanbam/q/tv-kdramas-best-general/
- 데이터 원문: https://www.genrank.com/ko-kr/q/tv-kdramas-best-general
- GitHub: https://github.com/128june/hanbam · 최종 커밋: https://github.com/128june/hanbam/commit/f4b32f19471dec028aeacc259214f717c6705689
- 60초 시연 영상 (YouTube 공개): https://youtu.be/ezadyV99Hro
  - 제목: `한 밤 (HANBAM) — AI 추천 드라마 '밤새 정주행' 시계 (60초 시연)`
  - 공개 상태: 공개(Public) · 아동용 아님(Not made for kids)
  - 설명란: 위 ‘설명 (GenRank 제출용)’과 같은 문구 (출처: GenRank.com 으로 시작)

## 심사평 반영 체크 (0955 재제출 교훈)

| 지적 | 반영 |
|---|---|
| 주간 자동 갱신 예약 작업(cron) 없음 | `.github/workflows/weekly-refresh.yml` — `cron: '0 21 * * 0'`(월 06:00 KST) + `workflow_dispatch`. check → fetch → build_data → build_site → check_static → data/·docs/ 변경 시만 커밋·푸시. `GENRANK_API_KEY` 시크릿 없으면 fetch 건너뛰고 성공(수동 실행 성공 확인) |
| 판정 배지 옆 GenRank 페이지 연결 없음 | 홈 결과 배지(`밤샘 실패`/`밤샘 가능`)·카드 74개 배지·상세 판정 박스마다 `원문 근거 →`(`https://www.genrank.com/ko-kr/e/{slug}`) + `질문 원문`(`https://www.genrank.com/ko-kr/q/tv-kdramas-best-general`). 드라마를 바꾸면 홈 결과 링크도 갱신 |
| README 상단 실행 방법 없음 | README 최상단 `## 빠른 실행 방법 (Quick Start)` — git clone · build_data · build_site · check_static · test_fetch_genrank · verify_site |
| 휴대전화 화면·반응형 근거 부족 | README `## 모바일·디자인 실측` 표 — 1440×900·390×844·360×740, 가로 넘침 0px, 헤더 57/53/53px, 터치 ≥44px, 대비 ≥4.5:1(최저 9.22:1), CSS 변수 19개 |
| 느린 응답·API 실패 화면 없음 | 홈 결과 박스 아래·푸터 문구 `정적 스냅샷 기반이라 느린 응답·API 실패 화면 없이 즉시 표시됩니다 · 오류 시 재현: pipeline/fetch_genrank.py` + 빈 결과·localStorage 차단·Canvas 실패 대체 UI |

## 무엇을 했나

1. GenRank 한국어 인덱스 질문 ‘밤새 정주행할 한국 드라마 추천해 줘’(`tv-kdramas-best-general`)의 응답 6건(AI 6곳: Claude Haiku 5.5, Gemini 3.5 Flash-Lite, GPT-6 Luna, Google AI Overviews, Naver AI Tab, Naver AI Briefing)과 4주 셀(2026-12-06~2026-12-27)만 사용. API 추가 호출 없이 캐시 스냅샷(`data/source_genrank.json`)으로 재현합니다.
2. 응답 엔티티 81개에서 OTT·방송 채널 7개를 빼고 **드라마 74편**을 세웠습니다. 이번 주 응답 34편 + 4주 창 이전 주 40편.
3. 각 모델의 **답변 원문에 ‘N부작’으로 적힌 것만** 읽어 **회차 수 18편**(근거 20줄)을 확인했습니다. 회차 수를 말한 모델은 **3/6** — Gemini 3.5 Flash-Lite 5편, GPT-6 Luna 5편, Google AI Overviews 10편. 나머지 **56편은 ‘회차 수 미언급’**으로 두고 계산하지 않습니다(가짜 회차 수 0건).
4. 기본 기준(1화 60분 · 23:00 시작 · 쉬는 시간 0분 · 기상 07:00)에서 **밤샘 가능 8편 / 밤샘 불가 10편**. 예: 더 글로리 16부작 → 다음 날 오후 3:00 종료(8시간 초과), 마스크걸 7부작 → 아침 6:00 종료, 킹덤 6부작 → 아침 5:00 종료, 마이 네임 8부작 → 아침 7:00 종료.
5. 답변 원문 같은 줄에 OTT 이름이 나온 드라마만 붙여 **OTT 언급 22편**(넷플릭스 16 · 티빙 6 · tvN 2 · 웨이브 1 · 디즈니+ 1 · ENA 1 · KBS2 1), OTT 미언급 52편.
6. 첫 화면의 **밤하늘 시계**에서 `[밤새 ▶]`를 누르면 시계 바늘과 `1화 → N화`가 빨리 감기고 하늘 그라데이션이 밤 → 새벽 → 여명 → 일출 → 낮으로 바뀌며 결과가 찍힙니다. 시작 시각(20:00~02:00)·1화 길이(45/50/60/70분)·쉬는 시간(0/5/10분)을 바꾸면 즉시 다시 계산됩니다. 1080×1080 공유 카드 PNG와 .ics 캘린더 파일을 내려받을 수 있습니다.

## API 경로

- `GET https://www.genrank.com/api/v2/questions/tv-kdramas-best-general/results?language=ko` — 질문 결과(응답 6건·엔티티·4주 셀). 이 앱의 데이터 스냅샷은 `data/source_genrank.json`에 그대로 들어 있습니다.
- 재수집: `GENRANK_API_KEY=... python3 pipeline/fetch_genrank.py` (환경변수만 읽음 · 저장소에 키 0건 · `--dry-run`/`--check` 지원)
- 주간 자동 갱신: `.github/workflows/weekly-refresh.yml` — `schedule: cron: '0 21 * * 0'`(월 06:00 KST) + `workflow_dispatch`. `secrets.GENRANK_API_KEY`가 없으면 fetch를 `exit 0`으로 건너뜁니다.
- 원문 페이지: https://www.genrank.com/ko-kr/q/tv-kdramas-best-general · 엔티티 `https://www.genrank.com/ko-kr/e/{slug}`

## 방법론

- 측정 주 2026-12-27, 4주 셀 2026-12-06~2026-12-27, 방법론 7.3. 응답 수집 응답 수집 2026-12-27 01:20–01:22 KST.
- ‘AI k/6곳’은 이번 주 응답 6건의 엔티티 배열에 이름이 들어간 모델 수, ‘4주 n/6곳’은 4주 셀(`cells_4w`)의 `mentions > 0` 모델 수입니다.
- 회차 수·OTT는 각 모델 `response_text`의 같은 줄(문단) 안에서 드라마 이름과 함께 나온 것만 셉니다. 인용 제목이나 “이용 중인 OTT 플랫폼…” 같은 되묻기 문장은 제외했습니다.
- ‘밤샘 가능’은 시작한 날 다음 날 07:00 이전 종료(기본 23:00 시작 · 1화 60분 · 쉬는 시간 0분). 1화 길이·쉬는 시간·시작 시각은 사용자가 정하는 가정이며 드라마별 실제 러닝타임이 아닙니다(Google AI Overviews가 기리고를 ‘45분 내외’라고 표기). 쉬는 시간은 회차 사이 (N−1)번에 들어갑니다.

## 정직한 한계

- 회차 수는 74편 중 18편만 확인됩니다. 56편은 ‘회차 수 미언급’으로 두고 종료 시각을 계산하지 않습니다.
- 74편에는 이번 주 응답에 이름이 없고 4주 창의 이전 주에서만 나온 40편이 포함됩니다(이번 주 응답 34편).
- OTT 정보는 답변 원문에 이름이 나온 경우만으로, 실제 방영·편성과 다를 수 있습니다(52편은 OTT 미언급).
- 회차 수·런타임은 플랫폼에 따라 다를 수 있고, 측정 주 2026-12-27 스냅샷으로 고정했습니다. 다음 주에 다시 수집하면 바뀔 수 있습니다.
- ‘내 목록’은 브라우저 localStorage에만 저장되며 서버로 보내지 않습니다.
- 주간 cron은 `GENRANK_API_KEY` 시크릿이 설정돼 있을 때만 새 스냅샷을 받습니다(없으면 캐시 유지).

## 검증 요약

- `tests/check_static.py` **52/52 PASS** · `tests/test_fetch_genrank.py` **15/15 PASS** · `tests/verify_site.py` **135/135 PASS** · `tests/verify_live.py` **LIVE OK**
- 시연 영상: 60.000초 · 1280×720 · 30fps · H.264(yuv420p)/AAC 48kHz · `-16.2 LUFS` · 16.7MB · `docs/hanbam-demo-60s.mp4`(git 미추적)
