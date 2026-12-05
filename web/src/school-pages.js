// School profiles by pincode (Delhi, UDISE+ 2024-25): a browsable list of pincodes and one pincode's full profile next to Delhi.
// Replaces the old Flask /schools and /schools/<pincode> pages. A profile describes the schools of a postal area; it is not a score.
import { OFFLINE_MESSAGE, requestJson } from './api.js';
import { esc } from './html.js';

export const MIX_COLORS = { // the old site's colours, one per category key
  dept_education: '#176b70', local_body: '#2878b5', aided: '#8b46a5', private_unaided: '#db7618', central: '#5f3dc4', other: '#8a97a5',
  pre_primary: '#e8590c', primary: '#2f9e44', upper_primary: '#1098ad', secondary: '#2878b5', higher_secondary: '#8b46a5',
  cbse: '#176b70', state_board: '#db7618', icse: '#5f3dc4', no_secondary: '#c3ccd6',
  english: '#2878b5', hindi: '#e8590c', urdu: '#2f9e44',
};
export const LIST_INDICATORS = [ // the four the pincode list carries
  ['pupil_teacher_ratio', 'Pupil-teacher ratio', 'students per teacher'],
  ['students_per_classroom', 'Students per classroom', 'students'],
  ['pct_postgraduate_teachers', 'Postgraduate teachers', '% of teachers'],
  ['pct_computer_trained_teachers', 'Computer-trained teachers', '% of teachers'],
];
const MANAGEMENT_KEY = [['dept_education', 'Dept. of Education'], ['local_body', 'Local body'], ['aided', 'Govt. aided'], ['private_unaided', 'Private unaided'], ['central', 'Central govt.'], ['other', 'Other']];
export const SORTS = { pincode: 'Pincode', schools: 'Most schools', private: 'Private share', ptr: 'Pupil-teacher ratio' };
export const CAVEATS = [
  'A profile, not a quality score: pincode explains little of the difference between schools, so one number per pincode would hide most of it.',
  'Staffing and resource figures are reported by the schools themselves. They describe resources, not learning outcomes or teaching quality.',
  'Pincodes are postal areas, not the map’s 1 km grid cells, and the source has no school names or locations.',
];

// ---------- pure helpers (tested) ----------

export const isPincode = (p) => /^\d{6}$/.test(String(p ?? '').trim());
export const pincodeUrl = (p) => (isPincode(p) ? `/api/schools/pincodes/${String(p).trim()}` : null);

const isPct = (unit) => String(unit || '').startsWith('%');
const fmt = (v, pct) => (v == null ? '' : pct ? `${Math.round(v)}%` : (+v).toFixed(1));

// Median with the 10th–90th percentile range, or null when the API hides it (`shown` false: fewer than 5 schools report it).
export function statText(stats, unit) {
  if (!stats?.shown || stats.median == null) return null;
  const pct = isPct(unit);
  const range = stats.p10 != null && stats.p90 != null ? (pct ? `${Math.round(stats.p10)}–${Math.round(stats.p90)}%` : `${fmt(stats.p10)}–${fmt(stats.p90)}`) : '';
  return { median: fmt(stats.median, pct), range };
}

const mix = (items = []) => items.filter((m) => m.count > 0).map((m) => ({
  key: m.key, label: String(m.label), count: m.count, pct: +m.pct || 0, color: MIX_COLORS[m.key] || MIX_COLORS.other,
}));

