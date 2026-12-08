/* Tag reading. Three paths, in order of preference:
 *   1. Web NFC (NDEFReader) - Android Chrome/Edge only. Tap the sticker.
 *   2. BarcodeDetector      - Android Chrome; decodes the printed QR fallback.
 *   3. Manual entry          - works on every phone, including iOS.
 *
 * iOS Safari implements neither Web NFC nor BarcodeDetector. An iPhone courier
 * can tap an NFC tag, but iOS opens the URL itself rather than handing it to
 * the page, so the app falls back to QR/photo or manual entry. Full iOS NFC
 * reading needs a native app; this PWA does not pretend otherwise.
 */

const TOKEN_RE = /^[a-z2-7]{32}$/;
const LABEL_RE = /^MD-[A-Z0-9]{6}$/;

export function nfcSupported() {
  return typeof window !== "undefined" && "NDEFReader" in window;
}

export function barcodeSupported() {
  return typeof window !== "undefined" && "BarcodeDetector" in window;
}

/** Pull the tracking token out of whatever the reader handed us. */
export function tokenFrom(raw) {
  if (!raw) return null;
  const s = String(raw).trim();

  const url = s.match(/\/t\/([a-z2-7]{32})/i);
  if (url) return url[1].toLowerCase();

  if (TOKEN_RE.test(s)) return s.toLowerCase();

  // Human-readable label printed under the tag (MD-VE54GI). Resolves server-side.
  if (LABEL_RE.test(s)) return s.toUpperCase();

  return null;
}

/** Start a Web NFC session. `onToken` fires once per tag; call stop() after. */
export function startNfc(onToken, onError) {
  if (!nfcSupported()) {
    const err = new Error("Web NFC unavailable in this browser");
    err.code = "NO_NFC";
    throw err;
  }
  const reader = new NDEFReader();
  let stopped = false;

  reader.addEventListener("reading", (event) => {
    if (stopped) return;
    let text = null;
    for (const rec of event.message.records) {
      if (rec.recordType === "text") {
        const enc = rec.encoding || "utf-8";
        text = new TextDecoder(enc).decode(rec.data);
      } else if (rec.recordType === "uri") {
        const raw = new TextDecoder("utf-8").decode(rec.data);
        text = raw.startsWith("http") ? raw : "https://" + raw;
      }
      const tok = tokenFrom(text);
      if (tok) return onToken(tok);
    }
    // No parseable record: surface the raw payload so the operator can type it.
    if (onError) {
      const err = new Error("Tag read but no tracking URL found");
      err.code = "NO_TOKEN";
      err.raw = text;
      onError(err);
    }
  });

  reader.addEventListener("readingerror", () => {
    if (onError) onError(new Error("Tag read failed - keep the phone still"));
  });

  reader.scan({ once: false }).catch((e) => {
    if (onError) onError(e);
  });

  return { stop() { stopped = true; } };
}

/** Decode a QR from an image file (iOS / camera-less fallback). */
export async function tokenFromImageFile(file) {
  if (!barcodeSupported()) {
    const err = new Error("No QR decoder in this browser");
    err.code = "NO_DECODER";
    throw err;
  }
  const bmp = await createImageBitmap(file);
  const det = new BarcodeDetector({ formats: ["qr_code"] });
  const codes = await det.detect(bmp);
  if (!codes.length) {
    const err = new Error("No QR code found in that photo");
    err.code = "NO_QR";
    throw err;
  }
  return tokenFrom(codes[0].rawValue);
}
