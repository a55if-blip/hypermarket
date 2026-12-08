import { RashRuffleOrganismController, } from './organismBridge.js';
export const MIN_HIT_TARGET_PX = 44;
export const LAYOUT_STATE_DESCRIPTORS = [
    {
        state: 'SpecimenStage',
        ratioLabel: '61.8 : 38.2',
        description: 'Balanced golden-ratio stage for interactive specimen inspection.',
    },
    {
        state: 'DeepStudy',
        ratioLabel: '71.8 : 28.2',
        description: 'Expanded primary reading pane during calm, sustained dwell.',
    },
    {
        state: 'KineticExplorer',
        ratioLabel: '55.0 : 45.0',
        description: 'Symmetrical kinetic split during rapid pointer or scroll exploration.',
    },
    {
        state: 'WayfinderRecovery',
        ratioLabel: '61.8 : 38.2',
        description: 'Exact inverse-phi recovery layout after bounds snap or frame overrun.',
    },
];
export function applyReducedMotion(elements, bridge, enabled) {
    bridge.set_reduced_motion(enabled);
    elements.root.dataset['reducedMotion'] = enabled ? 'true' : 'false';
}
export function applyAccessibility(elements, bridge, profile) {
    const safeTarget = Number.isFinite(profile.minHitTargetPx) && profile.minHitTargetPx >= MIN_HIT_TARGET_PX
        ? profile.minHitTargetPx
        : MIN_HIT_TARGET_PX;
    applyReducedMotion(elements, bridge, profile.reducedMotion);
    elements.root.dataset['highContrast'] = profile.highContrast ? 'true' : 'false';
    elements.root.style.setProperty('--organism-min-target', `${safeTarget}px`);
    if (elements.rashSvg) {
        elements.rashSvg.setAttribute('aria-hidden', 'true');
        elements.rashSvg.style.pointerEvents = 'none';
    }
    if (elements.liveReadout) {
        elements.liveReadout.setAttribute('aria-live', 'polite');
    }
    return {
        reducedMotion: profile.reducedMotion,
        highContrast: profile.highContrast,
        minHitTargetPx: safeTarget,
    };
}
export function createStageFallbackState(reason) {
    return {
        fallbackActive: true,
        reason: reason.trim() || 'Stage runtime unavailable; static accessible UI active.',
    };
}
export function bootstrapOrganismGuide(elements, bridge, memory, viewportWidth, viewportHeight, profile = {
    reducedMotion: false,
    highContrast: false,
    minHitTargetPx: MIN_HIT_TARGET_PX,
}) {
    applyAccessibility(elements, bridge, profile);
    const controller = new RashRuffleOrganismController(bridge, memory, elements, viewportWidth, viewportHeight);
    controller.mount();
    controller.tick(0, 16);
    return controller;
}
