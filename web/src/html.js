// Escape text before it goes into innerHTML or an attribute. Use it on everything that comes from the API or the data files.
const ENTITIES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

export const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ENTITIES[c]);

// Distances in km: metres under 1 km, one or two decimals above.
export function distanceText(km) {
  if (km == null || !Number.isFinite(+km)) return '';
  const v = +km;
  if (v < 1) return `${Math.max(10, Math.round(v * 100) * 10)} m`;
  return `${v < 10 ? v.toFixed(2) : v.toFixed(1)} km`;
}
