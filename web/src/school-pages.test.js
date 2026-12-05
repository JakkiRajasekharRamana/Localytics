import { describe, expect, it } from 'vitest';
import { CAVEATS, detailHtml, detailView, isPincode, listHtml, listView, mixBarHtml, pincodeUrl, readingGuideHtml, statText } from './school-pages.js';

const stat = (n, median, p10, p90) => ({ n, shown: n >= 5, median: n >= 5 ? median : null, p10: n >= 5 ? p10 : null, p90: n >= 5 ? p90 : null });
const indicators = (n) => ({ pupil_teacher_ratio: stat(n, 24.7, 15, 33.5), students_per_classroom: stat(n, 33.2, 21.7, 43.4),
  pct_postgraduate_teachers: stat(n, 64, 47, 87), pct_computer_trained_teachers: stat(n, 49, 7, 97) });
const meta = { min_schools_for_range: 5, rules: ['Ranges are 10th, 50th and 90th percentiles.'], not_shown: ['Any single quality score.'], limitations: ['Pincodes are postal areas.'],
  schools_total: 5556, pincode_count: 93, schools_without_pincode: 4, source: 'UDISE+ <Delhi>', generated_at_utc: '2026-10-21T20:24:27+00:00' };
const list = {
  metadata: meta,
  delhi: { schools: 5556, private_pct: 47.5, management: [{ key: 'private_unaided', label: 'Private unaided', count: 2637, pct: 47.5 }], indicators: indicators(5541) },
  pincodes: [
    { pincode: '110004', has_boundary: true, schools: 1, private_pct: 0, management: [{ key: 'central', label: 'Central govt.', count: 1, pct: 100 }], indicators: indicators(1) },
    { pincode: '110001', has_boundary: true, schools: 40, private_pct: 27.5, management: [{ key: 'local_body', label: 'Local body', count: 15, pct: 37.5 }, { key: 'aided', label: 'Govt. aided', count: 0, pct: 0 }], indicators: indicators(40) },
    { pincode: '110094', has_boundary: false, schools: 90, private_pct: 60, management: [], indicators: { ...indicators(90), pupil_teacher_ratio: stat(90, 31, 20, 44) } },
  ],
};

describe('pincodes', () => {
  it('accepts only 6-digit pincodes', () => {
    expect(isPincode('110001')).toBe(true);
    expect(isPincode('11000')).toBe(false);
    expect(pincodeUrl(' 110001 ')).toBe('/api/schools/pincodes/110001');
    expect(pincodeUrl('../x')).toBe(null);
  });
});

describe('statText', () => {
  it('formats ratios with one decimal and percentages as whole numbers', () => {
    expect(statText(stat(40, 24.7, 15, 33.5), 'students per teacher')).toEqual({ median: '24.7', range: '15.0–33.5' });
    expect(statText(stat(40, 64, 47, 87), '% of teachers')).toEqual({ median: '64%', range: '47–87%' });
  });
  it('hides the median and range when shown is false', () => {
    expect(statText(stat(4, 1, 1, 1), 'students')).toBe(null);
    expect(statText({ n: 9, shown: true, median: null, p10: null, p90: null }, 'students')).toBe(null);
  });
});

describe('listView', () => {
  it('sorts by pincode by default and keeps a Delhi row', () => {
    const v = listView(list);
    expect(v.rows.map((r) => r.pincode)).toEqual(['110001', '110004', '110094']);
    expect(v.delhi.schools).toBe(5556);
    expect(v.rows[0].management.map((m) => m.key)).toEqual(['local_body']); // empty categories dropped
    expect(v.rows[1].cells[0]).toBe(null); // 1 school: no range
  });
  it('filters by digits and sorts by other columns', () => {
    expect(listView(list, { filter: '1100 9' }).rows.map((r) => r.pincode)).toEqual(['110094']);
    expect(listView(list, { sort: 'schools' }).rows.map((r) => r.pincode)).toEqual(['110094', '110001', '110004']);
    expect(listView(list, { sort: 'private' }).rows[0].pincode).toBe('110094');
    expect(listView(list, { sort: 'ptr' }).rows.map((r) => r.pincode)).toEqual(['110094', '110001', '110004']);
    expect(listView(list, { filter: '999' }).empty).toMatch(/No Delhi pincode/);
  });
  it('renders rows as buttons and a dash for hidden ranges', () => {
    const html = listHtml(listView(list));
    expect(html).toContain('data-pin="110001"');
    expect(html).toContain('All Delhi');
    expect(html).toContain('<b>24.7</b> <small>(15.0–33.5)</small>');
    expect(html).toMatch(/title="Fewer than 5 schools report this, so no range is shown">–/);
  });
});

