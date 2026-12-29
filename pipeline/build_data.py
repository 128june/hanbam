#!/usr/bin/env python3
"""HANBAM v2 데이터 정제 스크립트.

data/sources/{slug}.json (GenRank API v2 한국어 인덱스 8개 질문의 캐시 스냅샷)만 읽어서
  - data/dramas.json          (8개 질문 중복 제거 드라마 카탈로그 + 위키 실측 병합)
  - data/stats.json           (집계 수치 · 장르별 밤샘률 · AI vs 위키 교차검증)
  - data/excluded_entities.json (드라마가 아닌 엔티티 감사 목록)

원칙
  - 외부 요청 없음.
  - AI 회차 수는 각 모델 response_text 에 실제로 적힌 것만 읽는다(지어내지 않음).
  - 위키백과 표기는 data/wiki_audit.json (pipeline/fetch_wikipedia.py 가 생성)에서 병합한다.
    없으면 위키 필드는 null(미확인)로 둔다.
  - 판정을 바꾸는 소수 오류만 data/manual_corrections.json의 출처 있는 회차별 분량으로 정정한다.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "sources"
OUT_DRAMAS = ROOT / "data" / "dramas.json"
OUT_STATS = ROOT / "data" / "stats.json"
OUT_EXCLUDED = ROOT / "data" / "excluded_entities.json"
WIKI_AUDIT = ROOT / "data" / "wiki_audit.json"
MANUAL_CORRECTIONS = ROOT / "data" / "manual_corrections.json"

SITE_URL = "https://128june.github.io/hanbam"
GENRANK_ENTITY_BASE = "https://www.genrank.com/ko-kr/e/"
GENRANK_QUESTION_BASE = "https://www.genrank.com/ko-kr/q/"

QUESTION_DEFS = [
    ("tv-kdramas-best-general", "정주행", "밤새 정주행", "밤새 정주행할 한국 드라마 추천해 줘"),
    ("tv-kdramas-best-general-2", "로코", "설레는 로코", "설레는 로코 드라마 추천해 줘"),
    ("tv-kdramas-best-general-3", "스릴러", "몰입감 스릴러", "몰입감 있는 한국 스릴러 드라마 추천해 줘"),
    ("tv-kdramas-best-general-4", "사극", "재밌는 사극", "재밌는 사극 드라마 추천해 줘"),
    ("tv-kdramas-best-general-5", "방영중", "요즘 방영 중", "요즘 방영 중인 드라마 중에 재밌는 거 뭐야?"),
    ("tv-kdramas-best-general-6", "힐링", "힐링", "힐링되는 드라마 추천해 줘"),
    ("korean-dramas-all-time-ko", "역대", "역대 최고", "역대 최고의 한국 드라마는?"),
    ("k-dramas-popular-globally-ko", "글로벌", "글로벌 인기", "글로벌하게 가장 인기 있는 K-드라마는?"),
]
QUESTION_ORDER = [q[0] for q in QUESTION_DEFS]
QUESTION_META = {slug: {"slug": slug, "chip": chip, "label": label, "text": text,
                        "url": GENRANK_QUESTION_BASE + slug, "page": f"q/{slug}/"}
                 for slug, chip, label, text in QUESTION_DEFS}
PRIMARY_Q = "tv-kdramas-best-general"

# ---------------------------------------------------------------------------
# 드라마가 아닌 엔티티 (감사 목록에 사유와 함께 남긴다)
# ---------------------------------------------------------------------------
REASON_LABELS = {
    "ott": "OTT 플랫폼",
    "network": "방송 채널",
    "person": "인물(배우·가수)",
    "slot": "방송 시간대 표기",
    "series": "시리즈 묶음(개별 작품 아님)",
    "variety": "예능 프로그램",
}
EXCLUDED = {
    # OTT 플랫폼
    "디즈니": ("ott", "디즈니+"),
    "tving": ("ott", "TVING"),
    "wavve": ("ott", "Wavve"),
    "넷플릭스": ("ott", "넷플릭스"),
    "왓챠": ("ott", "왓챠"),
    "amazon-prime-video-2": ("ott", "Amazon Prime Video"),
    "쿠팡플레이": ("ott", "쿠팡플레이"),
    "lg-u-영상-시청-서비스": ("ott", "LG U+ (영상 시청 서비스)"),
    "hulu-2": ("ott", "Hulu"),
    "viu-2": ("ott", "Viu"),
    "라쿠텐-비키": ("ott", "라쿠텐 비키 (Rakuten Viki)"),
    "비키": ("ott", "비키 (Viki)"),
    # 방송 채널
    "ena-television-channel": ("network", "ENA (TV 채널)"),
    "kbs2": ("network", "KBS2"),
    "kbs": ("network", "KBS"),
    "tvn": ("network", "tvN"),
    "jtbc": ("network", "JTBC"),
    "sbs": ("network", "SBS"),
    "mbc": ("network", "MBC"),
    # 인물
    "이효리": ("person", "가수 · 예능인"),
    "이상순": ("person", "가수"),
    "박보영": ("person", "배우"),
    "최우식": ("person", "배우"),
    "신혜선": ("person", "배우"),
    "지창욱": ("person", "배우"),
    # 기타
    "수목금": ("slot", "방송 시간대 표기(월·화·수·목·금)"),
    "응답하라-시리즈": ("series", "‘응답하라’ 시리즈 묶음 — 개별 드라마 엔티티 아님"),
    "효리네-민박": ("variety", "JTBC 예능 프로그램"),
    "bloody-game": ("variety", "Wavve·넷플릭스 서바이벌 예능 ‘피의 게임’"),
}

# ---------------------------------------------------------------------------
# 같은 드라마인데 질문마다 다른 엔티티(한/영 제목, 부제, 시즌 묶음)로 잡힌 것 병합
# canonical slug -> {primary: 대표 엔티티 slug, members: [...], name: 표시 이름}
# ---------------------------------------------------------------------------
MERGE_GROUPS = {
    "퍼펙트-크라운": {
        "primary": "perfect-crown-2026-korean-tv-series",
        "members": ["perfect-crown-2026-korean-tv-series", "perfect-crown-2"],
        "name": "퍼펙트 크라운",
    },
    "참교육": {
        "primary": "참교육-드라마",
        "members": ["참교육-드라마", "teach-you-a-lesson"],
        "name": "참교육",
    },
    "닥터x-하얀-마피아의-시대": {
        "primary": "닥터x-하얀-마피아의-시대",
        "members": ["닥터x-하얀-마피아의-시대", "doctor-x-mafia-in-white-2"],
        "name": "닥터X: 하얀 마피아의 시대",
    },
    "동궁": {
        "primary": "동궁",
        "members": ["동궁", "동궁-오컬트-사극", "the-east-palace-2"],
        "name": "동궁",
    },
    "더-원더풀스": {
        "primary": "더-원더풀스",
        "members": ["더-원더풀스", "the-wonderfools-2"],
        "name": "더 원더풀스",
    },
    "푸른길": {
        "primary": "푸른길-2026년-한국-스릴러-드라마",
        "members": ["푸른길-2026년-한국-스릴러-드라마", "the-blue-road-2"],
        "name": "푸른길",
    },
    "블러디-플라워": {
        "primary": "블러디-플라워",
        "members": ["블러디-플라워", "bloody-flower-죽음의-꽃"],
        "name": "블러디 플라워",
    },
    "d-p": {
        "primary": "d-p",
        "members": ["d-p", "d-p-시즌-1-2"],
        "name": "D.P.",
    },
    "무브-투-헤븐": {
        "primary": "무브-투-헤븐",
        "members": ["무브-투-헤븐", "무브-투-헤븐-나는-유품정리사입니다"],
        "name": "무브 투 헤븐",
    },
    "탄타라": {
        "primary": "탄타라",
        "members": ["탄타라", "탄타라-넷플릭스-드라마"],
        "name": "탄타라",
    },
}
SLUG_TO_CANON = {}
for _canon, _g in MERGE_GROUPS.items():
    for _m in _g["members"]:
        SLUG_TO_CANON[_m] = _canon

# 표시 이름(괄호 부제·영문 제목 등 정리). 키 = canonical slug
NAME_OVERRIDES = {
    "flower-of-evil-2": "악의 꽃",
    "queen-of-tears-2": "눈물의 여왕",
    "alchemy-of-souls-2": "환혼",
    "the-world-of-the-married": "부부의 세계",
    "twenty-five-twenty-one": "스물다섯 스물하나",
    "지금-이-순간을-살아요-when-life-gives-you-tangerines": "지금 이 순간을 살아요",
    "환상의-커플-2026": "환상의 커플 (2026)",
    "jtbc-신입사원-강회장": "신입사원 강회장",
    "kbs-2tv-사랑을-처방해-드립니다": "사랑을 처방해 드립니다",
    "키드냅-게임-채널a-드라마": "키드냅 게임",
    "보스의-노골적-취향-mbn-드라마": "보스의 노골적 취향",
    "아름다운-인생-일본-드라마": "아름다운 인생 (일본 드라마)",
    "메리-베리-러브-디즈니-일본-실사-시리즈": "메리 베리 러브",
    "인-유어-래디언트-시즌": "인 유어 래디언트",
    "판타g스팟": "판타G스팟",
    "인간x구미호": "인간X구미호",
    "찐한-고백-183hz": "찐한 고백: 183Hz",
    "도적-칼의-소리": "도적: 칼의 소리",
    "사마귀-살인자의-외출": "사마귀: 살인자의 외출",
    "중증외상센터-골든-아워": "중증외상센터: 골든 아워",
    "크래시-2-분노의-도로": "크래시 2: 분노의 도로",
    "달의-연인-보보경심-려-tv-series": "달의 연인 - 보보경심 려",
    "약한영웅-class-1": "약한영웅 Class 1",
    "이재-곧-죽습니다-content": "이재, 곧 죽습니다",
    "사랑이-온다": "사랑이 온다",
    "바이-썸머": "바이, 썸머",
    "쌈-마이웨이": "쌈, 마이웨이",
    "세작-매혹된-자들": "세작, 매혹된 자들",
    "조선로코-녹두전": "조선로코-녹두전",
    "랑야방-권력의-의지": "랑야방: 권력의 의지",
    "퐁당퐁당-love": "퐁당퐁당 LOVE",
    "런-온-south-korean-television-series": "런 온",
    "what-s-wrong-with-secretary-kim-south-korean-tv-series": "김비서가 왜 그럴까",
    "when-the-weather-is-fine-south-korean-tv-series": "날씨가 좋으면 찾아가겠어요",
    "a-killer-paradox-tv-series": "살인자ㅇ난감",
    "mousetrap-netflix-series": "Mousetrap",
    "my-royal-nemesis-한국-드라마": "My Royal Nemesis",
    "our-sticky-love-한국-드라마": "Our Sticky Love",
    "my-bias-my-boss": "My Bias, My Boss",
    "bloody-game": "Bloody Game",
    "더-에이트쇼": "더 에이트쇼",
}

# 위키백과 후보 제목(한글 제목 우선). canonical slug -> [후보...]
WIKI_ALIASES = {
    "flower-of-evil-2": ["악의 꽃", "Flower of Evil"],
    "queen-of-tears-2": ["눈물의 여왕", "Queen of Tears"],
    "alchemy-of-souls-2": ["환혼", "Alchemy of Souls"],
    "the-world-of-the-married": ["부부의 세계", "The World of the Married"],
    "twenty-five-twenty-one": ["스물다섯 스물하나", "Twenty-Five Twenty-One"],
    "지금-이-순간을-살아요-when-life-gives-you-tangerines": ["폭싹 속았수다", "지금 이 순간을 살아요"],
    "d-p": ["D.P.", "D.P. (드라마)"],
    "무브-투-헤븐": ["무브 투 헤븐: 나는 유품정리사입니다", "무브 투 헤븐"],
    "참교육": ["참교육 (드라마)", "참교육"],
    "닥터x-하얀-마피아의-시대": ["닥터X: 하얀 마피아의 시대", "닥터X"],
    "동궁": ["동궁 (드라마)", "동궁 (오컬트 사극)", "동궁"],
    "더-원더풀스": ["더 원더풀스"],
    "푸른길": ["푸른길 (드라마)", "푸른길 (2026년 한국 스릴러 드라마)", "푸른길"],
    "블러디-플라워": ["블러디 플라워 (드라마)", "블러디 플라워"],
    "퍼펙트-크라운": ["퍼펙트 크라운", "퍼펙트 크라운 (드라마)"],
    "더-에이트쇼": ["더 에이트 쇼", "더 에이트쇼"],
    "김비서가-왜-그럴까": ["김비서가 왜 그럴까"],
    "what-s-wrong-with-secretary-kim-south-korean-tv-series": ["김비서가 왜 그럴까", "김비서가 왜 그럴까 (드라마)"],
    "when-the-weather-is-fine-south-korean-tv-series": ["날씨가 좋으면 찾아가겠어요", "날씨가 좋으면 찾아가겠어요 (드라마)"],
    "a-killer-paradox-tv-series": ["살인자ㅇ난감", "살인자ㅇ난감 (드라마)"],
    "런-온-south-korean-television-series": ["런 온"],
    "멋진-신세계-sbs-로맨틱-코미디-드라마": ["멋진 신세계 (2026년 드라마)", "멋진 신세계 (드라마)", "멋진 신세계"],
    "스캔들-netflix-historical-thriller-series": ["스캔들 (2026년 드라마)", "스캔들 (드라마)", "스캔들"],
    "연인-2023-tv-series": ["연인 (2023년 드라마)", "연인 (드라마)"],
    "구르미-그린-달빛-2016-tv-series": ["구르미 그린 달빛"],
    "뿌리-깊은-나무-2011-tv-series": ["뿌리 깊은 나무"],
    "킹덤": ["킹덤 (드라마)", "킹덤 (2019년 드라마)", "킹덤"],
    "무빙": ["무빙 (드라마)", "무빙"],
    "오징어-게임": ["오징어 게임"],
    "문무-드라마": ["문무 (드라마)", "문무"],
    "트리거-총기-액션-스릴러": ["트리거 (드라마)", "트리거 (2025년 드라마)", "트리거"],
    "재혼-황후-disney-television-series": ["재혼 황후 (드라마)", "재혼 황후"],
    "트렁크-드라마": ["트렁크 (드라마)"],
    "터널-드라마": ["터널 (드라마)"],
    "트랩-드라마": ["트랩 (드라마)"],
    "타인은-지옥이다-드라마": ["타인은 지옥이다 (드라마)"],
    "마우스-한국-드라마": ["마우스 (한국 드라마)", "마우스 (드라마)"],
    "나인-퍼즐-한국-드라마": ["나인 퍼즐 (한국 드라마)", "나인 퍼즐"],
    "괴물-2021년-드라마": ["괴물 (2021년 드라마)", "괴물 (드라마)"],
    "작은-아씨들-드라마": ["작은 아씨들 (드라마)"],
    "인간실격-드라마": ["인간실격 (드라마)"],
    "미지의-서울-드라마": ["미지의 서울 (드라마)", "미지의 서울"],
    "정신병동에도-아침이-와요-드라마": ["정신병동에도 아침이 와요 (드라마)", "정신병동에도 아침이 와요"],
    "이번-생도-잘-부탁해-드라마": ["이번 생도 잘 부탁해 (드라마)", "이번 생도 잘 부탁해"],
    "완벽한-결혼의-정석-드라마": ["완벽한 결혼의 정석 (드라마)", "완벽한 결혼의 정석"],
    "뷰티-인사이드-드라마": ["뷰티 인사이드 (드라마)", "뷰티 인사이드"],
    "월간남친-netflix-series": ["월간남친 (드라마)", "월간남친"],
    "쌉니다-천리마마트-드라마": ["쌉니다 천리마마트 (드라마)", "쌉니다 천리마마트"],
    "이재-곧-죽습니다-content": ["이재, 곧 죽습니다 (콘텐츠)", "이재, 곧 죽습니다"],
    "라이어-content": ["라이어 (콘텐츠)", "라이어"],
    "100일의-거짓말-티빙-오리지널-시리즈": ["100일의 거짓말"],
    "메이드-인-코리아-드라마": ["메이드 인 코리아 (드라마)", "메이드 인 코리아"],
    "뜨거운-안녕-tvn-드라마": ["뜨거운 안녕 (tvN 드라마)", "뜨거운 안녕"],
    "내-남편과-결혼해줘-한국-드라마": ["내 남편과 결혼해줘 (한국 드라마)", "내 남편과 결혼해줘"],
    "약한영웅-class-1": ["약한영웅 Class 1", "약한영웅"],
    "은애하는-도적님아-드라마": ["은애하는 도적님아"],
    "사냥개들-시즌-2": ["사냥개들 시즌 2", "사냥개들"],
    "킬러들의-쇼핑몰-시즌2": ["킬러들의 쇼핑몰 시즌2", "킬러들의 쇼핑몰 시즌 2"],
    "가족계획-시즌2": ["가족계획 시즌2", "가족계획 시즌 2", "가족계획"],
    "메이드-인-코리아-시즌-2": ["메이드 인 코리아 시즌 2"],
    "유미의-세포-시즌-3": ["유미의 세포 시즌 3", "유미의 세포들"],
    "굿파트너2": ["굿파트너2", "굿파트너 2"],
    "크래시-2-분노의-도로": ["크래시 2: 분노의 도로", "크래시"],
    "환상의-커플": ["환상의 커플"],
    "환상의-커플-2026": ["환상의 커플 (2026년 드라마)", "환상의 커플 (2026)"],
    "아름다운-인생-일본-드라마": ["아름다운 인생 (2000년 드라마)", "아름다운 인생 (일본 드라마)", "아름다운 인생 (TBS)"],
    "메리-베리-러브-디즈니-일본-실사-시리즈": ["메리 베리 러브"],
    "랑야방-권력의-의지": ["랑야방", "랑야방: 권력의 의지"],
    "인-유어-래디언트-시즌": ["인 유어 래디언트", "인 유어 래디언트 시즌"],
    "판타g스팟": ["판타G스팟"],
    "인간x구미호": ["인간X구미호"],
    "찐한-고백-183hz": ["찐한 고백: 183Hz"],
    "약한영웅-class-1": ["약한영웅 Class 1", "약한영웅"],
    "사랑이-온다": ["사랑이 온다"],
    "바이-썸머": ["바이, 썸머"],
    "쌈-마이웨이": ["쌈, 마이웨이"],
    "도적-칼의-소리": ["도적: 칼의 소리"],
    "사마귀-살인자의-외출": ["사마귀: 살인자의 외출"],
    "중증외상센터-골든-아워": ["중증외상센터: 골든 아워"],
    "조선로코-녹두전": ["조선로코-녹두전"],
    "퐁당퐁당-love": ["퐁당퐁당 LOVE"],
    "닥터-온-더-엣지": ["닥터 온 더 엣지"],
    "인-유어-래디언트-시즌-1": ["인 유어 래디언트"],
    "오늘부터-인간입니다만": ["오늘부터 인간입니다만"],
    "오늘도-매진했습니다": ["오늘도 매진했습니다"],
    "모두가-자신의-무가치함과-싸우고-있다": ["모두가 자신의 무가치함과 싸우고 있다"],
    "나인-투-식스": ["나인 투 식스"],
    "보통의-잭팟": ["보통의 잭팟"],
    "골드랜드": ["골드랜드"],
    "로또-1등도-출근합니다": ["로또 1등도 출근합니다"],
    "기프트": ["기프트 (드라마)", "기프트"],
    "엄마가-미쳤어요": ["엄마가 미쳤어요"],
    "나를-충전해줘": ["나를 충전해줘"],
    "나의-유죄인간": ["나의 유죄인간"],
    "에이전트-김-리액티베이트": ["에이전트 김 리액티베이트"],
    "신의-구슬": ["신의 구슬"],
    "두-번째-시그널": ["두 번째 시그널"],
    "사랑을-처방해-드립니다": ["사랑을 처방해 드립니다"],
}

# OTT/채널 판정 패턴 (원문 표기 → 키)
OTT_PATTERNS = [
    ("netflix", "넷플릭스", re.compile(r"넷플릭스|netflix\.com")),
    ("tving", "티빙", re.compile(r"티빙|TVING")),
    ("wavve", "웨이브", re.compile(r"웨이브|Wavve")),
    ("disney", "디즈니+", re.compile(r"디즈니\+")),
    ("coupang", "쿠팡플레이", re.compile(r"쿠팡플레이")),
    ("ena", "ENA", re.compile(r"ENA")),
    ("tvn", "tvN", re.compile(r"tvN")),
    ("jtbc", "JTBC", re.compile(r"JTBC")),
    ("kbs2", "KBS2", re.compile(r"KBS ?2")),
    ("sbs", "SBS", re.compile(r"SBS")),
    ("mbc", "MBC", re.compile(r"MBC")),
    ("watcha", "왓챠", re.compile(r"왓챠")),
]
OTT_ORDER = ["netflix", "tving", "wavve", "disney", "coupang", "ena", "tvn", "jtbc", "kbs2", "sbs", "mbc", "watcha"]
OTT_LABEL = {k: label for k, label, _ in OTT_PATTERNS}

ASK_LINE_HINT = "이용 중인 OTT 플랫폼"
EP_RE = re.compile(r"(\d+)\s*부작")

DEFAULT_START = 23 * 60      # 1380
WAKE = 24 * 60 + 7 * 60      # 1860
DEFAULT_EP = 60


# ---------------------------------------------------------------------------
def base_name(name: str) -> str:
    return re.split(r"\s*\(", name)[0].strip()


def canon_of(slug: str) -> str:
    return SLUG_TO_CANON.get(slug, slug)


def primary_of(canon: str) -> str:
    g = MERGE_GROUPS.get(canon)
    return g["primary"] if g else canon


def members_of(canon: str) -> list[str]:
    g = MERGE_GROUPS.get(canon)
    return list(g["members"]) if g else [canon]


def display_name(canon: str, raw_names: dict) -> str:
    if canon in NAME_OVERRIDES:
        return NAME_OVERRIDES[canon]
    if canon in MERGE_GROUPS:
        return MERGE_GROUPS[canon]["name"]
    nm = raw_names.get(canon) or next(iter(raw_names.values()), canon)
    return base_name(nm)


def wiki_candidates(canon: str, disp: str, raw_names: dict) -> list[str]:
    out: list[str] = []

    def add(t):
        t = (t or "").strip()
        if t and t not in out:
            out.append(t)

    for t in WIKI_ALIASES.get(canon, []):
        add(t)
    add(disp)
    for nm in raw_names.values():
        add(base_name(nm))
        add(nm)
    add(f"{disp} (드라마)")
    add(f"{disp} (텔레비전 드라마)")
    return out


# ---------------------------------------------------------------------------
def load_sources() -> dict:
    sources = {}
    for slug in QUESTION_ORDER:
        p = SOURCES / f"{slug}.json"
        if not p.is_file():
            raise FileNotFoundError(f"스냅샷 없음: {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        for key in ("question", "week_start", "methodology_version", "models", "responses", "cells_4w", "entities"):
            if key not in data:
                raise KeyError(f"{p.name} 에 '{key}' 없음")
        if data["question"]["slug"] != slug:
            raise ValueError(f"{p.name} question.slug={data['question']['slug']} != {slug}")
        if len(data["models"]) != 6 or len(data["responses"]) != 6:
            raise ValueError(f"{p.name}: models/responses 가 6이 아님")
        if any(r.get("status") != "ok" for r in data["responses"]):
            raise ValueError(f"{p.name}: status!=ok 응답 있음")
        sources[slug] = data
    return sources


def _is_heading(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if re.match(r"^#{1,4}\s+", s):
        return True
    if re.match(r"^\*\*\s*\d+[\.\)]", s):
        return True
    if re.match(r"^\d+[\.\)]\s+\*\*", s):
        return True
    if re.match(r"^[✅🍿🎬📺★▶•]?\s*\*\*[^*]{1,40}\*\*\s*[:(]", s) and len(s) < 90:
        return True
    return False


def _split_sentences(line: str) -> list[str]:
    parts = re.split(r"(?<=[.!?。])\s+", line)
    return [p.strip() for p in parts if p.strip()]


def extract(source: dict, q_slug: str, canon: str, entity_slugs: set[str], names: list[str],
            q_name_map: list[tuple[str, list[str]]]) -> dict:
    """한 질문 안에서 이 드라마(엔티티 묶음) 하나에 대한 AI 근거를 읽는다.

    같은 줄에 다른 드라마 이름도 함께 나오면 그 문장의 숫자는 어느 작품을 가리키는지
    확정할 수 없으므로 세지 않는다(문장 단위로 가름).
    """
    models = source["models"]
    name_of = {m["model_id"]: m["name"] for m in models}
    model_ids = [m["model_id"] for m in models]
    responses = {r["model_id"]: r for r in source["responses"]}
    my_names = set(names)
    other_names = sorted({nm for c, nms in q_name_map if c != canon for nm in nms
                          if nm and nm not in my_names and len(nm) >= 2}, key=len, reverse=True)

    named_by = []
    ep_hits = []
    runtime_hits = []
    ott_by_model = {k: set() for k in OTT_ORDER}
    ott_evidence = []

    for mid in model_ids:
        r = responses[mid]
        resp_slugs = {x.get("slug") for x in (r.get("entities") or []) if isinstance(x, dict)}
        hit_slugs = entity_slugs & resp_slugs
        if hit_slugs:
            rank = None
            for x in r["entities"]:
                if x.get("slug") in hit_slugs:
                    rank = x.get("rank")
                    break
            named_by.append({"model_id": mid, "model_name": name_of[mid], "rank": rank})

        if not hit_slugs:
            continue

        lines = r["response_text"].split("\n")
        owner = False  # 이 드라마를 제목으로 하는 소제목 아래인가
        for idx, raw_line in enumerate(lines):
            line = raw_line.strip()
            if not line:
                continue
            if _is_heading(line):
                owner = any(nm in line for nm in names)
            if re.match(r"^\[\d+\]", line):  # 인용 목록 줄 제외
                continue
            for sent in _split_sentences(line):
                sent_has = any(nm in sent for nm in names)
                has_other = any(om in sent for om in other_names)
                if has_other:
                    continue  # 다른 드라마와 같은 문장 — 숫자 귀속 불확정
                if sent_has:
                    scope = "line"
                elif owner:
                    scope = "heading"
                else:
                    continue
                quote = sent if len(sent) <= 180 else sent[:177] + "…"
                for m in EP_RE.finditer(sent):
                    ep_hits.append({
                        "q_slug": q_slug, "model_id": mid, "model_name": name_of[mid],
                        "episodes": int(m.group(1)), "line_index": idx, "scope": scope, "quote": quote,
                    })
                for m in re.finditer(r"(\d+)\s*분\s*내외", sent):
                    runtime_hits.append({
                        "q_slug": q_slug, "model_id": mid, "model_name": name_of[mid],
                        "minutes": int(m.group(1)), "quote": quote,
                    })
                if ASK_LINE_HINT in sent:
                    continue
                found_ott = [k for k, _, pat in OTT_PATTERNS if pat.search(sent)]
                if found_ott:
                    for k in found_ott:
                        ott_by_model[k].add((mid, q_slug))
                    ott_evidence.append({
                        "q_slug": q_slug, "model_id": mid, "model_name": name_of[mid],
                        "otts": found_ott, "line_index": idx, "quote": quote,
                    })
    return {"named_by": named_by, "ep_hits": ep_hits, "runtime_hits": runtime_hits,
            "ott_by_model": ott_by_model, "ott_evidence": ott_evidence}


def build_catalog(sources: dict) -> tuple[list[dict], list[dict], list[dict]]:
    # --- 1) 전체 엔티티 수집·제외 분류 ---
    excluded_items = []
    excluded_slugs = set()
    for q_slug in QUESTION_ORDER:
        src = sources[q_slug]
        for e in src["entities"]:
            if e["slug"] in EXCLUDED:
                excluded_slugs.add(e["slug"])
    for q_slug in QUESTION_ORDER:
        src = sources[q_slug]
        for e in src["entities"]:
            if e["slug"] in EXCLUDED and e["slug"] not in {x["slug"] for x in excluded_items}:
                reason, note = EXCLUDED[e["slug"]]
                excluded_items.append({
                    "slug": e["slug"], "name": e["name"], "reason": reason,
                    "reason_label": REASON_LABELS[reason], "note": note,
                    "questions": [q for q in QUESTION_ORDER
                                  if any(x["slug"] == e["slug"] for x in sources[q]["entities"])],
                })
    # 제외 엔티티의 questions 채우기(이미 위에서 채움)

    # --- 2) canonical 그룹별 수집 ---
    raw_names: dict[str, dict[str, str]] = defaultdict(dict)   # canon -> {entity_slug: name}
    entity_meta: dict[str, dict] = {}                          # entity_slug -> {id, name, q}
    for q_slug in QUESTION_ORDER:
        for e in sources[q_slug]["entities"]:
            if e["slug"] in excluded_slugs:
                continue
            canon = canon_of(e["slug"])
            raw_names[canon][e["slug"]] = e["name"]
            entity_meta[(q_slug, e["slug"])] = e

    canon_list = sorted(raw_names.keys())
    disp_of = {c: display_name(c, raw_names[c]) for c in canon_list}

    # 질문별 드라마 이름 사전 (다른 드라마 동시 언급 판별용)
    q_name_map = {}
    for q_slug in QUESTION_ORDER:
        entries = {}
        for e in sources[q_slug]["entities"]:
            if e["slug"] in excluded_slugs:
                continue
            c = canon_of(e["slug"])
            nms = entries.setdefault(c, set())
            nms.add(disp_of[c])
            nms.add(base_name(e["name"]))
            nms.add(e["name"])
            for a in WIKI_ALIASES.get(c, []):
                nms.add(a)
        q_name_map[q_slug] = [(c, sorted((x for x in nms if x), key=len, reverse=True)) for c, nms in entries.items()]

    dramas = []
    for canon in canon_list:
        disp = disp_of[canon]
        members = set(members_of(canon))
        prim = primary_of(canon)
        entity_slugs = sorted(members)
        names = sorted({disp, *raw_names[canon].values(), *[base_name(v) for v in raw_names[canon].values()]},
                       key=len, reverse=True)

        qs = []
        models_by_q = {}
        named_by_flat = []
        all_ep_hits = []
        all_rt_hits = []
        ott_models: dict[str, set[str]] = {k: set() for k in OTT_ORDER}
        ott_qs: dict[str, set[str]] = {k: set() for k in OTT_ORDER}
        mentions_4w_by_model: dict[str, int] = defaultdict(int)
        mentions_4w_total = 0
        per_q = []

        for q_slug in QUESTION_ORDER:
            src = sources[q_slug]
            ent_ids = [e["id"] for e in src["entities"] if e["slug"] in members]
            if not ent_ids:
                continue
            qs.append(q_slug)
            res = extract(src, q_slug, canon, members, names, q_name_map[q_slug])
            if res["named_by"]:
                models_by_q[q_slug] = res["named_by"]
                for nb in res["named_by"]:
                    named_by_flat.append({**nb, "q_slug": q_slug})
            all_ep_hits.extend(res["ep_hits"])
            all_rt_hits.extend(res["runtime_hits"])
            # 4주 셀
            cell_by_model = {}
            for c in src["cells_4w"]["cells"]:
                if c["entity_id"] in ent_ids:
                    cell_by_model[c["model_id"]] = cell_by_model.get(c["model_id"], 0) + (c.get("mentions") or 0)
            m4 = {m["model_id"]: cell_by_model.get(m["model_id"], 0) for m in src["models"]}
            q_mentions = sum(m4.values())
            mentions_4w_total += q_mentions
            for mid, val in m4.items():
                mentions_4w_by_model[mid] += val
            for k in OTT_ORDER:
                mids_q = {m for (m, qq) in res["ott_by_model"][k] if qq == q_slug}
                if mids_q:
                    ott_models[k] |= mids_q
                    ott_qs[k].add(q_slug)
            per_q.append({"q_slug": q_slug, "mentions_4w": m4, "mentions_4w_total": q_mentions})

        # AI 회차 수 대표값: 최빈값(동률이면 먼저 나온 값)
        episodes_ai = None
        episodes_ai_note = None
        if all_ep_hits:
            counts: dict[int, int] = {}
            for h in all_ep_hits:
                counts[h["episodes"]] = counts.get(h["episodes"], 0) + 1
            episodes_ai = max(counts, key=lambda n: (counts[n], -next(i for i, h in enumerate(all_ep_hits) if h["episodes"] == n)))
            if len(counts) > 1:
                episodes_ai_note = "모델별 회차 수가 다릅니다: " + ", ".join(f"{n}부작" for n in sorted(counts))
        if canon == "킹덤":
            episodes_ai_note = "시즌 1 기준 6부작 · Google AI Overviews는 시즌 1·2 각 6부작으로 표기"
        if canon == "기리고" and all_rt_hits:
            episodes_ai_note = (episodes_ai_note + " · " if episodes_ai_note else "") + "Google AI Overviews는 '45분 내외'라고 표기"

        ott_list = []
        for k in OTT_ORDER:
            if ott_models[k]:
                ott_list.append({
                    "key": k, "label": OTT_LABEL[k],
                    "models": [m["model_id"] for m in sources[QUESTION_ORDER[0]]["models"] if m["model_id"] in ott_models[k]],
                    "model_names": [m["name"] for m in sources[QUESTION_ORDER[0]]["models"] if m["model_id"] in ott_models[k]],
                    "questions": [qq for qq in QUESTION_ORDER if qq in ott_qs[k]],
                })

        named_models = {x["model_id"] for x in named_by_flat}
        models_4w = {mid for mid, v in mentions_4w_by_model.items() if v > 0}
        prim_slug = prim
        d = {
            "id": canon,
            "slug": canon,
            "name": disp,
            "short_name": disp,
            "aliases": raw_names[canon],
            "genrank_entity_slugs": entity_slugs,
            "primary_entity_slug": prim_slug,
            "genrank_entity_url": GENRANK_ENTITY_BASE + prim_slug,
            "detail_path": f"/d/{canon}/",
            "questions": qs,
            "question_chips": [QUESTION_META[qq]["chip"] for qq in qs],
            "models_by_q": models_by_q,
            "named_by": named_by_flat,
            "models_count": len(named_models),
            "ai_mention_count": len(named_by_flat),
            "models_count_4w": len(models_4w),
            "mentions_4w_total": mentions_4w_total,
            "episodes_ai": episodes_ai,
            "episodes_ai_note": episodes_ai_note,
            "episodes_evidence": all_ep_hits,
            "runtime_mentions": all_rt_hits,
            "ott": ott_list,
            "wiki_candidates": wiki_candidates(canon, disp, raw_names[canon]),
            "per_question": per_q,
        }
        dramas.append(d)

    # 정렬: 위키 실측 이후(적용 뒤) 다시 정리한다. 여기서는 안정적 1차 정렬.
    def sort_key(d):
        return (
            0 if (d.get("episodes") is not None) else 1,
            -(d.get("models_count") or 0),
            -(d.get("ai_mention_count") or 0),
            -(d.get("mentions_4w_total") or 0),
            d["name"],
        )
    # 위키 적용 전에는 episodes 키가 없으므로 임시 정렬 생략(적용 후 main 에서 정렬)
    return dramas, excluded_items, [QUESTION_META[q] for q in QUESTION_ORDER]


def load_wiki_audit() -> dict | None:
    if not WIKI_AUDIT.is_file():
        return None
    data = json.loads(WIKI_AUDIT.read_text(encoding="utf-8"))
    if "items" not in data:
        raise ValueError("wiki_audit.json 에 items 없음")
    return data


def load_manual_corrections() -> dict:
    if not MANUAL_CORRECTIONS.is_file():
        return {"meta": {}, "items": {}}
    data = json.loads(MANUAL_CORRECTIONS.read_text(encoding="utf-8"))
    items = data.get("items")
    if not isinstance(items, dict):
        raise ValueError("manual_corrections.json 에 items 객체 없음")
    for slug, correction in items.items():
        runtimes = correction.get("episode_runtimes_min")
        episodes = correction.get("episodes")
        total = correction.get("runtime_total_min")
        if not isinstance(episodes, int) or episodes <= 0:
            raise ValueError(f"수동 정정 {slug}: episodes가 양의 정수가 아님")
        if not isinstance(runtimes, list) or len(runtimes) != episodes or not all(
                isinstance(x, int) and x > 0 for x in runtimes):
            raise ValueError(f"수동 정정 {slug}: 회차별 분량 목록이 회차 수와 맞지 않음")
        if total != sum(runtimes):
            raise ValueError(f"수동 정정 {slug}: 총 분량 {total} != 회차별 합계 {sum(runtimes)}")
        if not correction.get("source_label") or not correction.get("source_url") or not correction.get("reason"):
            raise ValueError(f"수동 정정 {slug}: 출처·사유 누락")
    return data


def apply_wiki(dramas: list[dict], audit: dict | None, corrections: dict | None = None) -> None:
    correction_items = (corrections or {}).get("items", {})
    correction_checked_at = (corrections or {}).get("meta", {}).get("checked_at")
    items = (audit or {}).get("items", {})
    for d in dramas:
        w = items.get(d["slug"])
        d["wiki"] = None
        d["episodes_wiki"] = None
        d["runtime_min"] = None
        d["runtime_raw"] = None
        d["runtime_total_min"] = None
        d["runtime_episode_mins"] = None
        d["runtime_source"] = None
        d["runtime_source_label"] = None
        d["runtime_source_url"] = None
        d["manual_correction"] = None
        d["wiki_status"] = "unmatched"
        d["wiki_url"] = None
        d["wiki_title"] = None
        d["wiki_note"] = None
        d["wiki_episodes_raw"] = None
        d["ai_vs_wiki"] = None
        if w:
            d["wiki_status"] = w.get("status", "unmatched")
            d["wiki_title"] = w.get("matched_title")
            if w.get("matched_title"):
                d["wiki_url"] = "https://ko.wikipedia.org/wiki/" + w["matched_title"].replace(" ", "_")
            d["wiki_note"] = w.get("wiki_note")
            d["wiki_episodes_raw"] = w.get("episodes_raw")
            d["episodes_wiki"] = w.get("episodes")
            d["runtime_min"] = w.get("runtime_min")
            d["runtime_raw"] = w.get("runtime_raw")
            d["wiki"] = {
                "status": w.get("status"),
                "title": w.get("matched_title"),
                "url": d["wiki_url"],
                "pageid": w.get("pageid"),
                "method": w.get("method"),
                "episodes": w.get("episodes"),
                "episodes_raw": w.get("episodes_raw"),
                "episodes_season1": w.get("episodes_season1"),
                "episodes_total": w.get("episodes_total"),
                "season_counts": w.get("season_counts"),
                "episode_ambiguous": w.get("episode_ambiguous"),
                "seasons": w.get("seasons"),
                "runtime_min": w.get("runtime_min"),
                "runtime_lo": w.get("runtime_lo"),
                "runtime_hi": w.get("runtime_hi"),
                "runtime_raw": w.get("runtime_raw"),
                "runtime_source_field": w.get("runtime_source_field"),
                "broadcast_slot_raw": w.get("broadcast_slot_raw"),
                "broadcast_period_raw": w.get("broadcast_period_raw"),
                "broadcast_channel_raw": w.get("broadcast_channel_raw"),
                "genre_raw": w.get("genre_raw"),
                "note": w.get("wiki_note"),
                "checked_at": (audit or {}).get("meta", {}).get("fetched_at"),
            }
            if d["runtime_min"] is not None:
                d["runtime_source"] = "wiki"
                d["runtime_source_label"] = "한국어 위키백과 표기"
                d["runtime_source_url"] = d["wiki_url"]

        # 수동 정정: 위키 감사 원문은 보존하고, 계산에 쓰는 유효값만 마지막에 덮는다.
        correction = correction_items.get(d["slug"])
        if correction:
            d["manual_correction"] = {
                **correction,
                "checked_at": correction_checked_at,
                "original_episodes_wiki": d["episodes_wiki"],
                "original_runtime_min": d["runtime_min"],
            }
            d["runtime_episode_mins"] = list(correction["episode_runtimes_min"])
            d["runtime_total_min"] = correction["runtime_total_min"]
            d["runtime_min"] = round(correction["runtime_total_min"] / correction["episodes"])
            d["runtime_source"] = "manual_correction"
            d["runtime_source_label"] = correction["source_label"]
            d["runtime_source_url"] = correction["source_url"]

        # 유효 회차 수: 수동 정정 → 위키 표기 → AI 원문
        if correction:
            d["episodes_source"] = "manual_correction"
            d["episodes"] = correction["episodes"]
        elif d["episodes_wiki"] is not None:
            d["episodes_source"] = "wiki"
            d["episodes"] = d["episodes_wiki"]
        elif d["episodes_ai"] is not None:
            d["episodes_source"] = "ai"
            d["episodes"] = d["episodes_ai"]
        else:
            d["episodes_source"] = None
            d["episodes"] = None

        # 배지
        if d["episodes_wiki"] is not None and d.get("runtime_min") is not None:
            d["badge"] = "wiki"
        elif d["episodes_wiki"] is not None:
            d["badge"] = "wiki_partial"
        elif d["episodes_ai"] is not None:
            d["badge"] = "ai_only"
        else:
            d["badge"] = "unverified"
        d["badge_label"] = {
            "wiki": "위키 표기",
            "wiki_partial": "위키 표기",
            "ai_only": "AI 원문만",
            "unverified": "미확인",
        }[d["badge"]]
        d["badge_detail"] = {
            "wiki": (f"회당 {d['runtime_min']}분" if d.get("runtime_min") else ""),
            "wiki_partial": "분량 미확인 → 60분 가정",
            "ai_only": "위키 문서 미매칭",
            "unverified": "회차 정보 없음",
        }[d["badge"]]
        if correction:
            d["badge_label"] = "위키 표기·정정"
            d["badge_detail"] = f"회차별 합계 {correction['runtime_total_min']}분 정정"
        correction_note = None
        if correction:
            correction_note = (
                f"수동 정정: {correction['episodes']}부작 회차별 분량 합계 "
                f"{correction['runtime_total_min']}분({correction['source_label']})"
            )
        parts_note = [x for x in [d.get("wiki_note"), correction_note,
                                  (d.get("episodes_ai_note") if d["episodes_source"] == "ai" else None)] if x]
        d["episodes_note"] = " · ".join(parts_note) if parts_note else None

        # 기본 계산 (23:00 시작 · 확인된 분량 있으면 그 값, 없으면 60분 · 쉬는 시간 0)
        d["epmin_default"] = d["runtime_min"] if d.get("runtime_min") else DEFAULT_EP
        if d["episodes"] is not None:
            total = d["runtime_total_min"] if d.get("runtime_total_min") is not None else d["episodes"] * d["epmin_default"]
            d["total_min_default"] = total
            d["end_abs_default"] = DEFAULT_START + total
            d["overnight_default"] = d["end_abs_default"] <= WAKE
        else:
            d["total_min_default"] = None
            d["end_abs_default"] = None
            d["overnight_default"] = None

        # AI vs 위키 교차검증 (단일 시즌·단일 값으로 명확할 때만 100% 비교)
        d["ai_vs_wiki"] = None
        if d["episodes_wiki"] is not None and d["episodes_ai"] is not None:
            seasons_n = (w or {}).get("seasons") or 0
            ambiguous = bool((w or {}).get("episode_ambiguous"))
            season_counts = (w or {}).get("season_counts") or {}
            if seasons_n > 1 or ambiguous:
                same = (d["episodes_ai"] == d["episodes_wiki"])
                status = "match" if (seasons_n > 1 and same and not ambiguous) else "season_note"
                d["ai_vs_wiki"] = {"status": status, "ai": d["episodes_ai"], "wiki": d["episodes_wiki"],
                                    "same_as_total": same, "season_counts": season_counts}
            elif d["episodes_ai"] == d["episodes_wiki"]:
                d["ai_vs_wiki"] = {"status": "match", "ai": d["episodes_ai"], "wiki": d["episodes_wiki"]}
            else:
                d["ai_vs_wiki"] = {"status": "mismatch", "ai": d["episodes_ai"], "wiki": d["episodes_wiki"]}


def sort_dramas(dramas: list[dict]) -> None:
    """목록 기본 순서: 밤샘 가능 먼저 + 총시간 짧은 순, 불가 다음, 미확인은 뒤로.

    site/app.js 의 reorderCards 와 같은 키를 쓴다(기준을 바꾸면 JS가 다시 정렬).
    """
    def key(d):
        if d["episodes"] is None:
            group, total = 2, 0
        else:
            group = 0 if d["overnight_default"] else 1
            total = d["total_min_default"]
        return (
            group,
            total,
            -(d["models_count"] or 0),
            -(d["ai_mention_count"] or 0),
            -(d["mentions_4w_total"] or 0),
            d["name"],
        )
    dramas.sort(key=key)


def compute_stats(sources: dict, dramas: list[dict], excluded: list[dict], questions: list[dict],
                  wiki_audit: dict | None, corrections: dict | None = None) -> dict:
    models = sources[PRIMARY_Q]["models"]
    week = sources[PRIMARY_Q]["week_start"]
    # 질문별 통계
    q_stats = []
    for q in questions:
        q_slug = q["slug"]
        src = sources[q_slug]
        qd = [d for d in dramas if q_slug in d["questions"]]
        q_named = [d for d in qd if any(nb["q_slug"] == q_slug for nb in d["named_by"])]
        q_wiki_eps = [d for d in qd if d["episodes_wiki"] is not None]
        q_calc = [d for d in q_wiki_eps]  # 위키 실측 회차가 있는 것만 '실측 밤샘률' 분모
        q_possible = [d for d in q_calc if d["overnight_default"]]
        q_ai_only = [d for d in qd if d["episodes_wiki"] is None and d["episodes_ai"] is not None]
        q_unver = [d for d in qd if d["episodes"] is None]
        ep_models_q = sorted({h["model_id"] for d in qd for h in d["episodes_evidence"] if h["q_slug"] == q_slug})
        q_stats.append({
            "slug": q_slug, "chip": q["chip"], "label": q["label"], "text": q["text"],
            "url": q["url"], "page": q["page"],
            "entities_total": len(src["entities"]),
            "dramas_total": len(qd),
            "named_this_week": len(q_named),
            "models_stating_episode_counts": len(ep_models_q),
            "episode_model_names": [m["name"] for m in models if m["model_id"] in ep_models_q],
            "episodes_ai_known": len([d for d in qd if d["episodes_ai"] is not None]),
            "episodes_wiki_known": len(q_wiki_eps),
            "episodes_ai_only": len(q_ai_only),
            "unverified": len(q_unver),
            "wiki_verified": len([d for d in qd if d["wiki_status"] == "verified"]),
            "wiki_partial": len([d for d in qd if d["wiki_status"] == "partial"]),
            "wiki_unmatched": len([d for d in qd if d["wiki_status"] == "unmatched"]),
            "manual_corrections": len([d for d in qd if d.get("manual_correction")]),
            "calculable_wiki": len(q_calc),
            "overnight_possible_wiki": len(q_possible),
            "overnight_impossible_wiki": len(q_calc) - len(q_possible),
            "overnight_rate_wiki_pct": round(len(q_possible) / len(q_calc) * 100, 1) if q_calc else None,
            "overnight_possible_slugs": [d["slug"] for d in q_possible],
        })

    # 전체 위키 통계
    wiki_verified = [d for d in dramas if d["wiki_status"] == "verified"]
    wiki_partial = [d for d in dramas if d["wiki_status"] == "partial"]
    wiki_unmatched = [d for d in dramas if d["wiki_status"] == "unmatched"]
    eps_verified = [d for d in dramas if d["episodes_wiki"] is not None]
    corrected = [d for d in dramas if d.get("manual_correction")]

    def original_wiki_runtime(d):
        correction = d.get("manual_correction")
        return correction["original_runtime_min"] if correction else d.get("runtime_min")

    rt_wiki = [d for d in dramas if original_wiki_runtime(d) is not None]
    rt_verified = [d for d in dramas if d.get("runtime_min") is not None]
    both = [d for d in dramas if d["episodes_wiki"] is not None and original_wiki_runtime(d) is not None]
    eps_only = [d for d in dramas if d["episodes_wiki"] is not None and original_wiki_runtime(d) is None]
    rt_only = [d for d in dramas if d["episodes_wiki"] is None and original_wiki_runtime(d) is not None]
    both_effective = [d for d in dramas if d["episodes_wiki"] is not None and d.get("runtime_min") is not None]
    eps_only_effective = [d for d in dramas if d["episodes_wiki"] is not None and d.get("runtime_min") is None]

    comparable = [d for d in dramas if d["ai_vs_wiki"] and d["ai_vs_wiki"]["status"] in ("match", "mismatch")]
    mismatches = [d for d in dramas if d["ai_vs_wiki"] and d["ai_vs_wiki"]["status"] == "mismatch"]
    matches = [d for d in comparable if d["ai_vs_wiki"]["status"] == "match"]
    season_notes = [d for d in dramas if d["ai_vs_wiki"] and d["ai_vs_wiki"]["status"] == "season_note"]

    mismatch_items = []
    for d in mismatches:
        ev = d["episodes_evidence"]
        mismatch_items.append({
            "slug": d["slug"], "name": d["name"],
            "ai_episodes": d["episodes_ai"], "wiki_episodes": d["episodes_wiki"],
            "wiki_title": d["wiki_title"], "wiki_url": d["wiki_url"],
            "wiki_episodes_raw": d["wiki_episodes_raw"],
            "wiki_note": d["wiki_note"],
            "questions": d["questions"],
            "ai_evidence": [{"q_slug": h["q_slug"], "model_name": h["model_name"],
                             "episodes": h["episodes"], "quote": h["quote"]} for h in ev][:6],
        })

    overnight_calc = [d for d in dramas if d["episodes"] is not None]
    overnight_poss = [d for d in overnight_calc if d["overnight_default"]]
    overnight_imposs = [d for d in overnight_calc if not d["overnight_default"]]

    wiki_calc = eps_verified
    wiki_poss = [d for d in wiki_calc if d["overnight_default"]]

    # OTT 집계(8개 질문 합산)
    ott_counts = {}
    for k in OTT_ORDER:
        ds = [d for d in dramas if any(o["key"] == k for o in d["ott"])]
        if not ds:
            continue
        ms = sorted({mm for d in ds for o in d["ott"] if o["key"] == k for mm in o["models"]})
        ott_counts[k] = {
            "key": k, "label": OTT_LABEL[k], "dramas": len(ds),
            "drama_slugs": [d["slug"] for d in ds],
            "models": ms,
            "model_names": [m["name"] for m in models if m["model_id"] in ms],
        }
    any_ott = [d for d in dramas if d["ott"]]

    # 모델별 회차 수 언급
    per_model_ep = {}
    for m in models:
        mids = m["model_id"]
        slugs = sorted({d["slug"] for d in dramas for h in d["episodes_evidence"] if h["model_id"] == mids})
        per_model_ep[mids] = {"model_name": m["name"], "dramas": len(slugs), "slugs": slugs}

    count_hist: dict[int, int] = {}
    for d in dramas:
        count_hist[d["models_count"]] = count_hist.get(d["models_count"], 0) + 1

    badge_hist = {"wiki": 0, "wiki_partial": 0, "ai_only": 0, "unverified": 0}
    for d in dramas:
        badge_hist[d["badge"]] += 1
    src_hist = {"wiki": 0, "manual_correction": 0, "ai": 0, None: 0}
    for d in dramas:
        src_hist[d["episodes_source"]] += 1

    primary_q = next(q for q in q_stats if q["slug"] == PRIMARY_Q)

    stats = {
        "week_start": week,
        "window_from": sources[PRIMARY_Q]["cells_4w"].get("from_week"),
        "window_to": sources[PRIMARY_Q]["cells_4w"].get("to_week"),
        "methodology_version": sources[PRIMARY_Q]["methodology_version"],
        "questions_count": len(questions),
        "question_slugs": [q["slug"] for q in questions],
        "models": [{"model_id": m["model_id"], "name": m["name"], "provider": m["provider"]} for m in models],
        "measured_at_utc_by_q": {
            q["slug"]: sorted(r["measured_at"] for r in sources[q["slug"]]["responses"])[0] for q in questions
        },
        "entities_total": sum(q["entities_total"] for q in q_stats),
        "unique_entities_before_exclusion": len(dramas) + len(excluded),
        "excluded_total": len(excluded),
        "excluded_by_reason": {r: len([e for e in excluded if e["reason"] == r]) for r in REASON_LABELS},
        "dramas_total": len(dramas),
        "questions": q_stats,
        "per_genre": q_stats,
        "primary_question": primary_q,
        "wiki": {
            "source": "ko.wikipedia.org",
            "audit_file": "data/wiki_audit.json",
            "fetched_at": (wiki_audit or {}).get("meta", {}).get("fetched_at"),
            "verified": len(wiki_verified),
            "partial": len(wiki_partial),
            "unmatched": len(wiki_unmatched),
            "episodes_verified": len(eps_verified),
            "runtime_verified": len(rt_wiki),
            "episodes_and_runtime": len(both),
            "episodes_only": len(eps_only),
            "runtime_only": len(rt_only),
            "manual_corrections": len(corrected),
            "episodes_and_runtime_effective": len(both_effective),
            "episodes_only_effective": len(eps_only_effective),
            "runtime_known_effective": len(rt_verified),
        },
        "manual_corrections": {
            "count": len(corrected),
            "checked_at": (corrections or {}).get("meta", {}).get("checked_at"),
            "file": "data/manual_corrections.json",
            "items": [{"slug": d["slug"], "name": d["name"],
                       "episodes": d["episodes"],
                       "runtime_total_min": d["runtime_total_min"],
                       "source_label": d["runtime_source_label"],
                       "source_url": d["runtime_source_url"]} for d in corrected],
        },
        "episodes_known_wiki": len(eps_verified),
        "episodes_known_ai_only": src_hist["ai"],
        "episodes_unknown": src_hist[None],
        "runtime_known": len(rt_verified),
        "badge_histogram": badge_hist,
        "episodes_source_histogram": {"wiki": src_hist["wiki"],
                                      "manual_correction": src_hist["manual_correction"],
                                      "ai": src_hist["ai"], "none": src_hist[None]},
        "overnight_calculable_default": len(overnight_calc),
        "overnight_possible_default": len(overnight_poss),
        "overnight_impossible_default": len(overnight_imposs),
        "overnight_possible_slugs": [d["slug"] for d in overnight_poss],
        "overnight_impossible_slugs": [d["slug"] for d in overnight_imposs],
        "wiki_overnight_calculable": len(wiki_calc),
        "wiki_overnight_possible": len(wiki_poss),
        "wiki_overnight_impossible": len(wiki_calc) - len(wiki_poss),
        "wiki_overnight_rate_pct": round(len(wiki_poss) / len(wiki_calc) * 100, 1) if wiki_calc else None,
        "wiki_overnight_possible_runtime_known": len([d for d in wiki_poss if d.get("runtime_min") is not None]),
        "wiki_overnight_possible_runtime_assumed": len([d for d in wiki_poss if d.get("runtime_min") is None]),
        "overnight_possible_ai_only": len([d for d in overnight_poss if d["episodes_wiki"] is None]),
        "ai_vs_wiki": {
            "comparable": len(comparable),
            "match": len(matches),
            "mismatch": len(mismatches),
            "season_note": len(season_notes),
            "matches": [{"slug": d["slug"], "name": d["name"], "episodes": d["episodes_wiki"]} for d in matches],
            "mismatches": mismatch_items,
            "season_notes": [{"slug": d["slug"], "name": d["name"], "ai_episodes": d["episodes_ai"],
                              "wiki_episodes": d["episodes_wiki"], "wiki_note": d["wiki_note"]} for d in season_notes],
        },
        "models_stating_episode_counts": len([m for m, v in per_model_ep.items() if v["dramas"] > 0]),
        "per_model_episodes": per_model_ep,
        "ott_counts": ott_counts,
        "dramas_with_any_ott": len(any_ott),
        "dramas_without_ott": len(dramas) - len(any_ott),
        "models_count_histogram": {str(k): v for k, v in sorted(count_hist.items())},
        "defaults": {"start_min": DEFAULT_START, "episode_min": DEFAULT_EP, "break_min": 0, "wake_abs_min": WAKE},
        "episodes_source_lines": sum(len(d["episodes_evidence"]) for d in dramas),
        "excluded_entities_file": "data/excluded_entities.json",
    }
    return stats


def main() -> int:
    sources = load_sources()
    dramas, excluded, questions = build_catalog(sources)
    audit = load_wiki_audit()
    corrections = load_manual_corrections()
    apply_wiki(dramas, audit, corrections)
    sort_dramas(dramas)
    stats = compute_stats(sources, dramas, excluded, questions, audit, corrections)

    OUT_DRAMAS.write_text(json.dumps({"questions": questions, "dramas": dramas}, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_STATS.write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_EXCLUDED.write_text(json.dumps({
        "note": "GenRank 한국어 인덱스 8개 질문 엔티티 중 드라마가 아닌 엔티티(OTT·채널·인물·시간대·시리즈 묶음·예능) 감사 목록",
        "total": len(excluded),
        "by_reason": stats["excluded_by_reason"],
        "items": excluded,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"questions={len(questions)} entities_total={stats['entities_total']} excluded={stats['excluded_total']} "
          f"dramas={stats['dramas_total']}")
    print(f"wiki: verified={stats['wiki']['verified']} partial={stats['wiki']['partial']} unmatched={stats['wiki']['unmatched']} "
          f"(episodes+runtime {stats['wiki']['episodes_and_runtime']} · episodes_only {stats['wiki']['episodes_only']})")
    print(f"episodes: wiki={stats['episodes_known_wiki']} ai_only={stats['episodes_known_ai_only']} none={stats['episodes_unknown']}")
    print(f"overnight default: {stats['overnight_possible_default']}/{stats['overnight_calculable_default']} "
          f"· wiki-only {stats['wiki_overnight_possible']}/{stats['wiki_overnight_calculable']} ({stats['wiki_overnight_rate_pct']}%)")
    print(f"AI vs wiki: comparable={stats['ai_vs_wiki']['comparable']} match={stats['ai_vs_wiki']['match']} "
          f"mismatch={stats['ai_vs_wiki']['mismatch']} season_note={stats['ai_vs_wiki']['season_note']}")
    for q in stats["questions"]:
        print(f"  [{q['chip']}] {q['slug']}: dramas={q['dramas_total']} wiki_eps={q['episodes_wiki_known']} "
              f"overnight={q['overnight_possible_wiki']}/{q['calculable_wiki']} ({q['overnight_rate_wiki_pct']}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
