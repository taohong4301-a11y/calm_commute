/* Calm Commute Tokyo - front end.
   Vanilla JS on purpose: no build step, so deploying is copy + run.

   Design rules carried over from the mockup and the accessibility brief:
     - a load value never appears as colour alone; it always has a word
     - the layout does not reorder between answers
     - nothing animates except a 120ms fade, and that is disabled for
       prefers-reduced-motion
     - every control is at least 44px                                      */

const $ = (id) => document.getElementById(id);

// A stable per-browser id so the feedback loop can learn a profile without
// asking anyone to make an account.
const USER = (() => {
  let u = null;
  try { u = localStorage.getItem('cc_user'); } catch (e) { /* private mode */ }
  if (!u) {
    u = 'u-' + Math.random().toString(36).slice(2, 10);
    try { localStorage.setItem('cc_user', u); } catch (e) { /* ignore */ }
  }
  return u;
})();

const STR = {
  en: {
    title: 'Calm Commute',
    tag: 'Not the fastest route. The calmest one that still gets you there.',
    placeholder: 'Say or type where you need to go…',
    profHead: 'My sensory profile',
    profHint: "Move a slider only if it helps. Plans update next time you ask.",
    noise: 'Noise', crowd: 'Crowds', seat: 'Needing a seat',
    unc: 'Delays and surprises', lambda: "Extra minutes I'd trade for calm",
    empty: 'Ask for a trip and your plan appears here.',
    planTitle: 'Your calm plan',
    chartHead: 'Sensory load by departure time', chartSub: 'for your profile',
    breakHead: 'What makes up this load',
    tlHead: 'Door to destination',
    fbHead: 'How was this trip?',
    low: 'Low', medium: 'Medium', high: 'High', pick: 'Your pick',
    thinking: 'Working out your options…',
    examples: [
      'Otemachi by 10:00, and a pharmacy. Loud trains are hard for me.',
      'From Shinjuku to Kudanshita by 8:45, crowds are really hard',
      'Nishi-funabashi to Otemachi by 9:00, I need a seat',
    ],
    fb: { fine: 'That was fine', too_loud: 'Too loud', too_crowded: 'Too crowded',
          no_seat: 'No seat', delays_hurt: 'Delays were hard', too_slow: 'Too slow' },
    intro: "Tell me where you need to be and by when. I'll find the calmest way that still gets you there — and show you what it costs in time.",
    optionsLead: (o, d, t) => `From ${o} to ${d}, arriving before ${t}, here are 3 options. Tap one to see the trade-off.`,
    crowd_m: 'Crowding', noise_m: 'Noise', xfer_m: 'Transfers', delay_m: 'Delay risk',
    seatpen_m: 'No seat',
  },
  zh: {
    title: '静行东京',
    tag: '不是最快的路线，而是时间内赶得上的、最安静的那条。',
    placeholder: '说出或输入你要去哪里…',
    profHead: '我的感官设置',
    profHint: '只调你需要的。下次查询即生效。',
    noise: '噪音', crowd: '拥挤', seat: '需要座位',
    unc: '延误和意外', lambda: '为安静愿意多花的时间（分钟）',
    empty: '告诉我你要去哪，方案会显示在这里。',
    planTitle: '你的安静行程',
    chartHead: '各出发时刻的感官负荷', chartSub: '按你的设置计算',
    breakHead: '负荷构成',
    tlHead: '从家到目的地',
    fbHead: '这趟出行怎么样？',
    low: '低', medium: '中', high: '高', pick: '当前选择',
    thinking: '正在计算方案…',
    examples: [
      '明天大手町10点前到，电车太吵我受不了，还要去趟药店',
      '从新宿到九段下，8点45前到，很怕挤',
      '西船橋到大手町，9点前到，我想有座位',
    ],
    fb: { fine: '还不错', too_loud: '太吵了', too_crowded: '太挤了',
          no_seat: '没坐到', delays_hurt: '延误很难受', too_slow: '太慢了' },
    intro: '告诉我你要去哪、几点前到。我会找出时间内赶得上的最安静走法，并告诉你它要多花多少时间。',
    optionsLead: (o, d, t) => `从${o}到${d}，${t} 前到达，这是 3 个方案。点一个看具体差别。`,
    crowd_m: '拥挤', noise_m: '噪音', xfer_m: '换乘', delay_m: '延误风险',
    seatpen_m: '没有座位',
  },
  ja: {
    title: 'カームコミュート',
    tag: '最速ではなく、時間内に着ける一番静かなルートを。',
    placeholder: '行き先と時間を話すか入力してください…',
    profHead: '感覚プロフィール',
    profHint: '必要なものだけ動かしてください。次の検索から反映されます。',
    noise: '音', crowd: '混雑', seat: '座席の必要度',
    unc: '遅延・予定外のこと', lambda: '静けさのために足せる時間（分）',
    empty: '行き先を聞かせてください。ここにプランが出ます。',
    planTitle: '静かなプラン',
    chartHead: '出発時刻ごとの感覚負荷', chartSub: 'あなたの設定で',
    breakHead: '負荷の内訳',
    tlHead: '家から目的地まで',
    fbHead: '今回の移動はどうでしたか？',
    low: '低', medium: '中', high: '高', pick: '選択中',
    thinking: '選択肢を計算しています…',
    examples: [
      '明日、大手町に10時までに着きたい。うるさい電車がつらいです。薬局にも寄りたい。',
      '新宿から九段下へ8時45分までに。混雑がとてもつらい',
      '西船橋から大手町へ9時までに。座りたいです',
    ],
    fb: { fine: '問題なかった', too_loud: 'うるさすぎた', too_crowded: '混みすぎた',
          no_seat: '座れなかった', delays_hurt: '遅延がつらかった', too_slow: '時間がかかりすぎた' },
    intro: '行き先と到着時刻を教えてください。時間内に着ける一番静かな行き方と、その時間差をお見せします。',
    optionsLead: (o, d, t) => `${o}から${d}へ、${t}までに着く3つの案です。タップすると差がわかります。`,
    crowd_m: '混雑', noise_m: '音', xfer_m: '乗り換え', delay_m: '遅延リスク',
    seatpen_m: '座れない',
  },
};

