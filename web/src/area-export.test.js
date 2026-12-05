import { describe, expect, it } from 'vitest';
import { exportCsvUrl, rankingParams } from './area-export.js';

describe('CSV export URL', () => {
  it('sends exactly the ranking preferences, without the panel revision or blank values', () => {
    const ranking = new URLSearchParams('w_air=0&w_transit=4&w_school=3&radius=2&cap=10&work_lat=&work_lon=&must_park=0.5&must_school=&revision=7');
    expect(exportCsvUrl(ranking)).toBe('/api/areas/export.csv?w_air=0&w_transit=4&w_school=3&radius=2&cap=10&must_park=0.5');
  });
  it('keeps workplace coordinates and every factor weight', () => {
    const q = rankingParams('w_workplace=5&work_lat=28.45&work_lon=77.09&w_metro=1');
    expect([...q.keys()]).toEqual(['w_workplace', 'work_lat', 'work_lon', 'w_metro']);
  });
  it('drops anything that is not a preference parameter', () => {
    expect(exportCsvUrl('id=DL43_1&revision=2&foo=bar')).toBe('/api/areas/export.csv');
  });
});
