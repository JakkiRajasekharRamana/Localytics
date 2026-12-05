// Map helpers shared by the Explore tools (air, transport). No DOM or map at import time, so tests can import it.

// Set (or create) a GeoJSON source; returns false when there is no map.
export function setSource(map, id, data) {
  if (!map) return false;
  const src = map.getSource(id);
  if (src) src.setData(data);
  else map.addSource(id, { type: 'geojson', data });
  return true;
}

export function setVisible(map, layers, on) {
  for (const l of layers) if (map?.getLayer(l)) map.setLayoutProperty(l, 'visibility', on ? 'visible' : 'none');
}

// Bounds [[west, south], [east, north]] of points with lat/lon; a single point gets a small box around it.
export function boundsOf(points, pad = 0.01) {
  const ok = points.filter((p) => Number.isFinite(p?.lat) && Number.isFinite(p?.lon));
  if (!ok.length) return null;
  let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
  for (const p of ok) { w = Math.min(w, p.lon); e = Math.max(e, p.lon); s = Math.min(s, p.lat); n = Math.max(n, p.lat); }
  if (e - w < pad) { w -= pad; e += pad; }
  if (n - s < pad) { s -= pad; n += pad; }
  return [[w, s], [e, n]];
}

// Room the map should leave for the panels when it fits bounds.
export function fitPadding(isMobile) {
  if (isMobile) return { top: 60, bottom: Math.round(innerHeight * 0.62) + 30, left: 30, right: 30 };
  return { top: 70, bottom: 60, left: 380, right: 460 };
}

// Phone: the map strip above the sheet is too small for a popup, so a station's or stop's details go to the top of the results.
export function showInPanel(container, html) {
  let box = container.querySelector(':scope > .tool-detail');
  if (!box) {
    box = document.createElement('div');
    box.className = 'tool-detail';
    container.prepend(box);
  }
  box.innerHTML = `<button type="button" class="iconbtn tool-detail-close" aria-label="Close details">×</button>${html}`;
  box.querySelector('.tool-detail-close').onclick = () => box.remove();
  const scroller = container.closest('.tools-scroll');
  if (scroller) scroller.scrollTop = Math.max(0, box.offsetTop - scroller.offsetTop - 6);
  return box;
}
