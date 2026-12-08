/**
 * Pure GeoJSON-to-SVG projector, partner property layer, and live SVG renderer
 * for the 5 verified central Maldives atolls in `logistics-network/data/atolls.geojson`
 * and island/hub stops in `logistics-network/data/stops.json`.
 *
 * No invented geography or prices; preserves OCHA COD-AB v02 / OneMap attribution.
 */

export type SpatialLodLevel = 1 | 2 | 3 | 4;

export interface GeoJsonFeature {
  readonly properties?: {
    readonly code?: string;
    readonly name?: string;
    readonly pcode?: string;
  };
  readonly geometry?: {
    readonly type?: string;
    readonly coordinates?: readonly (readonly (readonly [number, number])[])[];
  };
}

export interface GeoJsonCollection {
  readonly attribution?: string;
  readonly features?: readonly GeoJsonFeature[];
}

export interface GeoStopRecord {
  readonly id: string;
  readonly name: string;
  readonly atoll: string;
  readonly lat: number;
  readonly lon: number;
  readonly kind?: string;
  readonly listedOffers?: number;
  readonly unlistedOffers?: number;
  readonly avgListedMvr?: number | null;
  readonly active?: boolean;
}

export interface GeoBounds {
  readonly minLon: number;
  readonly maxLon: number;
  readonly minLat: number;
  readonly maxLat: number;
  readonly offsetX: number;
  readonly offsetY: number;
  readonly scale: number;
}

export interface ProjectedAtoll {
  readonly code: string;
  readonly name: string;
  readonly pcode: string;
  readonly pathData: string;
  readonly centroidX: number;
  readonly centroidY: number;
}

export interface ProjectedPartnerNode {
  readonly id: string;
  readonly name: string;
  readonly atollCode: string;
  readonly kind: string;
  readonly x: number;
  readonly y: number;
  readonly listedOffers: number;
  readonly unlistedOffers: number;
  readonly avgListedMvr: number | null;
  readonly active: boolean;
}

export interface AtollsProjection {
  readonly attribution: string;
  readonly atolls: readonly ProjectedAtoll[];
  readonly bounds: GeoBounds | null;
  readonly width: number;
  readonly height: number;
}

export interface PartnerDashboardSummary {
  readonly selectedAtollCode: string;
  readonly totalProperties: number;
  readonly activeProperties: number;
  readonly selectedAtollProperties: number;
  readonly totalListedOffers: number;
  readonly totalUnlistedOffers: number;
  readonly meanListedMvr: number | null;
}

const SVG_NS = 'http://www.w3.org/2000/svg';

export const SPATIAL_LOD_LABELS: Readonly<Record<SpatialLodLevel, string>> = {
  1: 'Level 1: Macro Atoll Envelope',
  2: 'Level 2: Atoll Selection & Focus',
  3: 'Level 3: Routes & Logistics Overlay',
  4: 'Level 4: Focal Waypoint & Telemetry',
};

export function normalizeAtollCode(code: string): string {
  const upper = code.trim().toUpperCase();
  if (upper === 'MLE') return 'GREATER_MALE';
  return upper;
}

export function projectAtollsToSvg(
  collection: GeoJsonCollection,
  width: number,
  height: number,
  padding = 24,
): AtollsProjection {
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
          if (lon < minLon) minLon = lon;
          if (lon > maxLon) maxLon = lon;
          if (lat < minLat) minLat = lat;
          if (lat > maxLat) maxLat = lat;
        }
      }
    }
  }

  if (!Number.isFinite(minLon) || !Number.isFinite(minLat) || maxLon <= minLon || maxLat <= minLat) {
    return {
      attribution: collection.attribution ?? 'OCHA COD-AB v02 / OneMap Maldives',
      atolls: [],
      bounds: null,
      width: safeW,
      height: safeH,
    };
  }

  const drawW = Math.max(1, safeW - pad * 2);
  const drawH = Math.max(1, safeH - pad * 2);
  const scale = Math.min(drawW / (maxLon - minLon), drawH / (maxLat - minLat));
  const offsetX = pad + (drawW - (maxLon - minLon) * scale) * 0.5;
  const offsetY = pad + (drawH - (maxLat - minLat) * scale) * 0.5;

  const bounds: GeoBounds = { minLon, maxLon, minLat, maxLat, offsetX, offsetY, scale };
  const atolls: ProjectedAtoll[] = [];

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
    bounds,
    width: safeW,
    height: safeH,
  };
}

