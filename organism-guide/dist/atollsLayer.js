/**
 * Pure GeoJSON-to-SVG projector for the 5 verified central Maldives atolls in
 * `logistics-network/data/atolls.geojson` (AA, ADh, Greater_Male, K, V).
 *
 * No invented geography; preserves OCHA COD-AB v02 / OneMap attribution.
 */
export const SPATIAL_LOD_LABELS = {
    1: 'Level 1: Macro Atoll Envelope',
    2: 'Level 2: Atoll Selection & Focus',
    3: 'Level 3: Routes & Logistics Overlay',
    4: 'Level 4: Focal Waypoint & Telemetry',
};
export function projectAtollsToSvg(collection, width, height, padding = 24) {
    const safeW = Number.isFinite(width) && width > 0 ? width : 600;
    const safeH = Number.isFinite(height) && height > 0 ? height : 400;
    const pad = Number.isFinite(padding) && padding >= 0 ? Math.min(padding, safeW * 0.25) : 24;
    const features = collection.features ?? [];
    let minLon = Infinity;
    let maxLon = -Infinity;
    let minLat = Infinity;
    let maxLat = -Infinity;
    for (const feature of features) {
        const rings = feature.geometry?.coordinates ?? [];
        for (const ring of rings) {
            for (const [lon, lat] of ring) {
                if (Number.isFinite(lon) && Number.isFinite(lat)) {
                    if (lon < minLon)
                        minLon = lon;
                    if (lon > maxLon)
                        maxLon = lon;
                    if (lat < minLat)
                        minLat = lat;
                    if (lat > maxLat)
                        maxLat = lat;
                }
            }
        }
    }
    if (!Number.isFinite(minLon) || !Number.isFinite(minLat) || maxLon <= minLon || maxLat <= minLat) {
        return {
            attribution: collection.attribution ?? 'OCHA COD-AB v02 / OneMap Maldives',
            atolls: [],
            width: safeW,
            height: safeH,
        };
    }
    const drawW = Math.max(1, safeW - pad * 2);
    const drawH = Math.max(1, safeH - pad * 2);
    const scaleX = drawW / (maxLon - minLon);
    const scaleY = drawH / (maxLat - minLat);
    const scale = Math.min(scaleX, scaleY);
    const offsetX = pad + (drawW - (maxLon - minLon) * scale) * 0.5;
    const offsetY = pad + (drawH - (maxLat - minLat) * scale) * 0.5;
    const atolls = [];
    for (const feature of features) {
        const ring = feature.geometry?.coordinates?.[0];
        if (!ring || ring.length === 0) {
            continue;
        }
        let d = '';
        let sumX = 0;
        let sumY = 0;
        let count = 0;
        for (const [lon, lat] of ring) {
            if (!Number.isFinite(lon) || !Number.isFinite(lat)) {
                continue;
            }
            const x = offsetX + (lon - minLon) * scale;
            const y = offsetY + (maxLat - lat) * scale;
            d += count === 0 ? `M ${x.toFixed(1)} ${y.toFixed(1)}` : ` L ${x.toFixed(1)} ${y.toFixed(1)}`;
            sumX += x;
            sumY += y;
            count += 1;
        }
        if (count > 0) {
            d += ' Z';
            atolls.push({
                code: feature.properties?.code ?? 'UNKNOWN',
                name: feature.properties?.name ?? 'Unknown Atoll',
                pcode: feature.properties?.pcode ?? '',
                pathData: d,
                centroidX: sumX / count,
                centroidY: sumY / count,
            });
        }
    }
    return {
        attribution: collection.attribution ?? 'OCHA COD-AB v02 / OneMap Maldives',
        atolls,
        width: safeW,
        height: safeH,
    };
}
