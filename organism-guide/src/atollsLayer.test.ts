import assert from 'node:assert/strict';
import test from 'node:test';
import {
  SPATIAL_LOD_LABELS,
  computePartnerDashboardSummary,
  projectAtollsToSvg,
  projectPartnerStopsToSvg,
  type GeoJsonCollection,
  type GeoStopRecord,
} from './atollsLayer.ts';

const SAMPLE_ATOLLS: GeoJsonCollection = {
  attribution: 'OCHA COD-AB v02 / OneMap',
  features: [
    {
      properties: { code: 'AA', name: 'Alifu Alifu', pcode: 'MV008' },
      geometry: {
        type: 'Polygon',
        coordinates: [
          [
            [72.7, 4.0],
            [73.0, 4.0],
            [73.0, 4.4],
            [72.7, 4.4],
            [72.7, 4.0],
          ],
        ],
      },
    },
    {
      properties: { code: 'K', name: 'Kaafu', pcode: 'MV009' },
      geometry: {
        type: 'Polygon',
        coordinates: [
          [
            [73.3, 3.8],
            [73.7, 3.8],
            [73.7, 4.9],
            [73.3, 4.9],
            [73.3, 3.8],
          ],
        ],
      },
    },
  ],
};

const SAMPLE_STOPS: readonly GeoStopRecord[] = [
  {
    id: 'RASDHOO',
    name: 'Rasdhoo',
    atoll: 'AA',
    lat: 4.26,
    lon: 72.99,
    kind: 'island',
    listedOffers: 3,
    unlistedOffers: 1,
    avgListedMvr: 1400,
  },
  {
    id: 'MAAFUSHI',
    name: 'Maafushi',
    atoll: 'K',
    lat: 3.94,
    lon: 73.49,
    kind: 'island',
    listedOffers: 0,
    unlistedOffers: 2,
    avgListedMvr: null,
  },
];

test('projectAtollsToSvg and projectPartnerStopsToSvg project finite coordinates', () => {
  const proj = projectAtollsToSvg(SAMPLE_ATOLLS, 600, 400);
  assert.equal(proj.atolls.length, 2);
  for (const atoll of proj.atolls) {
    assert.ok(atoll.pathData.startsWith('M '));
    assert.ok(atoll.pathData.endsWith(' Z'));
    assert.ok(Number.isFinite(atoll.centroidX));
    assert.ok(Number.isFinite(atoll.centroidY));
  }

  const nodes = projectPartnerStopsToSvg(SAMPLE_STOPS, proj.bounds);
  assert.equal(nodes.length, 2);
  for (const node of nodes) {
    assert.ok(Number.isFinite(node.x));
    assert.ok(Number.isFinite(node.y));
  }

  const summaryK = computePartnerDashboardSummary(nodes, 'K');
  assert.equal(summaryK.selectedAtollProperties, 1);
  assert.equal(summaryK.meanListedMvr, null);

  const summaryAA = computePartnerDashboardSummary(nodes, 'AA');
  assert.equal(summaryAA.totalListedOffers, 3);
  assert.equal(summaryAA.meanListedMvr, 1400);
});

test('projectAtollsToSvg handles empty GeoJSON and defines all 4 LOD labels', () => {
  const empty = projectAtollsToSvg({ features: [] }, 600, 400);
  assert.equal(empty.atolls.length, 0);
  assert.equal(Object.keys(SPATIAL_LOD_LABELS).length, 4);
});
