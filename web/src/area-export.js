// The neighbourhood ranking's CSV export: GET /api/areas/export.csv with exactly the preference parameters the shown ranking used.

const PREFERENCE = /^(w_[a-z]+|must_[a-z_]+|radius|cap|work_lat|work_lon)$/;

// Keeps the preference parameters of a ranking query (drops the panel's own `revision` counter and blank values, which the API ignores).
export function rankingParams(query) {
  const out = new URLSearchParams();
  for (const [k, v] of new URLSearchParams(query)) if (PREFERENCE.test(k) && String(v).trim() !== '') out.set(k, String(v).trim());
  return out;
}

export function exportCsvUrl(query) {
  const q = rankingParams(query).toString();
  return `/api/areas/export.csv${q ? `?${q}` : ''}`;
}
