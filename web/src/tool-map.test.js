import { describe, expect, it } from 'vitest';
import { boundsOf, setSource, setVisible } from './tool-map.js';
import { toolTab } from './tools.js';

describe('boundsOf', () => {
  it('covers all valid points and pads a single point', () => {
    expect(boundsOf([{ lat: 10, lon: 70 }, { lat: 12, lon: 75 }, { lat: NaN, lon: 1 }])).toEqual([[70, 10], [75, 12]]);
    expect(boundsOf([{ lat: 10, lon: 70 }], 0.01)).toEqual([[69.99, 9.99], [70.01, 10.01]]);
    expect(boundsOf([])).toBe(null);
  });
});

describe('map sources', () => {
  it('creates a source once, then updates it', () => {
    const sources = {};
    const map = { getSource: (id) => sources[id], addSource: (id, s) => { sources[id] = { ...s, setData(d) { this.data = d; } }; } };
    expect(setSource(map, 'a', { n: 1 })).toBe(true);
    setSource(map, 'a', { n: 2 });
    expect(sources.a.data).toEqual({ n: 2 });
    expect(setSource(null, 'a', {})).toBe(false);
  });
  it('shows and hides only layers that exist', () => {
    const calls = [];
    const map = { getLayer: (id) => id === 'x', setLayoutProperty: (...a) => calls.push(a) };
    setVisible(map, ['x', 'y'], false);
    expect(calls).toEqual([['x', 'visibility', 'none']]);
  });
});

describe('toolTab', () => {
  it('falls back to the air tab', () => {
    expect(toolTab('schools')).toBe('schools');
    expect(toolTab('nope')).toBe('air');
  });
});
