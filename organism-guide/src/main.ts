/**
 * Entrypoint for `organism-guide`: wires the Rust/WASM `WasmOrganismBridge` and
 * `PartnerDashboardBridge` alongside `atollsLayer.ts` for live SVG rendering
 * of the Maldives atoll polygons, partner property layer, and partner dashboard.
 */

import {
  SPATIAL_LOD_LABELS,
  computePartnerDashboardSummary,
  projectAtollsToSvg,
  projectPartnerStopsToSvg,
  renderAtollsAndPartnersSvg,
  type GeoJsonCollection,
  type GeoStopRecord,
  type ProjectedPartnerNode,
  type SpatialLodLevel,
} from "./atollsLayer.ts";
import {
  applyAccessibility,
  applyReducedMotion,
  bootstrapOrganismGuide,
  createStageFallbackState,
} from "./organism-guide.ts";
import type {
  OrganismStageElements,
  WasmBridgeLike,
  WasmMemoryLike,
} from "./organismBridge.ts";
import {
  clearProfile,
  explainLastChange,
  initialAdaptationState,
  reset,
  setReducedMotion,
  setUserPause,
} from "./adaptationControls.ts";

interface PartnerDashboardBridgeLike {
  clear(): void;
  add_property(
    id: number,
    atollCode: string,
    lat: number,
    lon: number,
    listedOffers: number,
    unlistedOffers: number,
    avgListedMvr: number,
    statusCode: number,
  ): void;
  select_atoll(atollCode: string): void;
  total_properties(): number;
  active_properties(): number;
  selected_atoll_properties(): number;
  total_listed_offers(): number;
  total_unlisted_offers(): number;
  mean_listed_mvr(): number;
}

interface WasmPkgModule {
  default: () => Promise<{ readonly memory: WebAssembly.Memory }>;
  WasmOrganismBridge: new (width: number, height: number) => WasmBridgeLike;
  PartnerDashboardBridge?: new () => PartnerDashboardBridgeLike;
}

function getEl<T extends HTMLElement | SVGSVGElement>(id: string): T | null {
  return document.getElementById(id) as T | null;
}

function updatePartnerDashboardDom(
  rustDash: PartnerDashboardBridgeLike | null,
  nodes: readonly ProjectedPartnerNode[],
  selectedAtoll: string,
  lodLevel: SpatialLodLevel,
): void {
  const atollEl = getEl<HTMLElement>("dash-selected-atoll");
  const propsEl = getEl<HTMLElement>("dash-properties-count");
  const offersEl = getEl<HTMLElement>("dash-offers-count");
  const meanEl = getEl<HTMLElement>("dash-mean-mvr");
  const lodEl = getEl<HTMLElement>("dash-lod-level");

  if (rustDash) {
    rustDash.select_atoll(selectedAtoll);
    const mean = rustDash.mean_listed_mvr();
    if (atollEl) atollEl.textContent = selectedAtoll || "ALL";
    if (propsEl) {
      propsEl.textContent = `${rustDash.selected_atoll_properties()} / ${rustDash.total_properties()} (${rustDash.active_properties()} active)`;
    }
    if (offersEl) {
      offersEl.textContent = `${rustDash.total_listed_offers()} listed / ${rustDash.total_unlisted_offers()} unlisted`;
    }
    if (meanEl) {
      meanEl.textContent = Number.isFinite(mean)
        ? `MVR ${mean.toFixed(2)}`
        : "Not stated";
    }
  } else {
    const summary = computePartnerDashboardSummary(nodes, selectedAtoll);
    if (atollEl) atollEl.textContent = summary.selectedAtollCode;
    if (propsEl) {
      propsEl.textContent = `${summary.selectedAtollProperties} / ${summary.totalProperties} (${summary.activeProperties} active)`;
    }
    if (offersEl) {
      offersEl.textContent = `${summary.totalListedOffers} listed / ${summary.totalUnlistedOffers} unlisted`;
    }
    if (meanEl) {
      meanEl.textContent =
        summary.meanListedMvr !== null
          ? `MVR ${summary.meanListedMvr.toFixed(2)}`
          : "Not stated";
    }
  }

  if (lodEl) {
    lodEl.textContent = SPATIAL_LOD_LABELS[lodLevel];
  }
}

