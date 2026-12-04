export function renderStillGuide(root: HTMLElement): void {
  root.setAttribute("data-still-mode", "true");
  root.classList?.add("organism-still");
  // Same content/actions; no innerHTML; no aria-hidden; no external assets.
}

export function setOffline(root: HTMLElement, enabled: boolean): void {
  root.setAttribute("data-offline", enabled ? "true" : "false");
  // local-only; no external requests; no hiding content.
}

export function fallbackToStatic(_reason: string): void {
  // Static accessible alternative is rendered by caller; no silent error hiding;
  // no claim of AS3/legacy full compatibility; no trusted content; no external network.
}
