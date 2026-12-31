'use strict';
// 競馬シミュレーターの画面。#/ で始まるハッシュで画面を切り替える。

const $ = (s) => document.querySelector(s);
const main = $('#main');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

async function get(ep, params = {}) {
  const q = new URLSearchParams(params).toString();
  const r = await fetch(`/api/${ep}${q ? '?' + q : ''}`);
  const j = await r.json();
  if (j && j.error) throw new Error(j.error);
  return j;
}
async function post(ep, body = {}) {
  const r = await fetch(`/api/${ep}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json();
  if (j && j.error) throw new Error(j.error);
  return j;
}

// ---- 表示の部品 ----
const fmtTime = (t) => {
  if (t == null) return '';
  const m = Math.floor(t / 60), s = t - m * 60;
  return m ? `${m}:${s.toFixed(1).padStart(4, '0')}` : s.toFixed(1);
};
const yen = (man) => (man == null ? '' : man >= 10000 ? `${Math.floor(man / 10000)}億${man % 10000 ? (man % 10000) + '万' : ''}円` : `${man}万円`);
const badge = (g) => (g ? `<span class="badge ${esc(g)}">${esc(g)}</span>` : '');
const horseLink = (id, name) => (id ? `<a href="#/horse/${id}">${esc(name)}</a>` : esc(name || ''));
const personLink = (id, name) => (id ? `<a class="p" href="#/person/${id}">${esc(name)}</a>` : esc(name || ''));
const raceLink = (id, name, grade) => (id ? `<a href="#/race/${id}">${badge(grade)}${esc(name)}</a>` : `${badge(grade)}${esc(name)}`);
const frame = (f) => `<span class="frame f${f}">${f}</span>`;
const finishText = (f, st) => (f ? f : esc(st || '-'));
const f1 = (v) => (v == null ? '' : Number(v).toFixed(1));
const dateShort = (d) => d.slice(2).replace(/-/g, '/');

// ---- 時間を進める ----
let polling = null;
async function refreshStatus() {
  try {
    const [s, sv] = await Promise.all([get('status'), get('saves')]);
    noWorld = !!s.no_world;
    const sn = $('#savename');
    sn.classList.toggle('hidden', !sv.current);
    sn.textContent = sv.current ? `セーブ: ${sv.current}` : '';
    document.querySelectorAll('.adv button[data-until], #adv-years').forEach((b) => { if (!polling) b.disabled = !!s.no_world; });
    if (s.no_world) {
      $('#date').textContent = 'セーブが開かれていません';
      return s;
    }
    $('#date').innerHTML = `${esc(s.label)} <span class="small" style="opacity:.8">(${esc(s.next)})</span>`;
    return s;
  } catch (e) { return null; }
}
async function advance(body) {
  try { await post('advance', body); } catch (e) { alert(e.message); return; }
  watchJob();
}
// 世界を作っている間は画面全体を覆い、操作できないようにする
function showCreating(job, pct) {
  let ov = $('#creating');
  if (!ov) {
    ov = document.createElement('div');
    ov.id = 'creating';
    ov.innerHTML = `<div class="box"><h2>新しい世界を作っています</h2>
      <p class="small">架空の祖先馬から30年分の前史を進めています。1分ほどお待ちください。</p>
      <div class="bar"><div></div></div><p class="pct"></p><pre class="log"></pre></div>`;
    document.body.appendChild(ov);
  }
  ov.querySelector('.bar > div').style.width = pct + '%';
  ov.querySelector('.pct').textContent = `${Math.round(pct)}%`;
  ov.querySelector('.log').textContent = (job.log || []).slice(-5).join(String.fromCharCode(10)) || '準備中…';
}
function hideCreating() {
  const ov = $('#creating');
  if (ov) ov.remove();
}

function watchJob() {
  $('#progress').classList.remove('hidden');
  $('#stop').classList.remove('hidden');
  document.querySelectorAll('.adv button[data-until], #adv-years').forEach((b) => (b.disabled = true));
  if (polling) clearInterval(polling);
  polling = setInterval(async () => {
    const { job } = await get('job');
    if (!job) return;
    const pct = job.total ? Math.min(100, (job.done / job.total) * 100) : 0;
    $('#progress-bar').style.width = pct + '%';
    if (job.kind === 'new') showCreating(job, pct);
    $('#progress-text').textContent = job.kind === 'new' ? (job.log.at(-1) || '世界を作成中…') : `${job.label || ''} (${job.done}/${job.total}週)`;
    if (job.finished) {
      clearInterval(polling); polling = null;
      if (job.kind === 'new') {
        hideCreating();
        if (!job.error) location.hash = '#/';
      }
      $('#progress').classList.add('hidden');
      $('#stop').classList.add('hidden');
      document.querySelectorAll('.adv button[data-until], #adv-years').forEach((b) => (b.disabled = false));
      if (job.error) alert('エラー: ' + job.error);
      await refreshStatus();
      route();
    }
  }, 700);
}
document.querySelectorAll('.adv button[data-until]').forEach((b) => b.addEventListener('click', () => advance({ until: b.dataset.until })));
$('#adv-years').addEventListener('click', async () => {
  const s = await get('status');
  const n = parseInt(prompt('何年進めますか?', '5'), 10);
  if (!n || n < 1) return;
  const weeks = (s.week > 0 ? 53 - s.week : 53) + (n - 1) * 53;
  advance({ weeks });
});
$('#stop').addEventListener('click', () => post('stop'));
$('#search-form').addEventListener('submit', (e) => { e.preventDefault(); location.hash = `#/search/${encodeURIComponent($('#search').value)}`; });

// ---- 画面 ----
const routes = [
  [/^#?\/?$/, pageHome],
  [/^#\/calendar(?:\/(\d+))?$/, pageCalendar],
  [/^#\/day\/([\d-]+)$/, pageDay],
  [/^#\/race\/(\d+)$/, pageRace],
  [/^#\/horse\/(\d+)$/, pageHorse],
  [/^#\/graded$/, pageGradedList],
  [/^#\/graded\/(.+)$/, pageGraded],
  [/^#\/search\/(.*)$/, pageSearch],
  [/^#\/find(?:\?(.*))?$/, pageFind],
  [/^#\/person\/(\d+)$/, pagePerson],
  [/^#\/settings$/, pageSettings],
];
let noWorld = false;
async function route() {
  const h = location.hash || '#/';
  if (noWorld && !/^#\/(saves|new)/.test(h)) { location.hash = '#/saves'; return; }
  for (const [re, fn] of routes) {
    const m = h.match(re);
    if (m) {
      // 時間のかかる画面は「読み込み中」を出す
      const timer = setTimeout(() => { main.innerHTML = '<div class="loading"><span class="spin"></span>読み込み中…</div>'; }, 150);
      try { await fn(...m.slice(1).map((x) => (x === undefined ? x : decodeURIComponent(x)))); }
      catch (e) { main.innerHTML = `<p class="err">${esc(e.message)}</p>`; console.error(e); }
      finally { clearTimeout(timer); }
      window.scrollTo(0, 0);
      return;
    }
  }
  main.innerHTML = '<p>ページがありません</p>';
}
window.addEventListener('hashchange', route);

// ---- メニューの「今いる画面」 ----
// 下の階層の画面は、親のメニュー項目を光らせる
const NAV_PARENT = [
  [/^#\/(race|day)\//, '#/calendar'], [/^#\/sale\b/, '#/market'],
  [/^#\/(sireline|families|family)\b/, '#/sirelines'], [/^#\/(search|find)\b/, '#/find'], [/^#\/fanvote\b/, '#/graded'],
];
function markNav() {
  const h = location.hash || '#/';
  let target = null;
  for (const [re, to] of NAV_PARENT) if (re.test(h)) target = to;
  document.querySelectorAll('nav a[href]').forEach((a) => {
    const href = a.getAttribute('href');
    const on = target ? href === target : href === '#/' ? h === '#/' || h === '' : h === href || h.startsWith(href + '/') || h.startsWith(href + '?');
    if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
}
window.addEventListener('hashchange', markNav);
markNav();

// ---- キーボード: N で1週進める(文字の入力中は反応しない) ----
document.addEventListener('keydown', (e) => {
  if (e.key !== 'n' && e.key !== 'N') return;
  if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
  const t = e.target;
  if (t && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))) return;
  const b = document.querySelector('.adv button[data-until="week"]');
  if (b && !b.disabled) { e.preventDefault(); b.click(); }
});

async function pageHome() {
  const d = await get('home');
  if (d.no_world) { location.hash = '#/saves'; return; }
  main.innerHTML = `
    <h1>${esc(d.status.label)}</h1>
    <div class="grid2">
      <div><h2>最近の重賞</h2>${d.graded.length ? `<table><thead><tr><th>日付</th><th>レース</th><th>コース</th><th>勝ち馬</th><th>タイム</th><th>人気</th></tr></thead><tbody>
        ${d.graded.map((r) => `<tr><td>${dateShort(r.date)}</td><td>${raceLink(r.race_id, r.short, r.grade)}</td><td>${r.venue}${r.surface}${r.distance}</td>
        <td>${horseLink(r.horse_id, r.horse)}</td><td class="num">${fmtTime(r.time)}</td><td class="num">${r.pop}</td></tr>`).join('')}</tbody></table>`
        : '<p class="muted">まだレースが行われていません。右上のボタンで時間を進めてください。</p>'}</div>
      <div><h2>ニュース</h2>${d.news.length ? `<table><tbody>${d.news.map((n) => `<tr><td>${dateShort(n.date)}</td><td>${n.horse_id ? horseLink(n.horse_id, n.text) : esc(n.text)}</td></tr>`).join('')}</tbody></table>` : '<p class="muted">ニュースはまだありません。</p>'}</div>
    </div>`;
}

async function pageNewWorld() {
  const saves = await get('saves');
  let fname = 'world_1.db';
  const names = saves.files.map((f) => f.file);
  for (let i = 1; names.includes(fname); i++) fname = `world_${i}.db`;
  main.innerHTML = `<h1>新しい世界を作る</h1>
    <div class="panel"><p>架空の祖先馬(種牡馬30頭・牝馬の家系100)から30年分の前史を作り、2026年の年明けから始めます。1分ほどかかります。</p>
    <p>シード <input id="seed" type="number" value="${Math.floor(Math.random() * 100000)}"> (同じシードなら同じ世界になります)</p>
    <p>ファイル名 <input id="fname" type="text" value="${esc(fname)}"> <span class="small muted">今あるセーブ: ${names.map(esc).join('、') || 'なし'}</span></p>
    <p id="ow-box" class="hidden"><label class="err"><input id="overwrite" type="checkbox"> 同じ名前のセーブがあります。消して上書きする</label></p>
    <button id="create">作成する</button></div>`;
  const checkName = () => {
    let f = $('#fname').value.trim();
    if (!f.endsWith('.db')) f += '.db';
    $('#ow-box').classList.toggle('hidden', !names.includes(f));
  };
  $('#fname').addEventListener('input', checkName);
  $('#create').addEventListener('click', async () => {
    let f = $('#fname').value.trim();
    if (!f.endsWith('.db')) f += '.db';
    if (names.includes(f) && !$('#overwrite').checked) { checkName(); alert('同じ名前のセーブがあります。別の名前にするか、上書きにチェックを入れてください'); return; }
    showCreating({ log: [] }, 0);
    await post('new', { seed: $('#seed').value, name: f, overwrite: $('#overwrite').checked });
    watchJob();
  });
}

async function pageCalendar(year) {
  const d = await get('calendar', year ? { year } : {});
  const byMonth = {};
  d.days.forEach((x) => { const m = parseInt(x.date.slice(5, 7), 10); (byMonth[m] ||= []).push(x); });
  main.innerHTML = `<h1>${d.year}年 開催日程</h1>
    <div class="tabs">${d.years.map((y) => `<a href="#/calendar/${y}" class="${y === d.year ? 'on' : ''}">${y}</a>`).join('')}</div>
    ${Object.entries(byMonth).map(([m, days]) => `<div class="month"><h2>${m}月</h2><div class="days">
      ${days.map((x) => {
        const done = x.venues.some((v) => v.done);
        return `<div class="day ${done ? '' : 'future'}"><div class="d">${done ? `<a href="#/day/${x.date}">${esc(x.label)}</a>` : esc(x.label)}</div>
        ${x.venues.map((v) => `<div class="v">${esc(v.venue)} ${v.n}R ${v.graded ? `<span class="muted">${esc(v.graded)}</span>` : ''}</div>`).join('')}</div>`;
      }).join('')}</div></div>`).join('')}`;
}

async function pageDay(date) {
  const d = await get('day', { date });
  main.innerHTML = `<h1>${esc(d.label)}</h1>
    <div class="venues">${d.venues.map((v) => `<div><h2>${esc(v)}</h2><table><thead><tr><th>R</th><th>レース</th><th>コース</th><th>頭数</th><th>勝ち馬</th><th>人気</th></tr></thead><tbody>
      ${d.races.filter((r) => r.venue === v).map((r) => `<tr><td class="num">${r.race_no}</td><td>${raceLink(r.id, r.short, r.grade)}</td>
        <td>${r.surface}${r.distance} ${esc(r.going || '')}</td><td class="num">${r.field || ''}</td>
        <td>${r.winner ? horseLink(r.winner.id, r.winner.name) : ''}</td><td class="num">${r.winner ? r.winner.pop : ''}</td></tr>`).join('')}
      </tbody></table></div>`).join('')}</div>`;
}

async function pageRace(id) {
  const r = await get('race', { id });
  const cond = `${r.surface === '芝' ? '芝' : 'ダート'}${r.distance}m${r.course.includes('外') ? '(外)' : r.course.includes('内') ? '(内)' : r.course.includes('直') ? '(直線)' : ''}`;
  // 上がり3Fの速い順(同タイムは同順位)
  const l3 = [...new Set(r.results.filter((x) => x.finish && x.last3f != null).map((x) => x.last3f))].sort((a, b) => a - b);
  const l3rank = (v) => (v == null ? 0 : l3.indexOf(v) + 1);
  const rk = (n) => (n >= 1 && n <= 3 ? ` rk${n}` : '');
  main.innerHTML = `
    <div class="tabs">${r.same_day.map((s) => `<a href="#/race/${s.id}" class="${s.id === r.id ? 'on' : ''}">${s.race_no}R</a>`).join('')}
      <a href="#/day/${r.date}">${esc(r.date_label)}の全レース</a></div>
    <h1>${badge(r.grade)}${esc(r.full)} <span class="muted small">${r.grade ? `<a href="#/graded/${encodeURIComponent(r.name)}">歴代勝ち馬</a>` : ''}${['宝塚記念', '有馬記念'].includes(r.name) ? ` <a href="#/fanvote/${r.date.slice(0, 4)}">ファン投票</a>` : ''}</span></h1>
    ${raceTabs(r.id, 'result')}
    <div class="panel"><dl class="kv">
      <dt>日付</dt><dd>${esc(r.date_label)} ${esc(r.venue)}${r.race_no}R</dd>
      <dt>コース</dt><dd>${cond}</dd>
      <dt>天候・馬場</dt><dd>${esc(r.weather)} / ${esc(r.going)}</dd>
      <dt>条件</dt><dd>${esc(r.weight_rule)} ${r.field}頭 1着賞金${yen(r.prize)}</dd>
      <dt>ペース</dt><dd>${esc(r.pace)}${r.first3f ? `(前半3F ${r.first3f} / 後半3F ${r.last3f})` : ''}</dd>
      <dt>ラップ</dt><dd class="laps">${r.laps.map((x) => x.toFixed(1)).join(' - ')}</dd>
    </dl></div>
    <div class="scroll"><table><thead><tr><th>着</th><th>枠</th><th>馬番</th><th>馬名</th><th>性齢</th><th>斤量</th><th>騎手</th><th>タイム</th><th>着差</th>
      <th>通過</th><th>上り</th><th>単勝</th><th>人気</th><th>馬体重</th><th>調教師</th><th>馬主</th><th>父</th><th>賞金</th></tr></thead><tbody>
      ${r.results.map((x) => `<tr class="${x.finish === 1 ? 'win' : ''}"><td class="c">${finishText(x.finish, x.status)}</td><td class="c">${frame(x.frame)}</td>
        <td class="num">${x.number}</td><td>${x.gai ? '<span class="gai">外</span>' : ''}${horseLink(x.horse_id, x.horse)}</td><td>${esc(x.sexage)}</td><td class="num">${f1(x.impost)}</td>
        <td>${personLink(x.jockey_id, x.jockey)}</td><td class="num">${fmtTime(x.time)}</td><td>${esc(x.margin || '')}</td><td>${esc(x.corners || '')}</td>
        <td class="num${x.finish ? rk(l3rank(x.last3f)) : ''}">${f1(x.last3f)}</td><td class="num">${x.odds.toFixed(1)}</td><td class="num${rk(x.pop)}">${x.pop}</td>
        <td>${x.body_weight}(${x.weight_diff >= 0 ? '+' : ''}${x.weight_diff})</td><td>${personLink(x.trainer_id, x.trainer)}</td><td>${personLink(x.owner_id, x.owner)}</td>
        <td>${horseLink(x.sire_id, x.sire)}</td><td class="num">${x.prize ? yen(x.prize) : ''}</td></tr>`).join('')}
    </tbody></table></div>`;
}

const raceTabs = (id, on) => `<div class="tabs"><a href="#/race/${id}" class="${on === 'result' ? 'on' : ''}">結果</a><a href="#/race/${id}/card" class="${on === 'card' ? 'on' : ''}">競馬新聞(近走)</a></div>`;

routes.push([/^#\/race\/(\d+)\/card$/, async (id) => {
  const r = await get('race_card', { id });
  const pastCell = (p) => p ? `<td class="past ${p.finish === 1 ? 'pw' : p.finish && p.finish <= 3 ? 'pp' : ''}">
      <div class="small muted">${dateShort(p.date)} ${esc(p.venue)}</div>
      <div>${raceLink(p.race_id, p.short, p.grade)}</div>
      <div class="small">${p.surface}${p.distance} ${esc(p.going)} ${p.field}頭${p.number}番 ${p.pop}人</div>
      <div class="fin">${finishText(p.finish, p.status)}<span class="small">着</span> <span class="small">${fmtTime(p.time)}${p.diff != null ? ` (${p.diff > 0 ? '+' : ''}${p.diff.toFixed(1)})` : ''}</span></div>
      <div class="small">${esc(p.corners || '')} 上${f1(p.last3f)} ${personLink(p.jockey_id, p.jockey)} ${f1(p.impost)}</div>
      <div class="small muted">${p.ref_id ? (p.finish === 1 ? '2着 ' : '勝 ') + esc(p.ref) : ''}</div></td>` : '<td class="past"></td>';
  main.innerHTML = `
    <div class="tabs">${r.same_day.map((s) => `<a href="#/race/${s.id}/card" class="${s.id === r.id ? 'on' : ''}">${s.race_no}R</a>`).join('')}</div>
    <h1>${badge(r.grade)}${esc(r.full)} <span class="muted small">${esc(r.date_label)} ${esc(r.venue)} ${r.surface}${r.distance}m ${r.field}頭</span></h1>
    ${raceTabs(r.id, 'card')}
    <div class="scroll"><table class="card"><thead><tr><th>枠</th><th>馬番</th><th>馬名・血統</th><th>騎手・斤量</th><th>前走</th><th>2走前</th><th>3走前</th><th>4走前</th><th>5走前</th></tr></thead><tbody>
    ${r.card.map((x) => `<tr><td class="c">${frame(x.frame)}</td><td class="num">${x.number}</td>
      <td><div class="hn">${x.gai ? '<span class="gai">外</span>' : ''}${horseLink(x.horse_id, x.horse)}</div><div class="small">${esc(x.sexage)} 父 ${horseLink(x.sire_id, x.sire)}</div>
        <div class="small">母 ${horseLink(x.dam_id, x.dam)}</div><div class="small muted">母父 ${esc(x.damsire)}</div>
        <div class="small">${x.odds.toFixed(1)}倍 ${x.pop}人気 → <b>${finishText(x.finish, x.status)}着</b></div>
        ${x.cond ? `<div class="small">調教の印 ${condBadge(x.cond)}</div>` : ''}</td>
      <td><div>${personLink(x.jockey_id, x.jockey)}</div><div class="small">${f1(x.impost)}kg</div><div class="small muted">${personLink(x.trainer_id, x.trainer)}</div></td>
      ${[0, 1, 2, 3, 4].map((i) => pastCell(x.past[i])).join('')}</tr>`).join('')}
    </tbody></table></div>`;
}]);

const CROSS_COLORS = ['#e67e22', '#8e44ad', '#16a085', '#c0392b', '#2980b9', '#7f8c00'];

function pedigreeTable(ped, crosses) {
  // ped[g] は 2^(g+1) 個。5代 = 32行。
  const xc = {};
  crosses.forEach((c, i) => (xc[c.id] = CROSS_COLORS[i % CROSS_COLORS.length]));
  const G = ped.length, rows = 2 ** G;
  let html = '<table class="ped"><tbody>';
  for (let row = 0; row < rows; row++) {
    html += '<tr>';
    for (let g = 0; g < G; g++) {
      const span = rows / 2 ** (g + 1);
      if (row % span !== 0) continue;
      const idx = row / span;
      const x = ped[g][idx];
      const cls = (idx % 2 === 0 ? 'm' : 'f') + (x.id && xc[x.id] ? ' x' : '') + (x.id ? '' : ' u');
      const style = x.id && xc[x.id] ? ` style="--xc:${xc[x.id]}"` : '';
      html += `<td rowspan="${span}" class="${cls}"${style}>${x.id ? horseLink(x.id, x.name) : '<span class="muted">不明</span>'}</td>`;
    }
    html += '</tr>';
  }
  return html + '</tbody></table>';
}

async function pageHorse(id) {
  const h = await get('horse', { id });
  const record = `${h.starts}戦${h.wins}勝 [${h.wins}-${h.seconds}-${h.thirds}-${h.starts - h.wins - h.seconds - h.thirds}]`;
  const off = h.offspring;
  main.innerHTML = `
    <h1>${h.hof?.inducted ? '<span class="badge hof-b">顕彰馬</span>' : ''}${esc(h.name)}
      <span class="muted small">${esc(h.sex)}${h.age != null ? h.age + '歳' : ''} ${esc(h.color || '')} ${h.birth_year}年生${h.origin ? ` <span class="gai">外</span>${esc(h.origin)}` : ''} ${esc(h.status)}${h.retire_reason ? `(${esc(h.retire_reason)})` : ''}</span></h1>
    <div class="panel"><dl class="kv">
      <dt>父</dt><dd>${horseLink(h.sire_id, h.sire)}</dd><dt>母</dt><dd>${horseLink(h.dam_id, h.dam)}(母父 ${horseLink(h.damsire_id, h.damsire)})</dd>
      <dt>父系</dt><dd>${h.line_id ? `<a href="#/sireline/${h.line_id}">${esc(h.line)}系</a>` : ''}</dd>
      <dt>牝系</dt><dd>${h.family_id ? `<a href="#/family/${h.family_id}">${esc(h.family)}系</a>` : ''}</dd>
      <dt>生産</dt><dd>${personLink(h.breeder_id, h.breeder)}</dd><dt></dt><dd></dd>
      <dt>馬主</dt><dd>${personLink(h.owner_id, h.owner)}</dd><dt>調教師</dt><dd>${personLink(h.trainer_id, h.trainer)}${h.trainer_region ? `(${esc(h.trainer_region)})` : ''}</dd>
      <dt>成績</dt><dd>${record} ${esc(h.cls)}</dd><dt>獲得賞金</dt><dd>${yen(h.earnings)}</dd>
      ${h.stud_fee ? `<dt>種付け料</dt><dd>${yen(h.stud_fee)}</dd>` : ''}
      ${h.injury ? `<dt>状態</dt><dd>${esc(h.injury)}で休養中</dd>` : ''}
      <dt>近交係数</dt><dd>${h.inbreed_f != null ? (h.inbreed_f * 100).toFixed(2) + '%' : '-'}</dd>
    </dl></div>
    ${hofPanel(h)}${salesPanel(h)}
    ${h.abilities ? `<h2>能力 <span class="muted small">(設定で「すべての馬の能力を表示」がオンのため表示)</span></h2><div class="panel abil">
      ${h.abilities.map((a) => `<div>${a.rank ? `<span class="rank r${a.rank}">${a.rank}</span>` : ''}${esc(a.label)} <b>${esc(a.value)}</b></div>`).join('')}</div>` : ''}
    ${h.history_wins.length ? `<h2>主な勝ち鞍(前史)</h2><div class="panel">${h.history_wins.map((x) => `${x.year} ${badge(x.grade)}${esc(x.race)}`).join(' / ')}</div>` : ''}
    <h2>競走成績</h2>
    ${h.career.length ? `<div class="scroll"><table><thead><tr><th>日付</th><th>開催</th><th>レース</th><th>頭数</th><th>枠</th><th>馬番</th><th>単勝</th><th>人気</th><th>着順</th>
      <th>騎手</th><th>斤量</th><th>距離</th><th>馬場</th><th>タイム</th><th>着差</th><th>通過</th><th>ペース</th><th>上り</th><th>馬体重</th><th>勝ち馬(2着馬)</th><th>賞金</th></tr></thead><tbody>
      ${h.career.map((c) => `<tr class="${c.finish === 1 ? 'win' : ''}"><td><a href="#/day/${c.date}">${dateShort(c.date)}</a></td><td>${esc(c.venue)}</td>
        <td>${raceLink(c.race_id, c.short, c.grade)}</td><td class="num">${c.field}</td><td class="c">${frame(c.frame)}</td><td class="num">${c.number}</td>
        <td class="num">${c.odds.toFixed(1)}</td><td class="num">${c.pop}</td><td class="c"><b>${finishText(c.finish, c.status)}</b></td><td>${personLink(c.jockey_id, c.jockey)}</td>
        <td class="num">${f1(c.impost)}</td><td>${c.surface}${c.distance}</td><td>${esc(c.going)}</td><td class="num">${fmtTime(c.time)}</td>
        <td class="num">${c.ref_diff != null ? (c.ref_diff > 0 ? '+' : '') + c.ref_diff.toFixed(1) : ''}</td><td>${esc(c.corners || '')}</td>
        <td>${esc(c.pace)}</td><td class="num">${f1(c.last3f)}</td><td>${c.body_weight}(${c.weight_diff >= 0 ? '+' : ''}${c.weight_diff})</td>
        <td>${horseLink(c.ref_id, c.ref)}</td><td class="num">${c.prize ? yen(c.prize) : ''}</td></tr>`).join('')}
    </tbody></table></div>` : `<p class="muted">${h.prehistory ? '前史の馬のため、レースごとの記録はありません(通算成績のみ)。' : '出走記録はありません。'}</p>`}
    <h2>血統表</h2>
    <div class="scroll">${pedigreeTable(h.pedigree, h.crosses)}</div>
    <p>${h.crosses.length ? 'クロス: ' + h.crosses.map((c, i) => `<span style="border-left:4px solid ${CROSS_COLORS[i % CROSS_COLORS.length]};padding-left:4px">${horseLink(c.id, c.name)} ${c.sire_side.join('・') || '-'}×${c.dam_side.join('・') || '-'} (${c.blood}%)</span>`).join('　') : '5代内のクロスなし'}</p>
    ${off.total ? `<h2>産駒 <span class="muted small">${off.total}頭 / 出走${off.summary.runners} 勝ち上がり${off.summary.winners} 重賞勝ち${off.summary.graded} 総賞金${yen(off.summary.earnings)}</span></h2>
      <div class="scroll"><table><thead><tr><th>生年</th><th>馬名</th><th>性</th><th>${h.sex === '牝' ? '父' : '母'}</th><th>成績</th><th>賞金</th><th>状態</th><th>重賞勝ち</th></tr></thead><tbody>
      ${off.list.map((o) => `<tr><td>${o.birth_year}</td><td>${horseLink(o.id, o.name)}</td><td>${esc(o.sex)}</td><td>${horseLink(o.mate_id, o.mate)}</td>
        <td>${o.starts}戦${o.wins}勝</td><td class="num">${yen(o.earnings)}</td><td>${esc(o.status)}</td><td class="small">${o.wins_list.map(esc).join(', ')}</td></tr>`).join('')}
      </tbody></table></div>${off.total > off.list.length ? `<p class="muted small">新しい順に${off.list.length}頭まで表示</p>` : ''}` : ''}
    ${h.siblings.length ? `<h2>兄弟姉妹(母${esc(h.dam)})</h2><table><thead><tr><th>生年</th><th>馬名</th><th>性</th><th>父</th><th>成績</th><th>賞金</th></tr></thead><tbody>
      ${h.siblings.map((s) => `<tr><td>${s.birth_year}</td><td>${horseLink(s.id, s.name)}</td><td>${esc(s.sex)}</td><td>${horseLink(s.sire_id, s.sire)}</td>
        <td>${s.starts}戦${s.wins}勝${s.grade_wins ? ` (重賞${s.grade_wins}勝)` : ''}</td><td class="num">${yen(s.earnings)}</td></tr>`).join('')}</tbody></table>` : ''}`;
  wireHof(h);
}

async function pageGradedList() {
  const list = await get('graded_list');
  const groups = { G1: [], G2: [], G3: [], '交流重賞(地方)': [] };
  list.forEach((r) => groups[r.koryu ? '交流重賞(地方)' : r.grade].push(r));
  main.innerHTML = `<h1>重賞一覧 <span class="small"><a href="#/fanvote">ファン投票(宝塚記念・有馬記念)</a></span></h1>${Object.entries(groups).map(([g, rs]) => `<h2>${g}</h2><table><thead><tr><th>週</th><th>レース</th><th>競馬場</th><th>コース</th><th>条件</th><th>1着賞金</th></tr></thead><tbody>
    ${rs.map((r) => `<tr><td class="num">${r.week}</td><td><a href="#/graded/${encodeURIComponent(r.name)}">${badge(r.grade)}${esc(r.full)}</a></td><td>${esc(r.venue)}</td>
      <td>${r.surface}${r.distance}</td><td>${{ 2: '2歳', 3: '3歳', '3+': '3歳以上', '4+': '4歳以上' }[r.age]}${r.sex ? '牝馬' : ''} ${esc(r.weight)}</td><td class="num">${yen(r.prize)}</td></tr>`).join('')}
    </tbody></table>`).join('')}`;
}

async function pageGraded(name) {
  const d = await get('graded', { name });
  const i = d.info;
  main.innerHTML = `<h1>${badge(i?.grade)}${esc(d.full)} 歴代勝ち馬${['宝塚記念', '有馬記念'].includes(d.full) || ['宝塚記念', '有馬記念'].includes(name) ? ' <span class="small"><a href="#/fanvote">ファン投票</a></span>' : ''}</h1>
    ${i ? `<p class="muted">${esc(i.venue)} ${i.surface}${i.distance}m ${{ 2: '2歳', 3: '3歳', '3+': '3歳以上', '4+': '4歳以上' }[i.age]}${i.sex ? '牝馬' : ''} ${esc(i.weight)}</p>` : ''}
    <table><thead><tr><th>年</th><th>勝ち馬</th><th>父</th><th>騎手</th><th>タイム</th><th>人気</th><th>馬場</th><th>頭数</th></tr></thead><tbody>
    ${d.winners.map((x) => `<tr><td>${x.race_id ? `<a href="#/race/${x.race_id}">${x.year}</a>` : x.year}</td><td>${horseLink(x.horse_id, x.horse)}</td>
      <td>${horseLink(x.sire_id, x.sire)}</td><td>${personLink(x.jockey_id, x.jockey || '')}</td><td class="num">${x.prehistory ? '<span class="muted small">前史</span>' : fmtTime(x.time)}</td>
      <td class="num">${x.pop || ''}</td><td>${esc(x.going || '')}</td><td class="num">${x.field || ''}</td></tr>`).join('')}
    </tbody></table>`;
}

async function pageSearch(q) {
  $('#search').value = q;
  const list = await get('search', { q });
  main.innerHTML = `<h1>「${esc(q)}」の検索結果 <span class="small"><a href="#/find?name=${encodeURIComponent(q)}">詳細検索で絞り込む</a></span></h1>${list.length ? `<table><thead><tr><th>馬名</th><th>性</th><th>生年</th><th>状態</th><th>賞金</th></tr></thead><tbody>
    ${list.map((h) => `<tr><td>${horseLink(h.id, h.name)}</td><td>${esc(h.sex)}</td><td>${h.birth_year}</td><td>${esc(h.status)}</td><td class="num">${yen(h.earnings)}</td></tr>`).join('')}
    </tbody></table>` : '<p>見つかりませんでした。</p>'}`;
}

async function pageSettings() {
  const [s, saves] = await Promise.all([get('status'), get('saves')]);
  main.innerHTML = `<h1>設定</h1>
    <div class="panel"><h2>セーブ</h2>
      <div class="row">開いているセーブ: <b>${esc(saves.current || 'なし')}</b> <a class="btn" href="#/saves">セーブ一覧(開く・名前を変える・別名で保存)</a></div>
    </div>
    <div class="panel"><h2>表示</h2>
      <label><input id="showall" type="checkbox" ${s.show_all ? 'checked' : ''}> すべての馬の能力を表示する(ふだんは成績から推し量って楽しむため、隠しています)</label>
      <div style="margin-top:8px">外国馬・外国人の名前:
        <label><input type="radio" name="alpha" value="0" ${s.alpha_names ? '' : 'checked'}> カタカナ(例: ブラックワイルド(英))</label>
        <label><input type="radio" name="alpha" value="1" ${s.alpha_names ? 'checked' : ''}> アルファベット(例: Black Wild (GB))</label></div>
    </div>`;
  $('#showall').addEventListener('change', (e) => post('settings', { show_all: e.target.checked }));
  document.querySelectorAll('input[name=alpha]').forEach((r) => r.addEventListener('change', (e) => post('settings', { alpha_names: e.target.value === '1' })));
}
routes.push([/^#\/new$/, pageNewWorld]);

// ---- 系統図 ----
function renderTree(nodes, rowFn, openDepth = 99) {
  const kids = {};
  let roots = [];
  const ids = new Set(nodes.map((n) => n.id));
  nodes.forEach((n) => { if (n.parent && ids.has(n.parent)) (kids[n.parent] ||= []).push(n); else roots.push(n); });
  const rec = (n, depth) => {
    const ch = kids[n.id] || [];
    if (!ch.length) return `<li><span class="tg"></span>${rowFn(n)}</li>`;
    return `<li><details ${depth < openDepth ? 'open' : ''}><summary><span class="tg"></span>${rowFn(n)} <span class="muted small">(${ch.length})</span></summary>
      <ul>${ch.map((c) => rec(c, depth + 1)).join('')}</ul></details></li>`;
  };
  return `<div class="tree"><ul>${roots.map((r) => rec(r, 0)).join('')}</ul></div>`;
}
const heat = (v, max) => {
  if (!v) return '';
  const a = Math.min(1, 0.25 + 0.75 * Math.log1p(v) / Math.log1p(max || 1));
  // 実績の多さは背景の濃さで示す(濃くても文字が読める程度まで)
  return `background: rgba(230, 150, 40, ${(a * 0.38).toFixed(2)})`;
};
const sysTabs = (on) => `<div class="tabs"><a href="#/sirelines" class="${on === 's' ? 'on' : ''}">サイアーライン</a><a href="#/families" class="${on === 'f' ? 'on' : ''}">牝系</a></div>`;

routes.push([/^#\/sirelines$/, async () => {
  const L = await get('sirelines');
  main.innerHTML = `<h1>サイアーライン</h1>${sysTabs('s')}
    <p class="muted">祖先の種牡馬30頭から続く父系。系統名をクリックすると系統図を表示します。</p>
    <table><thead><tr><th>系統</th><th>生年</th><th>現役種牡馬</th><th>種牡馬(延べ)</th><th>現役・育成中の馬</th><th>重賞勝ち(延べ)</th><th>G1勝ち(延べ)</th></tr></thead><tbody>
    ${L.map((x) => `<tr><td><a href="#/sireline/${x.id}">${esc(x.name)}系</a></td><td>${x.birth_year ?? ''}</td><td class="num">${x.active}</td><td class="num">${x.stallions}</td>
      <td class="num">${x.current ?? 0}</td><td class="num">${x.graded ?? 0}</td><td class="num">${x.g1 ?? 0}</td></tr>`).join('')}</tbody></table>`;
}]);

routes.push([/^#\/sireline\/(\d+)$/, async (id) => {
  const d = await get('sireline', { id });
  const max = Math.max(...d.nodes.map((n) => n.prog.graded));
  const row = (n) => `<span class="node ${n.active ? 'active' : ''}" style="${heat(n.prog.graded, max)}">${horseLink(n.id, n.name)}${n.active ? '<span class="act">●</span>' : ''}
    <span class="st">${n.birth_year}年生${n.g1 ? ` G1 ${n.g1}勝` : n.graded ? ` 重賞${n.graded}勝` : ''}
    / 産駒${n.prog.n}頭 重賞${n.prog.graded}勝${n.prog.g1 ? `(G1 ${n.prog.g1}勝)` : ''}${n.active && n.fee ? ` / 種付け料${yen(n.fee)}` : ''}</span></span>`;
  main.innerHTML = `<h1>${esc(d.name)}系 サイアーライン</h1>${sysTabs('s')}
    <p class="legend">● 現役種牡馬 / 背景の濃さ = 産駒の重賞勝ち数 / 種牡馬になった馬のみ表示</p>
    ${renderTree(d.nodes, row)}`;
}]);

routes.push([/^#\/families$/, async () => {
  const L = await get('families');
  main.innerHTML = `<h1>牝系</h1>${sysTabs('f')}
    <p class="muted">祖先の牝馬100頭から続く母系(家系)。系統名をクリックすると牝系図を表示します。</p>
    <table><thead><tr><th>牝系</th><th>現役繁殖牝馬</th><th>現役・育成中の馬</th><th>延べ頭数</th><th>重賞勝ち(延べ)</th><th>G1勝ち(延べ)</th></tr></thead><tbody>
    ${L.map((x) => `<tr><td><a href="#/family/${x.id}">${esc(x.name)}系</a></td><td class="num">${x.mares}</td><td class="num">${x.current}</td>
      <td class="num">${x.horses}</td><td class="num">${x.graded}</td><td class="num">${x.g1}</td></tr>`).join('')}</tbody></table>`;
}]);

routes.push([/^#\/family\/(\d+)(?:\/(\w+))?$/, async (id, mode) => {
  const d = await get('family', { id, mode: mode || 'graded' });
  const row = (n) => `<span class="node ${n.active ? 'active' : ''}" style="${n.graded ? heat(n.graded + (n.g1 * 2), 8) : ''}">
    <span class="${n.sex === '牝' ? 'sexf' : 'sexm'}">${n.sex === '牝' ? '♀' : '♂'}</span> ${horseLink(n.id, n.name)}${n.active ? '<span class="act">●</span>' : ''}
    <span class="st">${n.birth_year}年生 父${esc(n.sire || '不明')}${n.starts ? ` ${n.starts}戦${n.wins}勝` : ''}${n.g1 ? ` G1 ${n.g1}勝` : n.graded ? ` 重賞${n.graded}勝` : ''}</span></span>`;
  main.innerHTML = `<h1>${esc(d.name)}系 牝系図</h1>${sysTabs('f')}
    <div class="tabs"><a href="#/family/${id}" class="${d.mode === 'graded' ? 'on' : ''}">重賞勝ち馬に至る枝</a><a href="#/family/${id}/mares" class="${d.mode === 'mares' ? 'on' : ''}">繁殖牝馬すべて</a></div>
    <p class="legend">● 現役繁殖牝馬 / 背景の濃さ = 重賞勝ち / 母→仔の順につながる</p>
    ${renderTree(d.nodes, row, d.mode === 'mares' ? 4 : 99)}`;
}]);

// ---- リーディング・JRA賞・記録 ----
const LEADING_TABS = [['sire', '種牡馬'], ['bms', '母父'], ['jockey', '騎手'], ['trainer', '調教師'], ['owner', '馬主'], ['breeder', '生産者']];
const pct = (v) => `${Number(v).toFixed(1)}%`;

routes.push([/^#\/leading(?:\/(\w+))?(?:\/(\w+))?$/, async (kind, year) => {
  kind = kind || 'sire';
  const d = await get('leading', { kind, year: year || '' });
  if (!year && d.years.length) { location.replace(`#/leading/${kind}/${d.years[0]}`); return; }
  const y = year || 'all';
  const horseKind = kind === 'sire' || kind === 'bms';
  const nameCell = (r) => (horseKind ? horseLink(r.id, r.name) : personLink(r.id, r.name));
  main.innerHTML = `<h1>${esc(d.label)}リーディング ${y === 'all' ? '(通算)' : `(${y}年)`}</h1>
    <div class="tabs">${LEADING_TABS.map(([k, l]) => `<a href="#/leading/${k}/${y}" class="${k === kind ? 'on' : ''}">${l}</a>`).join('')}</div>
    <div class="tabs">${d.years.map((x) => `<a href="#/leading/${kind}/${x}" class="${String(x) === y ? 'on' : ''}">${x}</a>`).join('')}
      <a href="#/leading/${kind}/all" class="${y === 'all' ? 'on' : ''}">通算</a></div>
    <div class="scroll"><table><thead><tr><th>順位</th><th>${esc(d.label)}</th><th>勝利</th><th>2着</th><th>3着</th><th>出走</th><th>勝率</th><th>複勝率</th>
      ${horseKind ? '<th>出走頭数</th><th>勝ち馬</th>' : ''}<th>重賞勝ち</th><th>G1勝ち</th><th>賞金</th>${horseKind ? '<th>代表産駒</th>' : ''}</tr></thead><tbody>
    ${d.rows.map((r) => `<tr><td class="num">${r.rank}</td><td>${nameCell(r)}</td><td class="num">${r.wins}</td><td class="num">${r.seconds}</td>
      <td class="num">${r.thirds}</td><td class="num">${r.starts}</td><td class="num">${pct(r.win_rate)}</td><td class="num">${pct(r.top3_rate)}</td>
      ${horseKind ? `<td class="num">${r.runners}</td><td class="num">${r.winners}</td>` : ''}<td class="num">${r.gwins}</td><td class="num">${r.g1}</td>
      <td class="num">${yen(r.earn)}</td>${horseKind ? `<td>${horseLink(r.top_id, r.top)}</td>` : ''}</tr>`).join('')}
    </tbody></table></div>`;
}]);

routes.push([/^#\/awards(?:\/(\d+))?$/, async (year) => {
  const d = await get('awards', year ? { year } : {});
  if (!d.years.length) { main.innerHTML = '<h1>JRA賞</h1><p class="muted">まだ1年が終わっていません。</p>'; return; }
  const short = (c) => c.replace('最優秀', '').replace('ダート短距離・マイル馬', 'ダート短・マイル').replace('ダート中長距離馬', 'ダート中長');
  main.innerHTML = `<h1>${d.year}年度 JRA賞</h1>
    <div class="tabs">${d.years.map((y) => `<a href="#/awards/${y}" class="${y === d.year ? 'on' : ''}">${y}</a>`).join('')}</div>
    <p class="muted small">重賞の着順をポイント化して選出(G1勝ち10点・2着4点・3着2点、主要G1の勝ちは+2点、G2勝ち4点、G3勝ち2点)。ダートは短距離・マイル(1600m以下)と中長距離(1700m以上)の2部門。</p>
    <table><thead><tr><th>部門</th><th>受賞馬</th><th>性齢</th><th>父</th><th>点</th><th>この年の重賞勝ち</th></tr></thead><tbody>
    ${d.detail.map((a) => `<tr class="${a.category === '年度代表馬' ? 'win' : ''}"><td>${esc(a.category)}</td><td>${horseLink(a.id, a.name)}</td><td>${esc(a.sexage)}</td>
      <td>${horseLink(a.sire_id, a.sire)}</td><td class="num">${a.score}</td>
      <td class="small">${a.wins.map((x) => raceLink(x.race_id, x.name, x.grade)).join(' ')}</td></tr>`).join('')}
    </tbody></table>
    <h2>歴代受賞馬</h2>
    <div class="scroll"><table><thead><tr><th>年</th>${d.categories.map((c) => `<th>${esc(short(c))}</th>`).join('')}</tr></thead><tbody>
    ${d.table.map((t) => `<tr><td><a href="#/awards/${t.year}">${t.year}</a></td>${t.cells.map((c) => `<td>${c ? horseLink(c.id, c.name) : ''}</td>`).join('')}</tr>`).join('')}
    </tbody></table></div>`;
}]);

routes.push([/^#\/records(?:\/(\w+))?$/, async (tab) => {
  tab = tab || 'earnings';
  const d = await get('records');
  const tabs = [['earnings', '通算獲得賞金'], ['g1', 'G1勝利数'], ['wins', '通算勝利数'], ['course', 'コースレコード']];
  let body;
  if (tab === 'course') {
    body = `<table><thead><tr><th>競馬場</th><th>コース</th><th>タイム</th><th>馬名</th><th>レース</th><th>日付</th><th>馬場</th></tr></thead><tbody>
      ${d.course.map((c) => `<tr><td>${esc(c.venue)}</td><td>${c.surface}${c.distance}m</td><td class="num"><b>${fmtTime(c.time)}</b></td>
        <td>${horseLink(c.horse_id, c.horse)}</td><td>${raceLink(c.race_id, c.race, '')}</td><td>${dateShort(c.date)}</td><td>${esc(c.going)}</td></tr>`).join('')}
      </tbody></table><p class="muted small">ゲーム開始(2026年)以降の勝ちタイムから。</p>`;
  } else {
    const rows = d[tab];
    body = `<table><thead><tr><th>順位</th><th>馬名</th><th>性</th><th>生年</th><th>父</th><th>成績</th><th>G1</th><th>重賞</th><th>獲得賞金</th></tr></thead><tbody>
      ${rows.map((h, i) => `<tr><td class="num">${i + 1}</td><td>${horseLink(h.id, h.name)}${h.prehistory ? ' <span class="muted small">前史</span>' : ''}</td><td>${esc(h.sex)}</td>
        <td>${h.birth_year}</td><td>${horseLink(h.sire_id, h.sire)}</td><td>${h.starts}戦${h.wins}勝</td><td class="num">${h.g1}</td>
        <td class="num">${h.graded}</td><td class="num">${yen(h.earnings)}</td></tr>`).join('')}</tbody></table>`;
  }
  main.innerHTML = `<h1>記録</h1><div class="tabs">${tabs.map(([k, l]) => `<a href="#/records/${k}" class="${k === tab ? 'on' : ''}">${l}</a>`).join('')}</div>${body}`;
}]);

(async () => {
  await refreshStatus();
  const { job } = await get('job');
  if (job && !job.finished) watchJob();
  route();
})();

// ---- 人物ページ ----
const recordText = (d) => `${d.wins}-${d.seconds}-${d.thirds}-${d.starts - d.wins - d.seconds - d.thirds}`;
const horseRows = (list) => `<div class="scroll"><table><thead><tr><th>馬名</th><th>性</th><th>生年</th><th>父</th><th>母</th><th>成績</th><th>重賞</th><th>G1</th><th>賞金</th><th>状態</th></tr></thead><tbody>
  ${list.map((x) => `<tr><td>${horseLink(x.id, x.name)}</td><td>${esc(x.sex)}</td><td>${x.birth_year}</td><td>${horseLink(x.sire_id, x.sire)}</td><td>${horseLink(x.dam_id, x.dam)}</td>
    <td>${x.starts}戦${x.wins}勝</td><td class="num">${x.graded || ''}</td><td class="num">${x.g1 || ''}</td><td class="num">${yen(x.earnings)}</td><td>${esc(x.status)}</td></tr>`).join('')}
  </tbody></table></div>`;

async function pagePerson(id) {
  const p = await get('person', { id });
  const t = p.total;
  const prof = [];
  if (p.region) prof.push(['所属', p.kind === 'breeder' ? `${esc(p.region)}(牧場所在地)` : esc(p.region) + (p.foreign ? '(海外)' : p.local ? '(地方)' : '')]);
  if (p.prefix) prof.push(['冠名', esc(p.prefix)]);
  if (p.age != null) prof.push(['年齢', `${p.age}歳`]);
  if (p.from_year) prof.push([p.kind === 'jockey' ? 'デビュー' : p.kind === 'trainer' ? '開業' : '開始', `${p.from_year}年`]);
  prof.push(['状態', p.active ? '現役' : `引退${p.to_year ? `(${p.to_year}年)` : ''}`]);
  if (p.intl) prof.push(['海外志向', esc(p.intl)]);
  if (p.skill != null) prof.push(['能力', `${p.skill} <span class="muted small">(すべての馬の能力を表示がオンのため)</span>`]);
  prof.push(['JRA通算', `${t.starts}戦${t.wins}勝 [${recordText(t)}] 重賞${t.gwins}勝 G1${t.g1}勝 賞金${yen(t.earn)}`]);
  if (p.titles.length) prof.push(['リーディング', `${p.titles.length}回(${p.titles.join('・')})`]);
  const nowList = p.kind === 'jockey' ? '' : p.horses_now.length ? `<h2>現役の馬 <span class="muted small">${p.horses_now.length}頭</span></h2>${horseRows(p.horses_now)}` : '';
  const pastList = p.kind === 'jockey'
    ? `<h2>主な騎乗馬 <span class="muted small">重賞勝ち・勝利数の多い順に100頭まで</span></h2><div class="scroll"><table><thead><tr><th>馬名</th><th>騎乗</th><th>勝利</th><th>重賞勝ち</th><th>期間</th></tr></thead><tbody>
      ${p.rides.map((x) => `<tr><td>${horseLink(x.horse_id, x.horse)}</td><td class="num">${x.rides}</td><td class="num">${x.wins}</td><td class="num">${x.gwins || ''}</td><td>${x.y0}${x.y1 !== x.y0 ? '〜' + x.y1 : ''}</td></tr>`).join('')}
      </tbody></table></div>`
    : p.horses_past.length ? `<h2>過去の馬 <span class="muted small">${p.horses_past_total}頭のうち、G1・重賞・賞金の多い順に${p.horses_past.length}頭</span></h2>${horseRows(p.horses_past)}` : '';
  main.innerHTML = `
    <h1>${esc(p.name)} <span class="muted small">${esc(p.kind_name)}</span></h1>
    <div class="panel"><dl class="kv">${prof.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl></div>
    ${p.years.length ? `<h2>年度別成績 <span class="muted small">JRAのレースのみ</span></h2><div class="scroll"><table><thead><tr><th>年</th><th>順位</th><th>1着</th><th>2着</th><th>3着</th><th>着外</th><th>出走</th><th>勝率</th><th>複勝率</th><th>重賞</th><th>G1</th><th>賞金</th></tr></thead><tbody>
      ${p.years.map((d) => `<tr class="${d.rank === 1 ? 'win' : ''}"><td><a href="#/leading/${p.kind}/${d.year}">${d.year}</a></td><td class="num">${d.rank ?? ''}</td>
        <td class="num">${d.wins}</td><td class="num">${d.seconds}</td><td class="num">${d.thirds}</td><td class="num">${d.starts - d.wins - d.seconds - d.thirds}</td><td class="num">${d.starts}</td>
        <td class="num">${pct(d.win_rate)}</td><td class="num">${pct(d.top3_rate)}</td><td class="num">${d.gwins || ''}</td><td class="num">${d.g1 || ''}</td><td class="num">${yen(d.earn)}</td></tr>`).join('')}
      <tr class="sum"><td>通算</td><td></td><td class="num">${t.wins}</td><td class="num">${t.seconds}</td><td class="num">${t.thirds}</td><td class="num">${t.starts - t.wins - t.seconds - t.thirds}</td><td class="num">${t.starts}</td>
        <td class="num">${pct(t.win_rate)}</td><td class="num">${pct(t.top3_rate)}</td><td class="num">${t.gwins}</td><td class="num">${t.g1}</td><td class="num">${yen(t.earn)}</td></tr>
      </tbody></table></div>` : '<p class="muted">JRAのレースの成績はまだありません。</p>'}
    ${p.awards.length ? `<h2>JRA賞</h2><div class="panel">${p.awards.map((a) => `${a.year} ${esc(a.category)} ${horseLink(a.horse_id, a.horse)}`).join('<br>')}</div>` : ''}
    ${p.graded_wins.length ? `<h2>主な勝ち鞍 <span class="muted small">重賞 ${p.graded_wins.length}勝(交流・海外を含む)</span></h2><div class="scroll"><table><thead><tr><th>年</th><th>レース</th><th>馬</th>${p.kind === 'jockey' ? '' : '<th>騎手</th>'}</tr></thead><tbody>
      ${p.graded_wins.map((x) => `<tr><td>${x.year}</td><td>${x.prehistory ? `${badge(x.grade)}${esc(x.short)} <span class="muted small">前史</span>` : raceLink(x.race_id, x.short, x.grade)}</td>
        <td>${horseLink(x.horse_id, x.horse)}</td>${p.kind === 'jockey' ? '' : `<td>${x.prehistory ? '' : personLink(x.jockey_id, x.jockey)}</td>`}</tr>`).join('')}
      </tbody></table></div>` : ''}
    ${nowList}${pastList}`;
}

// ---- 詳細検索 ----
let findOptions = null;
const FIND_KEYS = ['name', 'sex', 'by_from', 'by_to', 'status', 'region', 'sire', 'dam', 'damsire', 'line', 'family',
  'min_wins', 'min_graded', 'min_g1', 'min_earn', 'owner', 'trainer', 'breeder', 'sort'];

async function pageFind(qs) {
  if (!findOptions) findOptions = await get('search_options');
  const o = findOptions;
  const q = Object.fromEntries(new URLSearchParams(qs || ''));
  const sts = (q.status || '').split(',');
  const v = (k) => esc(q[k] || '');
  const sel = (k, opts) => `<select name="${k}">${opts.map(([val, label]) => `<option value="${esc(val)}" ${String(q[k] ?? '') === String(val) ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select>`;
  const searched = qs != null && qs !== '';
  const r = searched ? await get('find', q) : null;   // 結果を取ってから画面を作る(読み込み中表示に消されないように)
  main.innerHTML = `<h1>馬の詳細検索</h1>
    <form id="find" class="panel find">
      <fieldset><legend>基本</legend>
        <label>馬名 <input type="text" name="name" value="${v('name')}" placeholder="部分一致"></label>
        <label>性 ${sel('sex', [['', 'すべて'], ['牡', '牡'], ['牝', '牝'], ['騸', 'せん']])}</label>
        <label>生年 <input type="number" name="by_from" value="${v('by_from')}" style="width:80px">〜<input type="number" name="by_to" value="${v('by_to')}" style="width:80px"></label>
        <label>地域 ${sel('region', [['jp', '日本の馬'], ['foreign', '外国の馬'], ['all', 'すべて']])}</label>
        <div class="checks">状態 ${o.statuses.map((s) => `<label><input type="checkbox" name="status" value="${s.key}" ${sts.includes(s.key) ? 'checked' : ''}>${esc(s.label)}</label>`).join('')}</div>
      </fieldset>
      <fieldset><legend>血統</legend>
        <label>父 <input type="text" name="sire" value="${v('sire')}"></label>
        <label>母 <input type="text" name="dam" value="${v('dam')}"></label>
        <label>母父 <input type="text" name="damsire" value="${v('damsire')}"></label>
        <label>父系 ${sel('line', [['', 'すべて'], ...o.lines.map((l) => [l.id, l.name + '系'])])}</label>
        <label>牝系 ${sel('family', [['', 'すべて'], ...o.families.map((f) => [f.id, f.name + '系'])])}</label>
      </fieldset>
      <fieldset><legend>成績</legend>
        <label>勝利 <input type="number" name="min_wins" value="${v('min_wins')}" min="0" style="width:60px">勝以上</label>
        <label>重賞 <input type="number" name="min_graded" value="${v('min_graded')}" min="0" style="width:60px">勝以上</label>
        <label>G1 <input type="number" name="min_g1" value="${v('min_g1')}" min="0" style="width:60px">勝以上</label>
        <label>賞金 <input type="number" name="min_earn" value="${v('min_earn')}" min="0" step="0.1" style="width:70px">億円以上</label>
      </fieldset>
      <fieldset><legend>関係者</legend>
        <label>馬主 <input type="text" name="owner" value="${v('owner')}"></label>
        <label>調教師 <input type="text" name="trainer" value="${v('trainer')}"></label>
        <label>生産者 <input type="text" name="breeder" value="${v('breeder')}"></label>
      </fieldset>
      <div class="find-go">並び順 ${sel('sort', o.sorts.map((s) => [s.key, s.label]))} <button type="submit">検索</button> <a href="#/find">条件をクリア</a></div>
    </form>
    <div id="find-result"></div>`;
  $('#find').addEventListener('submit', (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const p = new URLSearchParams();
    for (const k of FIND_KEYS) {
      const vals = fd.getAll(k).filter((x) => x !== '');
      if (vals.length && !(k === 'region' && vals[0] === 'jp') && !(k === 'sort' && vals[0] === 'earnings')) p.set(k, vals.join(','));
    }
    if (![...p.keys()].length) p.set('sort', 'earnings');   // 条件なしでも検索する
    const nq = p.toString();
    if (`#/find?${nq}` === location.hash) route();
    else location.hash = `#/find?${nq}`;
  });
  if (!searched) return;
  $('#find-result').innerHTML = `<h2>検索結果 <span class="muted small">${r.total}頭${r.total > r.limit ? `(上位${r.limit}頭を表示)` : ''}</span></h2>
    ${r.rows.length ? `<div class="scroll"><table><thead><tr><th>馬名</th><th>性</th><th>生年</th><th>父</th><th>母</th><th>母父</th><th>成績</th><th>重賞</th><th>G1</th><th>賞金</th><th>状態</th><th>馬主</th><th>調教師</th></tr></thead><tbody>
    ${r.rows.map((x) => `<tr><td>${horseLink(x.id, x.name)}</td><td>${esc(x.sex)}</td><td>${x.birth_year}</td><td>${horseLink(x.sire_id, x.sire)}</td><td>${horseLink(x.dam_id, x.dam)}</td>
      <td>${horseLink(x.damsire_id, x.damsire)}</td><td>${x.starts}戦${x.wins}勝</td><td class="num">${x.graded || ''}</td><td class="num">${x.g1 || ''}</td>
      <td class="num">${yen(x.earnings)}</td><td>${esc(x.status)}</td><td>${personLink(x.owner_id, x.owner)}</td><td>${personLink(x.trainer_id, x.trainer)}</td></tr>`).join('')}
    </tbody></table></div>` : '<p>条件に合う馬は見つかりませんでした。</p>'}`;
}

// ---- 操作 ----
async function act(body) {
  try {
    const r = await post('act', body);
    flash(r.message);
    await refreshStatus();
    return r;
  } catch (e) { flash(e.message, true); return null; }
}
function flash(msg, err) {
  let el = $('#flash');
  if (!el) { el = document.createElement('div'); el.id = 'flash'; document.body.appendChild(el); }
  el.textContent = msg;
  el.className = err ? 'err' : '';
  el.style.display = 'block';
  clearTimeout(flash.t);
  flash.t = setTimeout(() => { el.style.display = 'none'; }, 4000);
}
// 2回押すと実行するボタン(取り消せない操作用)
function twoStep(btn, label, fn) {
  btn.addEventListener('click', async () => {
    if (!btn.dataset.armed) { btn.dataset.armed = '1'; btn.dataset.orig = btn.textContent; btn.textContent = label; btn.classList.add('danger'); return; }
    btn.disabled = true;
    await fn();
  });
}

const COND_CLASS = { 絶好調: 'c5', 好調: 'c4', 普通: 'c3', 不調: 'c2', 絶不調: 'c1' };
const condBadge = (t) => (t ? `<span class="cond ${COND_CLASS[t] || ''}">${esc(t)}</span>` : '');

// ---- セリ ----
const impText = (im) => (im ? `<span class="grade g${im.grade}">${im.grade}</span> <span class="small">${im.notes.map(esc).join('・')}</span>` : '');
const sibText = (s) => (s && s.n ? `兄弟${s.n}頭 出走${s.runners} 勝ち上がり${s.winners}${s.graded ? ` 重賞勝ち${s.graded}` : ''}${s.best ? ` 最高${yen(s.best)}` : ''}` : '初仔');
routes.push([/^#\/market$/, async () => {
  const [sales, st] = await Promise.all([get('sales'), get('status')]);
  const thisYear = sales.filter((s) => s.year === st.year);
  const past = sales.filter((s) => s.done);
  main.innerHTML = `<h1>セリ</h1>
    <h2>今年のセリ</h2>${thisYear.length ? `<table><thead><tr><th>セリ</th><th>開催</th><th>上場</th><th>結果</th></tr></thead><tbody>
        ${thisYear.map((s) => `<tr><td><a href="#/sale/${s.year}/${s.key}">${esc(s.name)}</a></td><td>${s.week}週目</td><td class="num">${s.n}頭</td>
          <td>${s.done ? `${s.sold}頭落札 平均${yen(s.avg)}` : '<span class="muted">これから</span>'}</td></tr>`).join('')}</tbody></table>`
        : '<p class="muted">上場馬は年明けに決まります。</p>'}
    <p class="small muted">セレクト(7月・1歳と当歳の上物)、サマー(8月・1歳)、オータム(10月・1歳)、繁殖牝馬(12月)。</p>
    <h2>過去のセリ</h2>${past.length ? `<table><thead><tr><th>年</th><th>セリ</th><th>落札</th><th>平均</th><th>最高</th></tr></thead><tbody>
      ${past.map((s) => `<tr><td>${s.year}</td><td><a href="#/sale/${s.year}/${s.key}">${esc(s.name)}</a></td><td class="num">${s.sold}/${s.n}頭</td>
        <td class="num">${yen(s.avg)}</td><td class="num">${yen(s.max)}</td></tr>`).join('')}</tbody></table>` : '<p class="muted">まだありません。</p>'}`;
}]);

routes.push([/^#\/sale\/(\d+)\/(\w+)(?:\?(.*))?$/, async (year, key, qs) => {
  const q = Object.fromEntries(new URLSearchParams(qs || ''));
  const d = await get('catalog', { year, key, ...q });
  const sel = (k, opts) => `<select data-q="${k}">${opts.map(([v, l]) => `<option value="${v}" ${(q[k] || '') === v ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
  const s = d.summary;
  main.innerHTML = `<h1>${d.year}年 ${esc(d.name)} <span class="muted small">${dateShort(d.date)} ${s.n}頭上場${d.done ? ` / ${s.sold}頭落札 平均${yen(s.avg)} 最高${yen(s.max)}` : ''}</span></h1>
    <p><a href="#/market">セリの一覧に戻る</a></p>
    <div class="row filters">${d.key === 'select' ? sel('session', [['', '1歳・当歳'], ['1歳', '1歳'], ['当歳', '当歳']]) : ''}
      ${sel('sex', [['', '牡・牝'], ['牡', '牡'], ['牝', '牝']])} <input id="q-sire" type="text" placeholder="父の名前" value="${esc(q.sire || '')}" style="width:140px"> <button id="q-go">絞り込む</button></div>
    <div class="scroll"><table class="cat"><thead><tr><th>No</th><th>馬</th><th>父</th><th>母(母父)</th><th>生産</th><th>馬体の印象</th><th>母の産駒</th>
      <th>相場</th><th>落札</th></tr></thead><tbody>
    ${d.lots.map((x) => `<tr><td class="num">${x.lot}</td>
      <td>${horseLink(x.id, x.name)}<div class="small muted">${esc(x.session)} ${esc(x.sex || '')}</div></td>
      <td>${horseLink(x.sire_id, x.sire)}</td><td>${horseLink(x.dam_id, x.dam)}${x.damsire ? `<div class="small muted">(${esc(x.damsire)})</div>` : ''}
        ${x.in_foal ? `<div class="small">受胎: ${horseLink(x.in_foal_id, x.in_foal)}</div>` : ''}${x.record ? `<div class="small">${esc(x.record)} ${yen(x.earnings)}</div>` : ''}</td>
      <td class="small">${esc(x.seller || x.breeder || '')}</td><td>${impText(x.impression)}</td><td class="small">${x.siblings ? sibText(x.siblings) : ''}</td>
      <td class="num">${yen(x.est)}</td>
      <td>${x.status === 'sold' ? `${yen(x.price)}<div class="small muted">${esc(x.buyer)}</div>` : x.status === 'unsold' ? '<span class="muted">主取り</span>'
        : x.status === 'withdrawn' ? '<span class="muted">取り消し</span>' : ''}</td></tr>`).join('')}
    </tbody></table></div>`;
  const go = () => {
    const p = new URLSearchParams();
    document.querySelectorAll('.filters select').forEach((s2) => { if (s2.value) p.set(s2.dataset.q, s2.value); });
    if ($('#q-sire').value.trim()) p.set('sire', $('#q-sire').value.trim());
    location.hash = `#/sale/${year}/${key}${p.toString() ? '?' + p : ''}`;
  };
  document.querySelectorAll('.filters select').forEach((s2) => s2.addEventListener('change', go));
  $('#q-go').addEventListener('click', go);
}]);

function salesPanel(h) {
  if (!h.sales || !h.sales.length) return '';
  return `<h2>セリの記録</h2><div class="panel">${h.sales.map((s) => `${s.year}年 <a href="#/sale/${s.year}/${s.key}">${esc(s.name)}</a>(${esc(s.session)}) ${s.status === 'sold' ? `${yen(s.price)} ${esc(s.buyer)}` : '主取り'}`).join('<br>')}</div>`;
}

// ---- セーブ一覧 ----
const fmtSize = (b) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)}GB` : `${Math.max(1, Math.round(b / 1e6))}MB`);
async function pageSaves() {
  const [saves, s] = await Promise.all([get('saves'), get('status')]);
  const cur = saves.current;
  const curInfo = saves.files.find((f) => f.file === cur);
  main.innerHTML = `<h1>セーブ</h1>
    ${cur ? `<div class="panel save-cur"><div class="row"><b>開いているセーブ</b> <span class="savename-big">${esc(cur)}</span>
        <span class="muted">${esc(curInfo?.date || '')}</span></div>
      <p class="small muted">時間を進めるたびに、このセーブに自動で保存されます。</p>
      <div class="row"><b>別名で保存</b> <input id="snap" type="text" value="${esc(cur.replace(/\.db$/, ''))}_${s.year || ''}_${s.week || 0}週" style="width:240px">.db
        <button id="snap-btn">保存</button> <span class="small muted">今の状態をコピーして残します(開いているのは今のセーブのまま)</span></div></div>`
      : '<div class="notice">セーブを選んでください。続きから眺めるセーブの「開く」を押すか、新しい世界を作ります。</div>'}
    <div class="row" style="margin:12px 0"><a class="btn" href="#/new">新しい世界を作る</a></div>
    ${saves.files.length ? `<div class="scroll"><table class="saves"><thead><tr><th>セーブ</th><th>ゲーム内の日付</th><th>最後に開いた</th><th>容量</th><th></th></tr></thead><tbody>
      ${saves.files.map((f) => `<tr class="${f.file === cur ? 'mine' : ''}" data-f="${esc(f.file)}">
        <td><span class="fname">${esc(f.file)}</span>${f.file === cur ? ' <span class="badge mine-b">開いている</span>' : ''}
          <div class="rename-box hidden"><input type="text" class="rn" value="${esc(f.file.replace(/\.db$/, ''))}" style="width:200px">.db <button class="rn-go">変える</button> <button class="rn-cancel">やめる</button></div></td>
        <td>${f.broken ? '<span class="err">読めないファイル</span>' : esc(f.date || '-')}</td>
        <td class="num">${esc(f.modified)}</td><td class="num">${fmtSize(f.size)}</td>
        <td class="actions">${f.file === cur ? '' : `<button class="open-save primary-btn" ${f.broken ? 'disabled' : ''}>開く</button>`}
          <button class="rn-open">名前を変える</button></td></tr>`).join('')}
    </tbody></table></div>` : '<p class="muted">セーブはまだありません。「新しい世界を作る」から始めてください。</p>'}`;
  if ($('#snap-btn')) $('#snap-btn').addEventListener('click', async () => {
    try { const r = await post('snapshot', { name: $('#snap').value }); flash(`${r.name} として保存しました`); route(); } catch (e) { flash(e.message, true); }
  });
  document.querySelectorAll('table.saves tr[data-f]').forEach((tr) => {
    const f = tr.dataset.f;
    const box = tr.querySelector('.rename-box');
    const ob = tr.querySelector('.open-save');
    if (ob) ob.addEventListener('click', async () => {
      ob.disabled = true; ob.textContent = '開いています…';
      try { await post('load', { file: f }); await refreshStatus(); location.hash = '#/'; } catch (e) { flash(e.message, true); ob.disabled = false; ob.textContent = '開く'; }
    });
    tr.querySelector('.rn-open').addEventListener('click', () => { box.classList.remove('hidden'); box.querySelector('.rn').select(); });
    tr.querySelector('.rn-cancel').addEventListener('click', () => box.classList.add('hidden'));
    const go = async () => {
      try { const r = await post('rename', { file: f, name: box.querySelector('.rn').value }); flash(`${r.name} に変えました`); await refreshStatus(); route(); } catch (e) { flash(e.message, true); }
    };
    tr.querySelector('.rn-go').addEventListener('click', go);
    box.querySelector('.rn').addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); if (e.key === 'Escape') box.classList.add('hidden'); });
  });
}
routes.push([/^#\/saves$/, pageSaves]);

// ---- ファン投票 ----
routes.push([/^#\/fanvote(?:\/(\d+))?$/, async (year) => {
  const d = await get('fanvote', year ? { year } : {});
  main.innerHTML = `<h1>${d.year}年 ファン投票 <span class="muted small">宝塚記念・有馬記念</span></h1>
    <div class="tabs">${d.years.map((y) => `<a href="#/fanvote/${y}" class="${y === d.year ? 'on' : ''}">${y}</a>`).join('')}</div>
    <p class="small muted">レースの5週前・4週前に中間発表、2週前に最終結果。最終結果の上位10頭は優先出走できます。</p>
    ${d.races.length ? d.races.map((r) => {
      const fin = r.stages.find((s) => s.stage === 3) || r.stages[r.stages.length - 1];
      const prev = {};
      r.stages.filter((s) => s.stage < fin.stage).forEach((s) => s.rows.forEach((x) => { prev[x.id] = prev[x.id] || {}; prev[x.id][s.stage] = x.rank; }));
      return `<h2>${r.race_id ? raceLink(r.race_id, r.race, 'G1') : `${badge('G1')}${esc(r.race)}`} <span class="muted small">${esc(fin.label)}</span></h2>
        <div class="scroll"><table><thead><tr><th>順位</th><th>馬名</th><th>性齢</th><th>得票数</th>${r.stages.filter((s) => s.stage < fin.stage).map((s) => `<th>${esc(s.label.replace('発表', ''))}</th>`).join('')}<th>成績</th><th>本番</th></tr></thead><tbody>
        ${fin.rows.map((x) => `<tr><td class="num">${x.rank}${fin.stage === 3 && x.rank <= r.priority ? ' <span class="small muted">優先</span>' : ''}</td>
          <td>${horseLink(x.id, x.name)}</td><td>${esc(x.sexage)}</td>
          <td class="num">${x.votes.toLocaleString()}票</td>
          ${r.stages.filter((s) => s.stage < fin.stage).map((s) => `<td class="num small muted">${prev[x.id]?.[s.stage] ? prev[x.id][s.stage] + '位' : '-'}</td>`).join('')}
          <td class="small">${esc(x.record)}${x.g1 ? ` G1 ${x.g1}勝` : x.graded ? ` 重賞${x.graded}勝` : ''}</td>
          <td class="small">${x.ran ? (x.finish ? `${x.finish}着` : '出走') : r.race_id ? '<span class="muted">出走せず</span>' : ''}</td></tr>`).join('')}
        </tbody></table></div>`;
    }).join('') : '<p class="muted">この年のファン投票はまだありません(宝塚記念は5月中旬、有馬記念は11月中旬から発表)。</p>'}`;
}]);

// ---- 顕彰馬 ----
routes.push([/^#\/hof$/, async () => {
  const d = await get('hof');
  const row = (x, removed) => `<tr><td class="num">${x.year}</td><td>${horseLink(x.id, x.name)}${x.prehistory ? ' <span class="small muted">前史</span>' : ''}</td>
    <td>${esc(x.sex)} ${x.birth_year}年生</td><td>${horseLink(x.sire_id, x.sire)}</td><td>${esc(x.record)}<div class="small muted">${yen(x.earnings)}</div></td>
    <td class="small">${x.g1 ? `G1 ${x.g1}勝: ${x.g1_names.map(esc).join('・')}` : '-'}</td>
    <td class="small">${esc(x.reasons || '-')}</td><td class="small">${x.how === 'manual' ? '手動' : '自動'}</td>
    <td>${removed ? `<button class="hof-add" data-id="${x.id}">戻す</button>` : `<button class="hof-rm" data-id="${x.id}" data-l="本当に外す">外す</button>`}</td></tr>`;
  const head = '<thead><tr><th>選出</th><th>馬名</th><th>性・生年</th><th>父</th><th>成績</th><th>G1の勝ち鞍</th><th>選出の理由</th><th></th><th></th></tr></thead>';
  main.innerHTML = `<h1>顕彰馬 <span class="muted small">${d.rows.length}頭</span></h1>
    <p class="small muted">自動の基準: ${esc(d.rule)}。ほかの引退馬も、馬のページの「顕彰馬に加える」で加えられます。外した馬は自動で選び直しません。</p>
    ${d.rows.length ? `<div class="scroll"><table>${head}<tbody>${d.rows.map((x) => row(x, false)).join('')}</tbody></table></div>` : '<p class="muted">まだ顕彰馬はいません。</p>'}
    ${d.removed.length ? `<h2>外した馬</h2><div class="scroll"><table>${head}<tbody>${d.removed.map((x) => row(x, true)).join('')}</tbody></table></div>` : ''}`;
  document.querySelectorAll('button.hof-rm').forEach((b) => twoStep(b, b.dataset.l, async () => { if (await act({ action: 'hof_remove', horse_id: b.dataset.id })) route(); }));
  document.querySelectorAll('button.hof-add').forEach((b) => b.addEventListener('click', async () => { if (await act({ action: 'hof_add', horse_id: b.dataset.id })) route(); }));
}]);
function hofPanel(h) {
  const f = h.hof;
  if (!f || (!f.inducted && !f.can_add)) return '';
  return `<div class="panel hof-panel"><div class="row">${f.inducted ? `<b>顕彰馬</b> <span class="small muted">${f.year}年選出・${f.how === 'manual' ? '手動' : '自動'}${f.reasons ? `(${esc(f.reasons)})` : ''}</span>
      <a href="#/hof">顕彰馬の一覧</a> <button id="hof-rm">顕彰馬から外す</button>`
    : `<span class="muted">${f.removed ? '顕彰馬から外した馬です。' : ''}</span><button id="hof-add">顕彰馬に加える</button>`}</div></div>`;
}
function wireHof(h) {
  if ($('#hof-rm')) twoStep($('#hof-rm'), '本当に外す', async () => { if (await act({ action: 'hof_remove', horse_id: h.id })) route(); });
  if ($('#hof-add')) $('#hof-add').addEventListener('click', async () => { if (await act({ action: 'hof_add', horse_id: h.id })) route(); });
}
