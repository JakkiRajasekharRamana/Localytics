// Air-quality explorer: cached data.gov.in searches for any Indian state (and optional city), their monitoring stations on the map
// coloured by the API's indicative PM2.5 band, and every pollutant of a station on click. Replaces the old Flask /air-quality page.
import maplibregl from 'maplibre-gl';
import { ApiError, OFFLINE_MESSAGE, queryString, requestJson } from './api.js';
import { esc } from './html.js';
import { boundsOf, fitPadding, setSource, setVisible, showInPanel } from './tool-map.js';

export const MAX_FILTER = 100;
// The API's bands (api/air.py), in order; used for the legend. Not an official AQI.
export const BANDS = [
  { label: 'Good', upper: 30, color: '#008000' },
  { label: 'Satisfactory', upper: 60, color: '#8fbc3f' },
  { label: 'Moderate', upper: 90, color: '#ffff00' },
  { label: 'Poor', upper: 120, color: '#ff9900' },
  { label: 'Very poor', upper: 250, color: '#ff0000' },
  { label: 'Severe', upper: null, color: '#800000' },
  { label: 'No PM2.5 data', upper: null, color: '#808080' },
];
const NO_DATA = BANDS.at(-1);
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const LAYERS = ['tool-air-dots'];

// ---------- pure helpers (tested) ----------

