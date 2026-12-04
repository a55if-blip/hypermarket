import {
  RashRuffleOrganismController,
  type OrganismStageElements,
  type PhiLayoutState,
  type WasmBridgeLike,
  type WasmMemoryLike,
} from "./organismBridge.ts";
import { setStillMode } from "./accessibleCues.ts";

export interface LayoutStateDescriptor {
  readonly state: PhiLayoutState;
  readonly ratioLabel: string;
  readonly description: string;
}

export interface AccessibilityProfile {
  readonly reducedMotion: boolean;
  readonly highContrast: boolean;
  readonly minHitTargetPx: number;
}

export const MIN_HIT_TARGET_PX = 44;

export const LAYOUT_STATE_DESCRIPTORS: readonly LayoutStateDescriptor[] = [
  {
    state: "SpecimenStage",
    ratioLabel: "61.8 : 38.2",
    description:
      "Balanced golden-ratio stage for interactive specimen inspection.",
  },
  {
    state: "DeepStudy",
    ratioLabel: "71.8 : 28.2",
    description: "Expanded primary reading pane during calm, sustained dwell.",
  },
  {
    state: "KineticExplorer",
    ratioLabel: "55.0 : 45.0",
    description:
      "Symmetrical kinetic split during rapid pointer or scroll exploration.",
  },
  {
    state: "WayfinderRecovery",
    ratioLabel: "61.8 : 38.2",
    description:
      "Exact inverse-phi recovery layout after bounds snap or frame overrun.",
  },
];

export function applyReducedMotion(
  elements: OrganismStageElements,
  bridge: WasmBridgeLike,
  enabled: boolean,
): void {
  bridge.set_reduced_motion(enabled);
  elements.root.dataset["reducedMotion"] = enabled ? "true" : "false";
  setStillMode(elements.root, enabled);
}

export function applyAccessibility(
  elements: OrganismStageElements,
  bridge: WasmBridgeLike,
  profile: AccessibilityProfile,
): AccessibilityProfile {
  const safeTarget =
    Number.isFinite(profile.minHitTargetPx) &&
    profile.minHitTargetPx >= MIN_HIT_TARGET_PX
      ? profile.minHitTargetPx
      : MIN_HIT_TARGET_PX;

  applyReducedMotion(elements, bridge, profile.reducedMotion);
  elements.root.dataset["highContrast"] = profile.highContrast
    ? "true"
    : "false";
  elements.root.style.setProperty("--organism-min-target", `${safeTarget}px`);

  if (elements.rashSvg) {
    elements.rashSvg.setAttribute("aria-hidden", "true");
    elements.rashSvg.style.pointerEvents = "none";
  }
  if (elements.liveReadout) {
    elements.liveReadout.setAttribute("aria-live", "polite");
  }

  return {
    reducedMotion: profile.reducedMotion,
    highContrast: profile.highContrast,
    minHitTargetPx: safeTarget,
  };
}

export function createStageFallbackState(reason: string): {
  readonly fallbackActive: true;
  readonly reason: string;
} {
  return {
    fallbackActive: true,
    reason:
      reason.trim() ||
      "Stage runtime unavailable; static accessible UI active.",
  };
}

export function bootstrapOrganismGuide(
  elements: OrganismStageElements,
  bridge: WasmBridgeLike,
  memory: WasmMemoryLike,
  viewportWidth: number,
  viewportHeight: number,
  profile: AccessibilityProfile = {
    reducedMotion: false,
    highContrast: false,
    minHitTargetPx: MIN_HIT_TARGET_PX,
  },
): RashRuffleOrganismController {
  applyAccessibility(elements, bridge, profile);
  const controller = new RashRuffleOrganismController(
    bridge,
    memory,
    elements,
    viewportWidth,
    viewportHeight,
  );
  controller.mount();
  controller.tick(0, 16);
  return controller;
}