export function listView(data, { filter = '', sort = 'pincode' } = {}) {
  const q = String(filter).replace(/\D/g, '');
  const min = data?.metadata?.min_schools_for_range ?? 5;
  const row = (p) => ({
    pincode: p.pincode, schools: p.schools, privatePct: p.private_pct, management: mix(p.management), hasBoundary: p.has_boundary !== false,
    ptr: p.indicators?.pupil_teacher_ratio, cells: LIST_INDICATORS.map(([k, , unit]) => statText(p.indicators?.[k], unit)),
  });
  const by = {
    pincode: (a, b) => a.pincode.localeCompare(b.pincode),
    schools: (a, b) => b.schools - a.schools || a.pincode.localeCompare(b.pincode),
    private: (a, b) => b.privatePct - a.privatePct || a.pincode.localeCompare(b.pincode),
    ptr: (a, b) => (b.ptr?.shown ? b.ptr.median : -1) - (a.ptr?.shown ? a.ptr.median : -1) || a.pincode.localeCompare(b.pincode),
  }[sort] || ((a, b) => a.pincode.localeCompare(b.pincode));
  const all = (data?.pincodes || []).map(row);
  const rows = all.filter((r) => !q || r.pincode.includes(q)).sort(by);
  const d = data?.delhi;
  return {
    rows, total: all.length, min,
    delhi: d ? { schools: d.schools, management: mix(d.management), cells: LIST_INDICATORS.map(([k, , unit]) => statText(d.indicators?.[k], unit)) } : null,
    meta: data?.metadata || null,
    empty: rows.length ? '' : q ? `No Delhi pincode in the data contains “${q}”.` : 'No pincodes in the data.',
  };
}

export function detailView(data) {
  const min = data?.metadata?.min_schools_for_range ?? 5;
  return {
    pincode: data.pincode, hasBoundary: data.has_boundary !== false,
    stats: [['schools', data.schools], ['students enrolled', data.students], ['teachers', data.teachers]].map(([l, v]) => ({ label: l, value: (v ?? 0).toLocaleString('en-IN') })),
    mixes: [
      ['Who runs the schools', mix(data.management), ''],
      ['Highest level offered', mix(data.stage), ''],
      ['Board', mix(data.board), 'Secondary-section board, or the higher-secondary board if there is none.'],
      ['Main medium of instruction', mix(data.medium), ''],
    ].map(([title, items, note]) => ({ title, items, note })),
    indicators: (data.indicators || []).map((i) => ({
      label: i.label, unit: i.unit, here: statText(i.here, i.unit), delhi: statText(i.delhi, i.unit), n: i.here?.n ?? 0,
      hidden: !i.here?.shown ? (i.here?.n ? `${i.here.n} school${i.here.n === 1 ? ' reports' : 's report'} this; ranges need at least ${min}` : 'No school here reports this') : '',
    })),
    shares: (data.shares || []).map((s) => ({
      label: s.label,
      here: s.here?.pct == null ? '–' : `${Math.round(s.here.pct)}%`, of: s.here?.n ? `${s.here.yes} of ${s.here.n}` : 'no schools report this',
      delhi: s.delhi?.pct == null ? '–' : `${Math.round(s.delhi.pct)}%`,
    })),
    delhi: data.delhi || null,
    meta: data.metadata || null,
    min,
  };
}

export function mixBarHtml(items, label) {
  const aria = items.map((m) => `${m.label} ${Math.round(m.pct)}%`).join(', ');
  return `<div class="school-bar" role="img" aria-label="${esc(label)}: ${esc(aria)}">${items.map((m) => `<span style="width:${+m.pct}%;background:${esc(m.color)}" title="${esc(m.label)}: ${m.count} (${Math.round(m.pct)}%)"></span>`).join('')}</div>`;
}

const legendHtml = (items) => `<ul class="school-legend">${items.map((m) => `<li><i style="background:${esc(m.color)}"></i>${esc(m.label)}: ${m.count.toLocaleString('en-IN')} (${Math.round(m.pct)}%)</li>`).join('')}</ul>`;
const statHtml = (s) => (s ? `<b>${esc(s.median)}</b>${s.range ? ` <small>(${esc(s.range)})</small>` : ''}` : '<span class="muted" title="Fewer than 5 schools report this, so no range is shown">–</span>');

