"use client";
import {useEffect, useRef, useState} from 'react';
import {
  renderOffice3DFrame,
  type AgentHitBox,
  type AtelierLabelMode,
  type AtelierLayoutScale,
  type Camera3D,
  type FloorHitLabel,
  type Office3DFloorLayer,
  type Office3DRouteStep,
  type Office3DTheme,
  type Office3DViewStyle,
} from './office3dEngine';
import {
  renderEcoRotundaFrame,
  type PodHitPolygon,
} from './office3dRotunda';

const DEFAULT_CAMERA: Camera3D = {
  yaw: 0.74,
  pitch: 0.62,
  zoom: 1.04,
  panX: 0,
  panY: -18,
};

const ROTUNDA_CAMERA: Camera3D = {
  yaw: 0.42,
  pitch: 0.60,
  zoom: 1.02,
  panX: 0,
  panY: -8,
};

const TOWER_CAMERA: Camera3D = {
  yaw: 0.68,
  pitch: 0.28,
  zoom: 0.56,
  panX: 52,
  panY: -4,
};

const ROTUNDA_TOWER_CAMERA: Camera3D = {
  yaw: 0.54,
  pitch: 0.34,
  zoom: 0.96,
  panX: -12,
  panY: 16,
};

const DRONE_TOUR_STOPS: Array<Camera3D> = [
  {yaw: 0.42, pitch: 0.60, zoom: 1.02, panX: 0, panY: -8},
  {yaw: 1.48, pitch: 0.50, zoom: 1.38, panX: -24, panY: -12},
  {yaw: 2.75, pitch: 0.54, zoom: 1.32, panX: 28, panY: -6},
  {yaw: 4.15, pitch: 0.78, zoom: 1.18, panX: 0, panY: 8},
  {yaw: 5.55, pitch: 0.46, zoom: 1.44, panX: 12, panY: -18},
];