export function projectPartnerStopsToSvg(
  stops: readonly GeoStopRecord[],
  bounds: GeoBounds | null,
): readonly ProjectedPartnerNode[] {
  if (!bounds) {
    return [];
  }
  const nodes: ProjectedPartnerNode[] = [];
  for (const s of stops) {
    if (!Number.isFinite(s.lon) || !Number.isFinite(s.lat)) {
      continue;
    }
    const x = bounds.offsetX + (s.lon - bounds.minLon) * bounds.scale;
    const y = bounds.offsetY + (bounds.maxLat - s.lat) * bounds.scale;
    if (!Number.isFinite(x) || !Number.isFinite(y)) {
      continue;
    }
    const listedOffers =
      typeof s.listedOffers === 'number' && Number.isFinite(s.listedOffers) && s.listedOffers > 0
        ? Math.floor(s.listedOffers)
        : 0;
    const unlistedOffers =
      typeof s.unlistedOffers === 'number' &&
      Number.isFinite(s.unlistedOffers) &&
      s.unlistedOffers > 0
        ? Math.floor(s.unlistedOffers)
        : 0;
    const avgListedMvr =
      typeof s.avgListedMvr === 'number' &&
      Number.isFinite(s.avgListedMvr) &&
      s.avgListedMvr >= 0 &&
      listedOffers > 0
        ? s.avgListedMvr
        : null;

    nodes.push({
      id: s.id,
      name: s.name,
      atollCode: s.atoll,
      kind: s.kind ?? 'island',
      x,
      y,
      listedOffers,
      unlistedOffers,
      avgListedMvr,
      active: s.active ?? true,
    });
  }
  return nodes;
}

export function computePartnerDashboardSummary(
  nodes: readonly ProjectedPartnerNode[],
  selectedAtollCode: string,
): PartnerDashboardSummary {
  const normFilter = selectedAtollCode.trim() ? normalizeAtollCode(selectedAtollCode) : '';
  let activeProperties = 0;
  let selectedAtollProperties = 0;
  let totalListedOffers = 0;
  let totalUnlistedOffers = 0;
  let priceSum = 0;
  let priceWeight = 0;

  for (const node of nodes) {
    if (node.active) {
      activeProperties += 1;
    }
    const matches = !normFilter || normalizeAtollCode(node.atollCode) === normFilter;
    if (matches) {
      selectedAtollProperties += 1;
      totalListedOffers += node.listedOffers;
      totalUnlistedOffers += node.unlistedOffers;
      if (node.avgListedMvr !== null && node.listedOffers > 0) {
        priceSum += node.avgListedMvr * node.listedOffers;
        priceWeight += node.listedOffers;
      }
    }
  }

  return {
    selectedAtollCode: selectedAtollCode.trim() || 'ALL',
    totalProperties: nodes.length,
    activeProperties,
    selectedAtollProperties,
    totalListedOffers,
    totalUnlistedOffers,
    meanListedMvr: priceWeight > 0 ? priceSum / priceWeight : null,
  };
}

export function renderAtollsAndPartnersSvg(
  svg: SVGSVGElement,
  projection: AtollsProjection,
  partnerNodes: readonly ProjectedPartnerNode[],
  selectedAtollCode: string,
  onSelectAtoll: (atollCode: string, focalX: number, focalY: number) => void,
): void {
  svg.replaceChildren();
  svg.setAttribute('viewBox', `0 0 ${projection.width} ${projection.height}`);
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'Maldives Atolls and Partner Property Layer');

  const doc = svg.ownerDocument;
  const normSelected = selectedAtollCode.trim() ? normalizeAtollCode(selectedAtollCode) : '';

  const atollGroup = doc.createElementNS(SVG_NS, 'g');
  atollGroup.setAttribute('data-layer', 'atolls');
  for (const atoll of projection.atolls) {
    const isSelected = Boolean(normSelected) && normalizeAtollCode(atoll.code) === normSelected;
    const path = doc.createElementNS(SVG_NS, 'path');
    path.setAttribute('d', atoll.pathData);
    path.setAttribute('class', isSelected ? 'atoll-shape is-selected' : 'atoll-shape');
    path.setAttribute('data-atoll-code', atoll.code);
    path.setAttribute('tabindex', '0');
    path.setAttribute('role', 'button');
    path.setAttribute('aria-pressed', String(isSelected));
    path.setAttribute('aria-label', `${atoll.name} (${atoll.code})`);

    const selectHandler = () => onSelectAtoll(atoll.code, atoll.centroidX, atoll.centroidY);
    path.addEventListener('click', selectHandler);
    path.addEventListener('keydown', (ev: KeyboardEvent) => {
      if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        selectHandler();
      }
    });
    atollGroup.appendChild(path);
  }
  svg.appendChild(atollGroup);

  const partnerGroup = doc.createElementNS(SVG_NS, 'g');
  partnerGroup.setAttribute('data-layer', 'partners');
  for (const node of partnerNodes) {
    const inSelected = !normSelected || normalizeAtollCode(node.atollCode) === normSelected;
    const circle = doc.createElementNS(SVG_NS, 'circle');
    circle.setAttribute('cx', node.x.toFixed(1));
    circle.setAttribute('cy', node.y.toFixed(1));
    circle.setAttribute('r', node.kind === 'hub' ? '5.5' : '3.8');
    circle.setAttribute('class', inSelected ? 'partner-node is-highlighted' : 'partner-node');
    circle.setAttribute('data-partner-id', node.id);
    circle.setAttribute('data-atoll-code', node.atollCode);
    circle.setAttribute('tabindex', '0');
    circle.setAttribute('role', 'button');
    circle.setAttribute('aria-label', `${node.name} (${node.atollCode}, ${node.kind})`);

    const selectNode = () => onSelectAtoll(node.atollCode, node.x, node.y);
    circle.addEventListener('click', selectNode);
    circle.addEventListener('keydown', (ev: KeyboardEvent) => {
      if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        selectNode();
      }
    });
    partnerGroup.appendChild(circle);
  }
  svg.appendChild(partnerGroup);
}
