// Nearby transport: bus stops, metro stations and airport terminals around a point, from the bundled OpenStreetMap extract
// (GET /api/transport/search). Replaces the old Flask /connectivity page; results are listed by category and drawn on the map.
import maplibregl from 'maplibre-gl';
import { OFFLINE_MESSAGE, queryString, requestJson } from './api.js';
import { distanceText, esc } from './html.js';
import { fitPadding, setSource, setVisible, showInPanel } from './tool-map.js';

export const LIMITS = { radius: [0.1, 100], limit: [1, 20] };
export const DEFAULTS = { radius: 2, limit: 5 };
export const CATEGORIES = [ // the API's /api/transport/categories, used until (or if) that call answers
  { id: 'bus_stop', label: 'Bus stops', color: '#2878b5' },
  { id: 'metro_station', label: 'Metro stations', color: '#8b46a5' },
  { id: 'airport_terminal', label: 'Airport terminals', color: '#db7618' },
];
const LAYERS = ['tool-tr-ring-fill', 'tool-tr-ring-line', 'tool-tr-dots'];

// ---------- pure helpers (tested) ----------

const num = (v) => (v === '' || v == null ? NaN : Number(v));

// Checks the inputs the way the API does and returns the query parameters, or the first problem in plain words.
export function transportParams({ lat, lon, radius = DEFAULTS.radius, limit = DEFAULTS.limit }) {
  const la = num(lat), lo = num(lon), r = num(radius), n = num(limit);
  if (!Number.isFinite(la) || !Number.isFinite(lo)) return { error: 'Choose a starting point: pick one on the map, use the selected building or area, or type a latitude and longitude.' };
  if (la < -90 || la > 90 || lo < -180 || lo > 180) return { error: 'Latitude must be between -90 and 90, and longitude between -180 and 180.' };
  if (!Number.isFinite(r) || r < LIMITS.radius[0] || r > LIMITS.radius[1]) return { error: 'Radius must be from 0.1 to 100 km.' };
  if (!Number.isInteger(n) || n < LIMITS.limit[0] || n > LIMITS.limit[1]) return { error: 'Results per category must be a whole number from 1 to 20.' };
  return { params: { lat: +la.toFixed(6), lon: +lo.toFixed(6), radius_km: r, limit: n } };
}

export const transportUrl = (params) => `/api/transport/search${queryString(params)}`;

export const osmUrl = (type, id) => (/^(node|way|relation)$/.test(type) && /^\d+$/.test(String(id)) ? `https://www.openstreetmap.org/${type}/${id}` : null);