function pointInPolygon(px: number, py: number, pts: Array<{x: number; y: number}>): boolean {
  let inside = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i, i += 1) {
    const xi = pts[i].x;
    const yi = pts[i].y;
    const xj = pts[j].x;
    const yj = pts[j].y;
    const intersect = yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / ((yj - yi) || 1e-6) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function formatHourLabel(hour: number): string {
  const h = Math.floor(hour) % 24;
  const m = Math.round((hour - Math.floor(hour)) * 60) % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

export default function Office3DViewport({
  layers,
  selectedFloorId,
  selectedAgentId,
  running,
  routeSteps,
  onSelectAgent,
  onSelectFloor,
}: {
  layers: Office3DFloorLayer[];
  selectedFloorId: string;
  selectedAgentId: string | null;
  running: boolean;
  routeSteps: Office3DRouteStep[];
  onSelectAgent: (agentId: string, floorId: string) => void;
  onSelectFloor: (floorId: string) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const hitsRef = useRef<{agentHits: AgentHitBox[]; floorLabels: FloorHitLabel[]; podHits: PodHitPolygon[]}>({
    agentHits: [],
    floorLabels: [],
    podHits: [],
  });
  const dragRef = useRef<{active: boolean; pan: boolean; moved: boolean; startX: number; startY: number; startCam: Camera3D}>({
    active: false,
    pan: false,
    moved: false,
    startX: 0,
    startY: 0,
    startCam: ROTUNDA_CAMERA,
  });

  const [viewStyle, setViewStyle] = useState<Office3DViewStyle>('rotunda');
  const [towerMode, setTowerMode] = useState(false);
  const [theme, setTheme] = useState<Office3DTheme>('atelier');
  const [layoutScale, setLayoutScale] = useState<AtelierLayoutScale>('auto');
  const [labelMode, setLabelMode] = useState<AtelierLabelMode>('smart');
  const [autoOrbit, setAutoOrbit] = useState(false);
  const [showDome, setShowDome] = useState(true);
  const [huddleMode, setHuddleMode] = useState(false);
  const [tourActive, setTourActive] = useState(false);
  const [densityFocus, setDensityFocus] = useState(false);
  const [showHandoffs, setShowHandoffs] = useState(true);
  const [dayHour, setDayHour] = useState(22.0);
  const [focusedPodId, setFocusedPodId] = useState<string | null>(null);
  const [camera, setCamera] = useState<Camera3D>(ROTUNDA_CAMERA);
  const [hoveredAgentId, setHoveredAgentId] = useState<string | null>(null);

  const cameraRef = useRef(camera);
  cameraRef.current = camera;
  const domeAnimRef = useRef(1);
  const huddleAnimRef = useRef(0);
  const tourTimeRef = useRef(0);
  const targetCamRef = useRef<Camera3D | null>(null);

  function defaultCamFor(style: Office3DViewStyle, tower: boolean): Camera3D {
    if (style === 'rotunda') {
      return tower ? ROTUNDA_TOWER_CAMERA : ROTUNDA_CAMERA;
    }
    return tower ? TOWER_CAMERA : DEFAULT_CAMERA;
  }

  useEffect(() => {
    let rafId = 0;
    const startMs = performance.now();
    let prevMs = startMs;
    const reducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true;

    function drawFrame(nowMs: number) {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      const cssW = Math.max(320, Math.floor(rect.width));
      const cssH = Math.max(360, Math.floor(rect.height));
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      if (canvas.width !== Math.floor(cssW * dpr) || canvas.height !== Math.floor(cssH * dpr)) {
        canvas.width = Math.floor(cssW * dpr);
        canvas.height = Math.floor(cssH * dpr);
      }
      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      const dt = Math.min(0.08, Math.max(0.001, (nowMs - prevMs) * 0.001));
      prevMs = nowMs;
      const timeSec = (nowMs - startMs) * 0.001;

      const domeTarget = showDome ? 1 : 0;
      const huddleTarget = huddleMode ? 1 : 0;
      if (reducedMotion) {
        domeAnimRef.current = domeTarget;
        huddleAnimRef.current = huddleTarget;
      } else {
        domeAnimRef.current += (domeTarget - domeAnimRef.current) * Math.min(1, dt * 5.2);
        huddleAnimRef.current += (huddleTarget - huddleAnimRef.current) * Math.min(1, dt * 4.5);
      }

      if (tourActive && viewStyle === 'rotunda' && !towerMode && !dragRef.current.active && !reducedMotion) {
        tourTimeRef.current += dt * 0.24;
        const stopIdx = Math.floor(tourTimeRef.current) % DRONE_TOUR_STOPS.length;
        const nextIdx = (stopIdx + 1) % DRONE_TOUR_STOPS.length;
        const frac = tourTimeRef.current - Math.floor(tourTimeRef.current);
        const smooth = frac * frac * (3 - 2 * frac);
        const a = DRONE_TOUR_STOPS[stopIdx];
        const b = DRONE_TOUR_STOPS[nextIdx];
        cameraRef.current = {
          yaw: a.yaw + (b.yaw - a.yaw) * smooth,
          pitch: a.pitch + (b.pitch - a.pitch) * smooth,
          zoom: a.zoom + (b.zoom - a.zoom) * smooth,
          panX: a.panX + (b.panX - a.panX) * smooth,
          panY: a.panY + (b.panY - a.panY) * smooth,
        };
      } else if (targetCamRef.current && !dragRef.current.active) {
        const tgt = targetCamRef.current;
        const cur = cameraRef.current;
        const k = reducedMotion ? 1 : Math.min(1, dt * 6.5);
        const nextCam: Camera3D = {
          yaw: cur.yaw + (tgt.yaw - cur.yaw) * k,
          pitch: cur.pitch + (tgt.pitch - cur.pitch) * k,
          zoom: cur.zoom + (tgt.zoom - cur.zoom) * k,
          panX: cur.panX + (tgt.panX - cur.panX) * k,
          panY: cur.panY + (tgt.panY - cur.panY) * k,
        };
        cameraRef.current = nextCam;
        if (
          Math.abs(nextCam.yaw - tgt.yaw) < 0.004 &&
          Math.abs(nextCam.pitch - tgt.pitch) < 0.004 &&
          Math.abs(nextCam.zoom - tgt.zoom) < 0.004 &&
          Math.abs(nextCam.panX - tgt.panX) < 0.6 &&
          Math.abs(nextCam.panY - tgt.panY) < 0.6
        ) {
          cameraRef.current = tgt;
          targetCamRef.current = null;
        }
      }

      ctx.save();
      ctx.scale(dpr, dpr);
      const activeCam =
        autoOrbit && !tourActive && !reducedMotion && !dragRef.current.active
          ? {...cameraRef.current, yaw: cameraRef.current.yaw + timeSec * 0.2}
          : cameraRef.current;

      if (viewStyle === 'rotunda') {
        hitsRef.current = renderEcoRotundaFrame({
          ctx,
          width: cssW,
          height: cssH,
          camera: activeCam,
          layers,
          towerMode,
          showDome,
          domeAnim: domeAnimRef.current,
          dayHour,
          huddleAnim: huddleAnimRef.current,
          densityFocus,
          showHandoffs,
          labelMode,
          selectedFloorId,
          focusedPodId,
          selectedAgentId,
          hoveredAgentId,
          running,
          routeSteps,
          timeSec,
          reducedMotion,
        });
      } else {
        const res = renderOffice3DFrame({
          ctx,
          width: cssW,
          height: cssH,
          camera: activeCam,
          layers,
          towerMode,
          theme,
          labelMode,
          layoutScale,
          selectedFloorId,
          selectedAgentId,
          hoveredAgentId,
          running,
          routeSteps,
          timeSec,
          reducedMotion,
        });
        hitsRef.current = {agentHits: res.agentHits, floorLabels: res.floorLabels, podHits: []};
      }
      ctx.restore();

      if (!reducedMotion) {
        rafId = window.requestAnimationFrame(drawFrame);
      }
    }

    rafId = window.requestAnimationFrame(drawFrame);
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, [
    layers,
    viewStyle,
    towerMode,
    theme,
    layoutScale,
    labelMode,
    autoOrbit,
    showDome,
    huddleMode,
    tourActive,
    densityFocus,
    showHandoffs,
    dayHour,
    focusedPodId,
    selectedFloorId,
    selectedAgentId,
    hoveredAgentId,
    running,
    routeSteps,
    camera,
  ]);

  function switchTower(enable: boolean) {
    setTowerMode(enable);
    setTourActive(false);
    setFocusedPodId(null);
    targetCamRef.current = null;
    setCamera(defaultCamFor(viewStyle, enable));
  }

  function switchViewStyle(nextStyle: Office3DViewStyle) {
    setViewStyle(nextStyle);
    setTourActive(false);
    setFocusedPodId(null);
    targetCamRef.current = null;
    setCamera(defaultCamFor(nextStyle, towerMode));
  }

  function handlePointerDown(e: React.PointerEvent<HTMLCanvasElement>) {
    e.currentTarget.setPointerCapture(e.pointerId);
    setTourActive(false);
    targetCamRef.current = null;
    dragRef.current = {
      active: true,
      pan: e.shiftKey || e.button === 2,
      moved: false,
      startX: e.clientX,
      startY: e.clientY,
      startCam: cameraRef.current,
    };
  }

  function handlePointerMove(e: React.PointerEvent<HTMLCanvasElement>) {
    const canvas = canvasRef.current;
    if (!canvas) return;
    if (dragRef.current.active) {
      const dx = e.clientX - dragRef.current.startX;
      const dy = e.clientY - dragRef.current.startY;
      if (Math.hypot(dx, dy) > 4) dragRef.current.moved = true;
      if (dragRef.current.pan) {
        setCamera({
          ...dragRef.current.startCam,
          panX: dragRef.current.startCam.panX + dx,
          panY: dragRef.current.startCam.panY + dy,
        });
      } else {
        setCamera({
          ...dragRef.current.startCam,
          yaw: dragRef.current.startCam.yaw + dx * 0.0085,
          pitch: Math.max(0.28, Math.min(1.38, dragRef.current.startCam.pitch + dy * 0.0065)),
        });
      }
      return;
    }

    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const hit = hitsRef.current.agentHits.find(h => Math.hypot(mx - h.sx, my - h.sy) <= h.radius);
    setHoveredAgentId(hit ? hit.agent_instance_id : null);
  }

  function handlePointerUp(e: React.PointerEvent<HTMLCanvasElement>) {
    const wasMoved = dragRef.current.moved;
    dragRef.current.active = false;
    if (wasMoved) return;

    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    const hitAgent = hitsRef.current.agentHits.find(h => Math.hypot(mx - h.sx, my - h.sy) <= h.radius);
    if (hitAgent) {
      onSelectAgent(hitAgent.agent_instance_id, hitAgent.floor_id);
      return;
    }

    const hitFloor = hitsRef.current.floorLabels.find(
      f => mx >= f.sx && mx <= f.sx + f.w && my >= f.sy && my <= f.sy + f.h
    );
    if (hitFloor) {
      onSelectFloor(hitFloor.floor_id);
      return;
    }

    if (viewStyle === 'rotunda') {
      const hitPod = [...hitsRef.current.podHits].reverse().find(pod => pointInPolygon(mx, my, pod.pts));
      if (hitPod) {
        if (focusedPodId === hitPod.podId) {
          setFocusedPodId(null);
          targetCamRef.current = defaultCamFor('rotunda', towerMode);
        } else {
          setFocusedPodId(hitPod.podId);
          setTourActive(false);
          if (hitPod.floorId !== selectedFloorId) {
            onSelectFloor(hitPod.floorId);
          }
          if (!towerMode) {
            const cur = cameraRef.current;
            const cosY = Math.cos(cur.yaw);
            const sinY = Math.sin(cur.yaw);
            const sinP = Math.sin(cur.pitch);
            const rx = hitPod.cx * cosY - hitPod.cy * sinY;
            const ry = hitPod.cx * sinY + hitPod.cy * cosY;
            const baseScale = Math.min(rect.width * 0.95, rect.height * 1.18) / 60;
            const nextZoom = 1.85;
            targetCamRef.current = {
              yaw: cur.yaw,
              pitch: Math.max(0.52, Math.min(0.88, cur.pitch)),
              zoom: nextZoom,
              panX: -rx * baseScale * nextZoom,
              panY: -ry * sinP * baseScale * nextZoom,
            };
          }
        }
      } else if (focusedPodId) {
        setFocusedPodId(null);
        targetCamRef.current = defaultCamFor('rotunda', towerMode);
      }
    }
  }

  function handleWheel(e: React.WheelEvent<HTMLCanvasElement>) {
    e.preventDefault();
    setTourActive(false);
    targetCamRef.current = null;
    const delta = e.deltaY > 0 ? -0.1 : 0.1;
    setCamera(prev => ({
      ...prev,
      zoom: Math.max(0.45, Math.min(2.8, prev.zoom + delta)),
    }));
  }

  return (
    <div className="office-3d-shell" data-testid="office-3d-viewport">
      <div className="office-3d-toolbar">
        <div className="chips" style={{gap: '0.35rem', flexWrap: 'wrap'}}>
          <button
            type="button"
            aria-pressed={viewStyle === 'rotunda'}
            data-testid="office-3d-view-style-btn"
            onClick={() => switchViewStyle(viewStyle === 'rotunda' ? 'architectural' : 'rotunda')}
            title="Eco-Rotunda 3D Dijital İkiz ile klasik Atelier Mimari görünüm arasında geçiş yapar"
          >
            {viewStyle === 'rotunda' ? 'Eco-Rotunda 3D' : 'Atelier Mimari 3D'}
          </button>
          <button
            type="button"
            aria-pressed={!towerMode}
            data-testid="office-3d-single-floor-btn"
            onClick={() => switchTower(false)}
          >
            Aktif Kat 3D
          </button>
          <button
            type="button"
            aria-pressed={towerMode}
            data-testid="office-3d-tower-btn"
            onClick={() => switchTower(true)}
          >
            Çok Katlı 3D Kule ({layers.length} Kat)
          </button>
          <button
            type="button"
            aria-pressed={theme === 'atelier'}
            data-testid="office-3d-theme-atelier-btn"
            onClick={() => {
              setTheme('atelier');
              setDayHour(11.5);
            }}
            title="Atelier Mimari (sıcak meşe, taş zemin, kurumsal insan karakterler)"
          >
            Atelier Mimari
          </button>
          <button
            type="button"
            aria-pressed={theme === 'cyber'}
            data-testid="office-3d-theme-cyber-btn"
            onClick={() => {
              setTheme('cyber');
              setDayHour(22.0);
            }}
            title="Gece Siber 3D görünüm alternatifi"
          >
            Gece Siber
          </button>
          <button
            type="button"
            aria-pressed={layoutScale !== 'compact'}
            data-testid="office-3d-layout-scale-btn"
            onClick={() => setLayoutScale(v => (v === 'auto' ? 'expanded' : v === 'expanded' ? 'compact' : 'auto'))}
            title="Kat yoğunluğuna göre Atelier kat planını 20x14 / 26x18 genişletir"
          >
            Plan: {layoutScale === 'auto' ? 'Akıllı Geniş' : layoutScale === 'expanded' ? 'Geniş (26×18)' : 'Kompakt (12×8)'}
          </button>
          <button
            type="button"
            aria-pressed={labelMode !== 'off'}
            data-testid="office-3d-label-mode-btn"
            onClick={() => setLabelMode(v => (v === 'smart' ? 'all' : v === 'all' ? 'off' : 'smart'))}
            title="Ajan isim etiketlerini akıllı, tümü veya kapalı modda gösterir"
          >
            Etiketler: {labelMode === 'smart' ? 'Akıllı' : labelMode === 'all' ? 'Tümü' : 'Kapalı'}
          </button>
          <button
            type="button"
            aria-pressed={showDome}
            data-testid="office-3d-dome-btn"
            onClick={() => setShowDome(v => !v)}
            title="Jeodezik şeffaf cam kubbeyi açıp kapatır"
          >
            {showDome ? 'Cam Kubbe: Açık' : 'Cam Kubbe: Kapalı'}
          </button>
          <button
            type="button"
            aria-pressed={huddleMode}
            data-testid="office-3d-huddle-btn"
            onClick={() => setHuddleMode(v => !v)}
            title="Lider ajanları merkez Rotunda karar halkasında toplar"
          >
            {huddleMode ? 'Rotunda Huddle: Aktif' : 'Rotunda Huddle'}
          </button>
          <button
            type="button"
            aria-pressed={tourActive}
            data-testid="office-3d-tour-btn"
            onClick={() => {
              if (!tourActive) {
                setViewStyle('rotunda');
                setTowerMode(false);
                setFocusedPodId(null);
              }
              setTourActive(v => !v);
            }}
            title="Kampüs çevresinde 5 duraklı otomatik drone turu"
          >
            {tourActive ? 'Tur Durdur' : 'Drone Turu'}
          </button>
          <button
            type="button"
            aria-pressed={densityFocus}
            data-testid="office-3d-density-btn"
            onClick={() => setDensityFocus(v => !v)}
            title="Yalnızca aktif, bekleyen, engelli veya lider ajanları vurgular"
          >
            {densityFocus ? 'Yoğunluk: Aktif Odak' : 'Yoğunluk: Tümü'}
          </button>
          <button
            type="button"
            aria-pressed={showHandoffs}
            data-testid="office-3d-handoffs-btn"
            onClick={() => setShowHandoffs(v => !v)}
            title="Departmanlar arası Neural Flow görev devir yaylarını açıp kapatır"
          >
            {showHandoffs ? 'Neural Flow: Açık' : 'Neural Flow: Kapalı'}
          </button>
          <button
            type="button"
            aria-pressed={autoOrbit}
            data-testid="office-3d-orbit-btn"
            onClick={() => setAutoOrbit(v => !v)}
          >
            {autoOrbit ? 'Dönüşü Durdur' : '360° Döndür'}
          </button>
        </div>

        <div className="chips" style={{gap: '0.3rem', alignItems: 'center'}}>
          <label
            style={{display: 'inline-flex', alignItems: 'center', gap: '0.3rem', fontSize: '0.78rem', opacity: 0.9}}
            title="Kampüs gün ışığı ve gece atmosferi (08:00 - 23:00)"
          >
            <span>{formatHourLabel(dayHour)}</span>
            <input
              type="range"
              min={8}
              max={23}
              step={0.25}
              value={dayHour}
              data-testid="office-3d-time-slider"
              aria-label="Kampüs saat ışıklandırması"
              onChange={e => setDayHour(Number(e.target.value))}
              style={{width: '76px'}}
            />
          </label>
          <button
            type="button"
            onClick={() => {
              setTourActive(false);
              setFocusedPodId(null);
              targetCamRef.current = null;
              setCamera(defaultCamFor(viewStyle, towerMode));
            }}
            title="İzometrik 3D açı"
          >
            İzometrik
          </button>
          <button
            type="button"
            onClick={() => {
              setTourActive(false);
              targetCamRef.current = null;
              setCamera(prev => ({...prev, pitch: 1.32, yaw: 0.0, panX: 0, panY: 0}));
            }}
            title="Kuşbakışı 3D açı"
          >
            Kuşbakışı
          </button>
          <button
            type="button"
            onClick={() => setCamera(prev => ({...prev, yaw: prev.yaw + 0.45}))}
            aria-label="Kamerayı döndür"
          >
            ↻
          </button>
          <button
            type="button"
            onClick={() => setCamera(prev => ({...prev, zoom: Math.min(2.8, prev.zoom + 0.2)}))}
            aria-label="Yakınlaştır"
          >
            +
          </button>
          <button
            type="button"
            onClick={() => setCamera(prev => ({...prev, zoom: Math.max(0.45, prev.zoom - 0.2)}))}
            aria-label="Uzaklaştır"
          >
            −
          </button>
        </div>
      </div>

      <div className="office-3d-canvas-wrap" style={{height: 'clamp(580px, 74vh, 860px)'}}>
        <canvas
          ref={canvasRef}
          data-testid="office-3d-canvas"
          aria-label="3D Çok Katlı Atelier Sanal Ofis Sahnesi"
          className="office-3d-canvas"
          style={{cursor: hoveredAgentId ? 'pointer' : 'grab', width: '100%', height: '100%', display: 'block'}}
          onContextMenu={e => e.preventDefault()}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={() => {
            dragRef.current.active = false;
          }}
          onWheel={handleWheel}
        />
        <div className="office-3d-hud">
          <span>
            {viewStyle === 'rotunda'
              ? `Eco-Rotunda Dijital İkiz · ${formatHourLabel(dayHour)}`
              : theme === 'atelier'
                ? 'Genişletilmiş Atelier Mimari 3D'
                : 'Gece Siber 3D'}{' '}
            · {towerMode ? `Çok Katlı Kule (${layers.length} kat)` : 'Aktif Kat Kesiti'}
          </span>
          <span>Sürükle: 360° döndür · Shift+Sürükle: kaydır · Tekerlek: yakınlaştır · Pod/Karaktere tıkla: odak & detay</span>
        </div>
      </div>
    </div>
  );
}
