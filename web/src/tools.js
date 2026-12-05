// "Explore": one panel with three tools from the Localytics API (air-quality stations, nearby transport, school profiles by pincode).
// Desktop: it takes the right column. Phone: a bottom sheet, like the Ask panel. Other modules open it with an event:
//   document.dispatchEvent(new CustomEvent('localytics:open-tool', { detail: { tab: 'transport', point: { lat, lon, label } } }))
//   document.dispatchEvent(new CustomEvent('localytics:open-tool', { detail: { tab: 'schools', pincode: '110001' } }))
import './tools.css';
import { initAirExplorer } from './air-explorer.js';
import { initTransport } from './transport.js';
import { initSchoolPages } from './school-pages.js';

export const TABS = ['air', 'transport', 'schools'];
export const OPEN_TOOL = 'localytics:open-tool';
export const AREA_SELECTED = 'localytics:area-selected';

export const toolTab = (tab) => (TABS.includes(tab) ? tab : 'air');

const $ = (id) => document.getElementById(id);

export function initTools({ map, isMobile = false, selectedBuilding = () => null } = {}) {
  const panel = $('tools');
  const button = $('btn-tools');
  if (!panel || !button) return null;
  const mapReady = new Promise((resolve) => document.addEventListener('flat-finder-map-ready', () => resolve(map()), { once: true }));
  let selectedArea = null;
  document.addEventListener(AREA_SELECTED, (e) => { selectedArea = e.detail || null; features.transport?.origins(); });

  const ctx = {
    map, mapReady, isMobile,
    selectedBuilding,
    selectedArea: () => selectedArea,
    // Phone: shrink the sheet while the user picks a point on the map.
    picking(on) { document.body.classList.toggle('tools-picking', on); },
  };
  const features = {};
  const inits = { air: initAirExplorer, transport: initTransport, schools: initSchoolPages };
  let current = null;

  function show(tab) {
    tab = toolTab(tab);
    current = tab;
    for (const t of TABS) {
      $(`tool-${t}`).hidden = t !== tab;
      const b = panel.querySelector(`[data-tab="${t}"]`);
      b.classList.toggle('on', t === tab);
      b.setAttribute('aria-selected', String(t === tab));
    }
    if (!features[tab]) features[tab] = inits[tab]($(`tool-${tab}`), ctx);
    else features[tab].refresh?.();
    return features[tab];
  }

  function open(on, tab = current || 'air') {
    if (on && !$('advisor')?.hidden) $('adv-close')?.click(); // one panel in the right column at a time
    panel.hidden = !on;
    document.body.classList.toggle('tools-open', on);
    button.classList.toggle('live', on);
    button.setAttribute('aria-expanded', String(on));
    if (!on) { ctx.picking(false); features.transport?.cancelPick(); }
    return on ? show(tab) : null;
  }

  button.onclick = () => open(panel.hidden);
  $('tools-close').onclick = () => open(false);
  $('btn-ask')?.addEventListener('click', () => { if (!panel.hidden) open(false); });
  for (const b of panel.querySelectorAll('[data-tab]')) b.onclick = () => show(b.dataset.tab);

  document.addEventListener(OPEN_TOOL, (e) => {
    const d = e.detail || {};
    const feature = open(true, d.tab);
    if (d.tab === 'transport' && d.point) feature.searchFrom(d.point);
    if (d.tab === 'schools' && d.pincode) feature.openPincode(d.pincode);
  });

  const q = new URLSearchParams(location.search).get('tool');
  if (TABS.includes(q)) open(true, q);
  return { open, show };
}
