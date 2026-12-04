import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import {
  assessVerificationArtifacts,
  type VerificationReport,
} from "./verification.ts";

test("test_verification_checklist_no_placeholders_unsafe_telemetry_or_unsupported_claims", () => {
  const spec = readFileSync(
    new URL(
      "../../specs/002-rust-flash-organism-guide/spec.md",
      import.meta.url,
    ),
    "utf8",
  );
  const checklist = readFileSync(
    new URL(
      "../../specs/002-rust-flash-organism-guide/checklists/requirements.md",
      import.meta.url,
    ),
    "utf8",
  );
  const plan = readFileSync(
    new URL(
      "../../docs/superpowers/plans/2026-12-04-rust-flash-organism-guide.md",
      import.meta.url,
    ),
    "utf8",
  );

  const report: VerificationReport = assessVerificationArtifacts([
    spec,
    checklist,
    plan,
  ]);

  const forbidden = [
    "[NEEDS CLARIFICATION]",
    "[FEATURE NAME]",
    "[DATE]",
    "[Priority]",
    "[Brief Title]",
    "[Describe this...]",
    "[NEEDS...]",
    "TBD",
    "appropriate validation",
    "handle edge cases",
  ];
  for (const token of forbidden) {
    assert.ok(
      !report.placeholderFindings.includes(token),
      `placeholder ${token}`,
    );
  }

  assert.equal(report.externalTelemetry, false);
  assert.equal(report.unsafeCode, false);
  assert.deepEqual(report.unsupportedClaims, []);
  assert.ok(report.notes.some((n) => n.includes("SC-001")));
  assert.ok(report.notes.some((n) => n.includes("no claims without evidence")));
  assert.ok(!report.notes.join("\n").includes("speckit-plan claim"));
  assert.ok(!report.notes.join("\n").includes("slopcop claim"));
});

test("test_verification_detects_bad_artifacts", () => {
  const report = assessVerificationArtifacts([
    "TBD [NEEDS CLARIFICATION] no claims without evidence unsafe { sendBeacon fake consciousness",
  ]);
  assert.equal(report.ok, false);
  assert.ok(report.placeholderFindings.includes("TBD"));
  assert.equal(report.externalTelemetry, true);
  assert.equal(report.unsafeCode, true);
  assert.ok(report.unsupportedClaims.length > 0);
});
