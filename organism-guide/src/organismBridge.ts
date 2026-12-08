/**
 * TypeScript bridge and diegetic stage controller for `organism-wasm`.
 *
 * Consumes `WasmOrganismBridge` + `WebAssembly.Memory` (10-slot `f64` telemetry),
 * recreates `Float64Array` views whenever `memory.buffer` grows, and updates
 * accessible DOM/SVG diegetic cues without `innerHTML` or non-null assertions.
 */

export type PhiLayoutState =
  | 'SpecimenStage'
  | 'DeepStudy'
  | 'KineticExplorer'
  | 'WayfinderRecovery';

export interface OrganismTelemetry {
  readonly focalX: number;
  readonly focalY: number;
  readonly primaryWidth: number;
  readonly secondaryWidth: number;
  readonly baseUnit: number;
  readonly phiStep1: number;
  readonly elasticity: number;
  readonly calmness: number;
  readonly teachingCue: number;
  readonly healCount: number;
  readonly lastHealCode: number;
  readonly springEnergy: number;
  readonly layoutState: PhiLayoutState;
}

export interface WasmBridgeLike {
  resize(width: number, height: number): void;
  on_pointer_move(x: number, y: number): void;
  on_scroll(deltaY: number): void;
  tick_ptr(dtSec: number, frameMs: number, pointerSpeedPxS: number): number;
  spring_energy(): number;
  last_heal_code(): number;
  layout_state_code(): number;
  reset(): void;
  set_reduced_motion(enabled: boolean): void;
  set_user_pause(paused: boolean): void;
  clear_profile(): void;
}

export interface WasmMemoryLike {
  readonly buffer: ArrayBufferLike;
}

export interface RufflePlayerLike {
  load(options: { url: string }): Promise<void>;
}

export interface OrganismStageElements {
  readonly root: HTMLElement;
  readonly primaryPane: HTMLElement;
  readonly secondaryPane: HTMLElement;
  readonly rashSvg?: SVGSVGElement | null;
  readonly ruffleContainer?: HTMLElement | null;
  readonly liveReadout?: HTMLElement | null;
}

export const TELEMETRY_SLOT_COUNT = 10;
export const TEACHING_CUE_THRESHOLD = 0.45;

export function classifyLayoutState(code: number): PhiLayoutState {
  switch (code) {
    case 0:
      return 'SpecimenStage';
    case 1:
      return 'DeepStudy';
    case 2:
      return 'KineticExplorer';
    case 3:
      return 'WayfinderRecovery';
    default:
      return 'SpecimenStage';
  }
}

export function readTelemetryView(
  memory: WasmMemoryLike,
  ptr: number,
  cachedBuffer: ArrayBufferLike | null,
  cachedView: Float64Array | null,
): { readonly buffer: ArrayBufferLike; readonly view: Float64Array } {
  const byteOffset = Number.isFinite(ptr) && ptr >= 0 ? ptr : 0;
  const needsNewView =
    cachedView === null ||
    cachedBuffer !== memory.buffer ||
    cachedView.byteOffset !== byteOffset;

  if (!needsNewView) {
    return { buffer: memory.buffer, view: cachedView };
  }

  const view = new Float64Array(memory.buffer, byteOffset, TELEMETRY_SLOT_COUNT);
  return { buffer: memory.buffer, view };
}

export class RashRuffleOrganismController {
  private readonly bridge: WasmBridgeLike;
  private readonly memory: WasmMemoryLike;
  private readonly elements: OrganismStageElements;

  private viewportWidth: number;
  private viewportHeight: number;
  private lastPointerX: number | null = null;
  private lastPointerY: number | null = null;
  private lastPointerTimeMs: number | null = null;
  private lastPointerSpeed = 0;
  private lastTickTimeMs: number | null = null;

  private cachedBuffer: ArrayBufferLike | null = null;
  private cachedView: Float64Array | null = null;
  private mounted = false;

  private readonly onPointerMoveBound: (ev: PointerEvent) => void;
  private readonly onWheelBound: (ev: WheelEvent) => void;
  private readonly onResizeBound: () => void;

