import assert from "node:assert/strict";
import test from "node:test";
import { renderAccessibleCue, setStillMode } from "./accessibleCues.ts";
import { applyAccessibility, MIN_HIT_TARGET_PX } from "./organism-guide.ts";

function mockElement() {
  const attrs = new Map<string, string>();
  return {
    attrs,
    dataset: {} as Record<string, string>,
    textContent: "",
    hidden: false,
    ariaHidden: "",
    style: {
      setProperty: (_name: string, _value: string) => {},
      pointerEvents: "",
    },
    classList: { toggle() {} },
    setAttribute(name: string, value: string) {
      attrs.set(name, value);
    },
    removeAttribute(name: string) {
      attrs.delete(name);
    },
  };
}

test("test_visual_cue_has_semantic_readout", () => {
  const appended: unknown[] = [];
  const created = mockElement();
  const doc = {
    createElement: (_tag: string) => created,
    body: {
      append: (el: unknown) => {
        appended.push(el);
      },
    },
  };

  renderAccessibleCue(
    {
      id: "edge",
      text: "Edge tension; content remains available.",
      kind: "teaching",
    },
    doc as unknown as Document,
  );

  assert.ok(appended.includes(created));
  assert.equal(created.attrs.get("role"), "status");
  assert.equal(created.attrs.get("aria-live"), "polite");
  assert.equal(created.textContent, "Edge tension; content remains available.");
  assert.equal(created.attrs.get("aria-hidden"), undefined);
  assert.ok(!("innerHTML" in created));
});

test("test_reduced_motion_preserves_content_and_actions", () => {
  const root = mockElement();
  root.textContent = "Same content";
  const before = root.textContent;

  setStillMode(root as unknown as HTMLElement, true);

  assert.equal(root.textContent, before);
  assert.equal(root.hidden, false);
  assert.equal(root.attrs.get("aria-hidden"), undefined);
  assert.equal(root.attrs.get("data-still-mode"), "true");
});

test("test_keyboard_accessible_controls", () => {
  const root = mockElement();
  const rashSvg = mockElement();
  const bridge = {
    set_reduced_motion() {},
    resize() {},
    on_pointer_move() {},
    on_scroll() {},
    tick_ptr() {
      return 0;
    },
    spring_energy() {
      return 0;
    },
    last_heal_code() {
      return 0;
    },
    layout_state_code() {
      return 0;
    },
    reset() {},
    set_user_pause() {},
    clear_profile() {},
  };

  applyAccessibility(
    {
      root: root as unknown as HTMLElement,
      primaryPane: mockElement() as unknown as HTMLElement,
      secondaryPane: mockElement() as unknown as HTMLElement,
      rashSvg: rashSvg as unknown as SVGSVGElement,
      liveReadout: mockElement() as unknown as HTMLElement,
    },
    bridge,
    { reducedMotion: true, highContrast: true, minHitTargetPx: 12 },
  );

  assert.equal(root.attrs.get("aria-hidden"), undefined);
  assert.equal(rashSvg.attrs.get("aria-hidden"), "true");
  assert.equal(rashSvg.style.pointerEvents, "none");
  assert.equal(root.attrs.get("data-reduced-motion"), undefined); // organism-guide uses dataset, not attrs.
  assert.equal(root.dataset["reducedMotion"], "true");
});

test("test_hit_target_contrast_zoom", () => {
  const root = mockElement();
  const props = new Map<string, string>();
  root.style = {
    setProperty: (n: string, v: string) => {
      props.set(n, v);
    },
    pointerEvents: "",
  };
  const bridge = {
    set_reduced_motion() {},
    resize() {},
    on_pointer_move() {},
    on_scroll() {},
    tick_ptr() {
      return 0;
    },
    spring_energy() {
      return 0;
    },
    last_heal_code() {
      return 0;
    },
    layout_state_code() {
      return 0;
    },
    reset() {},
    set_user_pause() {},
    clear_profile() {},
  };

  const applied = applyAccessibility(
    {
      root: root as unknown as HTMLElement,
      primaryPane: mockElement() as unknown as HTMLElement,
      secondaryPane: mockElement() as unknown as HTMLElement,
      rashSvg: null,
      liveReadout: mockElement() as unknown as HTMLElement,
    },
    bridge,
    { reducedMotion: false, highContrast: true, minHitTargetPx: 1 },
  );

  assert.equal(applied.minHitTargetPx, MIN_HIT_TARGET_PX);
  assert.equal(applied.minHitTargetPx, 44);
  assert.equal(props.get("--organism-min-target"), "44px");
  assert.equal(root.dataset["highContrast"], "true");
});

test("test_no_fake_consciousness", () => {
  const created = mockElement();
  const doc = { createElement: () => created, body: { append() {} } };

  renderAccessibleCue(
    { id: "status", text: "Layout recovered safely.", kind: "status" },
    doc as unknown as Document,
  );

  const text = created.textContent.toLowerCase();
  assert.ok(!text.includes("sentient"));
  assert.ok(!text.includes("conscious"));
  assert.ok(!text.includes("alive"));
  assert.equal(created.textContent, "Layout recovered safely.");
});