const detail = {
  pincode: '110004', has_boundary: false, schools: 1, students: 1438, teachers: 66, private_pct: 0,
  management: [{ key: 'central', label: 'Central govt. (KV, JNV etc.)', count: 1, pct: 100 }],
  stage: [{ key: 'higher_secondary', label: 'Up to higher secondary', count: 1, pct: 100 }],
  board: [{ key: 'cbse', label: 'CBSE', count: 1, pct: 100 }],
  medium: [{ key: 'english', label: '<i>English</i>', count: 1, pct: 100 }],
  indicators: [
    { key: 'pupil_teacher_ratio', label: 'Pupil-teacher ratio', unit: 'students per teacher', here: stat(1, 20, 20, 20), delhi: stat(5541, 28.3, 16.5, 41.6) },
    { key: 'pct_regular_teachers', label: 'Regular teachers', unit: '% of teachers', here: { n: 0, shown: false, median: null, p10: null, p90: null }, delhi: stat(5554, 86, 40, 100) },
  ],
  shares: [{ key: 'has_smart_board', label: 'Schools with a smart board', here: { n: 1, yes: 1, pct: 100 }, delhi: { n: 5556, yes: 3652, pct: 65.7 } }],
  delhi: { schools: 5556 }, metadata: meta,
};

describe('detailView', () => {
  const v = detailView(detail);
  it('shows the mixes, the Delhi comparison and why ranges are hidden', () => {
    expect(v.stats.map((s) => s.value)).toEqual(['1', '1,438', '66']);
    expect(v.mixes.map((m) => m.title)).toEqual(['Who runs the schools', 'Highest level offered', 'Board', 'Main medium of instruction']);
    expect(v.indicators[0]).toMatchObject({ here: null, delhi: { median: '28.3', range: '16.5–41.6' }, hidden: '1 school reports this; ranges need at least 5' });
    expect(v.indicators[1]).toMatchObject({ here: null, delhi: { median: '86%', range: '40–100%' }, hidden: 'No school here reports this' });
    expect(v.shares[0]).toEqual({ label: 'Schools with a smart board', here: '100%', of: '1 of 1', delhi: '66%' });
  });
  it('renders the caveats, the no-boundary note and escapes API text', () => {
    const html = detailHtml(v);
    expect(html).toContain('profile, not a score');
    expect(html).toContain('not measures of teaching quality or results');
    expect(html).toContain('no boundary in the pincode map file');
    expect(html).toContain('&lt;i&gt;English&lt;/i&gt;');
    expect(html).not.toContain('<i>English');
    expect(html).toContain('UDISE+ &lt;Delhi&gt;');
  });
  it('omits the no-boundary note when the pincode is on the map', () => {
    expect(detailHtml(detailView({ ...detail, has_boundary: true }))).not.toContain('no boundary');
  });
});

describe('caveats and bars', () => {
  it('states the old pages’ caveats', () => {
    const text = CAVEATS.join(' ');
    expect(text).toMatch(/not a quality score/);
    expect(text).toMatch(/not learning outcomes/);
    expect(text).toMatch(/postal areas/);
  });
  it('labels the bar for screen readers and escapes labels', () => {
    const html = mixBarHtml([{ label: 'A"b', count: 2, pct: 50, color: '#123456' }], 'Board');
    expect(html).toContain('aria-label="Board: A&quot;b 50%"');
    expect(html).toContain('width:50%;background:#123456');
  });
  it('builds the how-to-read section from the metadata', () => {
    const html = readingGuideHtml(meta);
    expect(html).toContain('Not shown');
    expect(html).toContain('5,556 schools in 93 pincodes');
    expect(readingGuideHtml(null)).toBe('');
  });
});