export const safeColor = (c) => (/^#[0-9a-f]{3,8}$/i.test(String(c ?? '')) ? c : NO_DATA.color);
export const titleCase = (s) => String(s ?? '').trim().replace(/\s+/g, ' ').replace(/(^|[\s(-])(\p{L})/gu, (_, a, b) => a + b.toUpperCase());

export function placeLabel(state, city) {
  const st = titleCase(state);
  // scripts/refresh_air_openaq.py caches Delhi's OpenAQ reference monitors under the city "openaq".
  if (String(city ?? '').trim().toLowerCase() === 'openaq') return `${st} (OpenAQ monitors)`;
  return city && String(city).trim() ? `${titleCase(city)}, ${st}` : `${st} (whole state)`;
}

// Validates the two filters the way the API does: a state of 1–100 characters, a city of at most 100.
export function airQuery(state, city = '') {
  const s = String(state ?? '').trim(), c = String(city ?? '').trim();
  if (!s) return { error: 'Enter a state or union territory, for example Maharashtra.' };
  if (s.length > MAX_FILTER || c.length > MAX_FILTER) return { error: `Keep the state and city under ${MAX_FILTER} characters each.` };
  return { state: s, city: c };
}

export const stationsUrl = ({ state, city }) => `/api/air/stations${queryString({ state, city })}`;
export const refreshRequest = ({ state, city }) => ({ url: '/api/air/refresh', method: 'POST', body: { state, city: city || '' } });

// "2026-11-24T23:00:00+05:30" -> "24 Nov 2026, 23:00 IST"; "+00:00" -> UTC. Read from the string, so the browser's time zone never matters.
export function formatStamp(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::[\d.]+)?(Z|[+-]\d{2}:\d{2})?$/.exec(String(iso ?? ''));
  if (!m) return iso ? String(iso) : '';
  const zone = { '+05:30': 'IST', '+00:00': 'UTC', Z: 'UTC' }[m[6]] ?? (m[6] ? `UTC${m[6]}` : '');
  return `${+m[3]} ${MONTHS[+m[2] - 1]} ${m[1]}, ${m[4]}:${m[5]}${zone ? ' ' + zone : ''}`;
}

// data.gov.in's "DD-MM-YYYY HH:MM:SS" (India time) -> "24 Nov 2026, 23:00 IST".
export function formatReadingTime(s) {
  const m = /^(\d{2})-(\d{2})-(\d{4}) (\d{2}):(\d{2})/.exec(String(s ?? ''));
  return m ? `${+m[1]} ${MONTHS[+m[2] - 1]} ${m[3]}, ${m[4]}:${m[5]} IST` : s ? String(s) : '';
}

const value = (v) => (v == null || v === '' || String(v).toUpperCase() === 'NA' ? '–' : String(v));
const ORDER = ['PM2.5', 'PM10', 'NO2', 'SO2', 'CO', 'OZONE', 'NH3'];
const rank = (id) => { const i = ORDER.indexOf(String(id).toUpperCase()); return i < 0 ? ORDER.length : i; };

export function stationView(s, i = 0) {
  const band = { label: s.band?.label || NO_DATA.label, color: safeColor(s.band?.color) };
  const updated = formatStamp(s.updated);
  const readings = [...(s.readings || [])]
    .sort((a, b) => rank(a.pollutant_id) - rank(b.pollutant_id) || String(a.pollutant_id).localeCompare(String(b.pollutant_id)))
    .map((r) => ({ pollutant: String(r.pollutant_id ?? '?'), avg: value(r.avg_value), min: value(r.min_value), max: value(r.max_value), time: formatReadingTime(r.last_update) }));
  return {
    i, name: String(s.name || 'Unnamed station'), lat: +s.lat, lon: +s.lon, pm25: s.pm25 ?? null,
    pmText: s.pm25 == null ? 'No PM2.5 reading' : `PM2.5 ${s.pm25} µg/m³`, band, updated,
    timeText: updated ? `Reading from ${updated}` : 'Reading time not given', readings,
  };
}

// The /api/air/stations (or /api/air/refresh) body as what the panel and the map show. Stations are listed worst PM2.5 first.
export function stationsView(data) {
  const stations = (data?.stations || []).map(stationView);
  const listed = [...stations].sort((a, b) => (b.pm25 ?? -1) - (a.pm25 ?? -1) || a.name.localeCompare(b.name));
  const counts = data?.counts || {};
  const legend = BANDS.map((b) => ({ ...b, n: stations.filter((s) => s.band.label === b.label).length })).filter((b) => b.n);
  const summary = [`${(counts.stations ?? stations.length).toLocaleString('en-IN')} stations`, `${(counts.records ?? 0).toLocaleString('en-IN')} readings`];
  if (counts.skipped) summary.push(`${counts.skipped} skipped for missing coordinates`);
  return {
    title: placeLabel(data?.state, data?.city),
    fetched: data?.fetched_at ? `Fetched ${formatStamp(data.fetched_at)}` : '',
    summary: summary.join(' · '),
    empty: stations.length === 0,
    stations, listed, legend,
    bounds: boundsOf(stations),
    notCached: data?.cached === false,
  };
}

export function stationsGeoJSON(view) {
  return { type: 'FeatureCollection', features: view.stations.filter((s) => Number.isFinite(s.lat) && Number.isFinite(s.lon)).map((s) => ({
    type: 'Feature', id: s.i, properties: { i: s.i, color: s.band.color, pm: s.pm25 ?? -1 }, geometry: { type: 'Point', coordinates: [s.lon, s.lat] } })) };
}

export function searchesView(data) {
  return (data?.searches || []).map((s) => ({
    state: s.state, city: s.city || '', label: placeLabel(s.state, s.city),
    meta: `${(s.records ?? 0).toLocaleString('en-IN')} readings · fetched ${formatStamp(s.fetched_at)}`,
  }));
}

// What to tell the user for a failed load ("load") or refresh ("refresh"). `detail` is the API's own text, shown under the explanation.
export function airErrorText(err, action, query = {}) {
  const status = err instanceof ApiError || err?.status != null ? err.status : 0;
  const detail = err?.body?.detail && typeof err.body.detail === 'string' ? err.body.detail : '';
  if (!status) return { text: err?.message || OFFLINE_MESSAGE, detail: '' };
  if (status === 503 && action === 'refresh') {
    return { text: 'Fetching fresh readings needs a data.gov.in API key, and the API has none. Add DATA_GOV_API_KEY=<your key> to the .env file in the repository root (a free key from data.gov.in), then restart the API. Cached searches still work without it.', detail };
  }
  if (status === 502) return { text: 'data.gov.in did not answer properly, so the cached readings were left as they were. Try again in a minute, or narrow the search to one city.', detail };
  if (status === 404 && action === 'load') {
    return { text: `Nothing is cached for ${query.state ? placeLabel(query.state, query.city) : 'that search'} yet. Pick a cached search below, or fetch fresh readings from data.gov.in.`, detail };
  }
  return { text: detail || err.message, detail: '' };
}

export function stationPopupHtml(s) {
  const span = (r) => (r.min === '–' && r.max === '–' ? '–' : `${esc(r.min)}–${esc(r.max)}`);
  const rows = s.readings.map((r) => `<tr><td>${esc(r.pollutant)}</td><td>${esc(r.avg)}</td><td>${span(r)}</td>${r.time && r.time !== s.updated ? `<td>${esc(r.time)}</td>` : '<td></td>'}</tr>`).join('');
  return `<div class="tp"><b class="tp-name">${esc(s.name)}</b>
    <div class="tp-pm"><i style="background:${esc(s.band.color)}"></i>${esc(s.pmText)} · ${esc(s.band.label)}</div>
    <small>${esc(s.timeText)}</small>
    ${rows ? `<table><tr><th>Pollutant</th><th>Avg</th><th>Min–max</th><th></th></tr>${rows}</table>` : '<small>No pollutant readings.</small>'}
    <small>Values as published by CPCB on data.gov.in. PM2.5 and PM10 in µg/m³.</small></div>`;
}

export function stationsListHtml(view) {
  if (view.empty) return '<p class="fine">No stations with coordinates in this search. Check the spelling, or leave City blank to see the whole state.</p>';
  const legend = view.legend.map((b) => `<span><i style="background:${esc(b.color)}"></i>${esc(b.label)} <small>${b.n}</small></span>`).join('');
  const items = view.listed.map((s) => `<li><button type="button" data-i="${s.i}"><i style="background:${esc(s.band.color)}"></i><span class="tl-name">${esc(s.name)}<small>${esc(s.updated || 'time not given')}</small></span><b>${s.pm25 == null ? '–' : esc(s.pm25)}</b></button></li>`).join('');
  return `<div class="tool-summary"><b>${esc(view.title)}</b><small>${esc(view.summary)}${view.fetched ? ' · ' + esc(view.fetched) : ''}</small></div>
    ${view.notCached ? '<p class="tool-note">These readings could not be saved to the cache; they are shown but not stored.</p>' : ''}
    <div class="air-bands tool-bands">${legend}</div>
    <div class="tool-k">Stations, worst PM2.5 first <small>µg/m³</small></div>
    <ol class="tool-list">${items}</ol>`;
}

// ---------- the panel ----------

export function initAirExplorer(root, ctx) {
  root.innerHTML = `
    <form class="tool-form" id="air-form" novalidate>
      <label><span>State or union territory</span><input name="state" maxlength="${MAX_FILTER}" placeholder="e.g. Maharashtra" autocomplete="off" list="air-states"></label>
      <label><span>City <small>(optional)</small></span><input name="city" maxlength="${MAX_FILTER}" placeholder="Leave blank for the whole state" autocomplete="off"></label>
      <datalist id="air-states"></datalist>
      <div class="tool-actions"><button class="primary" type="submit">Show cached readings</button><button class="ghost" type="button" id="air-refresh">Fetch fresh from data.gov.in</button><button class="linkbtn" type="button" id="air-clear" hidden>Clear from map</button></div>
    </form>
    <div class="tool-msg" id="air-msg" role="status" aria-live="polite" hidden></div>
    <div id="air-result"></div>
    <details class="tool-cached" id="air-cached-box" open><summary>Cached searches</summary><ul class="tool-cached-list" id="air-searches"><li class="fine">Loading…</li></ul></details>
    <p class="fine">Readings: CPCB real-time air quality on data.gov.in. Colours are indicative PM2.5 bands (assumed µg/m³), not the official AQI; grey means no valid PM2.5 reading. Works for any state in the dataset, not only Delhi and Gurugram.</p>`;
  const form = root.querySelector('#air-form');
  const msg = root.querySelector('#air-msg');
  const result = root.querySelector('#air-result');
  const refreshBtn = root.querySelector('#air-refresh');
  let view = null, popup = null, busy = false, clickBound = false, token = 0;

  const say = (text, kind = '', detail = '') => {
    msg.hidden = !text;
    msg.className = `tool-msg ${kind}`;
    msg.innerHTML = text ? `${esc(text)}${detail ? `<small>The API said: ${esc(detail)}</small>` : ''}` : '';
  };
  const setBusy = (on) => { busy = on; for (const b of form.querySelectorAll('button')) b.disabled = on; };

  async function loadSearches() {
    const list = root.querySelector('#air-searches');
    try {
      const rows = searchesView(await requestJson('/api/air/searches'));
      root.querySelector('#air-states').innerHTML = [...new Set(rows.map((r) => titleCase(r.state)))].map((s) => `<option value="${esc(s)}">`).join('');
      list.innerHTML = rows.length
        ? rows.map((r, i) => `<li><button type="button" data-k="${i}"><span>${esc(r.label)}</span><small>${esc(r.meta)}</small></button></li>`).join('')
        : '<li class="fine">No cached searches yet. Fetch one from data.gov.in above.</li>';
      list.querySelectorAll('button').forEach((b) => (b.onclick = () => {
        const r = rows[+b.dataset.k];
        form.state.value = titleCase(r.state);
        form.city.value = titleCase(r.city);
        load({ state: r.state, city: r.city });
      }));
    } catch (e) {
      list.innerHTML = `<li class="fine">${esc(airErrorText(e, 'searches').text)}</li>`;
    }
  }

  async function show(data) {
    view = stationsView(data);
    result.innerHTML = stationsListHtml(view);
    result.querySelectorAll('[data-i]').forEach((b) => (b.onclick = () => focusStation(view.stations[+b.dataset.i])));
    popup?.remove();
    const map = await ctx.mapReady;
    if (!map) return;
    setSource(map, 'tool-air', stationsGeoJSON(view));
    if (!map.getLayer('tool-air-dots')) {
      map.addLayer({ id: 'tool-air-dots', type: 'circle', source: 'tool-air', paint: {
        'circle-color': ['get', 'color'], 'circle-opacity': 0.92,
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 4, 9, 6.5, 13, 10],
        'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1.4,
      } });
    }
    setVisible(map, LAYERS, true);
    root.querySelector('#air-clear').hidden = false;
    if (!clickBound) {
      clickBound = true;
      map.on('click', 'tool-air-dots', (e) => { const s = view?.stations[e.features[0].properties.i]; if (s) openPopup(map, s); });
      map.on('mouseenter', 'tool-air-dots', () => { map.getCanvas().style.cursor = 'pointer'; });
      map.on('mouseleave', 'tool-air-dots', () => { map.getCanvas().style.cursor = ''; });
    }
    if (view.bounds) map.fitBounds(view.bounds, { padding: fitPadding(ctx.isMobile), maxZoom: 12.5, pitch: 0, bearing: 0, duration: 1600 });
  }

  function openPopup(map, s) {
    popup?.remove();
    if (ctx.isMobile) { showInPanel(result, stationPopupHtml(s)); return; }
    popup = new maplibregl.Popup({ maxWidth: '300px', className: 'tool-popup', focusAfterOpen: false }).setLngLat([s.lon, s.lat]).setHTML(stationPopupHtml(s)).addTo(map);
  }

  async function focusStation(s) {
    const map = await ctx.mapReady;
    if (!map || !Number.isFinite(s.lat)) return;
    map.flyTo({ center: [s.lon, s.lat], zoom: Math.max(map.getZoom(), 12), pitch: 0, duration: 1200, offset: ctx.isMobile ? [0, -Math.round(innerHeight * 0.28)] : [-40, 0] });
    openPopup(map, s);
  }

  async function load(query) {
    const mine = ++token;
    say(`Loading cached readings for ${placeLabel(query.state, query.city)}…`, 'wait');
    try {
      const data = await requestJson(stationsUrl(query));
      if (mine !== token) return;
      say('');
      await show(data);
    } catch (e) {
      if (mine !== token) return;
      const { text, detail } = airErrorText(e, 'load', query);
      say(text, 'err', detail);
    }
  }

  form.onsubmit = (e) => {
    e.preventDefault();
    if (busy) return;
    const q = airQuery(form.state.value, form.city.value);
    if (q.error) { say(q.error, 'err'); form.state.focus(); return; }
    load(q);
  };

  refreshBtn.onclick = async () => {
    if (busy) return;
    const q = airQuery(form.state.value, form.city.value);
    if (q.error) { say(q.error, 'err'); form.state.focus(); return; }
    const mine = ++token;
    setBusy(true);
    say(`Fetching ${placeLabel(q.state, q.city)} from data.gov.in. A whole state can take a couple of minutes.`, 'wait');
    try {
      const req = refreshRequest(q);
      const data = await requestJson(req.url, { method: req.method, body: req.body });
      if (mine !== token) return;
      say(data.stations?.length ? '' : `data.gov.in returned no readings for ${placeLabel(q.state, q.city)}. Check the spelling, or leave City blank.`, data.stations?.length ? '' : 'err');
      await show(data);
      loadSearches();
    } catch (e) {
      if (mine !== token) return;
      const { text, detail } = airErrorText(e, 'refresh', q);
      say(text, 'err', detail);
    } finally {
      setBusy(false);
    }
  };

  root.querySelector('#air-clear').onclick = () => {
    setVisible(ctx.map?.(), LAYERS, false);
    popup?.remove();
    result.innerHTML = '';
    view = null;
    root.querySelector('#air-clear').hidden = true;
  };

  loadSearches();
  return {};
}