export async function initOrganismGuideApp(): Promise<void> {
  const root = getEl<HTMLElement>("organism-guide-root");
  const primaryPane = getEl<HTMLElement>("phi-primary-pane");
  const secondaryPane = getEl<HTMLElement>("phi-secondary-pane");
  const rashSvg = getEl<SVGSVGElement>("rash-diegetic-svg");
  const atollsSvg = getEl<SVGSVGElement>("atolls-spatial-svg");
  const ruffleContainer = getEl<HTMLElement>("ruffle-stage-host");
  const liveReadout = getEl<HTMLElement>("organism-live-readout");
  const attributionEl = getEl<HTMLElement>("atolls-attribution");

  if (!root || !primaryPane || !secondaryPane) {
    return;
  }

  const elements: OrganismStageElements = {
    root,
    primaryPane,
    secondaryPane,
    rashSvg,
    ruffleContainer,
    liveReadout,
  };

  let bridge: WasmBridgeLike | null = null;
  let memory: WasmMemoryLike | null = null;
  let rustDash: PartnerDashboardBridgeLike | null = null;

  try {
    const pkgPath = "../pkg/organism_wasm.js";
    const mod = (await import(pkgPath)) as WasmPkgModule;
    const wasm = await mod.default();
    memory = wasm.memory;
    bridge = new mod.WasmOrganismBridge(
      window.innerWidth || 1000,
      window.innerHeight || 800,
    );
    if (mod.PartnerDashboardBridge) {
      rustDash = new mod.PartnerDashboardBridge();
    }
  } catch {
    const fallback = createStageFallbackState(
      "WASM bundle not built yet; run wasm-pack build --target web organism-wasm.",
    );
    if (liveReadout) {
      liveReadout.textContent = fallback.reason;
    }
  }

  const controller =
    bridge && memory
      ? bootstrapOrganismGuide(
          elements,
          bridge,
          memory,
          window.innerWidth || 1000,
          window.innerHeight || 800,
        )
      : null;

  let selectedAtoll = "";
  let lodLevel: SpatialLodLevel = 1;
  let partnerNodes: readonly ProjectedPartnerNode[] = [];

  try {
    const [atollsRes, stopsRes] = await Promise.all([
      fetch("../logistics-network/data/atolls.geojson"),
      fetch("../logistics-network/data/stops.json"),
    ]);
    if (atollsRes.ok) {
      const geojson = (await atollsRes.json()) as GeoJsonCollection;
      const stops = stopsRes.ok
        ? ((await stopsRes.json()) as GeoStopRecord[])
        : [];
      const projection = projectAtollsToSvg(geojson, 640, 460, 24);
      partnerNodes = projectPartnerStopsToSvg(stops, projection.bounds);

      if (attributionEl) {
        attributionEl.textContent = projection.attribution;
      }

      if (rustDash) {
        rustDash.clear();
        partnerNodes.forEach((node, idx) => {
          rustDash?.add_property(
            idx + 1,
            node.atollCode,
            stops[idx]?.lat ?? 0,
            stops[idx]?.lon ?? 0,
            node.listedOffers,
            node.unlistedOffers,
            node.avgListedMvr ?? Number.NaN,
            node.active ? 0 : 1,
          );
        });
      }

      const renderScene = () => {
        if (!atollsSvg) return;
        renderAtollsAndPartnersSvg(
          atollsSvg,
          projection,
          partnerNodes,
          selectedAtoll,
          (code, fx, fy) => {
            selectedAtoll = selectedAtoll === code ? "" : code;
            lodLevel = selectedAtoll ? 2 : 1;
            if (bridge && controller) {
              bridge.on_pointer_move(fx, fy);
              controller.tick(performance.now(), 16);
            }
            renderScene();
            updatePartnerDashboardDom(
              rustDash,
              partnerNodes,
              selectedAtoll,
              lodLevel,
            );
          },
        );
      };

      renderScene();
      updatePartnerDashboardDom(
        rustDash,
        partnerNodes,
        selectedAtoll,
        lodLevel,
      );
    }
  } catch {
    if (attributionEl) {
      attributionEl.textContent =
        "Serve via local HTTP (not file://) to load logistics-network/data/atolls.geojson.";
    }
  }

  let reducedMotion =
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  let highContrast =
    window.matchMedia?.("(prefers-contrast: more)").matches ?? false;
  let adaptation = { ...initialAdaptationState(), reducedMotion };

  const pauseBtn = getEl<HTMLButtonElement>("btn-pause-adaptation");
  const motionBtn = getEl<HTMLButtonElement>("btn-reduced-motion");
  const contrastBtn = getEl<HTMLButtonElement>("btn-high-contrast");
  const resetBtn = getEl<HTMLButtonElement>("btn-reset-organism");
  const clearBtn = getEl<HTMLButtonElement>("btn-clear-profile");
  const clearAtollBtn = getEl<HTMLButtonElement>("btn-clear-atoll");

  pauseBtn?.addEventListener("click", () => {
    adaptation = setUserPause(adaptation, !adaptation.paused);
    bridge?.set_user_pause(adaptation.paused);
    pauseBtn.setAttribute("aria-pressed", String(adaptation.paused));
    pauseBtn.textContent = adaptation.paused
      ? "Resume Adaptation"
      : "Pause Adaptation";
    if (liveReadout) liveReadout.textContent = explainLastChange(adaptation);
  });

  motionBtn?.addEventListener("click", () => {
    reducedMotion = !reducedMotion;
    adaptation = setReducedMotion(adaptation, reducedMotion);
    if (bridge) applyReducedMotion(elements, bridge, reducedMotion);
    motionBtn.setAttribute("aria-pressed", String(reducedMotion));
    if (liveReadout) liveReadout.textContent = explainLastChange(adaptation);
  });

  contrastBtn?.addEventListener("click", () => {
    highContrast = !highContrast;
    if (bridge) {
      applyAccessibility(elements, bridge, {
        reducedMotion,
        highContrast,
        minHitTargetPx: 44,
      });
    }
    contrastBtn.setAttribute("aria-pressed", String(highContrast));
  });

  resetBtn?.addEventListener("click", () => {
    adaptation = reset(adaptation);
    bridge?.reset();
    controller?.tick(performance.now(), 16);
    if (liveReadout) liveReadout.textContent = explainLastChange(adaptation);
  });

  clearBtn?.addEventListener("click", () => {
    adaptation = clearProfile(adaptation);
    bridge?.clear_profile();
    controller?.tick(performance.now(), 16);
    if (liveReadout) liveReadout.textContent = explainLastChange(adaptation);
  });

  clearAtollBtn?.addEventListener("click", () => {
    selectedAtoll = "";
    lodLevel = 1;
    updatePartnerDashboardDom(rustDash, partnerNodes, selectedAtoll, lodLevel);
  });
}

if (typeof document !== "undefined") {
  void initOrganismGuideApp();
}
