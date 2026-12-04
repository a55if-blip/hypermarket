export type AccessibleCueKind =
  "teaching" | "status" | "recovery" | "adaptation";

export interface AccessibleCue {
  readonly id: string;
  readonly text: string;
  readonly kind?: AccessibleCueKind;
}

export function renderAccessibleCue(cue: AccessibleCue, doc: Document): void {
  const el = doc.createElement("p");
  el.setAttribute("role", "status");
  el.setAttribute("aria-live", "polite");
  el.setAttribute("data-cue-id", cue.id);
  el.setAttribute("data-cue-kind", cue.kind ?? "teaching");
  el.textContent = cue.text; // no innerHTML; no visual-only cue; no consciousness claim
  doc.body.append(el);
}

export function setStillMode(root: HTMLElement, enabled: boolean): void {
  root.setAttribute("data-still-mode", enabled ? "true" : "false");
  root.classList?.toggle("organism-still", enabled);
  // Never hide content/actions; no aria-hidden; no innerHTML.
}