  constructor(
    bridge: WasmBridgeLike,
    memory: WasmMemoryLike,
    elements: OrganismStageElements,
    viewportWidth: number,
    viewportHeight: number,
  ) {
    this.bridge = bridge;
    this.memory = memory;
    this.elements = elements;
    this.viewportWidth = Number.isFinite(viewportWidth) && viewportWidth > 0 ? viewportWidth : 1000;
    this.viewportHeight =
      Number.isFinite(viewportHeight) && viewportHeight > 0 ? viewportHeight : 800;

    this.onPointerMoveBound = (ev: PointerEvent) => {
      this.handlePointerMove(ev.clientX, ev.clientY, ev.timeStamp);
    };
    this.onWheelBound = (ev: WheelEvent) => {
      this.handleWheel(ev.deltaY);
    };
    this.onResizeBound = () => {
      if (typeof window !== 'undefined') {
        this.handleResize(window.innerWidth, window.innerHeight);
      }
    };
  }

  public mount(): void {
    if (this.mounted) {
      return;
    }
    this.mounted = true;
    this.elements.root.addEventListener('pointermove', this.onPointerMoveBound);
    this.elements.root.addEventListener('wheel', this.onWheelBound, { passive: true });
    if (typeof window !== 'undefined') {
      window.addEventListener('resize', this.onResizeBound);
    }
    if (this.elements.rashSvg) {
      this.elements.rashSvg.setAttribute('aria-hidden', 'true');
      this.elements.rashSvg.style.pointerEvents = 'none';
    }
  }

  public destroy(): void {
    if (!this.mounted) {
      return;
    }
    this.mounted = false;
    this.elements.root.removeEventListener('pointermove', this.onPointerMoveBound);
    this.elements.root.removeEventListener('wheel', this.onWheelBound);
    if (typeof window !== 'undefined') {
      window.removeEventListener('resize', this.onResizeBound);
    }
    this.cachedBuffer = null;
    this.cachedView = null;
  }

  public handlePointerMove(x: number, y: number, nowMs: number): void {
    if (!Number.isFinite(x) || !Number.isFinite(y)) {
      return;
    }
    if (
      this.lastPointerX !== null &&
      this.lastPointerY !== null &&
      this.lastPointerTimeMs !== null &&
      Number.isFinite(nowMs) &&
      nowMs > this.lastPointerTimeMs
    ) {
      const dx = x - this.lastPointerX;
      const dy = y - this.lastPointerY;
      const dtSec = Math.max(0.001, (nowMs - this.lastPointerTimeMs) / 1000);
      const speedPxS = Math.hypot(dx, dy) / dtSec;
      this.lastPointerSpeed = Number.isFinite(speedPxS) ? speedPxS : 0;
    }
    this.lastPointerX = x;
    this.lastPointerY = y;
    this.lastPointerTimeMs = Number.isFinite(nowMs) ? nowMs : this.lastPointerTimeMs;
    this.bridge.on_pointer_move(x, y);
  }

  public handleWheel(deltaY: number): void {
    if (!Number.isFinite(deltaY)) {
      return;
    }
    this.bridge.on_scroll(deltaY);
  }

