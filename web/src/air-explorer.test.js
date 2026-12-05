import { describe, expect, it } from 'vitest';
import { ApiError } from './api.js';
import { airErrorText, airQuery, formatReadingTime, formatStamp, placeLabel, refreshRequest, safeColor, searchesView, stationPopupHtml,
  stationsGeoJSON, stationsListHtml, stationsUrl, stationsView } from './air-explorer.js';

const response = {
  state: 'maharashtra', city: '', fetched_at: '2026-11-10T11:56:59.789896+00:00',
  counts: { records: 9, stations: 3, skipped: 1 },
  stations: [
    { name: 'Tarakpur, Ahmednagar - MPCB', lat: 19.10122, lon: 74.73339, pm25: 136, updated: '2026-11-10T16:00:00+05:30', band: { label: 'Very poor', color: '#ff0000' },
      readings: [
        { pollutant_id: 'NO2', avg_value: '12', min_value: '1', max_value: '30', last_update: '10-11-2026 16:00:00' },
        { pollutant_id: 'SO2', avg_value: 'NA', min_value: 'NA', max_value: 'NA', last_update: '10-11-2026 16:00:00' },
        { pollutant_id: 'PM2.5', avg_value: '136', min_value: '75', max_value: '233', last_update: '10-11-2026 16:00:00' },
        { pollutant_id: 'PM10', avg_value: '110', min_value: '65', max_value: '158', last_update: '10-11-2026 15:00:00' },
      ] },
    { name: '<b>Bandra</b> & "Co"', lat: 19.06, lon: 72.84, pm25: 25, updated: '2026-11-10T16:00:00+05:30', band: { label: 'Good', color: '#008000' }, readings: [] },
    { name: 'Silent station', lat: 18.5, lon: 73.8, pm25: null, updated: null, band: { label: 'No PM2.5 data', color: 'red;background:url(x)' }, readings: null },
  ],
};

describe('air query', () => {
  it('trims and requires a state; city is optional', () => {
    expect(airQuery('  Tamil Nadu ', ' ')).toEqual({ state: 'Tamil Nadu', city: '' });
    expect(airQuery('', 'Pune').error).toMatch(/state/);
    expect(airQuery('x'.repeat(101)).error).toMatch(/100/);
    expect(airQuery('Delhi', 'y'.repeat(101)).error).toMatch(/100/);
  });
  it('builds the stations URL and the refresh request', () => {
    expect(stationsUrl({ state: 'Tamil Nadu', city: '' })).toBe('/api/air/stations?state=Tamil+Nadu');
    expect(stationsUrl({ state: 'haryana', city: 'gurugram' })).toBe('/api/air/stations?state=haryana&city=gurugram');
    expect(refreshRequest({ state: 'Delhi', city: '' })).toEqual({ url: '/api/air/refresh', method: 'POST', body: { state: 'Delhi', city: '' } });
  });
});

describe('formatting', () => {
  it('reads time zones from the timestamp itself', () => {
    expect(formatStamp('2026-11-24T23:00:00+05:30')).toBe('24 Nov 2026, 23:00 IST');
    expect(formatStamp('2026-11-10T11:59:30.697676+00:00')).toBe('10 Nov 2026, 11:59 UTC');
    expect(formatStamp(null)).toBe('');
    expect(formatReadingTime('10-11-2026 16:00:00')).toBe('10 Nov 2026, 16:00 IST');
  });
  it('labels places in title case', () => {
    expect(placeLabel('andhra pradesh', '')).toBe('Andhra Pradesh (whole state)');
    expect(placeLabel('haryana', 'gurugram')).toBe('Gurugram, Haryana');
    expect(placeLabel('delhi', 'openaq')).toBe('Delhi (OpenAQ monitors)');
  });
  it('only lets hex colours through', () => {
    expect(safeColor('#ff9900')).toBe('#ff9900');
    expect(safeColor('red;background:url(x)')).toBe('#808080');
  });
});

