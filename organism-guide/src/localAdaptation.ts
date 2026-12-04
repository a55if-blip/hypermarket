import type { LocalAdaptationProfile } from "./adaptationControls.ts";

export const LOCAL_ADAPTATION_VERSION = 1;
export const LOCAL_ONLY = true;

function unitNumber(value: unknown): number | undefined {
  return typeof value === "number" &&
    Number.isFinite(value) &&
    value >= 0 &&
    value <= 1
    ? value
    : undefined;
}

export function sanitizeLocalAdaptation(
  input: unknown,
): LocalAdaptationProfile {
  const record =
    typeof input === "object" && input !== null
      ? (input as Record<string, unknown>)
      : {};
  const density = unitNumber(record["density"]);
  const pacing = unitNumber(record["pacing"]);
  const teaching = unitNumber(record["teaching"]);
  return {
    version: 1,
    ...(density !== undefined ? { density } : {}),
    ...(pacing !== undefined ? { pacing } : {}),
    ...(teaching !== undefined ? { teaching } : {}),
  };
}