  public handleResize(width: number, height: number): void {
    if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) {
      return;
    }
    this.viewportWidth = width;
    this.viewportHeight = height;
    this.bridge.resize(width, height);
  }

  public tick(nowMs: number, frameMs?: number): OrganismTelemetry {
    const rawDt =
      this.lastTickTimeMs !== null && Number.isFinite(nowMs) && nowMs > this.lastTickTimeMs
        ? (nowMs - this.lastTickTimeMs) / 1000
        : 0.016;
    const dtSec = Math.min(0.05, Math.max(0, Number.isFinite(rawDt) ? rawDt : 0.016));
    const measuredFrameMs =
      frameMs !== undefined && Number.isFinite(frameMs) ? Math.max(0, frameMs) : dtSec * 1000;
    this.lastTickTimeMs = Number.isFinite(nowMs) ? nowMs : this.lastTickTimeMs;

    const ptr = this.bridge.tick_ptr(dtSec, measuredFrameMs, this.lastPointerSpeed);
    this.lastPointerSpeed = 0;

    const updated = readTelemetryView(this.memory, ptr, this.cachedBuffer, this.cachedView);
    this.cachedBuffer = updated.buffer;
    this.cachedView = updated.view;

    const v = updated.view;
    const primaryWidth = v[2] ?? this.viewportWidth * 0.618;
    const secondaryWidth = Math.max(0, this.viewportWidth - primaryWidth);
    const layoutState = classifyLayoutState(this.bridge.layout_state_code());

    const telemetry: OrganismTelemetry = {
      focalX: v[0] ?? 0,
      focalY: v[1] ?? 0,
      primaryWidth,
      secondaryWidth,
      baseUnit: v[3] ?? 12,
      phiStep1: v[4] ?? 19.4,
      elasticity: v[5] ?? 0.5,
      calmness: v[6] ?? 0.5,
      teachingCue: v[7] ?? 0,
      healCount: v[8] ?? 0,
      lastHealCode: v[9] ?? this.bridge.last_heal_code(),
      springEnergy: this.bridge.spring_energy(),
      layoutState,
    };

    this.applyStageAndCues(telemetry);
    return telemetry;
  }

  public applyStageAndCues(t: OrganismTelemetry): void {
    const rootStyle = this.elements.root.style;
    rootStyle.setProperty('--phi-base-unit', `${t.baseUnit.toFixed(2)}px`);
    rootStyle.setProperty('--phi-step-1', `${t.phiStep1.toFixed(2)}px`);
    rootStyle.setProperty('--organism-calmness', t.calmness.toFixed(3));
    rootStyle.setProperty('--organism-elasticity', t.elasticity.toFixed(3));
    rootStyle.setProperty('--organism-primary-width', `${t.primaryWidth.toFixed(1)}px`);
    rootStyle.setProperty('--organism-secondary-width', `${t.secondaryWidth.toFixed(1)}px`);

    this.elements.root.dataset['phiState'] = t.layoutState;
    this.elements.primaryPane.style.flexBasis = `${t.primaryWidth.toFixed(1)}px`;
    this.elements.secondaryPane.style.flexBasis = `${t.secondaryWidth.toFixed(1)}px`;

    if (this.elements.rashSvg) {
      const showSpiral = t.teachingCue >= TEACHING_CUE_THRESHOLD;
      const showHealPulse = t.lastHealCode === 3 || t.lastHealCode === 4;
      this.elements.rashSvg.dataset['spiralActive'] = showSpiral ? 'true' : 'false';
      this.elements.rashSvg.dataset['healPulse'] = showHealPulse ? 'true' : 'false';
      this.elements.rashSvg.dataset['focalX'] = t.focalX.toFixed(1);
      this.elements.rashSvg.dataset['focalY'] = t.focalY.toFixed(1);
      this.elements.rashSvg.dataset['springEnergy'] = t.springEnergy.toFixed(2);
    }

    if (this.elements.liveReadout) {
      this.elements.liveReadout.textContent =
        `State: ${t.layoutState} | Primary: ${Math.round(t.primaryWidth)}px | ` +
        `Calmness: ${t.calmness.toFixed(2)} | Elasticity: ${t.elasticity.toFixed(2)} | ` +
        `Heals: ${Math.round(t.healCount)}`;
    }
  }

  public async loadOptionalRuffle(swfUrl: string): Promise<boolean> {
    if (!this.elements.ruffleContainer || typeof window === 'undefined') {
      return false;
    }
    const win = window as unknown as {
      RufflePlayer?: { newest?: () => { createPlayer?: () => RufflePlayerLike } };
    };
    const factory = win.RufflePlayer?.newest?.();
    const player = factory?.createPlayer?.();
    if (!player) {
      return false;
    }
    try {
      await player.load({ url: swfUrl });
      return true;
    } catch {
      return false;
    }
  }

  public getLastPointerSpeed(): number {
    return this.lastPointerSpeed;
  }

  public getViewport(): { readonly width: number; readonly height: number } {
    return { width: this.viewportWidth, height: this.viewportHeight };
  }
}
