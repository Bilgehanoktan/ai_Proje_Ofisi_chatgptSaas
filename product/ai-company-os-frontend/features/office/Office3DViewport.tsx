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
} from './office3dEngine';

const DEFAULT_CAMERA: Camera3D = {
  yaw: 0.74,
  pitch: 0.62,
  zoom: 1.04,
  panX: 0,
  panY: -18,
};

const TOWER_CAMERA: Camera3D = {
  yaw: 0.68,
  pitch: 0.28,
  zoom: 0.56,
  panX: 52,
  panY: -4,
};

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
  const hitsRef = useRef<{agentHits: AgentHitBox[]; floorLabels: FloorHitLabel[]}>({
    agentHits: [],
    floorLabels: [],
  });
  const dragRef = useRef<{active: boolean; pan: boolean; moved: boolean; startX: number; startY: number; startCam: Camera3D}>({
    active: false,
    pan: false,
    moved: false,
    startX: 0,
    startY: 0,
    startCam: DEFAULT_CAMERA,
  });

  const [towerMode, setTowerMode] = useState(false);
  const [theme, setTheme] = useState<Office3DTheme>('atelier');
  const [layoutScale, setLayoutScale] = useState<AtelierLayoutScale>('auto');
  const [labelMode, setLabelMode] = useState<AtelierLabelMode>('smart');
  const [autoOrbit, setAutoOrbit] = useState(false);
  const [camera, setCamera] = useState<Camera3D>(DEFAULT_CAMERA);
  const [hoveredAgentId, setHoveredAgentId] = useState<string | null>(null);
  const cameraRef = useRef(camera);
  cameraRef.current = camera;

  useEffect(() => {
    let rafId = 0;
    const startMs = performance.now();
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

      ctx.save();
      ctx.scale(dpr, dpr);
      const timeSec = (nowMs - startMs) * 0.001;
      const activeCam =
        autoOrbit && !reducedMotion && !dragRef.current.active
          ? {...cameraRef.current, yaw: cameraRef.current.yaw + timeSec * 0.2}
          : cameraRef.current;

      hitsRef.current = renderOffice3DFrame({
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
      ctx.restore();

      if (!reducedMotion) {
        rafId = window.requestAnimationFrame(drawFrame);
      }
    }

    rafId = window.requestAnimationFrame(drawFrame);
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, [layers, towerMode, theme, layoutScale, labelMode, autoOrbit, selectedFloorId, selectedAgentId, hoveredAgentId, running, routeSteps, camera]);

  function switchTower(enable: boolean) {
    setTowerMode(enable);
    setCamera(enable ? TOWER_CAMERA : DEFAULT_CAMERA);
  }

  function handlePointerDown(e: React.PointerEvent<HTMLCanvasElement>) {
    e.currentTarget.setPointerCapture(e.pointerId);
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
    }
  }

  function handleWheel(e: React.WheelEvent<HTMLCanvasElement>) {
    e.preventDefault();
    const delta = e.deltaY > 0 ? -0.1 : 0.1;
    setCamera(prev => ({
      ...prev,
      zoom: Math.max(0.45, Math.min(2.8, prev.zoom + delta)),
    }));
  }

  return (
    <div className="office-3d-shell" data-testid="office-3d-viewport">
      <div className="office-3d-toolbar">
        <div className="chips" style={{gap: '0.35rem'}}>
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
            onClick={() => setTheme('atelier')}
            title="Atelier Mimari (sıcak meşe, taş zemin, kurumsal insan karakterler)"
          >
            Atelier Mimari
          </button>
          <button
            type="button"
            aria-pressed={theme === 'cyber'}
            data-testid="office-3d-theme-cyber-btn"
            onClick={() => setTheme('cyber')}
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
            aria-pressed={autoOrbit}
            data-testid="office-3d-orbit-btn"
            onClick={() => setAutoOrbit(v => !v)}
          >
            {autoOrbit ? 'Dönüşü Durdur' : '360° Döndür'}
          </button>
        </div>

        <div className="chips" style={{gap: '0.3rem'}}>
          <button
            type="button"
            onClick={() => setCamera(towerMode ? TOWER_CAMERA : DEFAULT_CAMERA)}
            title="İzometrik 3D açı"
          >
            İzometrik
          </button>
          <button
            type="button"
            onClick={() => setCamera(prev => ({...prev, pitch: 1.32, yaw: 0.0, panX: 0, panY: 0}))}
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
            {theme === 'atelier' ? 'Genişletilmiş Atelier Mimari 3D' : 'Gece Siber 3D'} ·{' '}
            {towerMode ? `Çok Katlı Kule (${layers.length} kat)` : 'Aktif Kat Kesiti'}
          </span>
          <span>Sürükle: 360° döndür · Shift+Sürükle: kaydır · Tekerlek: yakınlaştır · Karaktere tıkla: detay</span>
        </div>
      </div>
    </div>
  );
}
