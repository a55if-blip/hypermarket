export interface GapReport {
  readonly ok: boolean;
  readonly missing: readonly string[];
  readonly externalTelemetry: boolean;
  readonly silentProfileChanges: boolean;
  readonly unsupportedClaims: readonly string[];
}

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
