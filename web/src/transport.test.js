import { describe, expect, it, vi } from 'vitest';
import { requestJson } from './api.js';
import { CATEGORIES, categoriesFrom, circleBounds, circlePolygon, osmUrl, transportGeoJSON, transportParams, transportPopupHtml,
  transportResultsHtml, transportUrl, transportView } from './transport.js';

const response = {
  lat: 28.6139, lon: 77.209, radius_km: 2, limit: 2, covered: true,
  results: {
    bus_stop: [{ name: 'Udyog Bhawan', category: 'bus_stop', lat: 28.6126506, lon: 77.211843, distance_km: 0.31, approximate: false, coordinate_method: 'mapped_point', operator: null, network: null, osm_type: 'node', osm_id: '5483954474' }],
    metro_station: [{ name: '<script>x</script>', category: 'metro_station', lat: 28.6158794, lon: 77.2122822, distance_km: 1.389, approximate: true, coordinate_method: 'approximate_bbox_center', operator: 'DMRC', network: 'Delhi Metro', osm_type: 'way', osm_id: '42' }],
    airport_terminal: [],
  },
};

describe('transportParams', () => {
  it('accepts the API ranges', () => {
    expect(transportParams({ lat: '28.6139', lon: '77.209', radius: '0.1', limit: '1' }).params).toEqual({ lat: 28.6139, lon: 77.209, radius_km: 0.1, limit: 1 });
    expect(transportParams({ lat: 28.6, lon: 77.2, radius: 100, limit: 20 }).params).toMatchObject({ radius_km: 100, limit: 20 });
  });
  it('uses 2 km and 5 results by default', () => {
    expect(transportParams({ lat: 28.6, lon: 77.2 }).params).toMatchObject({ radius_km: 2, limit: 5 });
  });
  it('rejects a missing point, bad coordinates, radius and limit', () => {
    expect(transportParams({ lat: '', lon: '77' }).error).toMatch(/starting point/);
    expect(transportParams({ lat: 91, lon: 77 }).error).toMatch(/Latitude/);
    expect(transportParams({ lat: 28, lon: 181 }).error).toMatch(/longitude/);
    expect(transportParams({ lat: 28, lon: 77, radius: 0.05 }).error).toMatch(/0\.1 to 100/);
    expect(transportParams({ lat: 28, lon: 77, radius: 101 }).error).toMatch(/0\.1 to 100/);
    expect(transportParams({ lat: 28, lon: 77, limit: 0 }).error).toMatch(/1 to 20/);
    expect(transportParams({ lat: 28, lon: 77, limit: 21 }).error).toMatch(/1 to 20/);
    expect(transportParams({ lat: 28, lon: 77, limit: 2.5 }).error).toMatch(/whole number/);
  });
  it('builds the search URL', () => {
    expect(transportUrl({ lat: 28.6139, lon: 77.209, radius_km: 2, limit: 5 })).toBe('/api/transport/search?lat=28.6139&lon=77.209&radius_km=2&limit=5');
  });
  it('sends that URL with fetch and returns the body', async () => {
    const fetchImpl = vi.fn(async () => ({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => response }));
    const { params } = transportParams({ lat: 28.6139, lon: 77.209, radius: 2, limit: 2 });
    await expect(requestJson(transportUrl(params), { fetchImpl })).resolves.toBe(response);
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/transport/search?lat=28.6139&lon=77.209&radius_km=2&limit=2');
  });
});

describe('transportView', () => {
  const view = transportView(response, CATEGORIES, 'Green Parc II');
  it('groups by category, always all three, with distances', () => {
    expect(view.groups.map((g) => [g.id, g.items.length])).toEqual([['bus_stop', 1], ['metro_station', 1], ['airport_terminal', 0]]);
    expect(view.groups[0].items[0]).toMatchObject({ name: 'Udyog Bhawan', distance: '310 m', approximate: false, by: '', osm: 'https://www.openstreetmap.org/node/5483954474' });
    expect(view.groups[1].items[0]).toMatchObject({ distance: '1.39 km', approximate: true, by: 'DMRC · Delhi Metro', i: 1 });
    expect(view.groups[2].empty).toBe('None mapped within 2 km.');
    expect(view.title).toBe('From Green Parc II');
    expect(view.total).toBe(2);
  });
  it('says nothing about coverage when covered', () => {
    expect(view.covered).toBe(true);
    expect(view.coverage).toBe('');
  });
  it('warns when the circle leaves the transport data', () => {
    const partial = transportView({ ...response, covered: false });
    expect(partial.coverage).toMatch(/Part of this circle lies outside/);
    const outside = transportView({ lat: 19.07, lon: 72.87, radius_km: 5, limit: 5, covered: false, results: { bus_stop: [], metro_station: [], airport_terminal: [] } });
    expect(outside.coverage).toMatch(/outside the area the transport data covers/);
    expect(outside.coverage).toMatch(/does not mean there is no transport/);
    expect(outside.title).toBe('From 19.0700, 72.8700');
    expect(transportResultsHtml(outside)).toContain('Outside the transport data.');
  });
  it('uses the API categories when it sends them', () => {
    expect(categoriesFrom({ categories: [{ id: 'bus_stop', label: 'Bus', color: 'bad' }] })).toEqual([{ id: 'bus_stop', label: 'Bus', color: '#888888' }]);
    expect(categoriesFrom(null)).toBe(CATEGORIES);
  });
  it('only links real OSM ids', () => {
    expect(osmUrl('way', '42')).toBe('https://www.openstreetmap.org/way/42');
    expect(osmUrl('javascript:', '1')).toBe(null);
  });
  it('escapes names in the list and the popup', () => {
    const html = transportResultsHtml(view);
    expect(html).toContain('&lt;script&gt;x&lt;/script&gt;');
    expect(html).not.toContain('<script>');
    expect(transportPopupHtml(view.items[1])).toContain('&lt;script&gt;');
  });
});

describe('map geometry', () => {
  it('draws the search circle and its bounds', () => {
    const c = circlePolygon(28.6, 77.2, 1, 4);
    expect(c.geometry.coordinates[0]).toHaveLength(5);
    expect(c.geometry.coordinates[0][0]).toEqual(c.geometry.coordinates[0][4]);
    const [[w, s], [e, n]] = circleBounds(28.6, 77.2, 1);
    expect(n - s).toBeCloseTo(2 / 110.574, 5);
    expect(e - w).toBeGreaterThan(n - s); // a km of longitude is shorter than a km of latitude away from the equator
  });
  it('makes one point per result, coloured by category', () => {
    const g = transportGeoJSON(transportView(response));
    expect(g.features.map((f) => f.properties)).toEqual([{ i: 0, color: '#2878b5' }, { i: 1, color: '#8b46a5' }]);
  });
});
