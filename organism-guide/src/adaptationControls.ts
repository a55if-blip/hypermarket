export type AdaptationField = "density" | "pacing" | "teaching" | "motion";
export type AdaptationValue = number | boolean;

export interface LocalAdaptationProfile {
  readonly version: 1;
  readonly density?: number;
  readonly pacing?: number;
  readonly teaching?: number;
}

export interface AdaptationEvent {
  readonly type:
    | "pause"
    | "reduced-motion"
    | "disable"
    | "pin"
    | "unpin"
    | "override"
    | "reset"
    | "clear-profile";
  readonly field?: AdaptationField;
  readonly explanation: string;
  readonly silent: false;
  readonly reversible: true;
}

export interface AdaptationState {
  readonly enabled: boolean;
  readonly paused: boolean;
  readonly reducedMotion: boolean;
  readonly pinned: readonly AdaptationField[];
  readonly overrides: Partial<Record<AdaptationField, AdaptationValue>>;
  readonly profile: LocalAdaptationProfile | null;
  readonly lastEvent: AdaptationEvent | null;
}

const PROTECTED_FIELDS = new Set([
  "reducedMotion",
  "highContrast",
  "minHitTargetPx",
  "contrast",
  "safety",
  "accessibility",
  "keyboard",
  "screenReader",
  "screen-reader",
]);

export function initialAdaptationState(): AdaptationState {
  return {
    enabled: true,
    paused: false,
    reducedMotion: false,
    pinned: [],
    overrides: {},
    profile: null,
    lastEvent: null,
  };
}

function event(
  type: AdaptationEvent["type"],
  explanation: string,
  field?: AdaptationField,
): AdaptationEvent {
  return {
    type,
    explanation,
    silent: false,
    reversible: true,
    ...(field ? { field } : {}),
  };
}

function assertAdaptableField(field: AdaptationField): void {
  if (PROTECTED_FIELDS.has(field)) {
    throw new Error(`accessibility/safety cannot be adapted: ${field}`);
  }
}

export function setUserPause(
  state: AdaptationState,
  paused: boolean,
): AdaptationState {
  return {
    ...state,
    paused,
    lastEvent: event(
      "pause",
      paused ? "Paused adaptation." : "Resumed adaptation.",
    ),
  };
}

export function setReducedMotion(
  state: AdaptationState,
  enabled: boolean,
): AdaptationState {
  return {
    ...state,
    reducedMotion: enabled,
    lastEvent: event(
      "reduced-motion",
      `Reduced motion ${enabled ? "enabled" : "disabled"}.`,
    ),
  };
}

export function disableAdaptation(state: AdaptationState): AdaptationState {
  return {
    ...state,
    enabled: false,
    paused: true,
    lastEvent: event("disable", "Disabled adaptation."),
  };
}

export function pin(
  state: AdaptationState,
  field: AdaptationField,
): AdaptationState {
  assertAdaptableField(field);
  const pinned = state.pinned.includes(field)
    ? state.pinned
    : [...state.pinned, field];
  return {
    ...state,
    pinned,
    lastEvent: event("pin", `Pinned ${field}.`, field),
  };
}

export function unpin(
  state: AdaptationState,
  field: AdaptationField,
): AdaptationState {
  assertAdaptableField(field);
  return {
    ...state,
    pinned: state.pinned.filter((f) => f !== field),
    lastEvent: event("unpin", `Unpinned ${field}.`, field),
  };
}

export function override(
  state: AdaptationState,
  field: AdaptationField,
  value: AdaptationValue,
): AdaptationState {
  assertAdaptableField(field);
  if (typeof value === "number" && !Number.isFinite(value)) {
    throw new Error("override value must be finite");
  }
  return {
    ...state,
    overrides: { ...state.overrides, [field]: value },
    lastEvent: event("override", `Override ${field}.`, field),
  };
}

export function reset(state: AdaptationState): AdaptationState {
  return {
    ...initialAdaptationState(),
    reducedMotion: state.reducedMotion,
    profile: state.profile,
    lastEvent: event("reset", "Reset adaptation."),
  };
}

export function clearProfile(state: AdaptationState): AdaptationState {
  return {
    ...state,
    profile: null,
    pinned: [],
    overrides: {},
    lastEvent: event("clear-profile", "Clear local profile."),
  };
}

export function explainLastChange(
  stateOrEvent: AdaptationState | AdaptationEvent | null,
): string {
  const event =
    stateOrEvent && "type" in stateOrEvent && "explanation" in stateOrEvent
      ? stateOrEvent
      : ((stateOrEvent as AdaptationState | null)?.lastEvent ?? null);
  return event?.explanation ?? "No adaptation changes yet.";
}
