/* 한 밤 (HANBAM) v2 — 밤새 정주행 시계
   데이터: GenRank 한국어 인덱스 질문 8개 (측정 주 2026-12-27) + 한국어 위키백과 표기 · 출처: GenRank.com */
(function () {
  'use strict';

  const DATA_EL = document.getElementById('hanbam-data');
  if (!DATA_EL) return;

  let D = null;
  try { D = JSON.parse(DATA_EL.textContent); } catch (e) { fatal('데이터를 불러오지 못했어요. 이 페이지는 정적 스냅샷이라 보통 즉시 표시됩니다. 새로고침해도 같으면 잠시 뒤 다시 열어 주세요.'); return; }
  if (!D || !Array.isArray(D.dramas)) { fatal('시계 데이터 형식이 올바르지 않아요.'); return; }

  const C = D.constants || {};
  const WAKE_ABS = Number(C.wake_abs) || 1860;         // 시작한 날 다음 날 07:00
  const DEFAULT_START = Number(C.default_start) || 1380; // 23:00
  const DEFAULT_BREAK = 0;
  const ATTRIBUTION = C.attribution || '출처: GenRank.com';
  const SITE = C.site || 'https://128june.github.io/hanbam';
  const STORAGE_KEY = 'hanbam.saved.v1';
  const PROFILE_KEY = 'hanbam.profile.v1';
  const WIKI_BASE = 'https://ko.wikipedia.org/wiki/';

  const dramas = D.dramas;
  const questions = D.questions || [];
  const qBySlug = Object.create(null);
  const qLabel = Object.create(null);
  questions.forEach(function (x) { qBySlug[x.slug] = x; qLabel[x.slug] = x.chip; });

  const bySlug = Object.create(null);
  const cardsBySlug = Object.create(null);
  const OTT_LABEL = Object.create(null);
  (D.ott || []).forEach(function (o) { OTT_LABEL[o.key] = o.label; });
  dramas.forEach(function (d) { bySlug[d.slug] = d; });

  const $ = function (sel, root) { return (root || document).querySelector(sel); };
  const $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  const byId = function (id) { return document.getElementById(id); };

  const els = {
    sky: byId('sky'), skyPhase: byId('sky-phase'), skyTime: byId('sky-time'),
    sun: byId('sun'), moon: byId('moon'),
    hourHand: byId('hour-hand'), minuteHand: byId('minute-hand'),
    epNow: byId('ep-now'), epTotal: byId('ep-total'), epStatus: byId('ep-status'), epStrip: byId('ep-strip'),
    select: byId('drama-select'), quick: byId('quick-picks'),
    dramaSearch: byId('drama-search'), dramaSearchResults: byId('drama-search-results'),
    runBtn: byId('run-btn'), runLabel: byId('run-label'), runSub: byId('run-sub'),
    result: byId('result'), resKicker: byId('result-kicker'), resMain: byId('result-main'), resSub: byId('result-sub'), nowLine: byId('now-line'),
    resNote: byId('result-note'), verdict: byId('verdict'),
    resultSource: byId('result-source'),
    resultEntity: byId('result-entity-link'), resultQuestion: byId('result-question-link'),
    spanWrap: byId('spanbar-wrap'), spanStart: byId('span-start'), spanEnd: byId('span-end'), spanWake: byId('span-wake'),
    spanOk: byId('span-ok'), spanOver: byId('span-over'), spanBuffer: byId('span-buffer'),
    btnCard: byId('btn-card'), btnIcs: byId('btn-ics'), btnSaveCurrent: byId('btn-save-current'), btnPossible: byId('btn-possible'), actionMsg: byId('action-msg'), cardError: byId('card-error'),
    startRange: byId('start-range'), startOut: byId('start-out'), calcNote: byId('calc-note'),
    runtimeToggle: byId('runtime-toggle'), runtimeToggleVal: byId('runtime-toggle-val'), epMinSeg: byId('ep-min-seg'),
    epMinRadios: $$('input[name="ep-min"]'), breakRadios: $$('input[name="break-min"]'), wakeRadios: $$('input[name="wake-min"]'),
    tabs: $$('.tab'), ottChips: $$('.ott-chip'), ottClear: byId('ott-clear'), search: byId('search'),
    genreChips: $$('.genre-chip[data-genre]'),
    listStatus: byId('list-status'), listEmpty: byId('list-empty'), cards: byId('cards'),
    savedList: byId('saved-list'), savedEmpty: byId('saved-empty'), savedCount: byId('saved-count'), savedHeadingCount: byId('saved-heading-count'),
    storageWarn: byId('storage-warning'),
    tabPossibleCount: byId('tab-possible-count'), tabOverCount: byId('tab-over-count'), tabUnknownCount: byId('tab-unknown-count'),
    navPossibleCount: byId('nav-possible-count'),
    canvas: byId('share-canvas'), jsError: byId('js-error'), liveStatus: byId('live-status')
  };

  if (!els.sky || !els.select || !els.runBtn || !els.result) { fatal('시계 화면 요소를 찾지 못했어요.'); return; }

  function fatal(msg) {
    const box = document.getElementById('js-error');
    if (box) { box.hidden = false; box.textContent = msg; }
  }

  const state = {
    startMin: DEFAULT_START, epMin: 60, breakMin: DEFAULT_BREAK, wakeMin: 420,
    runtimeMode: 'wiki',  // 'wiki' = 위키 표기·수동 정정 분량이 있으면 사용, 'manual' = 45/50/60/70 선택
    slug: D.default_slug || (dramas[0] && dramas[0].slug),
    genre: 'all', model: null,
    tab: 'all', ott: new Set(), query: '', limit: 24,
    saved: { items: Object.create(null) }, storageOk: true,
    raf: 0, running: false, stripEpisodes: -1, lastRes: null
  };

  /* ---------------- 시간 계산 ---------------- */
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function wrapDay(m) { return ((Math.round(m) % 1440) + 1440) % 1440; }
  function fmtClock(absMin) { const m = wrapDay(absMin); return pad2(Math.floor(m / 60)) + ':' + pad2(m % 60); }
  function periodOf(h) { if (h < 5) return '새벽'; if (h < 9) return '아침'; if (h < 12) return '오전'; if (h === 12) return '낮'; if (h < 18) return '오후'; return '밤'; }
  function koreanTime(absMin) {
    const m = wrapDay(absMin); const h = Math.floor(m / 60); const mm = m % 60;
    const h12 = (h % 12 === 0) ? 12 : (h % 12);
    return periodOf(h) + ' ' + h12 + ':' + pad2(mm);
  }
  function fmtDuration(mins) {
    const h = Math.floor(mins / 60), m = mins % 60; const parts = [];
    if (h) parts.push(h + '시간'); if (m) parts.push(m + '분');
    if (!parts.length) parts.push('0분');
    return parts.join(' ');
  }
  function totalMinutes(eps, epMin, brk) { return eps * epMin + Math.max(0, eps - 1) * brk; }
  function dayWordOf(startAbs, endAbs) {
    const sd = Math.floor(startAbs / 1440), ed = Math.floor(endAbs / 1440);
    if (ed === sd) return '같은 날';
    if (ed === sd + 1) return '다음 날';
    return (ed - sd) + '일 뒤';
  }
  function wakeAbs() { return 1440 + state.wakeMin; }  // 시작한 날 다음 날 기상 시각
  function clampStart(v) {
    v = Number(v);
    if (!isFinite(v)) return DEFAULT_START;
    return Math.min(1560, Math.max(1200, Math.round(v / 30) * 30));
  }

  function useWikiRuntime(d) { return state.runtimeMode === 'wiki' && !!(d && d.runtime_min); }
  function resolvedEpMin(d) { return useWikiRuntime(d) ? d.runtime_min : state.epMin; }

  /* 23:00 시작 · 확인된 분량(없으면 1화 60분) · 쉬는 시간 0분 · 기상 07:00 기준의 결과 계산 */
  function computeResult(d, start, epMin, brk, wikiRuntime) {
    if (!d || d.episodes == null) return null;
    const useWiki = !!wikiRuntime && !!d.runtime_min;
    const epm = useWiki ? d.runtime_min : epMin;
    const total = (useWiki && d.runtime_total_min != null)
      ? d.runtime_total_min + Math.max(0, d.episodes - 1) * brk
      : totalMinutes(d.episodes, epm, brk);
    const endAbs = start + total;
    const dayWord = dayWordOf(start, endAbs);
    const timeText = koreanTime(endAbs);
    const overnight = endAbs <= wakeAbs();
    let verdict, kind;
    if (overnight) {
      const diff = wakeAbs() - endAbs;
      kind = 'ok';
      verdict = diff === 0 ? '밤샘 가능 — 딱 기상 시간 ' + fmtClock(state.wakeMin) + '에 끝나요'
        : '밤샘 가능 — 기상 ' + fmtClock(state.wakeMin) + '보다 ' + fmtDuration(diff) + ' 먼저 끝나요';
    } else {
      kind = 'fail';
      verdict = '밤샘 실패 — 기상 ' + fmtClock(state.wakeMin) + '을 ' + fmtDuration(endAbs - wakeAbs()) + ' 넘겨요';
    }
    // 밤 단위(한 밤 = 23:00~07:00, 8시간)와 기상까지 볼 수 있는 회차(컷오프)
    const nights = total / 480;
    let cutoffEps = d.episodes;
    if (!overnight) {
      const avail = wakeAbs() - start;
      let acc = 0; cutoffEps = 0;
      for (let i = 0; i < d.episodes; i++) {
        const m = (useWiki && d.runtime_episode_mins && d.runtime_episode_mins[i] != null)
          ? d.runtime_episode_mins[i] : epm;
        acc += m + (i > 0 ? brk : 0);
        if (acc <= avail) cutoffEps = i + 1; else break;
      }
    }
    const nightsTxt = nights.toFixed(2) + '밤짜리';
    const cutoffTxt = overnight ? ''
      : (cutoffEps > 0
        ? '기상 ' + fmtClock(state.wakeMin) + '까지 ' + cutoffEps + '화까지 볼 수 있어요 · ' + (cutoffEps + 1) + '화부터는 내일 밤에'
        : '기상 ' + fmtClock(state.wakeMin) + '까지 1화도 다 못 봐요');
    let rtTag;
    if (useWiki && d.runtime_source === 'manual_correction') rtTag = '수동 정정';
    else if (useWiki) rtTag = '위키 표기';
    else if (d.runtime_min && !wikiRuntime) rtTag = '직접 선택';
    else if (d.episodes_wiki != null) rtTag = '분량 미확인·가정';
    else rtTag = '가정';
    return {
      total: total, endAbs: endAbs, dayWord: dayWord, timeText: timeText,
      overnight: overnight, verdict: verdict, kind: kind,
      kicker: fmtClock(start) + '에 시작하면',
      main: dayWord + ' ' + timeText + '에 끝납니다',
      sub: (useWiki && d.runtime_total_min != null)
        ? d.episodes + '부작 · 회차별 분량 합계 ' + d.runtime_total_min + '분 (' + rtTag + ') · 쉬는 시간 ' + brk + '분 · 총 ' + fmtDuration(total)
        : d.episodes + '부작 · 1화 ' + epm + '분 (' + rtTag + ') · 쉬는 시간 ' + brk + '분 · 총 ' + fmtDuration(total),
      note: [nightsTxt + ' (한 밤 = 8시간)', cutoffTxt, d.episodes_note || ''].filter(Boolean).join(' · '),
      nights: nights, cutoffEps: cutoffEps,
      episodes: d.episodes, start: start, epMin: epm, breakMin: brk, useWiki: useWiki,
      runtimeTotalMin: useWiki ? (d.runtime_total_min || null) : null,
      runtimeSource: useWiki ? (d.runtime_source || null) : null
    };
  }

  /* ---------------- 하늘 (시각별 그라데이션) ---------------- */
  const SKY_KEYS = [
    [0, [5, 9, 24], [11, 18, 44], [22, 33, 68]],
    [300, [7, 12, 32], [18, 28, 62], [40, 54, 92]],
    [345, [18, 28, 60], [72, 68, 104], [164, 102, 84]],
    [390, [26, 44, 88], [162, 104, 84], [250, 156, 82]],
    [450, [80, 128, 186], [214, 170, 142], [255, 216, 152]],
    [510, [104, 162, 216], [180, 216, 240], [255, 238, 204]],
    [750, [120, 180, 234], [198, 228, 248], [255, 246, 224]],
    [1020, [86, 134, 188], [214, 186, 160], [255, 214, 150]],
    [1110, [34, 54, 98], [150, 104, 86], [240, 150, 84]],
    [1170, [10, 16, 38], [20, 32, 68], [44, 54, 92]],
    [1440, [5, 9, 24], [11, 18, 44], [22, 33, 68]]
  ];
  const STAR_KEYS = [[0, 1], [300, 0.95], [345, 0.55], [390, 0.18], [450, 0], [1020, 0], [1110, 0.1], [1170, 0.65], [1320, 0.95], [1440, 1]];

  function findSegment(keys, t) {
    for (let i = 0; i < keys.length - 1; i++) {
      if (t >= keys[i][0] && t <= keys[i + 1][0]) {
        const span = (keys[i + 1][0] - keys[i][0]) || 1;
        return { t: (t - keys[i][0]) / span, a: keys[i], b: keys[i + 1] };
      }
    }
    const last = keys[keys.length - 1];
    return { t: 0, a: last, b: last };
  }
  function mixRgb(a, b, t) { return [Math.round(a[0] + (b[0] - a[0]) * t), Math.round(a[1] + (b[1] - a[1]) * t), Math.round(a[2] + (b[2] - a[2]) * t)]; }
  function rgbStr(c) { return 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')'; }

  function skyAt(absMin) {
    const tod = wrapDay(absMin);
    const k = findSegment(SKY_KEYS, tod);
    const sk = findSegment(STAR_KEYS, tod);
    return {
      top: mixRgb(k.a[1], k.b[1], k.t), mid: mixRgb(k.a[2], k.b[2], k.t), bot: mixRgb(k.a[3], k.b[3], k.t),
      star: sk.a[1] + (sk.b[1] - sk.a[1]) * sk.t, tod: tod
    };
  }
  function phaseOf(absMin) {
    const tod = wrapDay(absMin);
    if (tod >= 1170 || tod < 300) return { key: 'night', label: '밤' };
    if (tod < 345) return { key: 'predawn', label: '새벽' };
    if (tod < 390) return { key: 'dawn', label: '여명' };
    if (tod < 450) return { key: 'sunrise', label: '일출' };
    if (tod < 1020) return { key: 'day', label: '낮' };
    return { key: 'sunset', label: '노을' };
  }

  function applySky(absMin) {
    const s = skyAt(absMin);
    els.sky.style.setProperty('--sky-top', rgbStr(s.top));
    els.sky.style.setProperty('--sky-mid', rgbStr(s.mid));
    els.sky.style.setProperty('--sky-bot', rgbStr(s.bot));
    els.sky.style.setProperty('--stars', String(s.star.toFixed(2)));
    const ph = phaseOf(absMin);
    els.sky.dataset.phase = ph.key;
    if (els.skyPhase) els.skyPhase.textContent = ph.label;
    if (els.skyTime) els.skyTime.textContent = fmtClock(absMin);

    const sunT = (s.tod - 330) / 900;
    if (sunT >= 0 && sunT <= 1) {
      els.sun.style.left = (44 + sunT * 52) + '%';
      els.sun.style.bottom = (6 + Math.sin(sunT * Math.PI) * 26) + '%';
      els.sun.style.opacity = String(Math.min(1, Math.min(sunT, 1 - sunT) * 12));
    } else { els.sun.style.opacity = '0'; }

    const moonT = s.tod >= 1170 ? (s.tod - 1170) / 630 : (s.tod + 270) / 630;
    if (moonT >= 0 && moonT <= 1) {
      els.moon.style.left = (10 + moonT * 80) + '%';
      els.moon.style.bottom = (6 + Math.sin(moonT * Math.PI) * 26) + '%';
      els.moon.style.opacity = String(Math.min(1, Math.min(moonT, 1 - moonT) * 14));
    } else { els.moon.style.opacity = '0'; }
  }

  function setHands(absMin) {
    const m = wrapDay(absMin);
    const hourDeg = ((m / 60) % 12) * 30;
    const minDeg = (m % 60) * 6;
    if (els.hourHand) els.hourHand.setAttribute('transform', 'rotate(' + hourDeg.toFixed(2) + ' 64 64)');
    if (els.minuteHand) els.minuteHand.setAttribute('transform', 'rotate(' + minDeg.toFixed(2) + ' 64 64)');
  }

  function buildStrip(n) {
    if (state.stripEpisodes === n) return;
    state.stripEpisodes = n;
    els.epStrip.innerHTML = '';
    els.epStrip.style.gridTemplateColumns = 'repeat(' + n + ', minmax(0, 1fr))';
    for (let i = 1; i <= n; i++) {
      const t = document.createElement('span');
      t.className = 'tick'; t.dataset.ep = String(i);
      els.epStrip.appendChild(t);
    }
  }
  function paintStrip(epIdx) {
    const ticks = els.epStrip.children;
    for (let i = 0; i < ticks.length; i++) {
      const k = i + 1;
      ticks[i].classList.toggle('on', k <= epIdx);
      ticks[i].classList.toggle('is-current', k === epIdx);
    }
  }
  function setEpLine(epIdx, eps, status) {
    if (els.epNow) els.epNow.textContent = epIdx + '화';
    if (els.epTotal) els.epTotal.textContent = eps != null ? eps + '화' : '—';
    if (els.epStatus) els.epStatus.textContent = status;
  }
  function setView(absMin, epIdx, status) {
    applySky(absMin); setHands(absMin);
    if (epIdx != null) paintStrip(epIdx);
    if (status) { els.epStatus.textContent = status; }
  }

  /* ---------------- 결과 표시 ---------------- */
  function fillResult(res) {
    els.resKicker.textContent = res.kicker;
    els.resMain.textContent = res.main;
    els.resSub.textContent = res.sub;
    if (res.note) { els.resNote.hidden = false; els.resNote.textContent = res.note; } else { els.resNote.hidden = true; els.resNote.textContent = ''; }
    els.verdict.hidden = false;
    els.verdict.textContent = fmtClock(state.startMin) + ' 시작 기준 · ' + res.verdict;
    els.verdict.className = 'verdict ' + res.kind;
    els.spanWrap.hidden = false;
    const span = Math.max(res.endAbs, wakeAbs()) - res.start;
    const okMin = Math.min(res.endAbs, wakeAbs()) - res.start;
    const overMin = Math.max(0, res.endAbs - wakeAbs());
    const bufMin = Math.max(0, wakeAbs() - res.endAbs);
    els.spanOk.style.width = (okMin / span * 100) + '%';
    els.spanOver.style.width = (overMin / span * 100) + '%';
    els.spanBuffer.style.width = (bufMin / span * 100) + '%';
    els.spanStart.textContent = fmtClock(res.start);
    els.spanEnd.textContent = fmtClock(res.endAbs);
    els.spanWake.style.left = (okMin / span * 100) + '%';
    els.spanWake.textContent = '기상 ' + fmtClock(state.wakeMin);
  }

  function updateSourceBadge(d) {
    const el = els.resultSource;
    if (!el) return;
    if (d.episodes_wiki != null && d.wiki_url) {
      el.href = d.wiki_url;
      el.textContent = d.manual_correction
        ? '위키 표기·정정 · 총 ' + d.runtime_total_min + '분 정정'
        : '위키 표기' + (d.runtime_min ? ' · 회당 ' + d.runtime_min + '분' : ' · 분량 미확인');
      el.className = 'src-badge wiki result-badge';
      el.setAttribute('title', '한국어 위키백과 「' + (d.wiki_title || '') + '」 문서');
    } else if (d.badge === 'ai_only') {
      el.removeAttribute('href');
      el.textContent = 'AI 원문만 · ' + d.episodes_ai + '부작';
      el.className = 'src-badge ai result-badge';
    } else {
      el.removeAttribute('href');
      el.textContent = '미확인';
      el.className = 'src-badge none result-badge';
    }
  }

  function updateRuntimeControls(d) {
    const hasWiki = !!(d && d.runtime_min);
    if (els.runtimeToggle) {
      if (hasWiki) {
        els.runtimeToggle.disabled = false;
        els.runtimeToggle.setAttribute('aria-pressed', state.runtimeMode === 'wiki' ? 'true' : 'false');
        if (els.runtimeToggleVal) els.runtimeToggleVal.textContent = d.runtime_total_min != null ? '총 ' + d.runtime_total_min + '분 정정' : '회당 ' + d.runtime_min + '분';
        els.runtimeToggle.textContent = (state.runtimeMode === 'wiki' ? '확인된 분량 사용' : '확인된 분량으로 되돌리기') + ' ';
        if (els.runtimeToggleVal) els.runtimeToggle.appendChild(els.runtimeToggleVal);
      } else {
        els.runtimeToggle.disabled = true;
        els.runtimeToggle.setAttribute('aria-pressed', 'false');
        els.runtimeToggle.textContent = '확인된 분량 없음 — 직접 선택';
        if (els.runtimeToggleVal) els.runtimeToggleVal.textContent = '';
      }
    }
    const useWiki = !!(d && hasWiki && state.runtimeMode === 'wiki');
    els.epMinRadios.forEach(function (r) { r.disabled = useWiki; });
    if (els.epMinSeg) els.epMinSeg.classList.toggle('is-disabled', useWiki);
  }

  /* 지금 시작하면: 현재 시각 기준 종료 시각과 기상까지 남은 시간 */
  function updateNowLine() {
    if (!els.nowLine) return;
    const d = bySlug[state.slug];
    const now = new Date();
    const nowMin = now.getHours() * 60 + now.getMinutes();
    // 기상까지 남은 시간: 오늘 기상이 지났으면 내일 기상 기준
    let untilWake = state.wakeMin - nowMin;
    if (untilWake <= 0) untilWake += 1440;
    if (!d || d.episodes == null) {
      els.nowLine.textContent = '지금 ' + fmtClock(nowMin) + ' · 기상 ' + fmtClock(state.wakeMin) + '까지 ' + fmtDuration(untilWake) + ' 남았어요.';
      return;
    }
    const res = computeResult(d, nowMin, state.epMin, state.breakMin, state.runtimeMode === 'wiki');
    const endTxt = dayWordOf(nowMin, res.endAbs) + ' ' + koreanTime(res.endAbs);
    els.nowLine.textContent = '실시간 기준 — 지금 ' + fmtClock(nowMin) + '에 시작하면 ' + endTxt + '에 끝나요 · 기상 ' + fmtClock(state.wakeMin) + '까지 ' + fmtDuration(untilWake) + ' 남았어요'
      + (res.total <= untilWake ? ' — 밤 안에 끝납니다.' : ' — 밤이 ' + fmtDuration(res.total - untilWake) + ' 모자라요.');
  }

  function renderHero() {
    const d = bySlug[state.slug];
    if (!d) return;
    if (state.raf) { cancelAnimationFrame(state.raf); state.raf = 0; }
    state.running = false;
    document.body.dataset.sim = 'idle';
    els.result.classList.remove('is-stamped', 'is-pending');
    els.runBtn.classList.remove('is-running');

    if (els.resultEntity) {
      els.resultEntity.href = d.genrank_entity_url || ('https://www.genrank.com/ko-kr/e/' + encodeURIComponent(d.slug));
      els.resultEntity.setAttribute('aria-label', d.short_name + ' GenRank 원문 보기');
    }
    if (els.resultQuestion) {
      els.resultQuestion.href = d.question_url || (C.question_url || '');
      els.resultQuestion.setAttribute('aria-label', (qLabel[d.question_slug] || '질문') + ' 원 질문');
    }
    updateSourceBadge(d);
    updateRuntimeControls(d);
    if (els.actionMsg) els.actionMsg.textContent = '';
    updateNowLine();
    if (els.btnSaveCurrent) { els.btnSaveCurrent.dataset.save = d.slug; syncSaveButtons(); }

    const res = computeResult(d, state.startMin, state.epMin, state.breakMin, state.runtimeMode === 'wiki');
    state.lastRes = res;

    if (!res) {
      els.result.dataset.known = 'false';
      els.result.dataset.verdict = 'unknown';
      els.resKicker.textContent = '회차 정보가 없어요';
      els.resMain.textContent = '미확인 — 회차 정보 없음';
      els.resSub.textContent = '한국어 위키백과에서 이 작품의 TV 드라마 문서를 찾지 못했고, AI 답변 원문에도 회차 수가 없어 종료 시각을 계산할 수 없어요. 다른 드라마를 고르거나 GenRank 원문에서 확인해 보세요.';
      els.resNote.hidden = true; els.resNote.textContent = '';
      els.verdict.hidden = true;
      els.spanWrap.hidden = true;
      els.epStrip.hidden = true; els.epStrip.innerHTML = ''; state.stripEpisodes = -1;
      if (els.epNow) els.epNow.textContent = '회차';
      if (els.epTotal) els.epTotal.textContent = '미확인';
      if (els.epStatus) els.epStatus.textContent = '계산 불가';
      els.runBtn.disabled = true;
      els.runLabel.textContent = '밤새 ▶';
      els.runSub.textContent = '회차 정보가 없어 계산할 수 없어요';
      els.btnCard.disabled = true; els.btnIcs.disabled = true;
      setView(state.startMin, null);
      return;
    }

    els.result.dataset.known = 'true';
    els.result.dataset.verdict = res.kind;
    els.runBtn.disabled = false;
    els.runLabel.textContent = '밤새 ▶';
    els.runSub.textContent = '시계 돌리기';
    els.btnCard.disabled = false; els.btnIcs.disabled = false;
    els.epStrip.hidden = false;
    buildStrip(d.episodes);
    fillResult(res);
    setEpLine(1, d.episodes, '정주행 전');
    setView(state.startMin, 1, '정주행 전');
  }

  /* ---------------- 시뮬레이션 ---------------- */
  function runSimulation() {
    const d = bySlug[state.slug];
    if (!d || d.episodes == null || state.running) return;
    const res = computeResult(d, state.startMin, state.epMin, state.breakMin, state.runtimeMode === 'wiki');
    if (!res) return;
    const eps = d.episodes, epMin = res.epMin, brk = state.breakMin, start = state.startMin, total = res.total;
    if (state.raf) cancelAnimationFrame(state.raf);
    state.running = true;
    document.body.dataset.sim = 'running';
    els.result.classList.remove('is-stamped');
    els.result.classList.add('is-pending');
    els.runBtn.disabled = true;
    els.runBtn.classList.add('is-running');
    els.runLabel.textContent = '정주행 중…';
    els.runSub.textContent = '시계가 빨리 감겨요';
    buildStrip(eps);

    const reduced = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    const realMs = Math.max(2800, Math.min(6400, 1500 + total * 4.4));

    function finish() {
      state.raf = 0; state.running = false;
      document.body.dataset.sim = 'done';
      setView(start + total, eps, '끝');
      setEpLine(eps, eps, '끝');
      fillResult(res);
      els.result.classList.remove('is-pending');
      els.result.classList.add('is-stamped');
      els.runBtn.disabled = false;
      els.runBtn.classList.remove('is-running');
      els.runLabel.textContent = '밤새 ▶';
      els.runSub.textContent = '다시 돌리기';
      if (els.liveStatus) els.liveStatus.textContent = res.kicker + ' ' + res.main + '. ' + res.verdict;
    }
    if (reduced) { finish(); return; }

    const t0 = performance.now();
    function frame(now) {
      const t = Math.min(1, (now - t0) / realMs);
      const e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      const elapsed = e * total;
      const abs = start + elapsed;
      let epIdx;
      if (res.runtimeTotalMin != null && d.runtime_episode_mins) {
        let boundary = 0;
        epIdx = eps;
        for (let i = 0; i < d.runtime_episode_mins.length; i++) {
          boundary += d.runtime_episode_mins[i] + (i < eps - 1 ? brk : 0);
          if (elapsed < boundary) { epIdx = i + 1; break; }
        }
      } else {
        const unit = epMin + brk;
        epIdx = 1 + Math.floor(elapsed / unit);
      }
      if (epIdx > eps) epIdx = eps;
      if (epIdx < 1) epIdx = 1;
      setView(abs, epIdx);
      setEpLine(epIdx, eps, '보는 중');
      if (t < 1) state.raf = requestAnimationFrame(frame); else finish();
    }
    state.raf = requestAnimationFrame(frame);
  }

  /* ---------------- 공유 결과 카드 (1080×1080 PNG) ---------------- */
  function fitFont(ctx, text, weight, family, size, maxWidth) {
    let s = size;
    while (s > 20) {
      ctx.font = weight + ' ' + s + 'px ' + family;
      if (ctx.measureText(text).width <= maxWidth) break;
      s -= 2;
    }
    return s;
  }
  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function srcLine(d) {
    if (d.episodes_wiki != null) {
      if (d.manual_correction) return '수동 정정 ' + d.episodes + '부작 · 회차별 분량 합계 ' + d.runtime_total_min + '분';
      return '한국어 위키백과 표기 ' + d.episodes_wiki + '부작' + (d.runtime_min ? ' · 회당 ' + d.runtime_min + '분' : ' · 분량 미확인(60분 가정)');
    }
    if (d.badge === 'ai_only') return 'AI 답변 원문만 ' + d.episodes_ai + '부작 · 위키백과 문서 미매칭';
    return '회차 정보 미확인';
  }
  function cardLines(d, res) {
    const criteria = (state.epMin !== 60 || state.breakMin !== 0 || state.startMin !== DEFAULT_START || state.runtimeMode !== 'wiki')
      ? '내 기준: ' + fmtClock(state.startMin) + ' 시작 · 1화 ' + res.epMin + '분 · 쉬는 시간 ' + state.breakMin + '분'
      : '기본 기준: 23:00 시작 · 확인된 분량(없으면 60분) · 쉬는 시간 0분';
    return [
      '한 밤 — 밤새 정주행 시계',
      d.short_name,
      res.runtimeTotalMin != null
        ? d.episodes + '부작 · 회차별 분량 합계 ' + res.runtimeTotalMin + '분 · 쉬는 시간 ' + state.breakMin + '분'
        : d.episodes + '부작 · 1화 ' + res.epMin + '분 · 쉬는 시간 ' + state.breakMin + '분',
      fmtClock(state.startMin) + ' → ' + res.dayWord + ' ' + res.timeText,
      res.verdict,
      srcLine(d),
      'AI 6곳 중 ' + d.models_count + '곳이 꼽음 · 측정 주 ' + (C.week_start || '2026-12-27'),
      criteria, ATTRIBUTION, '128june.github.io/hanbam'
    ];
  }

  function drawCard(canvas, d, res) {
    const W = 1080, H = 1920;
    canvas.width = W; canvas.height = H;
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('canvas 2d context unavailable');
    const SERIF = '"Noto Serif KR", "Noto Serif CJK KR", Georgia, serif';
    const SANS = '"Pretendard", "Noto Sans KR", "Noto Sans CJK KR", sans-serif';

    const sky = skyAt(res.endAbs);
    const ph = phaseOf(res.endAbs);
    const g = ctx.createLinearGradient(0, 0, 0, 460);
    g.addColorStop(0, rgbStr(sky.top)); g.addColorStop(0.56, rgbStr(sky.mid)); g.addColorStop(1, rgbStr(sky.bot));
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, 460);

    const startSky = skyAt(res.start);
    if (startSky.star > 0.02) {
      ctx.fillStyle = 'rgba(255,255,255,' + (0.8 * startSky.star).toFixed(2) + ')';
      for (let i = 0; i < 64; i++) {
        const x = (i * 149 + 41) % W, y = (i * 97 + 23) % 420;
        ctx.beginPath(); ctx.arc(x, y, (i % 6 === 0) ? 3.2 : 1.9, 0, Math.PI * 2); ctx.fill();
      }
    }
    const light = (ph.key === 'day' || ph.key === 'sunrise' || ph.key === 'dawn' || ph.key === 'sunset' || ph.key === 'predawn');
    if (light) {
      const sx = 830, sy = 250;
      const sg = ctx.createRadialGradient(sx, sy, 12, sx, sy, 180);
      sg.addColorStop(0, 'rgba(255,246,214,0.96)'); sg.addColorStop(0.4, 'rgba(255,196,110,0.72)'); sg.addColorStop(1, 'rgba(255,170,80,0)');
      ctx.fillStyle = sg; ctx.beginPath(); ctx.arc(sx, sy, 180, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#fff3cf'; ctx.beginPath(); ctx.arc(sx, sy, 66, 0, Math.PI * 2); ctx.fill();
    } else {
      const mx = 846, my = 190;
      const mg = ctx.createRadialGradient(mx, my, 8, mx, my, 150);
      mg.addColorStop(0, 'rgba(238,236,212,0.55)'); mg.addColorStop(1, 'rgba(238,236,212,0)');
      ctx.fillStyle = mg; ctx.beginPath(); ctx.arc(mx, my, 150, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#f1ecd2'; ctx.beginPath(); ctx.arc(mx, my, 58, 0, Math.PI * 2); ctx.fill();
    }

    const blocks = [[0, 0, 380, 120], [120, 0, 340, 56], [176, 0, 400, 90], [266, 0, 352, 64], [330, 0, 410, 120], [450, 0, 372, 70], [520, 0, 418, 60], [580, 0, 344, 76], [656, 0, 402, 90], [746, 0, 366, 70], [816, 0, 414, 60], [876, 0, 350, 70], [946, 0, 398, 80], [1026, 0, 372, 54]];
    ctx.fillStyle = 'rgba(5,8,18,0.94)';
    blocks.forEach(function (b) { ctx.fillRect(b[0], b[2], b[3], 460 - b[2]); });
    ctx.fillRect(0, 452, W, 8);

    const ink = light ? '#0f1728' : '#f5f7ff';
    ctx.textBaseline = 'alphabetic';
    ctx.fillStyle = ink;
    ctx.font = '700 116px ' + SERIF;
    ctx.fillText('한 밤', 64, 190);
    ctx.font = '600 34px ' + SANS;
    ctx.globalAlpha = 0.86;
    ctx.fillText('밤새 정주행 시계', 66, 244);
    ctx.globalAlpha = 1;

    ctx.fillStyle = '#080e20'; ctx.fillRect(0, 460, W, H - 460);
    ctx.fillStyle = '#ffd9a6'; ctx.font = '700 30px ' + SANS;
    ctx.fillText('GenRank 8개 질문 · AI 추천 한국 드라마', 64, 536);

    ctx.fillStyle = '#ffffff';
    const nameSize = fitFont(ctx, d.short_name, '700', SERIF, 104, W - 128);
    ctx.font = '700 ' + nameSize + 'px ' + SERIF;
    ctx.fillText(d.short_name, 64, 652);

    ctx.fillStyle = '#aebbd9'; ctx.font = '500 32px ' + SANS;
    ctx.fillText(res.runtimeTotalMin != null
      ? d.episodes + '부작 · 회차별 합계 ' + res.runtimeTotalMin + '분 · 쉬는 시간 ' + state.breakMin + '분 · 총 ' + fmtDuration(res.total)
      : d.episodes + '부작 · 1화 ' + res.epMin + '분 · 쉬는 시간 ' + state.breakMin + '분 · 총 ' + fmtDuration(res.total), 64, 712);

    ctx.fillStyle = '#ffffff';
    const timeStr = fmtClock(state.startMin) + ' → ' + res.dayWord + ' ' + res.timeText;
    const timeSize = fitFont(ctx, timeStr, '700', SERIF, 66, W - 128);
    ctx.font = '700 ' + timeSize + 'px ' + SERIF;
    ctx.fillText(timeStr, 64, 806);

    ctx.font = '800 30px ' + SANS;
    const vw = Math.min(W - 128, ctx.measureText(res.verdict).width + 52);
    ctx.fillStyle = res.overnight ? '#0f3a2c' : '#3a1d26';
    roundRect(ctx, 64, 838, vw, 58, 29); ctx.fill();
    ctx.fillStyle = res.overnight ? '#a8f5d3' : '#ffc1b6';
    ctx.fillText(res.verdict, 90, 877);

    ctx.fillStyle = '#93a2c4'; ctx.font = '500 23px ' + SANS;
    const crit = '기상 ' + fmtClock(state.wakeMin) + ' 기준 · AI 6곳 중 ' + d.models_count + '곳이 꼽음 · 측정 주 ' + (C.week_start || '2026-12-27');
    ctx.fillText(crit, 64, 930);
    ctx.fillText(srcLine(d), 64, 962);

    ctx.fillStyle = '#ffd9a6'; ctx.font = '800 34px ' + SANS;
    ctx.fillText('— 밤의 영수증 —', 64, 1060);
    ctx.fillStyle = '#dfe7fb'; ctx.font = '500 32px ' + SANS;
    const nights = (res.total / 480).toFixed(2);
    const debt = Math.max(0, Math.round((res.endAbs - (state.wakeMin + 1440)) / 60 * 10) / 10);
    const rows = [
      ['작품', d.short_name + ' ' + d.episodes + '부작'],
      ['AI 추천', '6곳 중 ' + d.models_count + '곳'],
      ['필요한 밤', nights + '밤 (한 밤 = 8시간)'],
      ['수면 부채', debt > 0 ? debt + '시간' : '없음'],
      ['환불', '불가 — 내일 일정은 그대로']
    ];
    rows.forEach(function (r, i) {
      const y = 1140 + i * 76;
      ctx.fillStyle = '#93a2c4'; ctx.fillText(r[0], 64, y);
      ctx.fillStyle = '#ffffff'; ctx.textAlign = 'right'; ctx.fillText(r[1], W - 64, y); ctx.textAlign = 'left';
    });
    ctx.strokeStyle = 'rgba(150,172,226,0.25)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(64, 1560); ctx.lineTo(W - 64, 1560); ctx.stroke();

    ctx.fillStyle = '#ffd9a6'; ctx.font = '800 32px ' + SANS;
    ctx.fillText(ATTRIBUTION, 64, 1640);
    ctx.fillStyle = '#aebbd9'; ctx.font = '600 26px ' + SANS;
    ctx.textAlign = 'right';
    ctx.fillText('128june.github.io/hanbam', W - 64, 1640);
    ctx.textAlign = 'left';

    canvas.setAttribute('aria-label', cardLines(d, res).join(' / '));
  }

  function showActionMsg(msg, isError) {
    if (!els.actionMsg) return;
    els.actionMsg.textContent = msg || '';
    els.actionMsg.classList.toggle('is-error', !!isError);
  }
  function showCardError(msg) {
    if (els.cardError) { els.cardError.hidden = false; els.cardError.textContent = msg; }
    showActionMsg(msg, true);
  }

  function saveCardBlob(blob, fname) {
    try {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = fname;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
      showActionMsg('밤의 영수증 PNG(1080×1920)를 내려받았어요 — ' + ATTRIBUTION + ' 표기 포함', false);
    } catch (err) { showCardError('이 브라우저에서는 파일을 내려받지 못했어요.'); }
  }

  function downloadCard() {
    const d = bySlug[state.slug], res = state.lastRes;
    if (!d || !res) return;
    if (els.cardError) els.cardError.hidden = true;
    try {
      drawCard(els.canvas, d, res);
      els.canvas.toBlob(function (blob) {
        if (!blob) { showCardError('브라우저가 이미지를 만들지 못했어요. 화면을 캡처해 주세요.'); return; }
        const fname = 'hanbam-' + d.slug + '.png';
        const file = (typeof File !== 'undefined') ? new File([blob], fname, { type: 'image/png' }) : null;
        if (file && navigator.share && navigator.canShare && navigator.canShare({ files: [file] })) {
          navigator.share({
            files: [file],
            title: '한 밤 (HANBAM) — ' + d.short_name,
            text: res.kicker + ' ' + res.main + ' · ' + ATTRIBUTION
          }).then(function () {
            showActionMsg('결과 카드를 공유했어요 — ' + ATTRIBUTION + ' 표기 포함', false);
          }).catch(function (err) {
            if (err && err.name === 'AbortError') return;  // 사용자가 공유를 취소함
            saveCardBlob(blob, fname);
          });
          return;
        }
        saveCardBlob(blob, fname);
      }, 'image/png');
    } catch (err) {
      showCardError('이 브라우저에서는 결과 카드를 만들지 못했어요. 화면을 캡처해 주세요.');
    }
  }

  /* ---------------- 캘린더 (.ics) ---------------- */
  function icsEscape(s) { return String(s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n'); }
  function foldIcsLine(line) {
    const out = []; let cur = ''; let curLen = 0;
    for (const ch of line) {
      const l = new TextEncoder().encode(ch).length;
      if (curLen + l > 75) { out.push(cur); cur = ' '; curLen = 1; }
      cur += ch; curLen += l;
    }
    out.push(cur);
    return out.join('\r\n');
  }
  function toIcsUtc(dt) { return dt.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z'); }

  function buildIcs(d, res) {
    const now = new Date();
    const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, 0, 0, 0);
    const startDt = new Date(midnight.getTime() + res.start * 60000);
    const endDt = new Date(startDt.getTime() + res.total * 60000);
    const detailUrl = SITE + d.detail_path;
    const summary = '밤샘 정주행: ' + d.short_name + ' ' + d.episodes + '부작';
    const desc = [
      fmtClock(res.start) + ' 시작 → ' + res.dayWord + ' ' + res.timeText + ' 종료',
      res.sub, res.verdict,
      srcLine(d),
      'AI 6곳 중 ' + d.models_count + '곳이 꼽은 드라마 · 측정 주 ' + (C.week_start || '2026-12-27'),
      ATTRIBUTION + ' · ' + detailUrl,
      '원 질문: ' + (d.question_url || C.question_url || 'https://www.genrank.com/ko-kr/q/tv-kdramas-best-general')
    ].join('\n');
    const lines = [
      'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//HANBAM//밤새 정주행 시계//KO', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH',
      'BEGIN:VTIMEZONE', 'TZID:Asia/Seoul', 'BEGIN:STANDARD', 'DTSTART:19500101T000000', 'TZOFFSETFROM:+0900', 'TZOFFSETTO:+0900', 'TZNAME:KST', 'END:STANDARD', 'END:VTIMEZONE',
      'BEGIN:VEVENT',
      'UID:hanbam-' + encodeURIComponent(d.slug) + '-' + toIcsUtc(startDt) + '@128june.github.io',
      'DTSTAMP:' + toIcsUtc(new Date()),
      'DTSTART:' + toIcsUtc(startDt),
      'DTEND:' + toIcsUtc(endDt),
      'SUMMARY:' + icsEscape(summary),
      'DESCRIPTION:' + icsEscape(desc),
      'URL:' + detailUrl,
      'LOCATION:128june.github.io/hanbam',
      'BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + icsEscape('밤샘 정주행 시작: ' + d.short_name + ' ' + d.episodes + '부작'), 'TRIGGER:PT0M', 'END:VALARM',
      'BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + icsEscape('수면 계약: 여기서 끊고 자세요 — ' + d.short_name), 'TRIGGER;RELATED=END:PT0M', 'END:VALARM',
      'END:VEVENT', 'END:VCALENDAR'
    ];
    return lines.map(foldIcsLine).join('\r\n') + '\r\n';
  }

  document.querySelectorAll('.contract-chip').forEach(function (chip) {
    chip.addEventListener('click', function () {
      const wake = +chip.dataset.wake, sleep = +chip.dataset.sleep, prep = +chip.dataset.prep;
      const d = bySlug[state.slug], res = state.lastRes;
      const stopAbs = wake + 1440 - sleep - prep;
      const latestStart = stopAbs - (res ? res.total : 0);
      const msg = document.getElementById('contract-msg');
      if (msg && d && res) {
        const epMin = res.epMin || 60;
        const eps = Math.max(0, Math.floor((stopAbs - state.startMin) / (epMin + state.breakMin)));
        msg.textContent = chip.textContent + ' 계약: ' + (latestStart < state.startMin ? '오늘 밤 완주는 계약 위반, ' : '늦어도 ' + fmtClock(((latestStart % 1440) + 1440) % 1440) + ' 시작, ') + ' + fmtClock(((stopAbs % 1440) + 1440) % 1440) + '에 중단 (' + Math.min(eps, d.episodes) + '화까지). .ics에 중단 알람이 들어갑니다.';
      }
    });
  });

  function downloadIcs() {
    const d = bySlug[state.slug], res = state.lastRes;
    if (!d || !res) return;
    try {
      const blob = new Blob([buildIcs(d, res)], { type: 'text/calendar;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = 'hanbam-' + d.slug + '.ics';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
      showActionMsg('캘린더 파일(.ics)을 내려받았어요 — ' + res.kicker + ' ' + res.main, false);
    } catch (err) {
      showActionMsg('이 브라우저에서는 캘린더 파일을 만들지 못했어요.', true);
    }
  }

  /* ---------------- 목록 필터 ---------------- */
  function resultForList(d) {
    return computeResult(d, state.startMin, state.epMin, state.breakMin, state.runtimeMode === 'wiki');
  }
  function isOvernight(d) {
    const r = resultForList(d);
    return !!(r && r.overnight);
  }

  /* 밤 채우기 플랜: 밤샘 가능작 완주 + 다음 작품 컷오프로 기상까지 채우기 */
  function renderCombos() {
    const list = byId('combo-list');
    if (!list) return;
    const avail = wakeAbs() - state.startMin;
    const wiki = state.runtimeMode === 'wiki';
    const pool = [];
    dramas.forEach(function (d) {
      if (d.episodes == null) return;
      const r = computeResult(d, state.startMin, state.epMin, state.breakMin, wiki);
      if (r) pool.push({ d: d, total: r.total, res: r });
    });
    const firsts = pool.filter(function (x) { return x.total <= avail; });
    const plans = [];
    firsts.forEach(function (f) {
      const remain = avail - f.total - state.breakMin;
      if (remain <= 0) return;
      pool.forEach(function (s) {
        if (s.d.slug === f.d.slug) return;
        if (wiki && !s.d.runtime_min && !s.d.runtime_episode_mins) return;
        // 다음 작품을 remain 안에 몇 화까지 볼 수 있는지
        let acc = 0, eps = 0, okAcc = 0;
        for (let i = 0; i < s.d.episodes; i++) {
          const m = (wiki && s.d.runtime_episode_mins && s.d.runtime_episode_mins[i] != null)
            ? s.d.runtime_episode_mins[i]
            : ((wiki && s.d.runtime_min) ? s.d.runtime_min : state.epMin);
          acc += m + (i > 0 ? state.breakMin : 0);
          if (acc <= remain) { eps = i + 1; okAcc = acc; } else break;
        }
        if (eps === 0) return;
        const filled = f.total + state.breakMin + okAcc;
        plans.push({ f: f, s: s, eps: eps, filled: Math.min(filled, avail), whole: eps >= s.d.episodes });
      });
    });
    plans.sort(function (x, y) { return y.filled - x.filled; });
    const seen = {};
    const top = [];
    plans.forEach(function (pl) {
      const key = pl.f.d.slug;
      if (seen[key]) return;
      seen[key] = 1;
      if (top.length < 5) top.push(pl);
    });
    list.innerHTML = '';
    if (!top.length) {
      list.innerHTML = '<li class="genre-row model-row"><span class="g-name">지금 설정으로는 플랜이 없어요</span></li>';
      return;
    }
    top.forEach(function (pl) {
      const li = document.createElement('li');
      li.className = 'genre-row model-row';
      const endAbs = state.startMin + pl.filled;
      const left = avail - pl.filled;
      li.innerHTML = '<span class="g-name"><button type="button" class="g-model-btn combo-pick" data-slug="' + pl.f.d.slug + '">' + pl.f.d.short_name + ' 완주</button>'
        + ' → <button type="button" class="g-model-btn combo-pick" data-slug="' + pl.s.d.slug + '">' + pl.s.d.short_name + ' ' + pl.eps + '화까지</button></span>'
        + '<span class="g-bar" aria-hidden="true"><span style="width:' + (pl.filled / avail * 100).toFixed(1) + '%"></span></span>'
        + '<span class="g-rate"><strong>' + fmtClock(endAbs) + ' 종료</strong> · ' + fmtDuration(left) + ' 남음</span>';
      list.appendChild(li);
    });
    $$('.combo-pick', list).forEach(function (btn) {
      btn.addEventListener('click', function () {
        setSlug(btn.dataset.slug, true);
        const clock = byId('clock');
        if (clock) clock.scrollIntoView({ behavior: 'smooth' });
      });
    });
  }

  /* 오늘 밤의 한 편: 날짜+장르 결정적 추천, 내 목록 제외 */
  let tonightGenre = '전체';
  let tonightOffset = 0;
  function renderTonight() {
    const wrap = byId('tonight-card');
    const chips = byId('tonight-genres');
    if (!wrap || !chips) return;
    const genres = ['전체', '정주행', '스릴러', '로코', '힐링', '사극', '방영중', '역대', '글로벌'];
    chips.innerHTML = genres.map(function (g) {
      return '<button type="button" class="chip' + (g === tonightGenre ? ' on' : '') + '" data-genre="' + g + '" aria-pressed="' + (g === tonightGenre) + '">' + g + '</button>';
    }).join('');
    $$('button[data-genre]', chips).forEach(function (btn) {
      btn.addEventListener('click', function () { tonightGenre = btn.dataset.genre; tonightOffset = 0; renderTonight(); });
    });
    const avail = wakeAbs() - state.startMin;
    const wiki = state.runtimeMode === 'wiki';
    const pool = dramas.filter(function (d) {
      if (d.episodes == null || state.saved.items[d.slug]) return false;
      if (tonightGenre !== '전체' && (d.question_chips || []).indexOf(tonightGenre) < 0) return false;
      const r = computeResult(d, state.startMin, state.epMin, state.breakMin, wiki);
      return r && r.total <= avail;
    });
    if (!pool.length) {
      wrap.innerHTML = '<p class="tab-note">지금 설정과 장르로는 밤 안에 끝나는 작품이 없어요. 기상 시각을 늦추거나 장르를 바꿔 보세요.</p>';
      return;
    }
    const today = new Date();
    const seedStr = today.getFullYear() + '-' + (today.getMonth() + 1) + '-' + today.getDate() + '|' + tonightGenre;
    let seed = 0;
    for (let i = 0; i < seedStr.length; i++) seed = (seed * 31 + seedStr.charCodeAt(i)) >>> 0;
    const pick = pool[(seed + tonightOffset) % pool.length];
    const r = computeResult(pick, state.startMin, state.epMin, state.breakMin, wiki);
    const endAbs = state.startMin + r.total;
    wrap.innerHTML = '<div class="tonight-pick">'
      + '<p class="tonight-name">' + pick.short_name + '</p>'
      + '<p class="tonight-meta">' + pick.episodes + '부작 · 총 ' + fmtDuration(r.total) + ' · ' + fmtClock(state.startMin) + ' 시작 → ' + fmtClock(endAbs) + ' 종료 · 기상 ' + fmtClock(state.wakeMin) + '까지 ' + fmtDuration(avail - r.total) + ' 남음</p>'
      + '<p class="tonight-why">' + (pick.models_count > 0 ? 'AI 6곳 중 ' + pick.models_count + '곳이 꼽았고, ' : '이번 주 답변엔 없지만 4주 창에서 추천됐고, ') + (pick.question_chips || []).join('·') + ' 질문에 나왔어요. 밤 안에 끝나는 ' + pool.length + '편(위키 확인 ' + pool.filter(function (x) { return x.badge !== 'ai_only'; }).length + '편 + AI 원문만 ' + pool.filter(function (x) { return x.badge === 'ai_only'; }).length + '편) 중 오늘의 한 편입니다.'
      + (pick.badge === 'ai_only' ? ' 이 작품은 AI 원문만이라 분량은 60분 가정입니다.' : '') + '</p>'
      + '<div class="chip-row">'
      + '<button type="button" class="chip on" id="tonight-clock">시계로 보기</button>'
      + '<button type="button" class="chip" id="tonight-next">다른 작품</button>'
      + '<button type="button" class="chip" id="tonight-save">내 목록에 넣기</button>'
      + '</div></div>';
    byId('tonight-clock').addEventListener('click', function () {
      setSlug(pick.slug, true);
      const clock = byId('clock');
      if (clock) clock.scrollIntoView({ behavior: 'smooth' });
    });
    byId('tonight-next').addEventListener('click', function () { tonightOffset += 1; renderTonight(); });
    byId('tonight-save').addEventListener('click', function () {
      toggleSaved(pick.slug);
      renderTonight();
    });
  }

  function refreshListDynamics() {
    renderTonight();
    renderCombos();
    let poss = 0, possWiki = 0, possAi = 0, over = 0, unknown = 0;
    dramas.forEach(function (d) {
      const card = cardsBySlug[d.slug];
      if (!card) return;
      const r = resultForList(d);
      const t = card.querySelector('[data-role="card-result"]');
      if (d.episodes == null || !r) {
        unknown++;
        if (t) t.textContent = '회차 정보 없음 — 계산할 수 없어요';
        card.dataset.overnight = '';
        card.classList.remove('is-overnight');
        return;
      }
      if (t) t.textContent = fmtClock(state.startMin) + ' → ' + r.dayWord + ' ' + r.timeText + ' · ' + (r.overnight ? '밤샘 가능' : '밤샘 불가');
      card.dataset.overnight = r.overnight ? '1' : '0';
      card.classList.toggle('is-overnight', r.overnight);
      if (r.overnight) { poss++; if (d.episodes_wiki != null) possWiki++; else possAi++; } else over++;
    });
    reorderCards();
    const possLabel = possAi > 0 ? possWiki + '+' + possAi : String(poss);
    if (els.tabPossibleCount) els.tabPossibleCount.textContent = possLabel;
    if (els.tabOverCount) els.tabOverCount.textContent = String(over);
    if (els.tabUnknownCount) els.tabUnknownCount.textContent = String(unknown);
    if (els.navPossibleCount) els.navPossibleCount.textContent = possLabel;

    const d = bySlug[state.slug];
    if (els.calcNote) {
      if (d && d.episodes != null) {
        const r = resultForList(d);
        const epm = r.epMin;
        if (r.runtimeTotalMin != null) {
          els.calcNote.textContent = state.breakMin > 0
            ? '회차별 분량 합계 ' + r.runtimeTotalMin + '분 + 쉬는 시간 ' + state.breakMin + '분 × ' + (d.episodes - 1) + '번 = ' + fmtDuration(r.total)
            : '회차별 분량 합계 ' + r.runtimeTotalMin + '분 = ' + fmtDuration(r.total);
        } else {
          els.calcNote.textContent = state.breakMin > 0
            ? d.episodes + '화 × ' + epm + '분 + 쉬는 시간 ' + state.breakMin + '분 × ' + (d.episodes - 1) + '번 = ' + fmtDuration(r.total)
            : d.episodes + '화 × ' + epm + '분 = ' + fmtDuration(r.total);
        }
      } else {
        els.calcNote.textContent = '회차 정보 미확인 — 계산할 수 없어요';
      }
    }
  }

  function reorderCards() {
    // pipeline/build_data.py sort_dramas 와 같은 키: 가능 먼저 + 총시간 짧은 순, 미확인 뒤로
    if (!els.cards) return;
    const ordered = dramas.slice().sort(function (a, b) {
      const ra = resultForList(a), rb = resultForList(b);
      const ga = !ra ? 2 : (ra.overnight ? 0 : 1);
      const gb = !rb ? 2 : (rb.overnight ? 0 : 1);
      if (ga !== gb) return ga - gb;
      const ta = ra ? ra.total : 0, tb = rb ? rb.total : 0;
      if (ta !== tb) return ta - tb;
      if (b.models_count !== a.models_count) return b.models_count - a.models_count;
      if (b.ai_mention_count !== a.ai_mention_count) return b.ai_mention_count - a.ai_mention_count;
      if ((b.mentions_4w_total || 0) !== (a.mentions_4w_total || 0)) return (b.mentions_4w_total || 0) - (a.mentions_4w_total || 0);
      return a.name < b.name ? -1 : (a.name > b.name ? 1 : 0);
    });
    ordered.forEach(function (d) {
      const card = cardsBySlug[d.slug];
      if (card) els.cards.appendChild(card);
    });
  }

  function applyFilters() {
    let shown = 0;
    let matched = 0;
    const q = state.query.trim().toLowerCase();
    dramas.forEach(function (d) {
      const card = cardsBySlug[d.slug];
      if (!card) return;
      let ok = true;
      if (ok && state.genre !== 'all') ok = d.questions.indexOf(state.genre) >= 0;
      if (ok && state.tab === 'possible') ok = d.episodes != null && isOvernight(d);
      else if (ok && state.tab === 'over') ok = d.episodes != null && !isOvernight(d);
      else if (ok && state.tab === 'unknown') ok = d.episodes == null;
      if (ok && state.model) ok = (d.named_models || []).indexOf(state.model) >= 0;
      if (ok && state.ott.size > 0) ok = d.ott.some(function (k) { return state.ott.has(k); });
      if (ok && q) ok = d.name.toLowerCase().indexOf(q) >= 0 || d.short_name.toLowerCase().indexOf(q) >= 0 || d.slug.toLowerCase().indexOf(q) >= 0;
      if (ok) matched++;
      if (ok && state.limit && matched > state.limit) ok = false;
      card.hidden = !ok;
      if (ok) shown++;
    });
    els.tabs.forEach(function (t) { t.setAttribute('aria-pressed', t.dataset.tab === state.tab ? 'true' : 'false'); });
    els.genreChips.forEach(function (c) { c.setAttribute('aria-pressed', c.dataset.genre === state.genre ? 'true' : 'false'); });
    const tabName = { all: '전체', possible: '밤샘 가능', over: '밤샘 불가', unknown: '미확인' }[state.tab] || '전체';
    const parts = [];
    if (state.model) parts.push(state.model + ' 추천');
    if (state.genre !== 'all') parts.push(qLabel[state.genre] || state.genre);
    parts.push(tabName);
    if (state.ott.size) parts.push(Array.from(state.ott).map(function (k) { return OTT_LABEL[k] || k; }).join('·'));
    if (q) parts.push("'" + state.query.trim() + "'");
    if (els.listStatus) els.listStatus.textContent = parts.join(' · ') + ' — ' + shown + '편 표시 중 (전체 ' + dramas.length + '편)';
    var moreBtn = byId('list-more');
    if (moreBtn) { moreBtn.hidden = !(state.limit && matched > shown); moreBtn.textContent = '더 보기 (' + shown + '/' + matched + '편)'; }
    if (els.listEmpty) els.listEmpty.hidden = shown !== 0;
    if (els.ottClear) els.ottClear.hidden = state.ott.size === 0;
  }

  /* ---------------- 내 목록 (localStorage) ---------------- */
  function markStorageBlocked() {
    state.storageOk = false;
    if (els.storageWarn) els.storageWarn.hidden = false;
  }
  /* 내 밤 프로필: 시작·기상·쉬는 시간·1화 길이를 저장해 재방문 시 적용 */
  function readProfile() {
    try {
      const raw = window.localStorage.getItem(PROFILE_KEY);
      if (!raw) return;
      const p = JSON.parse(raw);
      if (!p || typeof p !== 'object') return;
      if (isFinite(p.startMin)) state.startMin = clampStart(p.startMin);
      if ([360, 420, 480].indexOf(Number(p.wakeMin)) >= 0) state.wakeMin = Number(p.wakeMin);
      if ([0, 5, 10].indexOf(Number(p.breakMin)) >= 0) state.breakMin = Number(p.breakMin);
      if ([45, 50, 60, 70].indexOf(Number(p.epMin)) >= 0) state.epMin = Number(p.epMin);
    } catch (e) { markStorageBlocked(); }
  }
  function persistProfile() {
    if (!state.storageOk) return;
    try {
      window.localStorage.setItem(PROFILE_KEY, JSON.stringify({
        v: 1, startMin: state.startMin, wakeMin: state.wakeMin,
        breakMin: state.breakMin, epMin: state.epMin
      }));
    } catch (e) { markStorageBlocked(); }
  }
  function readSaved() {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return { items: Object.create(null) };
      const p = JSON.parse(raw);
      const items = Object.create(null);
      if (p && p.items && typeof p.items === 'object') {
        Object.keys(p.items).forEach(function (k) {
          if (!bySlug[k]) return;
          const it = p.items[k] || {};
          items[k] = { addedAt: Number(it.addedAt) || 0, watched: !!it.watched, progress: Math.max(0, Math.floor(Number(it.progress) || 0)) };
        });
      }
      return { items: items };
    } catch (e) { markStorageBlocked(); return { items: Object.create(null) }; }
  }
  function persistSaved() {
    if (!state.storageOk) return;
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ v: 1, savedAt: new Date().toISOString(), items: state.saved.items }));
    } catch (e) { markStorageBlocked(); }
  }
  function detailHref(slug) { return 'd/' + encodeURIComponent(slug) + '/'; }

  function toggleSaved(slug) {
    if (!bySlug[slug]) return;
    if (state.saved.items[slug]) delete state.saved.items[slug];
    else state.saved.items[slug] = { addedAt: Date.now(), watched: false, progress: 0 };
    persistSaved(); syncSaveButtons(); renderSaved();
  }
  function syncSaveButtons() {
    $$('.save-btn').forEach(function (b) {
      const on = !!state.saved.items[b.dataset.save];
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.textContent = b.id === 'btn-save-current' ? (on ? '내 목록에 담김' : '내 목록에 넣기') : (on ? '담김' : '내 목록에 담기');
    });
  }
  function renderSaved() {
    if (!els.savedList) return;
    const slugs = Object.keys(state.saved.items).sort(function (a, b) { return (state.saved.items[b].addedAt || 0) - (state.saved.items[a].addedAt || 0); });
    els.savedList.innerHTML = '';
    if (els.savedCount) els.savedCount.textContent = String(slugs.length);
    if (els.savedHeadingCount) els.savedHeadingCount.textContent = String(slugs.length);
    if (els.savedEmpty) els.savedEmpty.hidden = slugs.length !== 0;

    slugs.forEach(function (slug) {
      const d = bySlug[slug], it = state.saved.items[slug];
      const maxP = d.episodes != null ? d.episodes : 99;
      if (it.progress > maxP) it.progress = maxP;
      const li = document.createElement('li');
      li.className = 'saved-item'; li.dataset.slug = slug;

      const head = document.createElement('div'); head.className = 'si-head';
      const a = document.createElement('a'); a.className = 'si-name'; a.href = detailHref(slug); a.textContent = d.short_name;
      const meta = document.createElement('span'); meta.className = 'si-meta';
      meta.textContent = (d.episodes != null ? d.episodes + '부작' : '회차 미확인') + ' · ' +
        (d.episodes != null ? (isOvernight(d) ? '밤샘 가능' : '밤샘 불가') : '계산 불가');
      head.appendChild(a); head.appendChild(meta);

      const row = document.createElement('div'); row.className = 'si-row';
      const chkLabel = document.createElement('label'); chkLabel.className = 'chk';
      const chk = document.createElement('input'); chk.type = 'checkbox'; chk.checked = it.watched; chk.dataset.act = 'watched';
      chk.setAttribute('aria-label', d.short_name + ' 다 봤어요');
      chkLabel.appendChild(chk); chkLabel.appendChild(document.createTextNode(' 다 봤어요'));

      const prog = document.createElement('div'); prog.className = 'prog';
      const minus = document.createElement('button'); minus.type = 'button'; minus.className = 'prog-btn'; minus.dataset.act = 'minus';
      minus.setAttribute('aria-label', d.short_name + ' 본 화수 줄이기'); minus.textContent = '−'; minus.disabled = it.progress <= 0;
      const val = document.createElement('span'); val.className = 'prog-val';
      const strong = document.createElement('strong'); strong.textContent = String(it.progress);
      val.appendChild(strong); val.appendChild(document.createTextNode('화 봄'));
      const plus = document.createElement('button'); plus.type = 'button'; plus.className = 'prog-btn'; plus.dataset.act = 'plus';
      plus.setAttribute('aria-label', d.short_name + ' 본 화수 늘리기'); plus.textContent = '+'; plus.disabled = it.progress >= maxP;
      prog.appendChild(minus); prog.appendChild(val); prog.appendChild(plus);

      const rm = document.createElement('button'); rm.type = 'button'; rm.className = 'si-remove'; rm.dataset.act = 'remove'; rm.textContent = '빼기';

      row.appendChild(chkLabel); row.appendChild(prog); row.appendChild(rm);

      const note = document.createElement('p'); note.className = 'si-note';
      if (d.episodes != null) {
        note.textContent = it.progress >= d.episodes ? ('완주! ' + d.episodes + '화 모두 봤어요')
          : ('다음은 ' + (it.progress + 1) + '화 · ' + d.episodes + '화 중 ' + it.progress + '화 (' + Math.round(it.progress / d.episodes * 100) + '%)');
      } else {
        note.textContent = it.progress > 0 ? (it.progress + '화까지 기록 · 회차 미확인') : '회차 미확인 — 본 화수만 기록할 수 있어요';
      }

      li.appendChild(head); li.appendChild(row); li.appendChild(note);
      if (d.episodes != null) {
        const bar = document.createElement('div'); bar.className = 'prog-bar';
        const sp = document.createElement('span'); sp.style.width = Math.min(100, Math.round(it.progress / d.episodes * 100)) + '%';
        bar.appendChild(sp); li.appendChild(bar);
      }
      els.savedList.appendChild(li);
    });
  }

  /* ---------------- 장르 필터 · 선택 · 칩 · 탭 · 내비 ---------------- */
  function genrePool(genre) {
    if (genre === 'all') return dramas;
    return dramas.filter(function (d) { return d.questions.indexOf(genre) >= 0; });
  }
  function pickQuick(genre) {
    // build_site.py pick_quick 과 같은 규칙: 인기순 + 밤샘 가능작 최소 2개 보장
    const pool = genrePool(genre).filter(function (d) { return d.episodes != null; });
    pool.sort(function (a, b) {
      if (b.models_count !== a.models_count) return b.models_count - a.models_count;
      if (b.ai_mention_count !== a.ai_mention_count) return b.ai_mention_count - a.ai_mention_count;
      if (a.episodes !== b.episodes) return a.episodes - b.episodes;
      if ((b.mentions_4w_total || 0) !== (a.mentions_4w_total || 0)) return (b.mentions_4w_total || 0) - (a.mentions_4w_total || 0);
      return a.name < b.name ? -1 : (a.name > b.name ? 1 : 0);
    });
    const rank = Object.create(null);
    pool.forEach(function (d, i) { rank[d.slug] = i; });
    const picks = [];
    pool.forEach(function (d) {
      if (d.overnight_default && picks.length < 2) picks.push(d);
    });
    pool.forEach(function (d) {
      if (picks.length < 5 && picks.indexOf(d) < 0) picks.push(d);
    });
    picks.sort(function (a, b) { return rank[a.slug] - rank[b.slug]; });
    return picks.slice(0, 5);
  }
  function optionLabel(d) {
    if (d.episodes != null) {
      if (d.episodes_wiki != null) {
        if (d.manual_correction) return d.short_name + ' — ' + d.episodes + '부작 · 정정 총 ' + d.runtime_total_min + '분';
        if (d.runtime_min) return d.short_name + ' — ' + d.episodes + '부작 · 위키 ' + d.runtime_min + '분';
        return d.short_name + ' — ' + d.episodes + '부작 · 위키 표기(분량 미확인)';
      }
      return d.short_name + ' — ' + d.episodes + '부작 · AI 원문';
    }
    return d.short_name + ' — 회차 정보 미확인';
  }
  function rebuildSelect() {
    const pool = genrePool(state.genre);
    const wiki = pool.filter(function (d) { return d.episodes_wiki != null; });
    const ai = pool.filter(function (d) { return d.episodes_wiki == null && d.episodes_ai != null; });
    const unk = pool.filter(function (d) { return d.episodes == null; });
    els.select.innerHTML = '';
    function addGroup(label, items) {
      if (!items.length) return;
      const g = document.createElement('optgroup'); g.label = label + ' ' + items.length + '편';
      items.forEach(function (d) {
        const o = document.createElement('option');
        o.value = d.slug; o.textContent = optionLabel(d);
        if (d.slug === state.slug) o.selected = true;
        g.appendChild(o);
      });
      els.select.appendChild(g);
    }
    addGroup('위키 표기', wiki);
    addGroup('AI 원문만', ai);
    addGroup('미확인', unk);
  }
  function rebuildQuickChips() {
    if (!els.quick) return;
    els.quick.innerHTML = '';
    pickQuick(state.genre).forEach(function (d) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'chip quick-chip';
      b.dataset.slug = d.slug;
      b.setAttribute('aria-pressed', d.slug === state.slug ? 'true' : 'false');
      b.textContent = d.short_name + ' ' + d.episodes + '부작' + (d.overnight_default ? ' ●' : '');
      els.quick.appendChild(b);
    });
  }
  function updateQuickChips() {
    $$('.quick-chip').forEach(function (b) {
      b.setAttribute('aria-pressed', b.dataset.slug === state.slug ? 'true' : 'false');
    });
    if (els.select && els.select.value !== state.slug) els.select.value = state.slug;
  }
  function syncUrl() {
    try {
      const url = new URL(window.location.href);
      url.searchParams.set('d', state.slug);
      if (state.genre !== 'all') url.searchParams.set('g', state.genre); else url.searchParams.delete('g');
      window.history.replaceState(null, '', url.toString());
    } catch (e) { /* ignore */ }
  }
  function setSlug(slug, autoplay) {
    if (!bySlug[slug]) return;
    state.slug = slug;
    updateQuickChips();
    renderHero();
    refreshListDynamics();
    renderSaved();
    syncUrl();
    // 드라마를 바꾸면 시계가 바로 한 번 돌아 첫 화면에서 밤이 모자란지 체감된다.
    // prefers-reduced-motion이면 runSimulation이 애니메이션 없이 결과만 확정한다.
    if (autoplay) runSimulation();
  }
  function setGenre(genre) {
    if (genre !== 'all' && !qBySlug[genre]) return;
    state.genre = genre;
    els.genreChips.forEach(function (c) { c.setAttribute('aria-pressed', c.dataset.genre === genre ? 'true' : 'false'); });
    const pool = genrePool(genre);
    const inPool = pool.some(function (d) { return d.slug === state.slug; });
    if (!inPool) {
      const quick = pickQuick(genre);
      state.slug = quick.length ? quick[0].slug : (pool[0] ? pool[0].slug : state.slug);
    }
    rebuildSelect();
    rebuildQuickChips();
    renderHero();
    refreshListDynamics();
    renderSaved();
    applyFilters();
    syncUrl();
    if (!inPool) runSimulation();
  }
  function setActiveNav(target) {
    $$('.tabbar a, .topnav a').forEach(function (a) { a.classList.toggle('is-active', a === target); });
  }

  function bindEvents() {
    els.select.addEventListener('change', function () { setSlug(els.select.value, true); });

    if (els.dramaSearch && els.dramaSearchResults) {
      const hideSearchResults = function () {
        els.dramaSearchResults.hidden = true;
        els.dramaSearchResults.innerHTML = '';
      };
      const pickSearchResult = function (slug) {
        hideSearchResults();
        els.dramaSearch.value = '';
        if (els.select) els.select.value = slug;
        setSlug(slug, true);
      };
      els.dramaSearch.addEventListener('input', function () {
        const q = els.dramaSearch.value.trim().toLowerCase();
        if (!q) { hideSearchResults(); return; }
        const hits = dramas.filter(function (d) {
          if (d.name.toLowerCase().indexOf(q) >= 0 || d.short_name.toLowerCase().indexOf(q) >= 0) return true;
          return (d.aliases || []).some(function (a) { return String(a).toLowerCase().indexOf(q) >= 0; });
        }).slice(0, 8);
        els.dramaSearchResults.innerHTML = '';
        if (!hits.length) {
          const li = document.createElement('li');
          li.className = 'search-empty';
          li.textContent = '찾는 드라마가 없어요';
          els.dramaSearchResults.appendChild(li);
        } else {
          hits.forEach(function (d) {
            const li = document.createElement('li');
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'search-hit';
            b.dataset.slug = d.slug;
            b.textContent = d.short_name + (d.episodes != null ? ' · ' + d.episodes + '부작' : ' · 회차 미확인');
            li.appendChild(b);
            els.dramaSearchResults.appendChild(li);
          });
        }
        els.dramaSearchResults.hidden = false;
      });
      els.dramaSearchResults.addEventListener('click', function (ev) {
        const b = ev.target.closest('.search-hit');
        if (b && b.dataset.slug) pickSearchResult(b.dataset.slug);
      });
      els.dramaSearch.addEventListener('keydown', function (ev) {
        if (ev.key === 'Enter') {
          const first = els.dramaSearchResults.querySelector('.search-hit');
          if (first) { ev.preventDefault(); pickSearchResult(first.dataset.slug); }
        } else if (ev.key === 'Escape') {
          hideSearchResults();
        }
      });
      document.addEventListener('click', function (ev) {
        if (!ev.target.closest('.picker-search')) hideSearchResults();
      });
    }

    if (els.quick) {
      els.quick.addEventListener('click', function (ev) {
        const b = ev.target.closest('.quick-chip');
        if (b && b.dataset.slug) setSlug(b.dataset.slug, true);
      });
    }

    els.genreChips.forEach(function (c) {
      c.addEventListener('click', function () { state.limit = 0; setGenre(c.dataset.genre); });
    });

    els.runBtn.addEventListener('click', function () {
      if (els.runBtn.disabled) return;
      runSimulation();
    });

    if (els.startRange) {
      els.startRange.addEventListener('input', function () {
        state.startMin = clampStart(els.startRange.value);
        if (els.startOut) els.startOut.textContent = fmtClock(state.startMin);
        persistProfile(); renderHero(); refreshListDynamics(); renderSaved(); applyFilters();
      });
    }
    if (els.runtimeToggle) {
      els.runtimeToggle.addEventListener('click', function () {
        const d = bySlug[state.slug];
        if (!d || !d.runtime_min) return;
        state.runtimeMode = state.runtimeMode === 'wiki' ? 'manual' : 'wiki';
        renderHero(); refreshListDynamics(); renderSaved(); applyFilters();
      });
    }
    els.epMinRadios.forEach(function (r) {
      r.addEventListener('change', function () {
        if (!r.checked) return;
        state.epMin = Number(r.value) || 60;
        state.runtimeMode = 'manual';
        persistProfile(); renderHero(); refreshListDynamics(); renderSaved(); applyFilters();
      });
    });
    els.breakRadios.forEach(function (r) {
      r.addEventListener('change', function () {
        if (!r.checked) return;
        state.breakMin = Number(r.value) || 0;
        persistProfile(); renderHero(); refreshListDynamics(); renderSaved(); applyFilters();
      });
    });

    els.wakeRadios.forEach(function (r) {
      r.addEventListener('change', function () {
        if (!r.checked) return;
        state.wakeMin = Number(r.value) || 420;
        persistProfile(); renderHero(); refreshListDynamics(); renderSaved(); applyFilters();
      });
    });

    if (navigator.share && navigator.canShare) els.btnCard.textContent = '밤의 영수증 공유';
    els.btnCard.addEventListener('click', downloadCard);
    els.btnIcs.addEventListener('click', downloadIcs);
    if (els.btnPossible) {
      els.btnPossible.addEventListener('click', function () {
        state.tab = 'possible';
        applyFilters();
        const list = byId('list');
        if (list) list.scrollIntoView({ behavior: (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) ? 'auto' : 'smooth' });
      });
    }

    els.tabs.forEach(function (t) {
      t.addEventListener('click', function () { state.limit = 0; state.tab = t.dataset.tab; applyFilters(); });
    });

    els.ottChips.forEach(function (c) {
      c.addEventListener('click', function () {
        const k = c.dataset.ott;
        if (state.ott.has(k)) state.ott.delete(k); else state.ott.add(k);
        c.setAttribute('aria-pressed', state.ott.has(k) ? 'true' : 'false');
        applyFilters();
      });
    });
    if (els.ottClear) {
      els.ottClear.addEventListener('click', function () {
        state.ott.clear();
        els.ottChips.forEach(function (c) { c.setAttribute('aria-pressed', 'false'); });
        applyFilters();
      });
    }
    if (els.search) {
      els.search.addEventListener('input', function () { state.limit = 0; state.query = els.search.value; applyFilters(); });
    }
    $$('.g-model-btn').forEach(function (b) {
      b.addEventListener('click', function () {
        state.model = state.model === b.dataset.model ? null : b.dataset.model;
        $$('.g-model-btn').forEach(function (x) { x.classList.toggle('is-active', x.dataset.model === state.model); });
        applyFilters();
        const list = byId('list');
        if (list) list.scrollIntoView({ behavior: 'smooth' });
      });
    });
    const listReset = byId('list-reset');
    if (listReset) {
      listReset.addEventListener('click', function () {
        state.query = ''; if (els.search) els.search.value = '';
        state.genre = 'all'; state.tab = 'all'; state.model = null; if (state.ott) state.ott.clear();
        applyFilters();
      });
    }

    document.addEventListener('click', function (ev) {
      const saveBtn = ev.target.closest('.save-btn');
      if (saveBtn) { toggleSaved(saveBtn.dataset.save); return; }
      const tabLink = ev.target.closest('[data-tab-link]');
      if (tabLink) {
        state.tab = tabLink.dataset.tabLink;
        applyFilters();
        setActiveNav(tabLink);
        return;
      }
      const nav = ev.target.closest('.tabbar a, .topnav a');
      if (nav && !nav.hasAttribute('data-tab-link')) {
        setActiveNav(nav);
        if (nav.getAttribute('href') === '#list') { state.tab = 'all'; applyFilters(); }
      }
    });

    if (els.savedList) {
      els.savedList.addEventListener('click', function (ev) {
        const btn = ev.target.closest('[data-act]');
        if (!btn) return;
        const li = btn.closest('.saved-item'); if (!li) return;
        const slug = li.dataset.slug; const d = bySlug[slug]; const it = state.saved.items[slug];
        if (!d || !it) return;
        const act = btn.dataset.act;
        const maxP = d.episodes != null ? d.episodes : 99;
        if (act === 'minus') {
          it.progress = Math.max(0, it.progress - 1);
          if (d.episodes != null && it.progress < d.episodes) it.watched = false;
        } else if (act === 'plus') {
          it.progress = Math.min(maxP, it.progress + 1);
          if (d.episodes != null && it.progress >= d.episodes) it.watched = true;
        } else if (act === 'remove') {
          delete state.saved.items[slug];
        } else { return; }
        persistSaved(); renderSaved(); syncSaveButtons();
      });
      els.savedList.addEventListener('change', function (ev) {
        const chk = ev.target.closest('[data-act="watched"]');
        if (!chk) return;
        const li = chk.closest('.saved-item'); if (!li) return;
        const slug = li.dataset.slug; const d = bySlug[slug]; const it = state.saved.items[slug];
        if (!d || !it) return;
        it.watched = chk.checked;
        if (chk.checked && d.episodes != null) it.progress = d.episodes;
        persistSaved(); renderSaved();
      });
    }
  }


  /* ---------------- 같이 밤새기 링크 ---------------- */
  let together = null;
  function togetherUrl() {
    const u = new URL(window.location.href);
    u.search = '';
    u.searchParams.set('d', state.slug);
    u.searchParams.set('together', String(Date.now()));
    return u.toString();
  }
  function renderTogether() {
    const box = byId('together-banner');
    if (!box || !together) return;
    const d = bySlug[together.slug];
    if (!d || d.episodes == null) { box.hidden = true; return; }
    const res = computeResult(d, state.startMin, state.epMin, state.breakMin, state.runtimeMode === 'wiki');
    const total = res ? res.total : totalMinutes(d.episodes, 60, 0);
    const elapsed = Math.max(0, Math.floor((Date.now() - together.startTs) / 60000));
    const pct = Math.min(100, Math.round(elapsed / total * 100));
    const end = new Date(together.startTs + total * 60000);
    const endTxt = pad2(end.getHours()) + ':' + pad2(end.getMinutes());
    const ep = Math.min(d.episodes, Math.floor(elapsed / (total / d.episodes)) + 1);
    box.hidden = false;
    box.textContent = elapsed >= total
      ? '같이 밤새기 · 「' + d.name + '」 완주 시각(' + endTxt + ')이 지났어요. 같은 밤을 보냈네요.'
      : '같이 밤새기 · 「' + d.name + '」 ' + ep + '화쯤 · 진행률 ' + pct + '% · 같은 시작 시각 기준 완주 ' + endTxt;
  }
  function shareTogether() {
    const d = bySlug[state.slug];
    const url = togetherUrl();
    const text = '같이 밤새요 — 「' + (d ? d.name : '한 밤') + '」 같은 시각에 시작해 같은 시계로 봐요.';
    if (navigator.share) {
      navigator.share({ title: '한 밤 — 같이 밤새기', text: text, url: url }).catch(function () {});
    } else if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(function () {
        if (els.actionMsg) els.actionMsg.textContent = '같이 밤새기 링크를 복사했어요.';
      }).catch(function () { if (els.actionMsg) els.actionMsg.textContent = url; });
    } else if (els.actionMsg) { els.actionMsg.textContent = url; }
  }

  /* ---------------- 초기화 ---------------- */
  function init() {
    try {
      const p = new URLSearchParams(window.location.search);
      const qd = p.get('d');
      if (qd && bySlug[qd]) state.slug = qd;
      const qt = Number(p.get('together'));
      if (qd && bySlug[qd] && qt > 0) together = { slug: qd, startTs: qt };
      const qg = p.get('g');
      if (qg && (qg === 'all' || qBySlug[qg])) state.genre = qg;
    } catch (e) { /* ignore */ }

    $$('.card').forEach(function (c) { if (c.dataset.slug) cardsBySlug[c.dataset.slug] = c; });

    state.saved = readSaved();
    readProfile();
    els.wakeRadios.forEach(function (r) { r.checked = Number(r.value) === state.wakeMin; });
    els.breakRadios.forEach(function (r) { r.checked = Number(r.value) === state.breakMin; });
    els.epMinRadios.forEach(function (r) { r.checked = Number(r.value) === state.epMin; });
    window.setInterval(updateNowLine, 60000);

    if (els.startRange) els.startRange.value = String(state.startMin);
    if (els.startOut) els.startOut.textContent = fmtClock(state.startMin);

    rebuildSelect();
    rebuildQuickChips();
    bindEvents();
    updateQuickChips();
    renderHero();
    refreshListDynamics();
    applyFilters();
    syncSaveButtons();
    renderSaved();
    const btnTogether = byId('btn-together');
    if (btnTogether) btnTogether.addEventListener('click', shareTogether);
    renderTogether();
    if (together) window.setInterval(renderTogether, 30000);
  }

  /* 테스트·미리보기용 훅 (동작에는 영향 없음) */
  window.__hanbam = {
    state: state,
    computeResult: function () { return computeResult(bySlug[state.slug], state.startMin, state.epMin, state.breakMin, state.runtimeMode === 'wiki'); },
    run: runSimulation,
    buildIcs: function () { return buildIcs(bySlug[state.slug], computeResult(bySlug[state.slug], state.startMin, state.epMin, state.breakMin, state.runtimeMode === 'wiki')); },
    cardLines: function () { return cardLines(bySlug[state.slug], computeResult(bySlug[state.slug], state.startMin, state.epMin, state.breakMin, state.runtimeMode === 'wiki')); },
    setSlug: setSlug,
    setGenre: setGenre,
    pickQuick: pickQuick,
    previewAt: function (absMin, epIdx) {
      const d = bySlug[state.slug];
      if (!d || d.episodes == null) return false;
      if (state.raf) { cancelAnimationFrame(state.raf); state.raf = 0; }
      state.running = false;
      document.body.dataset.sim = 'preview';
      els.result.classList.remove('is-pending', 'is-stamped');
      els.runBtn.disabled = false; els.runBtn.classList.remove('is-running');
      els.runLabel.textContent = '밤새 ▶'; els.runSub.textContent = '시계 돌리기';
      buildStrip(d.episodes);
      setView(absMin, epIdx == null ? 1 : epIdx, '미리보기');
      setEpLine(epIdx == null ? 1 : epIdx, d.episodes, '미리보기');
      return true;
    }
  };

  var moreBtn0 = byId('list-more');
  if (moreBtn0) moreBtn0.addEventListener('click', function () { state.limit = (state.limit || 24) + 48; applyFilters(); });
  init();
})();

(function () {
  var ticking = false;
  function update() {
    var max = document.documentElement.scrollHeight - window.innerHeight;
    var ratio = max > 0 ? Math.min(1, window.scrollY / max) : 0;
    document.body.style.setProperty('--night-progress', String(ratio));
    ticking = false;
  }
  window.addEventListener('scroll', function () {
    if (!ticking) { ticking = true; window.requestAnimationFrame(update); }
  }, { passive: true });
  update();
})();
