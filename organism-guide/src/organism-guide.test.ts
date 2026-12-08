import assert from 'node:assert/strict';
import test from 'node:test';
import {
  LAYOUT_STATE_DESCRIPTORS,
  MIN_HIT_TARGET_PX,
  applyAccessibility,
  bootstrapOrganismGuide,
  createStageFallbackState,
} from './organism-guide.ts';
import type { OrganismStageElements, WasmBridgeLike, WasmMemoryLike } from './organismBridge.ts';

function createStageMock() {
  const attrs = new Map<string, string>();
  const props = new Map<string, string>();
  const makeNode = () => ({
    attrs: new Map<string, string>(),
    dataset: {} as Record<string, string>,
    textContent: '',
    style: {
      flexBasis: '',
      pointerEvents: '',
      setProperty(name: string, value: string) {
        props.set(name, value);
      },
    },
    setAttribute(name: string, value: string) {
      this.attrs.set(name, value);
      attrs.set(name, value);
    },
    addEventListener() {},
    removeEventListener() {},
  });

  const root = makeNode();
  const primaryPane = makeNode();
  const secondaryPane = makeNode();
  const rashSvg = makeNode();
  const liveReadout = makeNode();

  const elements: OrganismStageElements = {
    root: root as unknown as HTMLElement,
    primaryPane: primaryPane as unknown as HTMLElement,
    secondaryPane: secondaryPane as unknown as HTMLElement,
    rashSvg: rashSvg as unknown as SVGSVGElement,
    liveReadout: liveReadout as unknown as HTMLElement,
  };

  let reducedMotion = false;
  const buffer = new ArrayBuffer(10 * 8);
  const memory: WasmMemoryLike = { buffer };
  const bridge: WasmBridgeLike = {
    resize() {},
    on_pointer_move() {},
    on_scroll() {},
    tick_ptr() {
      return 0;
    },
    spring_energy: () => 0,
    last_heal_code: () => 0,
    layout_state_code: () => 0,
    reset() {},
    set_reduced_motion(enabled) {
      reducedMotion = enabled;
    },
    set_user_pause() {},
    clear_profile() {},
  };

  return {
    elements,
    root,
    rashSvg,
    liveReadout,
    props,
    bridge,
    memory,
    isReducedMotion: () => reducedMotion,
  };
}

test('LAYOUT_STATE_DESCRIPTORS covers all 4 golden-ratio states', () => {
  assert.equal(LAYOUT_STATE_DESCRIPTORS.length, 4);
  assert.deepEqual(
    LAYOUT_STATE_DESCRIPTORS.map((d) => d.ratioLabel),
    ['61.8 : 38.2', '71.8 : 28.2', '55.0 : 45.0', '61.8 : 38.2'],
  );
});

test('applyAccessibility clamps hit target to >= 44px and sets aria attributes', () => {
  const mock = createStageMock();
  const applied = applyAccessibility(mock.elements, mock.bridge, {
    reducedMotion: true,
    highContrast: true,
    minHitTargetPx: 18,
  });

  assert.equal(applied.minHitTargetPx, MIN_HIT_TARGET_PX);
  assert.equal(mock.isReducedMotion(), true);
  assert.equal(mock.root.dataset['reducedMotion'], 'true');
  assert.equal(mock.root.dataset['highContrast'], 'true');
  assert.equal(mock.props.get('--organism-min-target'), '44px');
  assert.equal(mock.rashSvg.attrs.get('aria-hidden'), 'true');
  assert.equal(mock.rashSvg.style.pointerEvents, 'none');
  assert.equal(mock.liveReadout.attrs.get('aria-live'), 'polite');
});

test('bootstrapOrganismGuide and stage fallback work without external network', () => {
  const mock = createStageMock();
  const controller = bootstrapOrganismGuide(mock.elements, mock.bridge, mock.memory, 1000, 800);
  assert.equal(controller.getViewport().width, 1000);
  controller.destroy();

  const fallback = createStageFallbackState('');
  assert.equal(fallback.fallbackActive, true);
  assert.ok(fallback.reason.length > 0);
});
