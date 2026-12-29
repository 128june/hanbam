#!/usr/bin/env python3
"""한국어 위키백과 API 로 드라마 회차 수·방영 분량 실측 (HANBAM v2).

  python3 pipeline/fetch_wikipedia.py            # 위키백과 조회(캐시 .cache/wiki/) → data/wiki_audit.json
  python3 pipeline/fetch_wikipedia.py --check    # 네트워크 없이 기존 audit 검증
  python3 pipeline/fetch_wikipedia.py --reparse-runtime  # 네트워크 없이 audit 원문(runtime_raw) 재파싱
  python3 pipeline/fetch_wikipedia.py --dry-run  # 요청 계획만 출력 (네트워크 없음)

원칙
  - https://ko.wikipedia.org/w/api.php 만 사용. 키 없음.
  - User-Agent: hanbam-drama-check/2.0 (https://github.com/128june/hanbam)
  - 요청은 순차 + 0.15초 간격, 제목은 50개씩 묶어 batch. 응답은 .cache/wiki/ 에 캐시.
  - TV 드라마 문서로 확인된 것만 채택. 영화·소설·웹툰·인물·동음이의 문서는 거절(사유 기록).
  - 원문에 없는 값은 만들지 않는다. 못 읽으면 null + raw 그대로.
"""
from __future__ import annotations

import argparse
import hashlib
import html as _html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DRAMAS = ROOT / "data" / "dramas.json"
AUDIT = ROOT / "data" / "wiki_audit.json"
CACHE = ROOT / ".cache" / "wiki"

API = "https://ko.wikipedia.org/w/api.php"
USER_AGENT = "hanbam-drama-check/2.0 (https://github.com/128june/hanbam)"
DELAY_SEC = 0.15
BATCH = 50
TIMEOUT = 30

INFOBOX_NAMES = ("텔레비전 방송 프로그램 정보", "텔레비전 프로그램 정보", "방송 프로그램 정보", "텔레비전 드라마 정보")
NON_TV_TEMPLATES = {
    "영화 정보": "영화 문서", "소설 정보": "소설 문서", "만화애니 정보": "만화·애니 문서",
    "만화 정보": "만화 문서", "웹툰 정보": "웹툰 문서", "인물 정보": "인물 문서", "영화인 정보": "인물 문서",
    "음악가 정보": "인물 문서", "작가 정보": "인물 문서", "음반 정보": "음반 문서",
    "비디오 게임 정보": "게임 문서", "책 정보": "도서 문서", "신문 정보": "신문 문서",
    "방송사 정보": "방송사 문서", "텔레비전 채널 정보": "방송 채널 문서",
}