let LANG = 'en';
let LAST = null;        // last plan response
let LAST_QUERY = '';    // so a language switch can re-ask in the new language
let CONTEXT = null;     // last plan's parameters, so follow-ups mean something
let SELECTED = 'calmest';
let STATUS = null;

const t = () => STR[LANG];

/* ----------------------------------------------------------------- profile */
function readProfile() {
  return {
    noise: $('sNoise').value / 100,
    crowd: $('sCrowd').value / 100,
    seat_need: $('sSeat').value / 100,
    unpredictability: $('sUnc').value / 100,
    lambda_minutes: Number($('sLambda').value),
    language: LANG,
  };
}

const BANDS = {
  en: ['very sensitive', 'sensitive', 'not sensitive'],
  ja: ['とても敏感', '敏感', '気にならない'],
  zh: ['非常敏感', '比较敏感', '不太在意'],
};

function bandWord(v) {
  const b = BANDS[LANG] || BANDS.en;
  if (v >= 0.75) return b[0];
  if (v >= 0.45) return b[1];
  return b[2];
}

function renderChips() {
  const p = readProfile();
  const chips = [
    `${t().noise}: ${bandWord(p.noise)}`,
    `${t().crowd}: ${bandWord(p.crowd)}`,
  ];
  const L = (en, ja, zh) => (LANG === 'ja' ? ja : LANG === 'zh' ? zh : en);
  if (p.seat_need >= 0.5) chips.push(L('Needs a seat', '座席が必要', '需要座位'));
  if (p.unpredictability >= 0.7) chips.push(L('Delays are hard', '遅延がつらい', '延误很难受'));
  chips.push(`${p.lambda_minutes} ${L('min trade', '分まで許容', '分钟可接受')}`);
  $('chipRow').innerHTML = chips.map((c) => `<span class="chip">${esc(c)}</span>`).join('');

  $('vNoise').textContent = bandWord(p.noise);
  $('vCrowd').textContent = bandWord(p.crowd);
  $('vSeat').textContent = bandWord(p.seat_need);
  $('vUnc').textContent = bandWord(p.unpredictability);
  $('vLambda').textContent = p.lambda_minutes + (LANG === 'en' ? ' min' : ' 分');

  try { localStorage.setItem('cc_profile', JSON.stringify(p)); } catch (e) { /* ignore */ }
}

