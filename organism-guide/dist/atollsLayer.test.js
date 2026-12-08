import assert from 'node:assert/strict';
import test from 'node:test';
import { SPATIAL_LOD_LABELS, projectAtollsToSvg, } from './atollsLayer.js';
const SAMPLE_ATOLLS = {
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
test('projectAtollsToSvg projects valid polygons with finite centroids', () => {
    const proj = projectAtollsToSvg(SAMPLE_ATOLLS, 600, 400);
    assert.equal(proj.atolls.length, 2);
    for (const atoll of proj.atolls) {
        assert.ok(atoll.pathData.startsWith('M '));
        assert.ok(atoll.pathData.endsWith(' Z'));
        assert.ok(Number.isFinite(atoll.centroidX));
        assert.ok(Number.isFinite(atoll.centroidY));
    }
});
test('projectAtollsToSvg handles empty GeoJSON and defines all 4 LOD labels', () => {
    const empty = projectAtollsToSvg({ features: [] }, 600, 400);
    assert.equal(empty.atolls.length, 0);
    assert.equal(Object.keys(SPATIAL_LOD_LABELS).length, 4);
});
