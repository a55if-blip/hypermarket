import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { assessLivingGuide } from "./verification.ts";

test("test_baseline_requires_still_offline_and_no_claims", () => {
  const specText = readFileSync(
    "specs/002-rust-flash-organism-guide/spec.md",
    "utf8",
  );
  const checklistText = readFileSync(
    "specs/002-rust-flash-organism-guide/checklists/requirements.md",
    "utf8",
  );
  const implementationText = readFileSync("organism-guide/src/main.ts", "utf8");

  const report = assessLivingGuide(
    specText + "\n" + checklistText,
    implementationText,
  );

  assert.ok(
    report.missing.includes("no-js-still-mode"),
    "no-JS still mode required",
  );
  assert.ok(
    report.missing.includes("no-wasm-still-mode"),
    "no-WASM still mode required",
  );
  assert.ok(
    report.missing.includes("missing-asset-still-mode"),
    "missing-asset still mode required",
  );
  assert.ok(
    report.missing.includes("offline-local-only"),
    "offline local-only required",
  );
  assert.equal(report.externalTelemetry, false, "no telemetry");
  assert.equal(report.silentProfileChanges, false, "no silent profile changes");
  assert.deepEqual(report.unsupportedClaims, [], "no unsupported claims");
});