function restoreProfile() {
  let p = null;
  try { p = JSON.parse(localStorage.getItem('cc_profile') || 'null'); } catch (e) { p = null; }
  if (!p) return;
  if (typeof p.noise === 'number') $('sNoise').value = Math.round(p.noise * 100);
  if (typeof p.crowd === 'number') $('sCrowd').value = Math.round(p.crowd * 100);
  if (typeof p.seat_need === 'number') $('sSeat').value = Math.round(p.seat_need * 100);
  if (typeof p.unpredictability === 'number') $('sUnc').value = Math.round(p.unpredictability * 100);
  if (typeof p.lambda_minutes === 'number') $('sLambda').value = p.lambda_minutes;
}

/* -------------------------------------------------------------------- i18n */
function applyLang() {
  const s = t();
  $('appTitle').textContent = s.title;
  $('appTag').textContent = s.tag;
  $('ask').placeholder = s.placeholder;
  $('profHead').textContent = s.profHead;
  $('profHint').textContent = s.profHint;
  $('lblNoise').textContent = s.noise;
  $('lblCrowd').textContent = s.crowd;
  $('lblSeat').textContent = s.seat;
  $('lblUnc').textContent = s.unc;
  $('lblLambda').textContent = s.lambda;
  $('emptyText').textContent = s.empty;
  $('planTitle').textContent = s.planTitle;
  $('chartHead').textContent = s.chartHead;
  $('chartSub').textContent = s.chartSub;
  $('breakHead').textContent = s.breakHead;
  $('tlHead').textContent = s.tlHead;
  $('fbHead').textContent = s.fbHead;
  $('langEn').setAttribute('aria-pressed', String(LANG === 'en'));
  $('langJa').setAttribute('aria-pressed', String(LANG === 'ja'));
  if ($('langZh')) $('langZh').setAttribute('aria-pressed', String(LANG === 'zh'));
  document.documentElement.lang = LANG;
  renderExamples();
  renderChips();
  renderFeedback();
  renderLegend();
  renderFoot();
  if (LAST && LAST.ok) renderPlan(LAST);
}

function renderExamples() {
  $('examples').innerHTML = t().examples
    .map((x, i) => `<button class="pill" type="button" data-ex="${i}">${esc(short(x))}</button>`).join('');
  $('examples').querySelectorAll('[data-ex]').forEach((b) => {
    b.addEventListener('click', () => {
      const full = t().examples[Number(b.dataset.ex)];
      $('ask').value = full;
      submit(full);
    });
  });
}

const short = (x) => (x.length > 46 ? x.slice(0, 44) + '…' : x);
const esc = (s) => String(s == null ? '' : s)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

/* -------------------------------------------------------------------- chat */
function addMsg(who, html, cls) {
  const d = document.createElement('div');
  d.className = 'msg ' + who + (cls ? ' ' + cls : '') + ' fade';
  d.innerHTML = html;
  $('chat').appendChild(d);
  $('chat').scrollTop = $('chat').scrollHeight;
  return d;
}

function renderOptions(res) {
  const wrap = document.createElement('div');
  wrap.className = 'options fade';
  wrap.innerHTML = res.options.map((o) => `
    <button class="option" type="button" data-key="${esc(o.key)}"
            aria-pressed="${o.key === SELECTED}">
      <span class="top">
        <span class="tag">${esc(o.tag)}</span>
        <span class="badge ${esc(o.load_band)}">${esc(t()[o.load_band] || o.load_label)}</span>
      </span>
      <span class="times">
        <span class="depart">${esc(o.depart)}</span>
        <span class="arrive">${LANG === 'en' ? 'arrive' : '到'} ${esc(o.arrive)} · ${o.minutes}${LANG === 'en' ? ' min' : '分'}</span>
      </span>
      <span class="detail">${esc(o.detail)}</span>
    </button>`).join('');
  $('chat').appendChild(wrap);
  wrap.querySelectorAll('.option').forEach((b) => {
    b.addEventListener('click', () => {
      SELECTED = b.dataset.key;
      wrap.querySelectorAll('.option').forEach((x) =>
        x.setAttribute('aria-pressed', String(x.dataset.key === SELECTED)));
      const o = LAST.options.find((x) => x.key === SELECTED);
      if (o) addMsg('bot', `<strong>${esc(o.tag)}</strong><br>${esc(o.note)}`);
      renderPlan(LAST);
    });
  });
  $('chat').scrollTop = $('chat').scrollHeight;
}

/* --------------------------------------------------------------- trip plan */
function selectedOption(res) {
  return res.options.find((o) => o.key === SELECTED) || res.options[0];
}

