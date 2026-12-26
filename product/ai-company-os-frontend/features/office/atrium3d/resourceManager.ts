export type WebGLCapabilityReport = {
  supported: boolean;
  contextType: 'webgl2' | 'webgl' | null;
  renderer: string | null;
  reason?: string;
};

export function detectWebGLSupport(): WebGLCapabilityReport {
  if (typeof document === 'undefined') {
    return {supported: false, contextType: null, renderer: null, reason: 'SSR_NO_DOCUMENT'};
  }
  try {
    const probeCanvas = document.createElement('canvas');
    const gl2 = probeCanvas.getContext('webgl2', {failIfMajorPerformanceCaveat: false});
    const gl = gl2 ?? probeCanvas.getContext('webgl', {failIfMajorPerformanceCaveat: false});
    if (!gl) {
      return {supported: false, contextType: null, renderer: null, reason: 'WEBGL_CONTEXT_UNAVAILABLE'};
    }
    let renderer: string | null = null;
    try {
      const dbg = gl.getExtension('WEBGL_debug_renderer_info');
      renderer = dbg ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL)) : String(gl.getParameter(gl.RENDERER));
    } catch {
      renderer = null;
    }
    try {
      const loseExt = gl.getExtension('WEBGL_lose_context');
      loseExt?.loseContext();
    } catch {
      // ignore cleanup hint failure
    }
    return {
      supported: true,
      contextType: gl2 ? 'webgl2' : 'webgl',
      renderer,
    };
  } catch {
    return {supported: false, contextType: null, renderer: null, reason: 'WEBGL_PROBE_EXCEPTION'};
  }
}

export type ResourceManagerStats = {
  activeFrames: number;
  activeListeners: number;
  activeObservers: number;
  activeDisposables: number;
  disposed: boolean;
};

export class AtriumResourceManager {
  private readonly frames = new Set<number>();
  private readonly disposables = new Set<() => void>();
  private readonly observers = new Set<ResizeObserver>();
  private readonly listeners: Array<() => void> = [];
  private disposed = false;

  requestFrame(callback: FrameRequestCallback): number {
    if (this.disposed || typeof window === 'undefined') return 0;
    const id = window.requestAnimationFrame(ts => {
      this.frames.delete(id);
      if (!this.disposed) callback(ts);
    });
    this.frames.add(id);
    return id;
  }

  cancelFrame(id: number): void {
    if (!id) return;
    if (typeof window !== 'undefined') {
      window.cancelAnimationFrame(id);
    }
    this.frames.delete(id);
  }

  addListener<K extends keyof WindowEventMap>(
    target: Window,
    type: K,
    handler: (ev: WindowEventMap[K]) => void,
    options?: boolean | AddEventListenerOptions
  ): void;
  addListener(
    target: EventTarget,
    type: string,
    handler: EventListenerOrEventListenerObject,
    options?: boolean | AddEventListenerOptions
  ): void;
  addListener(
    target: EventTarget,
    type: string,
    handler: EventListenerOrEventListenerObject,
    options?: boolean | AddEventListenerOptions
  ): void {
    if (this.disposed) return;
    target.addEventListener(type, handler, options);
    this.listeners.push(() => {
      target.removeEventListener(type, handler, options);
    });
  }

  observeResize(element: Element, callback: ResizeObserverCallback): ResizeObserver | null {
    if (this.disposed || typeof ResizeObserver === 'undefined') return null;
    const observer = new ResizeObserver(callback);
    observer.observe(element);
    this.observers.add(observer);
    return observer;
  }

  registerDisposable(fn: () => void): void {
    if (this.disposed) {
      try {
        fn();
      } catch {
        // already disposed
      }
      return;
    }
    this.disposables.add(fn);
  }

  getStats(): ResourceManagerStats {
    return {
      activeFrames: this.frames.size,
      activeListeners: this.listeners.length,
      activeObservers: this.observers.size,
      activeDisposables: this.disposables.size,
      disposed: this.disposed,
    };
  }

  disposeAll(): void {
    if (this.disposed) return;
    this.disposed = true;
    for (const id of this.frames) {
      if (typeof window !== 'undefined') {
        window.cancelAnimationFrame(id);
      }
    }
    this.frames.clear();

    for (const obs of this.observers) {
      try {
        obs.disconnect();
      } catch {
        // ignore observer cleanup failure
      }
    }
    this.observers.clear();

    while (this.listeners.length > 0) {
      const detach = this.listeners.pop();
      try {
        detach?.();
      } catch {
        // ignore listener cleanup failure
      }
    }

    for (const fn of this.disposables) {
      try {
        fn();
      } catch {
        // ignore disposable cleanup failure
      }
    }
    this.disposables.clear();
  }
}
