export type AtriumPerfSample = {
  fps: number;
  drawCalls: number;
  geometries: number;
  textures: number;
  agentCount: number;
  timestampMs: number;
};

export type AtriumPerfThresholds = {
  minFps: number;
  maxGeometryDrift: number;
  maxTextureDrift: number;
};

export type AtriumPerfReport = {
  currentFps: number;
  avgFps: number;
  minFps: number;
  meetsFpsTarget: boolean;
  geometryLeakDetected: boolean;
  textureLeakDetected: boolean;
  viewSwitchCount: number;
  samplesCount: number;
};

export const DEFAULT_PERF_THRESHOLDS: AtriumPerfThresholds = {
  minFps: 50,
  maxGeometryDrift: 0,
  maxTextureDrift: 0,
};

/**
 * Faz 6 — Rolling FPS and GPU resource-drift monitor for Atrium 3D acceptance criteria:
 * - Tracks 50+ FPS target on reference hardware
 * - Detects sustained GPU geometry/texture growth across repeated view/floor switches
 */
export class AtriumPerformanceMonitor {
  private readonly maxSamples: number;
  private readonly thresholds: AtriumPerfThresholds;
  private readonly samples: AtriumPerfSample[] = [];
  private readonly switchSnapshots: Array<{geometries: number; textures: number}> = [];

  constructor(maxSamples = 60, thresholds: AtriumPerfThresholds = DEFAULT_PERF_THRESHOLDS) {
    this.maxSamples = Math.max(5, maxSamples);
    this.thresholds = thresholds;
  }

  recordSample(sample: AtriumPerfSample): void {
    this.samples.push(sample);
    if (this.samples.length > this.maxSamples) {
      this.samples.shift();
    }
  }

  markViewSwitch(geometries: number, textures: number): void {
    this.switchSnapshots.push({geometries, textures});
  }

  private hasMonotonicLeak(values: number[], allowedDrift: number): boolean {
    if (values.length < 3) return false;
    const baseline = values[0];
    const latest = values[values.length - 1];
    if (latest - baseline <= allowedDrift) return false;
    let strictlyGrowingSteps = 0;
    for (let i = 1; i < values.length; i += 1) {
      if (values[i] > values[i - 1]) strictlyGrowingSteps += 1;
    }
    return strictlyGrowingSteps >= values.length - 1;
  }

  getReport(): AtriumPerfReport {
    if (this.samples.length === 0) {
      return {
        currentFps: 0,
        avgFps: 0,
        minFps: 0,
        meetsFpsTarget: false,
        geometryLeakDetected: false,
        textureLeakDetected: false,
        viewSwitchCount: this.switchSnapshots.length,
        samplesCount: 0,
      };
    }

    let sum = 0;
    let minFps = Number.POSITIVE_INFINITY;
    for (const s of this.samples) {
      sum += s.fps;
      if (s.fps < minFps) minFps = s.fps;
    }
    const currentFps = this.samples[this.samples.length - 1].fps;
    const avgFps = Math.round(sum / this.samples.length);

    const geoSeries = this.switchSnapshots.map(s => s.geometries);
    const texSeries = this.switchSnapshots.map(s => s.textures);

    return {
      currentFps,
      avgFps,
      minFps,
      meetsFpsTarget: avgFps >= this.thresholds.minFps,
      geometryLeakDetected: this.hasMonotonicLeak(geoSeries, this.thresholds.maxGeometryDrift),
      textureLeakDetected: this.hasMonotonicLeak(texSeries, this.thresholds.maxTextureDrift),
      viewSwitchCount: this.switchSnapshots.length,
      samplesCount: this.samples.length,
    };
  }

  reset(): void {
    this.samples.length = 0;
    this.switchSnapshots.length = 0;
  }
}