function renderPlan(res) {
  if (!res || !res.ok || !res.options.length) return;
  $('planEmpty').hidden = true;
  $('planBody').hidden = false;

  const o = selectedOption(res);
  const dl = new Date(res.deadline);
  const dlTxt = dl.getHours() + ':' + String(dl.getMinutes()).padStart(2, '0');
  const cjk = (LANG === 'ja' || LANG === 'zh');
  const oName = (cjk && res.origin.ja) ? res.origin.ja : res.origin.en.toUpperCase();
  const dName = (cjk && res.destination.ja) ? res.destination.ja : res.destination.en.toUpperCase();
  $('planKicker').textContent =
      LANG === 'ja' ? `${oName} → ${dName} · ${dlTxt}までに到着`
    : LANG === 'zh' ? `${oName} → ${dName} · ${dlTxt} 前到达`
    : `${oName} → ${dName} · BY ${dlTxt}`;
  $('planTitle').textContent = t().planTitle;

  renderChart(res, o);
  renderMeters(o);
  renderTimeline(res, o);
  renderAlert(res, o);
  renderFoot();
}

function renderChart(res, picked) {
  const bars = res.chart.bars || [];
  const host = $('bars');
  if (!bars.length) { host.innerHTML = ''; return; }
  const vals = bars.map((b) => b.percent);
  const lo = Math.max(0, Math.min(...vals) - 5);
  const hi = Math.max(...vals) + 5;
  const span = Math.max(1, hi - lo);
  host.innerHTML = bars.map((b) => {
    const isPick = b.time === picked.depart;
    const h = Math.max(8, Math.round(((b.percent - lo) / span) * 100));
    const word = t()[b.band];
    return `<button class="barwrap" type="button" data-iso="${esc(b.time_iso)}"
              data-time="${esc(b.time)}" data-arrive="${esc(b.arrive)}"
              data-pct="${b.percent}" data-word="${esc(word)}"
              aria-pressed="${isPick}"
              title="${esc(b.time)} · ${esc(word)} ${b.percent}% · ${LANG === 'ja' ? '着' : 'arrive'} ${esc(b.arrive)}">
              <span class="sr">${esc(b.time)}, ${esc(word)}, ${b.percent} percent, arrive ${esc(b.arrive)}</span>
              <span class="bar ${esc(b.band)}" style="height:${h}%"></span>
            </button>`;
  }).join('');

  host.querySelectorAll('.barwrap').forEach((btn) => {
    btn.addEventListener('click', () => {
      host.querySelectorAll('.barwrap').forEach((b) => b.setAttribute('aria-pressed', 'false'));
      btn.setAttribute('aria-pressed', 'true');
      const arrWord = LANG === 'ja' ? '着' : LANG === 'zh' ? '到达' : 'arrive';
      $('chartSub').textContent =
        `${btn.dataset.time} → ${arrWord} ${btn.dataset.arrive} · ${btn.dataset.word} (${btn.dataset.pct}%)`;
    });
  });

  const step = Math.max(1, Math.floor(bars.length / 5));
  const ticks = bars.filter((_, i) => i % step === 0);
  $('axis').innerHTML = ticks.map((b) => `<span>${esc(b.time)}</span>`).join('');
  renderLegend();
}

function renderLegend() {
  const s = t();
  $('legend').innerHTML = `
    <span><i class="swatch low"></i>${esc(s.low)}</span>
    <span><i class="swatch medium"></i>${esc(s.medium)}</span>
    <span><i class="swatch high"></i>${esc(s.high)}</span>
    <span><i class="swatch pick"></i>${esc(s.pick)}</span>`;
}

function renderMeters(o) {
  const c = o.components || {};
  const rows = [
    [t().crowd_m, c.crowd],
    [t().noise_m, c.noise],
    [t().xfer_m, c.transfers],
    [t().delay_m, c.delay_risk],
  ];
  if (c.seat_penalty > 0.01) rows.push([t().seatpen_m, c.seat_penalty]);
  const overall = LANG === 'ja' ? '総合' : LANG === 'zh' ? '总体' : 'overall';
  $('breakSub').textContent = `${overall} ${Math.round(o.load * 100)}% · ${esc(t()[o.load_band])}`;
  $('meters').innerHTML = rows.map(([name, v]) => {
    const pct = Math.round((v || 0) * 100);
    return `<div class="meter">
      <span class="name">${esc(name)}</span>
      <span class="track"><span class="fill" style="width:${Math.min(100, pct)}%"></span></span>
      <span class="num">${pct}%</span>
    </div>`;
  }).join('');
}