export function categoriesFrom(data) {
  const list = (data?.categories || []).filter((c) => c && c.id && c.label);
  return list.length ? list.map((c) => ({ id: String(c.id), label: String(c.label), color: /^#[0-9a-f]{3,8}$/i.test(c.color) ? c.color : '#888888' })) : CATEGORIES;
}

// The search response as the panel shows it: one group per category (always all three), closest first.
export function transportView(data, categories = CATEGORIES, label = '') {
  const radius = data.radius_km;
  let i = 0;
  const groups = categories.map((c) => {
    const items = (data.results?.[c.id] || []).map((p) => ({
      i: i++, category: c.id, categoryLabel: c.label, color: c.color,
      name: p.name || 'Unnamed', lat: +p.lat, lon: +p.lon, km: p.distance_km, distance: distanceText(p.distance_km),
      approximate: !!p.approximate,
      where: p.approximate ? 'Approximate centre of the mapped shape' : 'Mapped point',
      by: [p.operator, p.network].filter(Boolean).filter((v, k, a) => a.indexOf(v) === k).join(' · '),
      osm: osmUrl(p.osm_type, p.osm_id),
    }));
    return { ...c, items, empty: items.length ? '' : `None mapped within ${radius} km.` };
  });
  const items = groups.flatMap((g) => g.items);
  return {
    lat: data.lat, lon: data.lon, radius, limit: data.limit,
    title: label ? `From ${label}` : `From ${(+data.lat).toFixed(4)}, ${(+data.lon).toFixed(4)}`,
    summary: `${radius} km radius · up to ${data.limit} per category · straight-line distances`,
    covered: data.covered !== false,
    coverage: data.covered === false
      ? (items.length
        ? 'Part of this circle lies outside the area the transport data covers (an OpenStreetMap extract of north India around Delhi). Stops beyond that edge are missing from these lists.'
        : 'This point is outside the area the transport data covers (an OpenStreetMap extract of north India around Delhi), so nothing can be listed here. That does not mean there is no transport.')
      : '',
    groups, items, total: items.length,
  };
}

// A circle of `km` around a point as a GeoJSON polygon (good enough for drawing up to 100 km).
export function circlePolygon(lat, lon, km, steps = 64) {
  const dLat = km / 110.574, dLon = km / (111.32 * Math.cos((lat * Math.PI) / 180));
  const ring = Array.from({ length: steps + 1 }, (_, k) => {
    const a = (k / steps) * 2 * Math.PI;
    return [+(lon + dLon * Math.cos(a)).toFixed(6), +(lat + dLat * Math.sin(a)).toFixed(6)];
  });
  return { type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [ring] } };
}

export function circleBounds(lat, lon, km) {
  const dLat = km / 110.574, dLon = km / (111.32 * Math.cos((lat * Math.PI) / 180));
  return [[lon - dLon, lat - dLat], [lon + dLon, lat + dLat]];
}

export function transportGeoJSON(view) {
  return { type: 'FeatureCollection', features: view.items.filter((p) => Number.isFinite(p.lat) && Number.isFinite(p.lon)).map((p) => ({
    type: 'Feature', properties: { i: p.i, color: p.color }, geometry: { type: 'Point', coordinates: [p.lon, p.lat] } })) };
}

export function transportPopupHtml(p) {
  return `<div class="tp"><b class="tp-name">${esc(p.name)}</b>
    <div class="tp-pm"><i style="background:${esc(p.color)}"></i>${esc(p.categoryLabel)} · ${esc(p.distance)} away</div>
    <small>${esc(p.where)}${p.by ? ' · ' + esc(p.by) : ''}</small>
    ${p.osm ? `<small><a href="${esc(p.osm)}" target="_blank" rel="noopener">Open in OpenStreetMap</a></small>` : ''}</div>`;
}

export function transportResultsHtml(view) {
  const groups = view.groups.map((g) => `<section class="tr-group">
    <div class="tool-k"><span><i class="tr-dot" style="background:${esc(g.color)}"></i>${esc(g.label)}</span><small>${g.items.length}</small></div>
    ${g.items.length ? `<ol class="tool-list">${g.items.map((p) => `<li><button type="button" data-i="${p.i}"><i style="background:${esc(g.color)}"></i><span class="tl-name">${esc(p.name)}<small>${p.approximate ? 'approximate centre' : 'mapped point'}${p.by ? ' · ' + esc(p.by) : ''}</small></span><b>${esc(p.distance)}</b></button></li>`).join('')}</ol>`
      : `<p class="fine">${esc(g.empty)}</p>`}</section>`).join('');
  return `<div class="tool-summary"><b>${esc(view.title)}</b><small>${esc(view.summary)}</small></div>
    ${view.coverage ? `<p class="tool-note warn"><b>Outside the transport data.</b> ${esc(view.coverage)}</p>` : ''}${groups}`;
}

// ---------- the panel ----------

export function initTransport(root, ctx) {
  root.innerHTML = `
    <div class="tr-pickbar" id="tr-pickbar" hidden><span>Click the map where you want to search from.</span><button type="button" class="ghost" id="tr-pick-cancel">Cancel</button></div>
    <div class="tool-k">Search from</div>
    <div class="tool-origins" id="tr-origins"></div>
    <form class="tool-form" id="tr-form" novalidate>
      <div class="tool-grid2"><label><span>Latitude</span><input name="lat" type="number" step="any" min="-90" max="90" inputmode="decimal"></label>
      <label><span>Longitude</span><input name="lon" type="number" step="any" min="-180" max="180" inputmode="decimal"></label></div>
      <div class="tool-grid2"><label><span>Radius <small>(km, 0.1–100)</small></span><input name="radius" type="number" step="any" min="0.1" max="100" value="${DEFAULTS.radius}" inputmode="decimal"></label>
      <label><span>Per category <small>(1–20)</small></span><input name="limit" type="number" step="1" min="1" max="20" value="${DEFAULTS.limit}" inputmode="numeric"></label></div>
      <div class="tool-actions"><button class="primary" type="submit">Find nearby transport</button><button class="linkbtn" type="button" id="tr-clear" hidden>Clear from map</button></div>
    </form>
    <div class="tool-msg" id="tr-msg" role="status" aria-live="polite" hidden></div>
    <div id="tr-result"></div>
    <p class="fine">Distances are straight-line, not walking or driving. Results are mapped OpenStreetMap features: stops on both sides of a road, or several objects for one station, can appear separately. Airport passenger service is not verified. No result means nothing is mapped in the radius, not proof there is no transport. © OpenStreetMap contributors (ODbL).</p>`;
  const form = root.querySelector('#tr-form');
  const msg = root.querySelector('#tr-msg');
  const result = root.querySelector('#tr-result');
  let categories = CATEGORIES, label = '', view = null, popup = null, marker = null, picking = null, clickBound = false, token = 0;

  requestJson('/api/transport/categories').then((d) => { categories = categoriesFrom(d); }).catch(() => {});

  const say = (text, kind = '') => { msg.hidden = !text; msg.className = `tool-msg ${kind}`; msg.textContent = text; };

  function origins() {
    const box = root.querySelector('#tr-origins');
    const b = ctx.selectedBuilding?.(), a = ctx.selectedArea?.();
    const opts = [];
    if (b) opts.push(['building', `Selected building: ${b.label}`, b]);
    if (a) opts.push(['area', `Selected area: ${a.label}`, a]);
    opts.push(['pick', 'Pick a point on the map'], ['centre', 'Centre of the map']);
    box.innerHTML = opts.map(([k, text]) => `<button type="button" class="chip" data-o="${k}">${esc(text)}</button>`).join('');
    box.querySelectorAll('[data-o]').forEach((btn) => (btn.onclick = async () => {
      const k = btn.dataset.o, o = opts.find((x) => x[0] === k);
      if (k === 'pick') return startPick();
      if (k === 'centre') {
        const map = await ctx.mapReady;
        if (!map) { say('The map is not available, so type a latitude and longitude.', 'err'); return; }
        const c = map.getCenter();
        return searchFrom({ lat: c.lat, lon: c.lng, label: 'the map centre' });
      }
      searchFrom(o[2]);
    }));
  }

  async function startPick() {
    const map = await ctx.mapReady;
    if (!map) { say('The map is not available, so type a latitude and longitude.', 'err'); return; }
    cancelPick();
    root.querySelector('#tr-pickbar').hidden = false;
    ctx.picking(true);
    map.getCanvas().style.cursor = 'crosshair';
    picking = (e) => { cancelPick(); searchFrom({ lat: e.lngLat.lat, lon: e.lngLat.lng, label: 'the point you picked' }); };
    map.once('click', picking);
  }

  function cancelPick() {
    root.querySelector('#tr-pickbar').hidden = true;
    ctx.picking(false);
    const map = ctx.map?.();
    if (picking && map) { map.off('click', picking); map.getCanvas().style.cursor = ''; }
    picking = null;
  }
  root.querySelector('#tr-pick-cancel').onclick = cancelPick;

  function searchFrom(p) {
    form.lat.value = (+p.lat).toFixed(6);
    form.lon.value = (+(p.lon ?? p.lng)).toFixed(6);
    label = p.label || '';
    run();
  }

  async function run() {
    const { params, error } = transportParams({ lat: form.lat.value, lon: form.lon.value, radius: form.radius.value, limit: form.limit.value });
    if (error) { say(error, 'err'); return; }
    const mine = ++token;
    say('Searching the transport data…', 'wait');
    try {
      const data = await requestJson(transportUrl(params));
      if (mine !== token) return;
      say('');
      view = transportView(data, categories, label);
      result.innerHTML = transportResultsHtml(view);
      result.querySelectorAll('[data-i]').forEach((b) => (b.onclick = () => focusItem(view.items[+b.dataset.i])));
      root.querySelector('#tr-clear').hidden = false;
      draw();
    } catch (e) {
      if (mine === token) say(e?.message || OFFLINE_MESSAGE, 'err');
    }
  }

  async function draw() {
    const map = await ctx.mapReady;
    if (!map || !view) return;
    popup?.remove();
    setSource(map, 'tool-tr-ring', circlePolygon(view.lat, view.lon, view.radius));
    setSource(map, 'tool-tr', transportGeoJSON(view));
    if (!map.getLayer('tool-tr-dots')) {
      map.addLayer({ id: 'tool-tr-ring-fill', type: 'fill', source: 'tool-tr-ring', paint: { 'fill-color': '#ffd9a0', 'fill-opacity': 0.06 } });
      map.addLayer({ id: 'tool-tr-ring-line', type: 'line', source: 'tool-tr-ring', paint: { 'line-color': '#ffd9a0', 'line-width': 1.5, 'line-dasharray': [2, 2], 'line-opacity': 0.8 } });
      map.addLayer({ id: 'tool-tr-dots', type: 'circle', source: 'tool-tr', paint: {
        'circle-color': ['get', 'color'], 'circle-radius': ['interpolate', ['linear'], ['zoom'], 8, 4, 14, 8],
        'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1.4 } });
    }
    setVisible(map, LAYERS, true);
    if (!clickBound) {
      clickBound = true;
      map.on('click', 'tool-tr-dots', (e) => { const p = view?.items[e.features[0].properties.i]; if (p) openPopup(map, p); });
      map.on('mouseenter', 'tool-tr-dots', () => { map.getCanvas().style.cursor = 'pointer'; });
      map.on('mouseleave', 'tool-tr-dots', () => { if (!picking) map.getCanvas().style.cursor = ''; });
    }
    if (!marker) { const el = document.createElement('div'); el.className = 'tool-origin'; el.title = 'Search point'; marker = new maplibregl.Marker({ element: el }); }
    marker.setLngLat([view.lon, view.lat]).addTo(map);
    map.fitBounds(circleBounds(view.lat, view.lon, view.radius), { padding: fitPadding(ctx.isMobile), maxZoom: 15.5, pitch: 0, bearing: 0, duration: 1400 });
  }

  function openPopup(map, p) {
    popup?.remove();
    if (ctx.isMobile) { showInPanel(result, transportPopupHtml(p)); return; }
    popup = new maplibregl.Popup({ maxWidth: '280px', className: 'tool-popup', focusAfterOpen: false }).setLngLat([p.lon, p.lat]).setHTML(transportPopupHtml(p)).addTo(map);
  }

  async function focusItem(p) {
    const map = await ctx.mapReady;
    if (!map || !Number.isFinite(p.lat)) return;
    map.flyTo({ center: [p.lon, p.lat], zoom: Math.max(map.getZoom(), 15), pitch: 0, duration: 1000, offset: ctx.isMobile ? [0, -Math.round(innerHeight * 0.28)] : [-40, 0] });
    openPopup(map, p);
  }

  root.querySelector('#tr-clear').onclick = () => {
    const map = ctx.map?.();
    setVisible(map, LAYERS, false);
    marker?.remove();
    popup?.remove();
    result.innerHTML = '';
    view = null;
    root.querySelector('#tr-clear').hidden = true;
  };

  form.onsubmit = (e) => { e.preventDefault(); label = ''; run(); };
  origins();
  return { origins, refresh: origins, searchFrom, cancelPick };
}