export function readingGuideHtml(meta) {
  if (!meta) return '';
  const list = (t) => (t?.length ? `<ul>${t.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : '');
  return `<details class="tool-guide"><summary>How to read this</summary>${list(meta.rules)}
    ${meta.not_shown?.length ? `<h5>Not shown</h5>${list(meta.not_shown)}` : ''}${meta.limitations?.length ? `<h5>Limitations</h5>${list(meta.limitations)}` : ''}
    <p class="fine">${esc((meta.schools_total ?? 0).toLocaleString('en-IN'))} schools in ${esc(meta.pincode_count)} pincodes; ${esc(meta.schools_without_pincode ?? 0)} schools have no pincode and are left out. Source: ${esc(meta.source || 'UDISE+ Delhi 2024-25')}.${meta.generated_at_utc ? ` Built ${esc(String(meta.generated_at_utc).slice(0, 10))}.` : ''}</p></details>`;
}

export function listHtml(view) {
  const delhi = view.delhi ? `<li class="sp-row sp-delhi"><span class="sp-pin">All Delhi</span><span class="sp-n">${view.delhi.schools.toLocaleString('en-IN')}</span>${mixBarHtml(view.delhi.management, 'Management')}<span class="sp-ptr">${statHtml(view.delhi.cells[0])}</span></li>` : '';
  const rows = view.rows.map((r) => `<li><button type="button" class="sp-row" data-pin="${esc(r.pincode)}"><span class="sp-pin">${esc(r.pincode)}</span><span class="sp-n">${r.schools.toLocaleString('en-IN')}</span>${mixBarHtml(r.management, 'Management')}<span class="sp-ptr">${statHtml(r.cells[0])}</span></button></li>`).join('');
  return `<div class="sp-head"><span>Pincode</span><span>Schools</span><span>Run by</span><span>Pupils/teacher</span></div>
    <ol class="sp-list">${delhi}${rows}</ol>${view.empty ? `<p class="fine">${esc(view.empty)}</p>` : ''}
    <ul class="school-legend">${MANAGEMENT_KEY.map(([k, l]) => `<li><i style="background:${MIX_COLORS[k]}"></i>${esc(l)}</li>`).join('')}</ul>
    <p class="fine">Pupils per teacher: median, with the 10th–90th percentile range of schools in brackets; “–” means fewer than ${esc(view.min)} schools report it. Open a pincode for boards, medium, levels and the other ranges.</p>`;
}

export function detailHtml(v) {
  const mixes = v.mixes.filter((m) => m.items.length).map((m) => `<section class="sp-mix"><div class="tool-k">${esc(m.title)}</div>${mixBarHtml(m.items, m.title)}${legendHtml(m.items)}${m.note ? `<p class="fine">${esc(m.note)}</p>` : ''}</section>`).join('');
  const ind = v.indicators.map((i) => `<tr><td>${esc(i.label)}<small>${esc(i.unit)}</small></td><td>${statHtml(i.here)}${i.hidden ? `<small>${esc(i.hidden)}</small>` : `<small>${i.n} schools</small>`}</td><td>${statHtml(i.delhi)}</td></tr>`).join('');
  const shares = v.shares.map((s) => `<tr><td>${esc(s.label)}</td><td><b>${esc(s.here)}</b><small>${esc(s.of)}</small></td><td><b>${esc(s.delhi)}</b></td></tr>`).join('');
  return `<button type="button" class="linkbtn sp-back" data-back>← All pincodes</button>
    <h3 class="sp-title">Pincode ${esc(v.pincode)}</h3>
    <div class="sp-stats">${v.stats.map((s) => `<div><b>${esc(s.value)}</b><small>${esc(s.label)}</small></div>`).join('')}</div>
    <p class="tool-note">This is a <b>profile, not a score</b>: how the schools of this postal area differ, next to all of Delhi. Staffing and resource figures are reported by schools; they are not measures of teaching quality or results.</p>
    ${v.hasBoundary ? '' : '<p class="fine">This pincode has no boundary in the pincode map file, so a map click never lands on it; it is reachable only from this list.</p>'}
    ${mixes}
    <section><div class="tool-k">Ranges across schools</div>
    <p class="fine">Median, with the 10th–90th percentile range of schools in brackets. A wide range means the schools here differ a lot. “–” means fewer than ${esc(v.min)} schools report it, so no median or range is shown.</p>
    <table class="sp-table"><tr><th>Indicator</th><th>This pincode</th><th>Delhi</th></tr>${ind}${shares}</table></section>
    ${readingGuideHtml(v.meta)}`;
}

// ---------- the panel ----------

export function initSchoolPages(root) {
  root.innerHTML = `
    <div id="sp-index">
      <p class="fine">How Delhi’s schools differ by postal area: who runs them, what they teach up to, and staffing ranges. UDISE+ 2024-25 open data.</p>
      <ul class="tool-caveats">${CAVEATS.map((c) => `<li>${esc(c)}</li>`).join('')}</ul>
      <div class="tool-grid2 sp-tools">
        <label>Find a pincode<input id="sp-filter" type="search" inputmode="numeric" placeholder="e.g. 110094" autocomplete="off"></label>
        <label>Sort by<select id="sp-sort">${Object.entries(SORTS).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join('')}</select></label>
      </div>
      <div class="tool-msg" id="sp-msg" role="status" aria-live="polite" hidden></div>
      <div id="sp-list"></div>
      <div id="sp-guide"></div>
    </div>
    <div id="sp-detail" hidden></div>`;
  const msg = root.querySelector('#sp-msg');
  const index = root.querySelector('#sp-index');
  const detail = root.querySelector('#sp-detail');
  let data = null, loading = null, token = 0;
  const say = (box, text, kind = '') => { box.hidden = !text; box.className = `tool-msg ${kind}`; box.textContent = text; };

  function renderList() {
    if (!data) return;
    const view = listView(data, { filter: root.querySelector('#sp-filter').value, sort: root.querySelector('#sp-sort').value });
    const list = root.querySelector('#sp-list');
    list.innerHTML = listHtml(view);
    list.querySelectorAll('[data-pin]').forEach((b) => (b.onclick = () => openPincode(b.dataset.pin)));
    if (!root.querySelector('#sp-guide').innerHTML) root.querySelector('#sp-guide').innerHTML = readingGuideHtml(view.meta);
  }

  function loadList() {
    loading ||= requestJson('/api/schools/pincodes').then((d) => { data = d; say(msg, ''); renderList(); })
      .catch((e) => { loading = null; say(msg, e?.message || OFFLINE_MESSAGE, 'err'); });
    return loading;
  }

  function showIndex() {
    token++;
    detail.hidden = true;
    index.hidden = false;
    loadList();
  }

  async function openPincode(pin) {
    const mine = ++token;
    index.hidden = true;
    detail.hidden = false;
    const url = pincodeUrl(pin);
    detail.innerHTML = '<button type="button" class="linkbtn sp-back" data-back>← All pincodes</button><div class="tool-msg wait">Loading the profile…</div>';
    detail.querySelector('[data-back]').onclick = showIndex;
    if (!url) { detail.querySelector('.tool-msg').className = 'tool-msg err'; detail.querySelector('.tool-msg').textContent = `“${pin}” is not a 6-digit pincode.`; return; }
    try {
      const d = await requestJson(url);
      if (mine !== token) return;
      detail.innerHTML = detailHtml(detailView(d));
    } catch (e) {
      if (mine !== token) return;
      const box = detail.querySelector('.tool-msg');
      box.className = 'tool-msg err';
      box.textContent = e?.message || OFFLINE_MESSAGE;
    }
    detail.querySelector('[data-back]').onclick = showIndex;
    detail.scrollTop = 0;
    root.closest('.tools-scroll')?.scrollTo(0, 0);
  }

  root.querySelector('#sp-filter').oninput = renderList;
  root.querySelector('#sp-sort').onchange = renderList;
  root.querySelector('#sp-filter').onkeydown = (e) => { if (e.key === 'Enter' && isPincode(e.target.value)) openPincode(e.target.value.trim()); };
  loadList();
  return { openPincode, showIndex };
}