function renderTimeline(res, o) {
  const steps = res.timeline || [];
  $('timeline').innerHTML = steps.map((s) => `
    <div class="step">
      <span class="t">${esc(s.time || '')}</span>
      <span class="dot" aria-hidden="true"></span>
      <span class="body"><h4>${esc(s.title)}</h4><p>${esc(s.note)}</p></span>
    </div>`).join('');
}

function renderAlert(res, o) {
  const live = (res.alerts || []).filter((a) => a && (a.en || a.ja));
  let txt = '';
  if (live.length) {
    txt = live.map((a) => (LANG === 'ja' ? (a.ja || a.en) : (a.en || a.ja))).join(' · ');
  } else if (o && o.components && o.components.delay_risk >= 0.18) {
    txt = LANG === 'ja'
      ? `この路線は他社との直通運転があり、遅延の影響を受けやすいです（リスク ${Math.round(o.components.delay_risk * 100)}%）。少し早めに出ると安心です。`
      : `This route carries a higher delay risk (${Math.round(o.components.delay_risk * 100)}%) because the line runs through to other operators. Leaving a few minutes earlier gives you a buffer.`;
  } else if (!(STATUS && STATUS.data && STATUS.data.live_odpt)) {
    txt = LANG === 'ja'
      ? 'ライブの遅延情報はODPTキーを設定すると有効になります。いまは路線ごとの推定値です。'
      : 'Live disruption alerts switch on when an ODPT key is set. Right now delay risk is a per-line estimate.';
  }
  $('alertCard').hidden = !txt;
  $('alertText').textContent = txt;
}

/* ---------------------------------------------------------------- feedback */
function renderFeedback() {
  const fb = t().fb;
  $('fbRow').innerHTML = Object.keys(fb)
    .map((k) => `<button class="pill" type="button" data-fb="${k}">${esc(fb[k])}</button>`).join('');
  $('fbRow').querySelectorAll('[data-fb]').forEach((b) => {
    b.addEventListener('click', async () => {
      b.disabled = true;
      try {
        const r = await fetch('/api/feedback', {
          method: 'POST', headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ user: USER, verdict: b.dataset.fb,
                                 option: SELECTED }),
        });
        const d = await r.json();
        if (d.ok && d.profile) {
          $('sNoise').value = Math.round(d.profile.noise * 100);
          $('sCrowd').value = Math.round(d.profile.crowd * 100);
          $('sSeat').value = Math.round(d.profile.seat_need * 100);
          $('sUnc').value = Math.round(d.profile.unpredictability * 100);
          $('sLambda').value = d.profile.lambda_minutes;
          renderChips();
          $('fbNote').textContent = LANG === 'ja'
            ? 'ありがとうございます。次のプランに反映します。'
            : "Thanks — your profile is updated and the next plan will reflect it.";
        }
      } catch (e) {
        $('fbNote').textContent = LANG === 'ja' ? '送信できませんでした。' : "Couldn't send that, sorry.";
      } finally {
        b.disabled = false;
      }
    });
  });
}

/* -------------------------------------------------------------------- foot */
function renderFoot() {
  if (!STATUS) { $('foot').textContent = ''; return; }
  const d = STATUS.data || {};
  const on = !!d.live_odpt;
  const dot = `<span class="statusdot ${on ? 'on' : 'off'}"></span>`;
  const head = on
    ? (LANG === 'ja' ? '<b>ODPTライブデータ使用中</b>' : '<b>Live ODPT data</b>')
    : (LANG === 'ja' ? '<b>デモデータ（ODPTキー未設定）</b>' : '<b>Demo data — no ODPT key set</b>');
  const lines = [
    `${dot}${head}`,
    `${LANG === 'ja' ? '路線網' : 'Network'}: ${esc(d.network_source || '')}`,
    `${LANG === 'ja' ? '時刻表' : 'Timetable'}: ${esc(d.timetable_source || '')}`,
    `${LANG === 'ja' ? '遅延' : 'Delays'}: ${esc(d.delay_source || '')}`,
    `${LANG === 'ja' ? '混雑' : 'Crowding'}: ${esc(d.crowding_source || '')}`,
    esc(d.attribution || ''),
  ];
  $('foot').innerHTML = lines.join('<br>');
}

