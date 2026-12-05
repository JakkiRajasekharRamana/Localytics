// Schools for the selected building or neighbourhood: the pincode's UDISE+ profile (Delhi only) and the nearest named schools.
// A profile describes the schools of a postal area. It is not a score and not a catchment: the data has no school names or locations.

const cache = new Map();

function fetchSchools(lat, lng) {
  const key = `${lat.toFixed(4)},${lng.toFixed(4)}`;
  if (!cache.has(key)) {
    cache.set(key, fetch(`/api/localytics/schools?lat=${lat}&lon=${lng}`).then((r) => (r.ok ? r.json() : null)).catch(() => null));
  }
  return cache.get(key);
}

function node(tag, text, className) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text; // text only: school names come from OpenStreetMap
  if (className) n.className = className;
  return n;
}

// Opens the full pincode profile (boards, medium, levels, every range) in the Explore panel's Schools tab.
function pincodeLink(pincode) {
  const b = node('button', `Full profile of pincode ${pincode} →`, 'linkbtn');
  b.type = 'button';
  b.onclick = () => document.dispatchEvent(new CustomEvent('localytics:open-tool', { detail: { tab: 'schools', pincode } }));
  return b;
}

const distance = (km) => (km >= 1 ? `${km.toFixed(1)} km` : `${Math.round(km * 100) * 10} m`);
const row = (label, value) => { const r = node('div', null, 'srow'); r.append(node('span', label), node('b', value)); return r; };

function profileNodes(p) {
  if (p.status === 'outside') return [node('div', 'Detailed school profiles (UDISE+) cover Delhi pincodes only.', 'fine')];
  if (p.status === 'no_schools') return [node('div', `Pincode ${p.pincode} has no schools in the UDISE+ data.`, 'fine')];
  if (p.status !== 'ok') return [];
  const out = [node('div', `Pincode ${p.pincode} · ${p.schools.toLocaleString()} schools · ${p.students.toLocaleString()} students`, 'ssum')];
  const who = p.management.filter((m) => m.pct > 0).slice(0, 3).map((m) => `${m.label} ${m.pct}%`).join(' · ');
  if (who) out.push(row('Who runs them', who));
  for (const i of p.indicators) {
    const here = i.here ? `${i.here.median}${i.unit.startsWith('%') ? '%' : ''} (${i.here.range})` : `fewer than ${p.min_schools_for_range} schools: no range`;
    out.push(row(i.label, `${here}${i.delhi ? ` · Delhi ${i.delhi}${i.unit.startsWith('%') ? '%' : ''}` : ''}`));
  }
  out.push(node('div', `A profile of this postal area’s ${p.schools.toLocaleString()} schools, not a score or a catchment. Delhi has ${p.delhi.schools.toLocaleString()} schools, ${p.delhi.private_pct}% private unaided.`, 'fine'));
  out.push(pincodeLink(p.pincode));
  return out;
}

function render(data) {
  const out = profileNodes(data.profile || {});
  out.push(node('div', 'Nearest schools mapped in OpenStreetMap', 'ssub'));
  if (data.nearby?.length) for (const s of data.nearby) out.push(row(s.name, distance(s.km)));
  else out.push(node('div', 'No named school mapped within 2.5 km.', 'fine'));
  if (data.profile?.status === 'ok') out.push(node('div', `Profile source: ${data.source}.`, 'fine'));
  return out;
}

// A "Schools" block that fills itself in; it removes itself if the data service is not running, so nothing broken is ever shown.
export function schoolsSection(lat, lng) {
  const box = node('div', null, 'schools');
  const body = node('div', 'Loading schools…', 'fine');
  box.append(node('h4', 'Schools'), body);
  fetchSchools(lat, lng).then((data) => {
    if (!data) { box.remove(); return; }
    body.replaceWith(...render(data));
  });
  return box;
}