describe('stationsView', () => {
  const view = stationsView(response);
  it('summarises the search', () => {
    expect(view.title).toBe('Maharashtra (whole state)');
    expect(view.summary).toBe('3 stations · 9 readings · 1 skipped for missing coordinates');
    expect(view.fetched).toBe('Fetched 10 Nov 2026, 11:56 UTC');
    expect(view.empty).toBe(false);
  });
  it('lists the worst PM2.5 first and stations without PM2.5 last', () => {
    expect(view.listed.map((s) => s.pm25)).toEqual([136, 25, null]);
  });
  it('puts PM2.5 and PM10 first and shows NA as a dash', () => {
    const s = view.stations[0];
    expect(s.readings.map((r) => r.pollutant)).toEqual(['PM2.5', 'PM10', 'NO2', 'SO2']);
    expect(s.readings[3]).toMatchObject({ avg: '–', min: '–', max: '–' });
    expect(s.timeText).toBe('Reading from 10 Nov 2026, 16:00 IST');
    expect(view.stations[2].timeText).toBe('Reading time not given');
    expect(view.stations[2].band.color).toBe('#808080');
  });
  it('fits the map to every station', () => {
    expect(view.bounds).toEqual([[72.84, 18.5], [74.73339, 19.10122]]);
  });
  it('counts stations per band for the legend', () => {
    expect(view.legend.map((b) => [b.label, b.n])).toEqual([['Good', 1], ['Very poor', 1], ['No PM2.5 data', 1]]);
  });
  it('makes GeoJSON points coloured by band', () => {
    const g = stationsGeoJSON(view);
    expect(g.features).toHaveLength(3);
    expect(g.features[0]).toMatchObject({ properties: { i: 0, color: '#ff0000', pm: 136 }, geometry: { coordinates: [74.73339, 19.10122] } });
  });
  it('handles an empty search', () => {
    const empty = stationsView({ state: 'kerala', city: 'kochi', counts: { records: 0, stations: 0, skipped: 0 }, stations: [], cached: false });
    expect(empty.empty).toBe(true);
    expect(empty.bounds).toBe(null);
    expect(empty.notCached).toBe(true);
    expect(stationsListHtml(empty)).toMatch(/No stations/);
  });
});

describe('escaping', () => {
  const view = stationsView(response);
  it('escapes station names in the list and the popup', () => {
    const list = stationsListHtml(view);
    expect(list).toContain('&lt;b&gt;Bandra&lt;/b&gt; &amp; &quot;Co&quot;');
    expect(list).not.toContain('<b>Bandra');
    const popup = stationPopupHtml(view.stations[1]);
    expect(popup).toContain('&lt;b&gt;Bandra');
    expect(popup).not.toContain('url(x)');
  });
  it('shows a reading time in the popup only when it differs from the station time', () => {
    const popup = stationPopupHtml(view.stations[0]);
    expect(popup).toContain('<td>10 Nov 2026, 15:00 IST</td>');
    expect(popup.match(/16:00 IST/g)).toHaveLength(1);
  });
});

describe('searchesView', () => {
  it('labels cached searches', () => {
    expect(searchesView({ searches: [{ state: 'haryana', city: 'gurugram', fetched_at: '2026-11-24T19:49:01.491649+00:00', records: 5 }] })).toEqual([
      { state: 'haryana', city: 'gurugram', label: 'Gurugram, Haryana', meta: '5 readings · fetched 24 Nov 2026, 19:49 UTC' },
    ]);
  });
});

describe('airErrorText', () => {
  const err = (status, detail) => new ApiError(detail, status, { detail });
  it('explains a missing API key on refresh and keeps the API text', () => {
    const out = airErrorText(err(503, 'Air-quality refresh is not configured: set DATA_GOV_API_KEY in .env'), 'refresh');
    expect(out.text).toMatch(/DATA_GOV_API_KEY/);
    expect(out.text).toMatch(/\.env/);
    expect(out.text).toMatch(/restart the API/);
    expect(out.detail).toMatch(/not configured/);
  });
  it('explains a data.gov.in failure', () => {
    const out = airErrorText(err(502, 'The query exceeded 200 pages. Please narrow it to a city.'), 'refresh');
    expect(out.text).toMatch(/data\.gov\.in did not answer/);
    expect(out.detail).toBe('The query exceeded 200 pages. Please narrow it to a city.');
  });
  it('shows 400 messages as they are', () => {
    expect(airErrorText(err(400, 'Enter a state, and keep each filter under 100 characters.'), 'refresh'))
      .toEqual({ text: 'Enter a state, and keep each filter under 100 characters.', detail: '' });
  });
  it('turns a cache miss into plain words', () => {
    const out = airErrorText(err(404, 'No cached air-quality search for kerala. POST /api/air/refresh to fetch one.'), 'load', { state: 'kerala', city: '' });
    expect(out.text).toBe('Nothing is cached for Kerala (whole state) yet. Pick a cached search below, or fetch fresh readings from data.gov.in.');
  });
  it('says the API is down when there is no status', () => {
    expect(airErrorText(new ApiError('The Localytics API is not running.', 0), 'load').text).toMatch(/not running/);
  });
});