/* ------------------------------------------------------------------ submit */
async function submit(text) {
  if (!text || !text.trim()) return;
  LAST_QUERY = text;
  addMsg('me', esc(text));
  $('ask').value = '';
  $('sendBtn').disabled = true;
  const thinking = addMsg('bot', esc(t().thinking));

  try {
    const r = await fetch('/api/plan', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ text, user: USER, profile: readProfile(), context: CONTEXT }),
    });
    const res = await r.json();
    thinking.remove();

    if (!res.ok) {
      addMsg('bot', esc(res.message || 'Something went wrong.'), 'err');
      return;
    }
    LAST = res;
    CONTEXT = res.context || CONTEXT;
    SELECTED = (res.options[0] && res.options[0].key) || 'calmest';
    // A follow-up gets a direct answer first, including "I could not do that".
    if (res.reply) addMsg('bot', esc(res.reply));
    const dl = new Date(res.deadline);
    const dlTxt = dl.getHours() + ':' + String(dl.getMinutes()).padStart(2, '0');
    const useJa = (LANG === 'ja' || LANG === 'zh');
    const oLead = (useJa && res.origin.ja) ? res.origin.ja : res.origin.en;
    const dLead = (useJa && res.destination.ja) ? res.destination.ja : res.destination.en;
    if (res.mode !== 'refine') addMsg('bot', esc(t().optionsLead(oLead, dLead, dlTxt)));
    if (res.lead && res.mode !== 'refine') addMsg('bot', esc(res.lead));
    renderOptions(res);
    const lead = res.options[0];
    if (lead && lead.note) addMsg('bot', `<strong>${esc(lead.note)}</strong>`);
    renderPlan(res);
  } catch (e) {
    thinking.remove();
    addMsg('bot', LANG === 'ja' ? 'サーバーに接続できませんでした。' : "Couldn't reach the server.", 'err');
  } finally {
    $('sendBtn').disabled = false;
    $('ask').focus();
  }
}

/* -------------------------------------------------------------------- boot */
function wire() {
  $('composer').addEventListener('submit', (e) => {
    e.preventDefault();
    submit($('ask').value);
  });

  $('profileBtn').addEventListener('click', () => {
    const p = $('profilePanel');
    p.hidden = !p.hidden;
    $('profileBtn').setAttribute('aria-expanded', String(!p.hidden));
  });

  ['sNoise', 'sCrowd', 'sSeat', 'sUnc', 'sLambda'].forEach((id) =>
    $(id).addEventListener('input', renderChips));

  const setLang = (l) => {
    if (LANG === l) return;
    LANG = l;
    CONTEXT = null;
    try { localStorage.setItem('cc_lang', l); } catch (e) { /* ignore */ }
    applyLang();
    // The plan text comes from the server in the chosen language, so re-ask
    // rather than leave half the page in the other one.
    if (LAST_QUERY) submit(LAST_QUERY);
  };
  $('langEn').addEventListener('click', () => setLang('en'));
  $('langJa').addEventListener('click', () => setLang('ja'));
  if ($('langZh')) $('langZh').addEventListener('click', () => setLang('zh'));

  // Voice input where the browser offers it; the button hides otherwise.
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) {
    $('micBtn').hidden = true;
  } else {
    let rec = null, listening = false;
    $('micBtn').addEventListener('click', () => {
      if (listening && rec) { rec.stop(); return; }
      rec = new SR();
      rec.lang = LANG === 'ja' ? 'ja-JP' : LANG === 'zh' ? 'zh-CN' : 'en-US';
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      rec.onresult = (ev) => {
        const said = ev.results[0][0].transcript;
        $('ask').value = said;
        submit(said);
      };
      rec.onend = () => { listening = false; $('micBtn').style.background = ''; };
      rec.onerror = () => { listening = false; $('micBtn').style.background = ''; };
      listening = true;
      $('micBtn').style.background = 'var(--chip-bg)';
      rec.start();
    });
  }
}

async function boot() {
  restoreProfile();
  wire();
  try {
    const r = await fetch('/api/status');
    STATUS = await r.json();
  } catch (e) { STATUS = null; }
  const saved = (() => { try { return localStorage.getItem('cc_lang'); } catch (e) { return null; } })();
  if (saved === 'ja' || saved === 'en' || saved === 'zh') LANG = saved;
  applyLang();
  addMsg('bot', esc(t().intro));
}

boot();
