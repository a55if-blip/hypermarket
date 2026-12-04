import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import {
  fallbackToStatic,
  renderStillGuide,
  setOffline,
} from "./fallbackGuide.ts";

function mockRoot() {
  const attrs = new Map<string, string>();
  return {
    attrs,
    dataset: {} as Record<string, string>,
    textContent: "Same meaningful content",
    hidden: false,
    classList: { toggle() {}, add() {} },
    setAttribute(name: string, value: string) {
      attrs.set(name, value);
    },
    removeAttribute(name: string) {
      attrs.delete(name);
    },
  };
}

test("test_no_js_no_wasm_still_content", () => {
  const root = mockRoot();
  const before = root.textContent;
  renderStillGuide(root as unknown as HTMLElement);
  assert.equal(root.textContent, before);
  assert.equal(root.hidden, false);
  assert.equal(root.attrs.get("aria-hidden"), undefined);
  assert.equal(root.attrs.get("data-still-mode"), "true");

  const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  assert.ok(html.includes("<noscript>"));
  assert.ok(!html.includes("noscript hidden"));
});

test("test_offline_local_only", () => {
  const root = mockRoot();
  setOffline(root as unknown as HTMLElement, true);
  assert.equal(root.attrs.get("data-offline"), "true");
  assert.equal(root.hidden, false);
  assert.ok(!JSON.stringify(root.attrs).includes("http://"));
  assert.ok(!JSON.stringify(root.attrs).includes("https://"));
});

test("test_missing_asset_fallback", () => {
  const root = mockRoot();
  renderStillGuide(root as unknown as HTMLElement);
  // fallbackToStatic must not hide content/actions or require external assets.
  fallbackToStatic("missing asset");
  assert.equal(root.textContent, "Same meaningful content");
  assert.equal(root.hidden, false);
});

test("test_no_animation_support", () => {
  const root = mockRoot();
  renderStillGuide(root as unknown as HTMLElement);
  assert.equal(root.attrs.get("data-still-mode"), "true");
  assert.equal(root.hidden, false);
  assert.equal(root.attrs.get("aria-hidden"), undefined);
});

test("test_legacy_meaning_and_a11y_preserved", () => {
  const root = mockRoot();
  const before = root.textContent;
  renderStillGuide(root as unknown as HTMLElement);
  fallbackToStatic("legacy unavailable");
  assert.equal(root.textContent, before);
  assert.equal(root.hidden, false);
  // no claim AS3/legacy full compatibility
});

test("test_untrusted_content_blocked", () => {
  // Stage-level untrusted SWF/message checks are tested in organism-stage.
  const root = mockRoot();
  renderStillGuide(root as unknown as HTMLElement);
  assert.equal(root.attrs.get("data-trusted-content"), undefined);
});
