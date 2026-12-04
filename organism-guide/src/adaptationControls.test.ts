import assert from "node:assert/strict";
import test from "node:test";
import {
  clearProfile,
  disableAdaptation,
  explainLastChange,
  initialAdaptationState,
  override,
  pin,
  reset,
  setReducedMotion,
  setUserPause,
  unpin,
  type AdaptationField,
} from "./adaptationControls.ts";
import { sanitizeLocalAdaptation } from "./localAdaptation.ts";

test("test_every_adaptation_event_has_plain_language", () => {
  let state = initialAdaptationState();
  state = setUserPause(state, true);
  assert.match(explainLastChange(state), /paused adaptation/i);
  state = setReducedMotion(state, true);
  assert.match(explainLastChange(state), /reduced motion/i);
  state = disableAdaptation(state);
  assert.match(explainLastChange(state), /disabled adaptation/i);
  state = pin(state, "density");
  assert.match(explainLastChange(state), /pinned density/i);
  state = unpin(state, "density");
  assert.match(explainLastChange(state), /unpinned density/i);
  state = override(state, "pacing", 0.5);
  assert.match(explainLastChange(state), /override pacing/i);
  state = reset(state);
  assert.match(explainLastChange(state), /reset/i);
  state = clearProfile(state);
  assert.match(explainLastChange(state), /clear/i);
  assert.ok(!explainLastChange(state).includes("silent"));
});

test("test_pause_reset_clear_pin_override_disable", () => {
  let state = initialAdaptationState();
  state = pin(state, "teaching");
  state = override(state, "density", 0.7);
  state = setUserPause(state, true);
  assert.equal(state.paused, true);
  assert.ok(state.pinned.includes("teaching"));
  assert.equal(state.overrides.density, 0.7);

  state = setUserPause(state, false);
  state = disableAdaptation(state);
  assert.equal(state.enabled, false);

  state = reset(state);
  assert.equal(state.paused, false);
  assert.equal(state.enabled, true);
  assert.deepEqual(state.pinned, []);
  assert.deepEqual(state.overrides, {});

  state = clearProfile(state);
  assert.equal(state.profile, null);
  assert.equal(state.enabled, true);
  assert.equal(state.paused, false);
});

test("test_accessibility_and_safety_cannot_be_adapted", () => {
  const state = initialAdaptationState();
  const protectedFields = [
    "reducedMotion",
    "highContrast",
    "minHitTargetPx",
    "contrast",
    "safety",
    "accessibility",
    "keyboard",
    "screenReader",
  ];
  for (const field of protectedFields) {
    assert.throws(() => pin(state, field as AdaptationField));
    assert.throws(() => override(state, field as AdaptationField, false));
  }
  const after = setReducedMotion(state, true);
  assert.equal(after.reducedMotion, true);
  assert.ok(!("reducedMotion" in disableAdaptation(after).overrides));
});

test("test_no_silent_irreversible_change", () => {
  let state = initialAdaptationState();
  state = override(state, "density", 0.9);
  assert.equal(state.lastEvent?.silent, false);
  assert.equal(state.lastEvent?.reversible, true);
  assert.match(explainLastChange(state), /override density/i);
  assert.ok(state.overrides.density !== undefined);
  state = reset(state);
  assert.equal(state.overrides.density, undefined);
  assert.equal(state.lastEvent?.silent, false);
  assert.equal(state.lastEvent?.reversible, true);
});

test("test_no_sensitive_data", () => {
  const sanitized = sanitizeLocalAdaptation({
    version: 1,
    density: 0.7,
    pacing: 0.4,
    teaching: 0.5,
    identity: "person",
    rawKeystrokes: "secret",
    pageContents: "private",
    credentials: "token",
    sensitiveTraits: ["health"],
    externalIdentifiers: "email",
    unknownExtra: "x",
  });

  assert.deepEqual(sanitized, {
    version: 1,
    density: 0.7,
    pacing: 0.4,
    teaching: 0.5,
  });
  assert.ok(!JSON.stringify(sanitized).includes("secret"));
  assert.ok(!JSON.stringify(sanitized).includes("private"));
  assert.ok(!JSON.stringify(sanitized).includes("token"));
  assert.ok(!JSON.stringify(sanitized).includes("health"));
});
