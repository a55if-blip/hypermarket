/**
 * Entrypoint for `organism-guide`: mounts the WASM bridge when built, or falls
 * back cleanly to static accessible UI without external network requests.
 */
import { applyAccessibility, applyReducedMotion, bootstrapOrganismGuide, createStageFallbackState, } from './organism-guide.js';
function getEl(id) {
    return document.getElementById(id);
}
export async function initOrganismGuideApp() {
    const root = getEl('organism-guide-root');
    const primaryPane = getEl('phi-primary-pane');
    const secondaryPane = getEl('phi-secondary-pane');
    const rashSvg = getEl('rash-diegetic-svg');
    const ruffleContainer = getEl('ruffle-stage-host');
    const liveReadout = getEl('organism-live-readout');
    if (!root || !primaryPane || !secondaryPane) {
        return;
    }
    const elements = {
        root,
        primaryPane,
        secondaryPane,
        rashSvg,
        ruffleContainer,
        liveReadout,
    };
    let bridge = null;
    let memory = null;
    try {
        const pkgPath = '../pkg/organism_wasm.js';
        const mod = (await import(pkgPath));
        const wasm = await mod.default();
        memory = wasm.memory;
        bridge = new mod.WasmOrganismBridge(window.innerWidth || 1000, window.innerHeight || 800);
    }
    catch {
        const fallback = createStageFallbackState('WASM bundle not built yet; run wasm-pack build --target web organism-wasm.');
        if (liveReadout) {
            liveReadout.textContent = fallback.reason;
        }
        return;
    }
    const controller = bootstrapOrganismGuide(elements, bridge, memory, window.innerWidth || 1000, window.innerHeight || 800);
    let paused = false;
    let reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
    let highContrast = window.matchMedia?.('(prefers-contrast: more)').matches ?? false;
    const pauseBtn = getEl('btn-pause-adaptation');
    const motionBtn = getEl('btn-reduced-motion');
    const contrastBtn = getEl('btn-high-contrast');
    const resetBtn = getEl('btn-reset-organism');
    const clearBtn = getEl('btn-clear-profile');
    pauseBtn?.addEventListener('click', () => {
        paused = !paused;
        bridge.set_user_pause(paused);
        pauseBtn.setAttribute('aria-pressed', String(paused));
        pauseBtn.textContent = paused ? 'Resume Adaptation' : 'Pause Adaptation';
    });
    motionBtn?.addEventListener('click', () => {
        reducedMotion = !reducedMotion;
        applyReducedMotion(elements, bridge, reducedMotion);
        motionBtn.setAttribute('aria-pressed', String(reducedMotion));
    });
    contrastBtn?.addEventListener('click', () => {
        highContrast = !highContrast;
        applyAccessibility(elements, bridge, {
            reducedMotion,
            highContrast,
            minHitTargetPx: 44,
        });
        contrastBtn.setAttribute('aria-pressed', String(highContrast));
    });
    resetBtn?.addEventListener('click', () => {
        bridge.reset();
        controller.tick(performance.now(), 16);
    });
    clearBtn?.addEventListener('click', () => {
        bridge.clear_profile();
        controller.tick(performance.now(), 16);
    });
}
if (typeof document !== 'undefined') {
    void initOrganismGuideApp();
}
