import assert from 'node:assert/strict';
import test from 'node:test';
import { RashRuffleOrganismController, classifyLayoutState, readTelemetryView, } from './organismBridge.js';
function createMockElement() {
    const attrs = new Map();
    const props = new Map();
    const listeners = new Map();
    return {
        attrs,
        props,
        listeners,
        dataset: {},
        textContent: '',
        style: {
            flexBasis: '',
            pointerEvents: '',
            setProperty(name, value) {
                props.set(name, value);
            },
        },
        setAttribute(name, value) {
            attrs.set(name, value);
        },
        addEventListener(type, fn) {
            let set = listeners.get(type);
            if (!set) {
                set = new Set();
                listeners.set(type, set);
            }
            set.add(fn);
        },
        removeEventListener(type, fn) {
            listeners.get(type)?.delete(fn);
        },
    };
}
function createMockEnv() {
    let buffer = new ArrayBuffer(10 * 8);
    const memory = {
        get buffer() {
            return buffer;
        },
    };
    let layoutCode = 0;
    let healCode = 0;
    let lastSpeedArg = 0;
    const bridge = {
        resize() { },
        on_pointer_move() { },
        on_scroll() { },
        tick_ptr(_dtSec, _frameMs, pointerSpeedPxS) {
            lastSpeedArg = pointerSpeedPxS;
            const view = new Float64Array(buffer, 0, 10);
            view[0] = 320;
            view[1] = 240;
            view[2] = 618;
            view[3] = 12;
            view[4] = 19.416;
            view[5] = 0.6;
            view[6] = 0.7;
            view[7] = 0.5;
            view[8] = 2;
            view[9] = healCode;
            return 0;
        },
        spring_energy: () => 14.5,
        last_heal_code: () => healCode,
        layout_state_code: () => layoutCode,
        reset() { },
        set_reduced_motion() { },
        set_user_pause() { },
        clear_profile() { },
        growMemory() {
            buffer = new ArrayBuffer(20 * 8);
        },
        setCodes(layout, heal) {
            layoutCode = layout;
            healCode = heal;
        },
        getLastSpeedArg: () => lastSpeedArg,
    };
    const root = createMockElement();
    const primaryPane = createMockElement();
    const secondaryPane = createMockElement();
    const rashSvg = createMockElement();
    const liveReadout = createMockElement();
    const elements = {
        root: root,
        primaryPane: primaryPane,
        secondaryPane: secondaryPane,
        rashSvg: rashSvg,
        liveReadout: liveReadout,
    };
    return { bridge, memory, elements, root, rashSvg, liveReadout };
}
test('classifyLayoutState maps all four codes and safe default', () => {
    assert.equal(classifyLayoutState(0), 'SpecimenStage');
    assert.equal(classifyLayoutState(1), 'DeepStudy');
    assert.equal(classifyLayoutState(2), 'KineticExplorer');
    assert.equal(classifyLayoutState(3), 'WayfinderRecovery');
    assert.equal(classifyLayoutState(99), 'SpecimenStage');
});
test('readTelemetryView recreates Float64Array when memory.buffer grows', () => {
    const { memory, bridge } = createMockEnv();
    const first = readTelemetryView(memory, 0, null, null);
    const same = readTelemetryView(memory, 0, first.buffer, first.view);
    assert.equal(same.view, first.view);
    bridge.growMemory();
    const grown = readTelemetryView(memory, 0, same.buffer, same.view);
    assert.notEqual(grown.view, same.view);
    assert.equal(grown.buffer, memory.buffer);
});
test('controller tracks pointer speed, updates diegetic cues, and cleans up on destroy', () => {
    const { bridge, memory, elements, root, rashSvg, liveReadout } = createMockEnv();
    const controller = new RashRuffleOrganismController(bridge, memory, elements, 1000, 800);
    controller.mount();
    assert.equal(rashSvg.attrs.get('aria-hidden'), 'true');
    bridge.setCodes(2, 3);
    controller.handlePointerMove(0, 0, 100);
    controller.handlePointerMove(100, 0, 200);
    assert.ok(controller.getLastPointerSpeed() > 0);
    const telemetry = controller.tick(216, 16);
    assert.ok(bridge.getLastSpeedArg() > 0);
    assert.equal(controller.getLastPointerSpeed(), 0);
    assert.equal(telemetry.layoutState, 'KineticExplorer');
    assert.equal(root.dataset['phiState'], 'KineticExplorer');
    assert.equal(rashSvg.dataset['spiralActive'], 'true');
    assert.equal(rashSvg.dataset['healPulse'], 'true');
    assert.match(liveReadout.textContent, /KineticExplorer/);
    controller.destroy();
    assert.equal(root.listeners.get('pointermove')?.size ?? 0, 0);
    assert.equal(root.listeners.get('wheel')?.size ?? 0, 0);
});