def cache_path(key: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    return CACHE / (hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


class WikiClient:
    def __init__(self, use_cache: bool = True):
        self.use_cache = use_cache
        self.requests = 0
        self.cache_hits = 0
        self._last = 0.0

    def _get(self, params: dict, cache_key: str) -> dict:
        cp = cache_path(cache_key)
        if self.use_cache and cp.is_file():
            self.cache_hits += 1
            return json.loads(cp.read_text(encoding="utf-8"))
        wait = DELAY_SEC - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        data = urllib.parse.urlencode(params).encode("utf-8")
        req = urllib.request.Request(API, data=data, headers={
            "User-Agent": USER_AGENT, "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        })
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode("utf-8")
        self._last = time.time()
        self.requests += 1
        out = json.loads(raw)
        cp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        return out

    def query_titles(self, titles: list[str]) -> dict:
        """제목 묶음 조회 → {요청 제목: page dict} (리다이렉트 해석 포함)."""
        if not titles:
            return {}
        params = {
            "action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
            "titles": "|".join(titles), "redirects": "1", "format": "json", "formatversion": "2",
        }
        key = "exact|" + "|".join(titles)
        res = self._get(params, key)
        q = res.get("query") or {}
        pages = q.get("pages") or []
        # 정규화/리다이렉트 별칭 맵
        alias = {}
        for n in q.get("normalized") or []:
            alias[n.get("from")] = n.get("to")
        for r in q.get("redirects") or []:
            alias[r.get("from")] = r.get("to")
        by_title = {p.get("title"): p for p in pages}
        out = {}
        for t in titles:
            cur = t
            seen = set()
            while cur in alias and cur not in seen and alias[cur] in by_title:
                seen.add(cur)
                cur = alias[cur]
            if cur in by_title:
                out[t] = by_title[cur]
            elif t in by_title:
                out[t] = by_title[t]
        return out

    def search(self, query: str, limit: int = 5) -> list[dict]:
        params = {
            "action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": str(limit),
            "gsrnamespace": "0", "prop": "revisions", "rvprop": "content", "rvslots": "main",
            "format": "json", "formatversion": "2",
        }
        res = self._get(params, f"search|{limit}|{query}")
        pages = (res.get("query") or {}).get("pages") or []
        pages.sort(key=lambda p: p.get("index", 999))
        return pages


# ---------------------------------------------------------------------------
# 위키텍스트 정리·틀 파서
# ---------------------------------------------------------------------------
def strip_comments_refs(s: str) -> str:
    s = re.sub(r"<ref[^>]*/\s*>", "", s)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    return s


def _replace_templates(s: str) -> str:
    """{{lang|en|X}} → X 처럼 가장 안쪽 틀을 마지막 인자(또는 이름)로 치환."""
    for _ in range(8):
        m = re.search(r"\{\{[^{}]*\}\}", s)
        if not m:
            break
        inner = m.group(0)[2:-2]
        parts = inner.split("|")
        val = parts[-1].strip() if len(parts) > 1 else ""
        s = s[:m.start()] + val + s[m.end():]
    return s


def clean_value(raw: str) -> str:
    if raw is None:
        return ""
    s = strip_comments_refs(raw)
    s = re.sub(r"<br\s*/?>", " / ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = _replace_templates(s)
    # [[표시|대상]] → 대상, [[대상]] → 대상
    s = re.sub(r"\[\[[^\[\]|]*\|([^\[\]]*)\]\]", r"\1", s)
    s = re.sub(r"\[\[([^\[\]]*)\]\]", r"\1", s)
    s = re.sub(r"\[https?://\S+\s+([^\]]+)\]", r"\1", s)
    s = s.replace("'''", "").replace("''", "")
    s = _html.unescape(s)
    s = s.replace("\u00a0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s*/\s*(?=/)", "", s)
    s = re.sub(r"(\s*/\s*)+", " / ", s)
    return s.strip(" /").strip()


def find_template(wikitext: str, names: tuple[str, ...]):
    """이름이 names 중 하나인 첫 번째 틀 전체(raw)와 시작 위치."""
    for nm in names:
        idx = wikitext.find("{{" + nm)
        if idx < 0:
            # '{{ 텔레비전 ...' 처럼 공백이 있을 수도
            m = re.search(r"\{\{\s*" + re.escape(nm), wikitext)
            if m:
                idx = m.start()
        if idx >= 0:
            depth = 0
            i = idx
            while i < len(wikitext) - 1:
                two = wikitext[i:i + 2]
                if two == "{{":
                    depth += 1
                    i += 2
                    continue
                if two == "}}":
                    depth -= 1
                    i += 2
                    if depth == 0:
                        return wikitext[idx:i], idx
                    continue
                i += 1
    return None, -1


def split_top_level(s: str, sep: str = "|") -> list[str]:
    out, buf, depth_c, depth_s, depth_l = [], [], 0, 0, 0
    i = 0
    while i < len(s):
        two = s[i:i + 2]
        if two == "{{":
            depth_c += 1; buf.append(two); i += 2; continue
        if two == "}}" and depth_c:
            depth_c -= 1; buf.append(two); i += 2; continue
        if two == "[[":
            depth_l += 1; buf.append(two); i += 2; continue
        if two == "]]" and depth_l:
            depth_l -= 1; buf.append(two); i += 2; continue
        ch = s[i]
        if ch == "<":
            # <ref>...</ref> 안의 | 는 구분자로 보지 않는다
            if s.startswith("<ref", i):
                j = s.find("</ref>", i)
                if j > 0:
                    buf.append(s[i:j + 6]); i = j + 6; continue
        if ch == sep and depth_c == 0 and depth_l == 0:
            out.append("".join(buf)); buf = []; i += 1; continue
        buf.append(ch); i += 1
    out.append("".join(buf))
    return out


def parse_template_params(raw_tpl: str) -> dict:
    body = raw_tpl[2:-2]
    parts = split_top_level(strip_comments_refs(body), "|")
    params: dict[str, str] = {}
    for p in parts[1:]:
        segs = split_top_level(p, "=")
        if not segs or segs[0].strip() == "":
            continue
        key = segs[0].strip()
        val = "=".join(segs[1:]) if len(segs) > 1 else ""
        if key not in params:
            params[key] = val.strip()
    return params


def first_param(params: dict, *keys) -> str | None:
    for k in keys:
        v = params.get(k)
        if v is not None and clean_value(v):
            return v
    return None


# ---------------------------------------------------------------------------
# 문서 분류
# ---------------------------------------------------------------------------
def classify_article(title: str, wikitext: str) -> dict:
    """문서가 TV 드라마인지 판별. 결과 dict 반환."""
    head = wikitext[:400].lstrip().lower()
    if head.startswith("#redirect") or head.startswith("#넘겨주기"):
        return {"is_tv_drama": False, "kind": "redirect", "reason": "리다이렉트 문서"}
    if "__DISAMBIG__" in wikitext or "{{동음이의" in wikitext or "동음이의어 문서" in wikitext:
        return {"is_tv_drama": False, "kind": "disambig", "reason": "동음이의 문서"}
    if "분류:동음이의어 문서" in wikitext:
        return {"is_tv_drama": False, "kind": "disambig", "reason": "동음이의 문서"}

    tpl_raw, start = find_template(wikitext, INFOBOX_NAMES)
    if tpl_raw:
        params = parse_template_params(tpl_raw)
        genre_raw = clean_value(first_param(params, "장르") or "")
        text_wo_tpl = wikitext.replace(tpl_raw, " ")
        genre_ok = "드라마" in genre_raw
        text_mentions_drama = bool(re.search(r"텔레비전 드라마|TV 드라마|텔레비전 시리즈|드라마", text_wo_tpl))
        # ‘서바이벌·스포츠·음악’은 드라마 장르에도 쓰이므로 예능 판정에서 제외
        variety_hit = re.search(r"예능|버라이어티|리얼리티|토크|교양|시사", genre_raw)
        if not genre_raw and not text_mentions_drama:
            return {"is_tv_drama": False, "kind": "tv_program", "reason": "방송 프로그램이지만 드라마 표시 없음",
                    "template": tpl_raw[:40], "params": params}
        if variety_hit and not genre_ok:
            return {"is_tv_drama": False, "kind": "variety", "reason": f"예능·교양 등 비드라마(장르: {genre_raw[:40]})",
                    "template": tpl_raw[:40], "params": params}
        if not genre_ok and not text_mentions_drama:
            return {"is_tv_drama": False, "kind": "tv_program",
                    "reason": f"장르에 드라마 없음(장르: {genre_raw[:40] or '없음'})",
                    "template": tpl_raw[:40], "params": params}
        return {"is_tv_drama": True, "kind": "tv_drama", "template": tpl_raw[:40],
                "params": params, "genre_raw": genre_raw}

    for nm, label in NON_TV_TEMPLATES.items():
        if "{{" + nm in wikitext or re.search(r"\{\{\s*" + re.escape(nm), wikitext):
            return {"is_tv_drama": False, "kind": "non_tv", "reason": f"TV 드라마 아님 — {label}"}
    # 방송 프로그램 정보 틀이 없어도 첫 문장이 TV 드라마/시리즈라고 명시하면 채택(부분)
    lead = re.split(r"\n\s*==", wikitext)[0]
    lead_clean = clean_value(lead)
    first_sent = re.split(r"(?<=다\.)\s|(?<=\.)\s", lead_clean, maxsplit=1)[0]
    if (re.search(r"텔레비전 드라마|TV 드라마|한국 TV 시리즈|텔레비전 시리즈|OTT 오리지널 드라마|드라마이다|드라마\s*이다", first_sent)
            and not re.search(r"영화이다|영화\s*이다|소설이다|웹툰이다|만화이다|가수이다|배우이다", first_sent)):
        return {"is_tv_drama": True, "kind": "tv_drama_text", "template": None,
                "params": {}, "genre_raw": None}
    if re.search(r"드라마는|드라마이다|텔레비전 드라마", wikitext[:1500]):
        return {"is_tv_drama": False, "kind": "other", "reason": "방송 프로그램 정보 틀 없는 문서(목록·서술 문서로 추정)"}
    return {"is_tv_drama": False, "kind": "other", "reason": "방송 프로그램 정보 틀 없음"}


# ---------------------------------------------------------------------------
# 회차 수·런타임 파서
# ---------------------------------------------------------------------------
EP_UNIT = r"(?:부작|회|화|편|에피소드|부)"


def parse_episodes(raw_clean: str) -> dict:
    """정리된 방송 횟수 문자열 → {episodes, total, season1, seasons, note, ambiguous}"""
    out = {"episodes": None, "total": None, "season1": None, "seasons": None, "season_counts": None,
           "note": None, "ambiguous": False}
    if not raw_clean:
        return out
    # ‘스페셜 1부작’ 같은 별도 편수 표기는 본편 회차 계산에서 뺀다
    if re.search(r"스페셜|특별편|번외편|특집", raw_clean):
        raw_clean = re.sub(r"[\(（][^\)）]*(?:전|총)\s*\d+\s*" + EP_UNIT + r"[^\)）]*[\)）]", "", raw_clean)
    s = re.sub(r"(?:스페셜|특별편|번외편|특집)\s*\d+\s*" + EP_UNIT, "", raw_clean)

    # 시즌/파트별 값: "시즌 1: 6부작 / 시즌 2: 6부작" 또는 "파트1: 8부작 / 파트2: 8부작"
    season_pairs = re.findall(r"(?:시즌|파트)\s*(\d+)\s*[:：]?\s*(?:총\s*)?(\d+)\s*" + EP_UNIT, s)
    seasons_map = {}
    for sn, cnt in season_pairs:
        sn_i = int(sn)
        if sn_i not in seasons_map:
            seasons_map[sn_i] = int(cnt)
    if seasons_map:
        out["seasons"] = len(seasons_map)
        out["season1"] = seasons_map.get(1, seasons_map[min(seasons_map)])
        out["total"] = sum(seasons_map.values())
        out["season_counts"] = {str(k): v for k, v in sorted(seasons_map.items())}

    # 방송 횟수 칸이 숫자만 있는 경우 (예: 오징어 게임 ‘22’)
    if re.fullmatch(r"\d{1,3}", s.strip()):
        v = int(s.strip())
        out["episodes"] = v
        out["total"] = v
        return out

    # 명시적 총계
    m_total = re.search(r"총\s*(?:합계\s*)?(\d+)\s*" + EP_UNIT, s)
    if m_total:
        out["total"] = int(m_total.group(1))
        out["episodes"] = out["total"]
        return out

    # 범위: "1~16회", "1-16부작"
    m_range = re.search(r"(\d+)\s*[~\-–—]\s*(\d+)\s*" + EP_UNIT, s)
    if m_range:
        lo, hi = int(m_range.group(1)), int(m_range.group(2))
        if lo == 1 and hi >= 1:
            out["episodes"] = hi
            out["total"] = hi
            if season_pairs:
                out["episodes"] = out["total"]
            return out

    nums = [int(x) for x in re.findall(r"(\d+)\s*" + EP_UNIT, s)]
    if not nums:
        return out
    uniq = sorted(set(nums))
    if len(uniq) == 1:
        out["episodes"] = uniq[0]
        if out["total"] is None:
            out["total"] = uniq[0]
        return out
    # 여러 숫자
    if seasons_map:
        out["episodes"] = out["total"]
        out["ambiguous"] = True
        return out
    # "16부작(1화~16화)" 처럼 범위 없이 중복 표기 → 최댓값
    out["episodes"] = max(uniq)
    out["total"] = max(uniq)
    out["ambiguous"] = True
    return out


def parse_runtime(raw_clean: str) -> dict:
    """정리된 방송 분량 문자열 → {runtime_min, lo, hi, note}

    표기 규칙(형식과 무관하게 일관 적용):
      - ‘70분 (1회당 35분)’처럼 회당 값이 명시되면 그 값을 쓴다.
      - ‘44~72분’·‘80분 ~ 113분’·‘1시간 10분~1시간 50분’ 같은 범위는 중간값.
      - ‘2시간 40분 (2회 분량)’은 회당으로 환산.
    """
    out = {"runtime_min": None, "lo": None, "hi": None, "note": None}
    if not raw_clean:
        return out
    s = raw_clean

    def per_episode(val: int) -> int:
        """‘(2회 분량)’처럼 여러 회차 합산 분량이면 회당으로 환산."""
        mdiv = re.search(r"\(?\s*(\d+)\s*회\s*(?:분량|분)\s*\)?", s)
        if mdiv:
            n = int(mdiv.group(1))
            if n > 1 and val % n == 0:
                out["note"] = (f"분량 원문 ‘{raw_clean[:60]}’ — {n}회 분량이라 회당 {val // n}분으로 환산")
                return val // n
            if n > 1:
                out["note"] = (f"분량 원문 ‘{raw_clean[:60]}’ — {n}회 분량이라 회당 {round(val / n)}분으로 환산")
                return int(round(val / n))
        return val

    # 회당 값이 명시된 경우: ‘70분 (1회당 35분)’, ‘1시간 10분(1회당 35분)’
    m = re.search(r"1\s*회당\s*(?:(\d+)\s*시간\s*)?(\d+)\s*분", s)
    if m:
        v = (int(m.group(1)) * 60 if m.group(1) else 0) + int(m.group(2))
        out.update(runtime_min=v, lo=v, hi=v,
                   note=f"분량 원문 ‘{raw_clean[:60]}’ — 회당 {v}분 표기를 사용")
        return out
    m = re.search(r"1\s*회당\s*(\d+)\s*시간(?!\s*\d)", s)
    if m:
        v = int(m.group(1)) * 60
        out.update(runtime_min=v, lo=v, hi=v,
                   note=f"분량 원문 ‘{raw_clean[:60]}’ — 회당 {v}분 표기를 사용")
        return out

    # 범위: 문자열 앞부분의 첫 표기가 범위일 때만 중간값으로 읽는다.
    # (뒤쪽 설명 문장 속 범위를 본 분량으로 오인하지 않기 위함)
    head = re.sub(r"^\s*(?:약|회당)\s*", "", s)
    range_patterns = [
        # 1시간 10분~1시간 50분 / 1시간~2시간
        (r"^(\d+)\s*시간(?:\s*(\d+)\s*분)?\s*[~\-–—]\s*(\d+)\s*시간(?:\s*(\d+)\s*분)?",
         lambda m: (int(m.group(1)) * 60 + int(m.group(2) or 0),
                    int(m.group(3)) * 60 + int(m.group(4) or 0))),
        # 44~72분 / 80분 ~ 113분 / 60분~90분
        (r"^(\d+)\s*(?:분)?\s*[~\-–—]\s*(\d+)\s*분",
         lambda m: (int(m.group(1)), int(m.group(2)))),
    ]
    for pat, conv in range_patterns:
        m = re.search(pat, head)
        if m:
            lo, hi = conv(m)
            if lo > hi:
                lo, hi = hi, lo
            mid = int(round((lo + hi) / 2))
            out.update(runtime_min=mid, lo=lo, hi=hi,
                       note=f"분량 원문 ‘{raw_clean[:60]}’ — {lo}~{hi}분 범위라 중간값 {mid}분으로 계산")
            return out

    # 1시간 10분
    m = re.search(r"(\d+)\s*시간\s*(\d+)\s*분", s)
    if m:
        v = per_episode(int(m.group(1)) * 60 + int(m.group(2)))
        out.update(runtime_min=v, lo=v, hi=v)
        return out
    # 1시간
    m = re.search(r"(\d+)\s*시간", s)
    if m:
        v = int(m.group(1)) * 60
        out.update(runtime_min=v, lo=v, hi=v)
        return out
    # N분
    m = re.search(r"(\d+)\s*분", s)
    if m:
        v = per_episode(int(m.group(1)))
        out.update(runtime_min=v, lo=v, hi=v)
        return out
    return out


def looks_like_runtime(s: str) -> bool:
    """방송 시간 칸이 시간대(예: ‘일요일 오후 10:00 ~ 11:35’)가 아니라 분량(예: ‘32~76분’)인지."""
    if not s:
        return False
    if re.search(r"요일|오전|오후|매주|밤 |시\s*\d|\d\s*시|:", s):
        return False
    return bool(re.match(r"^\s*(약\s*)?\d+\s*(?:[~\-–—]\s*\d+\s*)?(?:분|시간)", s))


def norm_title(t: str) -> str:
    return re.sub(r"[\s_]+", "", t or "")


def title_matches(candidate: str, title: str) -> bool:
    a, b = norm_title(candidate), norm_title(title)
    if not a or not b:
        return False
    return b == a or b.startswith(a + "(")


def build_item_from_page(drama: dict, page: dict, candidate: str, method: str) -> dict | None:
    """페이지를 평가해 채택 가능하면 audit item 본문 반환, 아니면 None (거절 사유는 호출부에서)."""
    title = page.get("title") or ""
    revs = page.get("revisions") or []
    if not revs:
        return None
    wikitext = revs[0].get("slots", {}).get("main", {}).get("content", "") or ""
    cls = classify_article(title, wikitext)
    if not cls.get("is_tv_drama"):
        return None
    params = cls.get("params") or {}
    extra_notes: list[str] = []

    ep_raw_wiki = first_param(params, "방송 횟수", "회차", "에피소드", "방송횟수", "화수")
    ep_clean = clean_value(ep_raw_wiki) if ep_raw_wiki else ""
    ep = parse_episodes(ep_clean)

    # 시즌별로 나뉜 번호 필드: 방송 횟수1 = 6, 방송 횟수2 = 6 (D.P. 등)
    numbered_ep = []
    for k, v in params.items():
        if re.fullmatch(r"방송\s*횟수\s*\d+", k.strip()):
            cv = clean_value(v)
            nums = re.findall(r"\d+", cv)
            if nums:
                numbered_ep.append((int(re.sub(r"\D", "", k)), int(nums[0])))
    if ep.get("episodes") is None and numbered_ep:
        numbered_ep.sort()
        smap = {str(i + 1): cnt for i, (_, cnt) in enumerate(numbered_ep)}
        ep["seasons"] = len(smap)
        ep["season_counts"] = smap
        ep["season1"] = smap["1"]
        ep["total"] = sum(smap.values())
        ep["episodes"] = ep["total"]
        ep_clean = " / ".join(f"시즌{sn}: {cnt}부작" for sn, cnt in smap.items())
        extra_notes.append("방송 횟수 번호 필드(방송 횟수1·2…)에서 시즌별 회차 합산")

    slot_raw = clean_value(first_param(params, "방송 시간") or "")
    rt_raw_wiki = first_param(params, "방송 분량", "분량", "재생 시간", "러닝타임", "방송 길이", "상영 시간")
    rt_clean = clean_value(rt_raw_wiki) if rt_raw_wiki else ""
    rt_source_field = "방송 분량" if rt_clean else None
    if not rt_clean and looks_like_runtime(slot_raw):
        # 한국어 위키백과는 넷플릭스 드라마 등에서 ‘방송 시간’ 칸에 분량(예: 32~76분)을 적기도 한다
        rt_clean = slot_raw
        rt_source_field = "방송 시간"
    rt = parse_runtime(rt_clean)

    # 칸이 바뀌어 적힌 경우 보정: 방송 횟수가 비고 방송 분량에 ‘7부작’(마스크걸)
    if ep.get("episodes") is None and rt_clean and re.search(r"\d+\s*" + EP_UNIT, rt_clean):
        ep2 = parse_episodes(rt_clean)
        if ep2.get("episodes") is not None:
            extra_notes.append(f"방송 횟수 칸이 비어 있어 방송 분량 칸의 ‘{rt_clean[:40]}’ 표기를 회차 수로 읽음")
            ep = ep2
            ep_clean = rt_clean
            rt = {"runtime_min": None, "lo": None, "hi": None, "note": None}
            rt_clean = ""
            rt_source_field = None

    # 방송 프로그램 정보 틀이 없는 문서 또는 횟수 칸이 빈 문서: 본문 서술에서 회차 수만 보수적으로 읽기
    if cls.get("kind") == "tv_drama_text" and ep.get("episodes") is None:
        te, ts = parse_episodes_from_text(wikitext)
        if te is not None:
            ep["episodes"] = te
            ep["total"] = te
            ep_clean = ts or f"{te}부작"
            extra_notes.append(f"방송 프로그램 정보 틀 없음 — 본문 서술 ‘{ts}’에서 회차 수 확인")
    elif ep.get("episodes") is None and not ep_clean:
        te, ts = parse_episodes_from_text(wikitext)
        if te is not None:
            ep["episodes"] = te
            ep["total"] = te
            ep_clean = ts or f"{te}부작"
            extra_notes.append(f"방송 횟수 칸이 비어 본문 서술 ‘{ts}’에서 회차 수 확인")

    period_raw = clean_value(first_param(params, "방송 기간") or "")
    channel_raw = clean_value(first_param(params, "방송 채널") or "")
    season_raw = clean_value(first_param(params, "방송 시즌") or "")

    seasons = ep.get("seasons")
    if seasons is None and season_raw:
        nums = re.findall(r"\d+", season_raw)
        if nums:
            seasons = len(set(nums)) if len(nums) > 1 else (int(nums[0]) if int(nums[0]) <= 10 else None)

    notes = list(extra_notes)
    if seasons and seasons > 1:
        if ep.get("season1") and ep.get("total"):
            notes.append(f"다시즌 — 시즌1 {ep['season1']}부작, 전체 {ep['total']}부작 기준(위키 원문: ‘{ep_clean[:80]}’)")
        elif ep.get("total"):
            notes.append(f"다시즌 {seasons}개 — 전체 {ep['total']}부작 기준(위키 원문: ‘{ep_clean[:80]}’)")
    if ep.get("ambiguous") and not (seasons and seasons > 1):
        notes.append(f"방송 횟수 원문이 여러 숫자 — 최댓값 사용(‘{ep_clean[:80]}’)")
    if rt.get("note"):
        notes.append(rt["note"])
    if ep.get("episodes") is None and ep_clean:
        notes.append(f"방송 횟수 필드는 있으나 숫자를 읽지 못함(‘{ep_clean[:80]}’)")
    if rt.get("runtime_min") is None and rt_clean:
        notes.append(f"방송 분량 필드는 있으나 분 단위를 읽지 못함(‘{rt_clean[:80]}’)")

    status = "verified" if (ep.get("episodes") is not None and rt.get("runtime_min") is not None) else "partial"

    tpl_raw, _ = find_template(wikitext, INFOBOX_NAMES)
    snippet = (tpl_raw or wikitext)[:1600]

    return {
        "matched_title": title,
        "pageid": page.get("pageid"),
        "method": method,
        "matched_candidate": candidate,
        "is_tv_drama": True,
        "article_kind": cls.get("kind"),
        "template": cls.get("template"),
        "status": status,
        "url": "https://ko.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
        "episodes": ep.get("episodes"),
        "episodes_total": ep.get("total"),
        "episodes_season1": ep.get("season1"),
        "seasons": seasons,
        "episode_ambiguous": ep.get("ambiguous", False),
        "episodes_raw": ep_clean or None,
        "season_counts": ep.get("season_counts"),
        "runtime_source_field": rt_source_field,
        "runtime_min": rt.get("runtime_min"),
        "runtime_lo": rt.get("lo"),
        "runtime_hi": rt.get("hi"),
        "runtime_raw": rt_clean or None,
        "broadcast_slot_raw": slot_raw or None,
        "broadcast_period_raw": period_raw or None,
        "broadcast_channel_raw": channel_raw or None,
        "season_raw": season_raw or None,
        "genre_raw": cls.get("genre_raw") or None,
        "wiki_note": " · ".join(notes) if notes else None,
        "infobox_snippet": snippet,
    }


def rejection_reason(wikitext: str, title: str) -> str:
    cls = classify_article(title, wikitext or "")
    return cls.get("reason") or "TV 드라마로 확인되지 않음"


def page_wikitext(page: dict) -> str:
    revs = page.get("revisions") or []
    if not revs:
        return ""
    return revs[0].get("slots", {}).get("main", {}).get("content", "") or ""


def parse_episodes_from_text(wikitext: str) -> tuple[int | None, str | None]:
    """방송 프로그램 정보 틀이 없는 문서에서 본문 서술의 회차 수만 보수적으로 읽는다."""
    txt = clean_value(strip_comments_refs(wikitext))
    for pat in [r"총\s*(?:에피소드\s*)?(\d+)\s*부작", r"전\s*(\d+)\s*부작",
                r"(\d+)\s*부작\s*(?:시리즈|드라마|작품)", r"\|\s*(\d+)\s*부작"]:
        m = re.search(pat, txt)
        if m:
            return int(m.group(1)), m.group(0).strip()
    return None, None


def fetch_all(client: WikiClient, dramas: list[dict]) -> dict:
    # 1) 후보 제목 일괄 조회 (50개씩)
    all_titles = []
    for d in dramas:
        for t in d.get("wiki_candidates", []):
            if t not in all_titles:
                all_titles.append(t)
    title_pages: dict[str, dict] = {}
    for i in range(0, len(all_titles), BATCH):
        chunk = all_titles[i:i + BATCH]
        title_pages.update(client.query_titles(chunk))

    items = {}
    for d in dramas:
        slug = d["slug"]
        rejected = []
        found = None
        for cand in d.get("wiki_candidates", []):
            page = title_pages.get(cand)
            if not page:
                continue
            if page.get("missing"):
                continue
            wt = page_wikitext(page)
            item = build_item_from_page(d, page, cand, "exact" if page.get("title") == cand else "redirect")
            if item:
                ym = re.search(r"\((\d{4})\)", d["name"])
                if ym and ym.group(1) not in (wt[:4000] + (page.get("title") or "")):
                    rejected.append({"title": page.get("title") or cand,
                                     "reason": f"동명 작품 — 문서에 {ym.group(1)}년 정보가 없어 다른 연도 작품으로 판단"})
                    continue
                found = item
                break
            rejected.append({"title": page.get("title") or cand, "reason": rejection_reason(wt, page.get("title") or cand)})
            # 거절해도 같은 제목의 다른 후보 시도 계속

        if not found:
            # 2) 검색 폴백 — 제목이 후보와 일치/‘제목 (…)’ 형태이고 TV 드라마인 것만 채택
            disp = d["name"]
            queries = [f"{disp} 드라마", disp]
            tried_q = set()
            for query in queries:
                if query in tried_q:
                    continue
                tried_q.add(query)
                for p in client.search(query, limit=5):
                    title = p.get("title") or ""
                    # 검색 결과 제목 매칭은 대표 표시 이름 또는 후보 중 하나와 일치할 때만
                    match_cand = None
                    for cand in [disp] + d.get("wiki_candidates", []):
                        if title_matches(cand, title):
                            match_cand = cand
                            break
                    if not match_cand:
                        continue
                    wt = page_wikitext(p)
                    item = build_item_from_page(d, p, match_cand, "search")
                    if item:
                        # 이름에 연도가 붙은 작품(예: ‘환상의 커플 (2026)’)은 그 연도가 문서에 있는지 확인
                        ym = re.search(r"\((\d{4})\)", d["name"])
                        if ym and ym.group(1) not in (wt[:4000] + title):
                            rejected.append({"title": title,
                                             "reason": f"동명 작품 — 문서에 {ym.group(1)}년 정보가 없어 다른 연도 작품으로 판단"})
                            continue
                        found = item
                        break
                    if not any(r["title"] == title for r in rejected):
                        rejected.append({"title": title, "reason": rejection_reason(wt, title)})
                if found:
                    break

        if found:
            found["candidates_tried"] = d.get("wiki_candidates", [])
            found["rejected"] = rejected
            items[slug] = {"slug": slug, "name": d["name"], **found}
        else:
            reason = "한국어 위키백과에서 TV 드라마 문서를 찾지 못함"
            if rejected:
                reason += " — 후보 문서 거절: " + "; ".join(f"{r['title']} ({r['reason']})" for r in rejected[:3])
            items[slug] = {
                "slug": slug, "name": d["name"], "status": "unmatched", "is_tv_drama": False,
                "matched_title": None, "pageid": None, "method": None, "url": None,
                "episodes": None, "episodes_total": None, "episodes_season1": None, "seasons": None,
                "episodes_raw": None, "runtime_min": None, "runtime_lo": None, "runtime_hi": None,
                "runtime_raw": None, "wiki_note": None, "infobox_snippet": None,
                "candidates_tried": d.get("wiki_candidates", []), "rejected": rejected,
                "unmatched_reason": reason,
            }
    return items


def validate_audit(data: dict) -> list[str]:
    errors = []
    if not isinstance(data, dict) or "items" not in data:
        return ["items 없음"]
    if not isinstance(data["items"], dict) or len(data["items"]) < 100:
        errors.append(f"items 수가 비정상: {len(data.get('items', {}))}")
    for slug, it in data["items"].items():
        if it.get("status") not in ("verified", "partial", "unmatched"):
            errors.append(f"{slug}: status {it.get('status')!r}")
        if it.get("status") != "unmatched":
            if not it.get("matched_title"):
                errors.append(f"{slug}: matched_title 없음")
            if it.get("episodes") is not None and not isinstance(it["episodes"], int):
                errors.append(f"{slug}: episodes 타입")
            if it.get("runtime_min") is not None and not isinstance(it["runtime_min"], int):
                errors.append(f"{slug}: runtime_min 타입")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="한국어 위키백과 드라마 실측 (HANBAM v2)")
    ap.add_argument("--check", action="store_true", help="기존 data/wiki_audit.json 검증 (네트워크 없음)")
    ap.add_argument("--reparse-runtime", action="store_true",
                    help="네트워크 없이 기존 audit의 runtime_raw 원문을 현재 파서로 다시 읽어 runtime 값 갱신")
    ap.add_argument("--dry-run", action="store_true", help="요청 계획만 출력")
    ap.add_argument("--no-cache", action="store_true", help="캐시 무시하고 다시 조회")
    args = ap.parse_args(argv)

    if args.check:
        if not AUDIT.is_file():
            print("FAIL — wiki_audit.json 없음")
            return 1
        data = json.loads(AUDIT.read_text(encoding="utf-8"))
        errs = validate_audit(data)
        if errs:
            print("FAIL —", errs[:5])
            return 1
        st = {}
        for it in data["items"].values():
            st[it["status"]] = st.get(it["status"], 0) + 1
        print(f"OK — items={len(data['items'])} status={st}")
        return 0

    if args.reparse_runtime:
        if not AUDIT.is_file():
            print("FAIL — wiki_audit.json 없음")
            return 1
        data = json.loads(AUDIT.read_text(encoding="utf-8"))
        changed = []
        for slug, it in data["items"].items():
            raw = it.get("runtime_raw")
            if not raw:
                continue
            rt = parse_runtime(raw)
            if rt["runtime_min"] is None:
                continue
            if (it.get("runtime_min"), it.get("runtime_lo"), it.get("runtime_hi")) != \
                    (rt["runtime_min"], rt["lo"], rt["hi"]):
                changed.append((it.get("name") or slug, raw, it.get("runtime_min"), rt["runtime_min"]))
            it["runtime_min"], it["runtime_lo"], it["runtime_hi"] = rt["runtime_min"], rt["lo"], rt["hi"]
            # wiki_note 안의 옛 분량 설명만 새 파서 설명으로 교체(다른 메모는 보존)
            notes = [x for x in (it.get("wiki_note") or "").split(" · ")
                     if x and not x.startswith("분량 원문")]
            if rt["note"]:
                notes.append(rt["note"])
            it["wiki_note"] = " · ".join(notes) if notes else None
            if it.get("status") != "unmatched":
                it["status"] = "verified" if (it.get("episodes") is not None) else "partial"
        data.setdefault("meta", {})["runtime_parser"] = (
            "회당 명시값 우선 · 범위 중간값 — runtime_raw 원문에서 재파싱(네트워크 없음)")
        errs = validate_audit(data)
        if errs:
            print("검증 실패:", errs[:5], file=sys.stderr)
            return 1
        AUDIT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        for name, raw, before, after in changed:
            print(f"  {name}: ‘{raw}’ {before}분 → {after}분")
        print(f"재파싱 완료 — 변경 {len(changed)}편 · 원문(runtime_raw) 보존 · 네트워크 호출 0")
        return 0

    doc = json.loads(DRAMAS.read_text(encoding="utf-8"))
    dramas = doc["dramas"]

    if args.dry_run:
        titles = sorted({t for d in dramas for t in d.get("wiki_candidates", [])})
        batches = (len(titles) + BATCH - 1) // BATCH
        print("[dry-run] 한국어 위키백과 API 호출은 하지 않습니다.")
        print(f"  endpoint: {API}")
        print(f"  User-Agent: {USER_AGENT}")
        print(f"  dramas: {len(dramas)} · 고유 후보 제목: {len(titles)} → {batches} batch(+검색 폴백 최대 {len(dramas)}회)")
        print(f"  캐시: {CACHE}")
        print(f"  출력: {AUDIT}")
        return 0

    client = WikiClient(use_cache=not args.no_cache)
    items = fetch_all(client, dramas)
    statuses = {}
    for it in items.values():
        statuses[it["status"]] = statuses.get(it["status"], 0) + 1
    audit = {
        "meta": {
            "source": "한국어 위키백과 (ko.wikipedia.org)",
            "endpoint": API,
            "user_agent": USER_AGENT,
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "delay_sec": DELAY_SEC,
            "batch_size": BATCH,
            "requests_made": client.requests,
            "cache_hits": client.cache_hits,
            "dramas": len(dramas),
            "statuses": statuses,
        },
        "items": items,
    }
    errs = validate_audit(audit)
    if errs:
        print("검증 실패:", errs[:5], file=sys.stderr)
        return 1
    AUDIT.write_text(json.dumps(audit, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장 완료 — {AUDIT} · items={len(items)} · status={statuses} · requests={client.requests} · cache_hits={client.cache_hits}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
