export interface GapReport {
  readonly ok: boolean;
  readonly missing: readonly string[];
  readonly externalTelemetry: boolean;
  readonly silentProfileChanges: boolean;
  readonly unsupportedClaims: readonly string[];
}

export interface VerificationReport {
  readonly ok: boolean;
  readonly placeholderFindings: readonly string[];
  readonly externalTelemetry: boolean;
  readonly unsafeCode: boolean;
  readonly unsupportedClaims: readonly string[];
  readonly notes: readonly string[];
}

const PLACEHOLDERS = [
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
] as const;

const REQUIRED_SNIPPETS: readonly [string, readonly string[]][] = [
  [
    "no-js-still-mode",
    [
      "no-js-still",
      "no-js still",
      "no javascript still",
      "fallbackGuide",
      "renderStillGuide",
    ],
  ],
  [
    "no-wasm-still-mode",
    [
      "no-wasm-still",
      "no wasm still",
      "no-wasm still",
      "fallbackGuide",
      "renderStillGuide",
    ],
  ],
  [
    "missing-asset-still-mode",
    ["missing-asset", "missing asset", "fallbackToStatic", "fallbackToStatic("],
  ],
  ["offline-local-only", ["offline", "local-only", "setOffline"]],
];

function containsAny(text: string, needles: readonly string[]): boolean {
  const lower = text.toLowerCase();
  return needles.some((needle) => lower.includes(needle.toLowerCase()));
}

export function assessLivingGuide(
  specText: string,
  implementationText: string,
): GapReport {
  const spec = specText ?? "";
  const implementation = implementationText ?? "";
  const combined = spec + "\n" + implementation;
  const missing: string[] = [];

  for (const [id, snippets] of REQUIRED_SNIPPETS) {
    // Requirement presence in spec is not implementation evidence.
    if (!containsAny(implementation, snippets)) {
      missing.push(id);
    }
  }

  const lower = combined.toLowerCase();
  const implementationLower = implementation.toLowerCase();
  const externalTelemetry = containsAny(lower, [
    "sendbeacon",
    "external telemetry",
    "send telemetry",
    "analytics endpoint",
    "track user",
    "navigator.sendbeacon",
  ]);
  const silentProfileChanges = containsAny(implementationLower, [
    "silent profile",
    "silently persist",
    "silent irreversible",
  ]);
  const unsupportedClaims: string[] = [];

  // No unsupported consciousness/performance/privacy claims are generated.
  if (
    containsAny(implementationLower, [
      "fake consciousness",
      "sentient organism",
      "guaranteed privacy",
      "100% as3",
      "100% flash",
    ])
  ) {
    unsupportedClaims.push("unsupported-claim");
  }

  return {
    ok:
      missing.length === 0 &&
      !externalTelemetry &&
      !silentProfileChanges &&
      unsupportedClaims.length === 0,
    missing,
    externalTelemetry,
    silentProfileChanges,
    unsupportedClaims,
  };
}

export function assessVerificationArtifacts(
  artifacts: readonly string[],
): VerificationReport {
  const text = artifacts.join("\n");
  const lower = text.toLowerCase();
  const scanText = text.replace(/`/g, "");
  const scanLower = scanText.toLowerCase();
  const placeholderFindings = PLACEHOLDERS.filter(
    (token) =>
      scanText.includes(token) &&
      !scanLower.includes("no " + token.toLowerCase()),
  );
  const externalTelemetry =
    containsAny(scanLower, [
      "sendbeacon",
      "navigator.sendbeacon",
      "external telemetry",
      "send telemetry",
      "analytics endpoint",
      "track user",
    ]) &&
    !containsAny(scanLower, [
      "no external telemetry",
      "no telemetry",
      "no send telemetry",
      "no analytics endpoint",
      "no track user",
    ]);
  const unsafeCode =
    containsAny(scanText, [
      "unwrap!",
      "unsafe {",
      "unsafe fn",
      "unsafe impl",
      ".innerHTML",
      "innerHTML =",
    ]) &&
    !containsAny(scanLower, [
      "no unwrap!",
      "no unsafe",
      "no innerhtml",
      "no `unwrap!",
      "no `unsafe",
      "no `innerhtml",
    ]);
  const unsupportedClaims: string[] = [];

  // Do not treat explicit prohibitions such as "no fake consciousness" as claims.
  const hasFakeConsciousness =
    containsAny(lower, ["fake consciousness", "sentient organism"]) &&
    !containsAny(lower, ["no fake consciousness", "no sentient organism"]);
  const hasGuaranteedPrivacy =
    containsAny(lower, ["guaranteed privacy", "100% as3", "100% flash"]) &&
    !containsAny(lower, [
      "no guaranteed privacy",
      "no claim 100%",
      "no claim of 100%",
    ]);
  if (hasFakeConsciousness || hasGuaranteedPrivacy)
    unsupportedClaims.push("unsupported-claim");

  return {
    ok:
      placeholderFindings.length === 0 &&
      !externalTelemetry &&
      !unsafeCode &&
      unsupportedClaims.length === 0,
    placeholderFindings,
    externalTelemetry,
    unsafeCode,
    unsupportedClaims,
    notes: [
      "SC-001 through SC-006 are verification targets, not evidence.",
      "no claims without evidence; real usability/accessibility/privacy/browser tests required.",
      "no speckit-plan command; no slopcop command; no wasm-pack claim without observed output.",
    ],
  };
}
