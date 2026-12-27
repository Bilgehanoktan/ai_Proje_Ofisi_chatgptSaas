import * as THREE from 'three';
import {createPlan, heatColor as getHeatColorHex, matchesWing, normalize, standingSpots, buildCorridorPath} from './plan.mjs';

// Adapted from the supplied HQ plan. All controls belong to this document only.
export function mountOffice(window, company) {
  const {document} = window;
  const el = id => document.getElementById(id);
  const {WORLD_W, WORLD_D, ZONES, APPROVALS, HANDOFF_PAIRS} = createPlan();
  let reading = company ? 'Şirket · Veri bekleniyor' : 'Örnek · Yerel simülasyon';
  let occupants = [];
  if (company) {
    APPROVALS.length = 0;
    HANDOFF_PAIRS.length = 0;
    for (const z of ZONES) z.runs = z.backlog = z.slo = z.pending = null;
  }

  const container = el('canvas-container');
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xeef2f6);
  scene.fog = new THREE.FogExp2(0xeef2f6, 0.0020);

  const camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 1, 1400);
  const canvas = document.createElement('canvas');
  container.appendChild(canvas);
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({canvas, antialias: true, powerPreference: 'high-performance'});
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.6));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  } catch { /* The same plan and controls remain available on the 2D canvas. */}
  const fallback = document.createElement('canvas');
  fallback.style.pointerEvents = 'none';
  fallback.style.position = 'absolute';
  fallback.style.inset = '0';
  container.appendChild(fallback);
  let flat = !renderer;
  fallback.hidden = !flat;
  fallback.style.display = flat ? 'block' : 'none';
  canvas.addEventListener('webglcontextlost', e => {
    e.preventDefault();
    enableFlatPlan();
  });
  const hemiLight = new THREE.HemisphereLight(0xffffff, 0xcbd5e1, 0.88);
  hemiLight.position.set(0, 80, 0);
  scene.add(hemiLight);

  const sunLight = new THREE.DirectionalLight(0xfff7ed, 0.92);
  sunLight.position.set(45, 95, 55);
  sunLight.castShadow = true;
  sunLight.shadow.mapSize.width = 2048;
  sunLight.shadow.mapSize.height = 2048;
  sunLight.shadow.camera.near = 10;
  sunLight.shadow.camera.far = 260;
  sunLight.shadow.camera.left = -95;
  sunLight.shadow.camera.right = 95;
  sunLight.shadow.camera.top = 80;
  sunLight.shadow.camera.bottom = -80;
  sunLight.shadow.bias = -0.0005;
  scene.add(sunLight);

  const atriumGlow = new THREE.PointLight(0x75d9d0, 0.72, 68);
  atriumGlow.position.set(0, 14, 0);
  scene.add(atriumGlow);

  // =========================================================================
  // 3. ARCHITECTURAL FLOOR, ATRIUM WATER RING, SKYLIGHT & BOTANICAL TREES
  // =========================================================================
  const baseSlab = new THREE.Mesh(
    new THREE.BoxGeometry(WORLD_W + 6, 1.4, WORLD_D + 6),
    new THREE.MeshStandardMaterial({color: 0xe2e8f0, roughness: 0.85, metalness: 0.05})
  );
  baseSlab.position.set(0, -0.75, 0);
  baseSlab.receiveShadow = true;
  scene.add(baseSlab);

  const ringFloor = new THREE.Mesh(
    new THREE.BoxGeometry(96, 0.14, 56),
    new THREE.MeshStandardMaterial({color: 0xf8fafc, roughness: 0.75})
  );
  ringFloor.position.set(0, 0.02, 0);
  ringFloor.receiveShadow = true;
  scene.add(ringFloor);

  const atriumCourt = new THREE.Mesh(
    new THREE.BoxGeometry(46, 0.22, 34),
    new THREE.MeshStandardMaterial({color: 0xa7f3d0, roughness: 0.88})
  );
  atriumCourt.position.set(0, 0.08, 0);
  atriumCourt.receiveShadow = true;
  scene.add(atriumCourt);

  const waterMat = new THREE.MeshStandardMaterial({
    color: 0x38bdf8,
    emissive: 0x0284c7,
    emissiveIntensity: 0.16,
    roughness: 0.12,
    metalness: 0.35,
    transparent: true,
    opacity: 0.62
  });
  const waterBasin = new THREE.Mesh(new THREE.BoxGeometry(27.5, 0.26, 23.5), waterMat);
  waterBasin.position.set(0, 0.14, 0);
  scene.add(waterBasin);

  const bridgeMat = new THREE.MeshStandardMaterial({color: 0xe2e8f0, roughness: 0.45, metalness: 0.2});
  const railMat = new THREE.MeshStandardMaterial({color: 0x75d9d0, transparent: true, opacity: 0.45, roughness: 0.15});
  [
    {x: 0, z: -13.5, w: 5, d: 9, horiz: false},
    {x: 0, z: 13.5, w: 5, d: 9, horiz: false},
    {x: -17.5, z: 0, w: 13, d: 5, horiz: true},
    {x: 17.5, z: 0, w: 13, d: 5, horiz: true}
  ].forEach(b => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(b.w, 0.38, b.d), bridgeMat);
    m.position.set(b.x, 0.34, b.z);
    m.receiveShadow = true;
    scene.add(m);
    if (b.horiz) {
      [-b.d / 2 + 0.1, b.d / 2 - 0.1].forEach(rz => {
        const r = new THREE.Mesh(new THREE.BoxGeometry(b.w, 0.85, 0.08), railMat);
        r.position.set(b.x, 0.95, b.z + rz);
        scene.add(r);
      });
    } else {
      [-b.w / 2 + 0.1, b.w / 2 - 0.1].forEach(rx => {
        const r = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.85, b.d), railMat);
        r.position.set(b.x + rx, 0.95, b.z);
        scene.add(r);
      });
    }
  });

  const skylightGroup = new THREE.Group();
  const ribMat = new THREE.MeshStandardMaterial({color: 0x94a3b8, metalness: 0.65, roughness: 0.28, transparent: true, opacity: 0.44});
  for (let x = -22; x <= 22; x += 11) {
    const curve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(x, 0.2, -18),
      new THREE.Vector3(x, 15.0, -13),
      new THREE.Vector3(x, 19.2, 0),
      new THREE.Vector3(x, 15.0, 13),
      new THREE.Vector3(x, 0.2, 18)
    ]);
    skylightGroup.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 24, 0.26, 8, false), ribMat));
  }
  const ridge = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.24, 46, 10), ribMat);
  ridge.rotation.z = Math.PI / 2;
  ridge.position.set(0, 19.2, 0);
  skylightGroup.add(ridge);
  scene.add(skylightGroup);
  const atriumFoliageGroup = new THREE.Group();
  scene.add(atriumFoliageGroup);

  const planterMat = new THREE.MeshStandardMaterial({color: 0xf1f5f9, roughness: 0.7});
  const soilMat = new THREE.MeshStandardMaterial({color: 0x57534e, roughness: 1.0});
  const trunkMat = new THREE.MeshStandardMaterial({color: 0x78350f, roughness: 0.9});
  const benchWoodMat = new THREE.MeshStandardMaterial({color: 0xd97706, roughness: 0.75});
  const leafMats = [
    new THREE.MeshStandardMaterial({color: 0x16a34a, roughness: 0.78}),
    new THREE.MeshStandardMaterial({color: 0x15803d, roughness: 0.80}),
    new THREE.MeshStandardMaterial({color: 0x22c55e, roughness: 0.74})
  ];

  function addBotanicalTree(x, z, scale) {
    const g = new THREE.Group();
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.18 * scale, 0.28 * scale, 2.8 * scale, 7), trunkMat);
    trunk.position.y = 1.4 * scale;
    trunk.castShadow = true;
    g.add(trunk);
    [[0, 3.1, 0, 1.5], [-0.7, 2.6, 0.5, 1.05], [0.75, 2.7, -0.4, 1.1], [0.2, 3.8, 0.2, 0.95]].forEach((p, idx) => {
      const crown = new THREE.Mesh(new THREE.DodecahedronGeometry(p[3] * scale, 1), leafMats[idx % leafMats.length]);
      crown.position.set(p[0] * scale, p[1] * scale, p[2] * scale);
      crown.castShadow = true;
      g.add(crown);
    });
    g.position.set(x, 0.65, z);
    atriumFoliageGroup.add(g);
  }

  [[-15.5, -12], [15.5, -12], [-15.5, 12], [15.5, 12], [-21, -5.5], [21, -5.5], [-21, 5.5], [21, 5.5]].forEach(([px, pz], i) => {
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(2.4, 2.1, 0.7, 14), planterMat);
    pot.position.set(px, 0.45, pz);
    pot.castShadow = true;
    pot.receiveShadow = true;
    atriumFoliageGroup.add(pot);
    const soil = new THREE.Mesh(new THREE.CylinderGeometry(2.05, 2.05, 0.12, 12), soilMat);
    soil.position.set(px, 0.78, pz);
    atriumFoliageGroup.add(soil);
    addBotanicalTree(px, pz, i < 4 ? 1.18 : 0.82);
  });

  [[-8, -15], [8, -15], [-8, 15], [8, 15]].forEach(([bx, bz]) => {
    const bench = new THREE.Mesh(new THREE.BoxGeometry(3.8, 0.42, 1.0), benchWoodMat);
    bench.position.set(bx, 0.42, bz);
    bench.castShadow = true;
    atriumFoliageGroup.add(bench);
  });

  // =========================================================================
  // 4. REAL-TIME WALL KPI SCREENS
  // =========================================================================
  const kpiScreens = [];

  function createKpiScreenTexture(zone) {
    const c = document.createElement('canvas');
    c.width = 256;
    c.height = 128;
    const ctx = c.getContext('2d');
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.minFilter = THREE.LinearFilter;
    const history = Array.from({length: 16}, () => 0.45 + Math.random() * 0.45);
    const entry = {zone, canvas: c, ctx, tex, history};
    drawKpiScreen(entry);
    kpiScreens.push(entry);
    return tex;
  }

  function drawKpiScreen(entry) {
    const {ctx, zone, history, tex} = entry;
    ctx.fillStyle = '#0b1120';
    ctx.fillRect(0, 0, 256, 128);
    ctx.fillStyle = zone.color;
    ctx.fillRect(0, 0, 256, 8);
    ctx.fillStyle = '#f8fafc';
    ctx.font = 'bold 16px Inter, sans-serif';
    ctx.fillText(zone.short.toUpperCase(), 12, 30);

    const activeRuns = zone.runs ?? '—';
    ctx.fillStyle = '#94a3b8';
    ctx.font = '12px Inter, sans-serif';
    ctx.fillText('RUN: ' + activeRuns + '   SLO: ' + (zone.slo ?? '—'), 12, 50);

    if (zone.pending > 0) {
      ctx.fillStyle = '#f59e0b';
      ctx.fillRect(172, 16, 74, 22);
      ctx.fillStyle = '#0f172a';
      ctx.font = 'bold 11px Inter, sans-serif';
      ctx.fillText('ONAY: ' + zone.pending, 184, 31);
    } else if (zone.pending === 0) {
      ctx.fillStyle = '#10b981';
      ctx.beginPath();
      ctx.arc(238, 25, 5, 0, Math.PI * 2);
      ctx.fill();
    }

    if (company) {
      ctx.fillText('Bekleyen iş: ' + (zone.backlog ?? '—'), 12, 82);
      ctx.fillText(reading, 12, 108);
      tex.needsUpdate = true;
      return;
    }
    history.shift();
    history.push(Math.max(0.15, Math.min(0.95, history[history.length - 1] + (Math.random() - 0.5) * 0.25)));

    ctx.strokeStyle = 'rgba(148, 163, 184, 0.22)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(12, 112);
    ctx.lineTo(244, 112);
    ctx.stroke();

    ctx.strokeStyle = zone.color;
    ctx.lineWidth = 3;
    ctx.beginPath();
    history.forEach((v, i) => {
      const px = 12 + (i / (history.length - 1)) * 232;
      const py = 112 - v * 46;
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.stroke();
    tex.needsUpdate = true;
  }

  // =========================================================================
  // 5. BUILD 18 GLASS DEPARTMENTS, MANAGER OFFICES & MEETING SEATS
  // =========================================================================
  const clickableMeshes = [];
  const zoneGroups = {};
  const deskAnchors = [];
  const meetingSeats = [];
  const floorMaterials = [];
  const glassWallObjects = [];
  const kpiScreenObjects = [];
  const heatmapOverlays = [];

  const frameMat = new THREE.MeshStandardMaterial({color: 0x334155, metalness: 0.55, roughness: 0.35});
  const deskWoodMat = new THREE.MeshStandardMaterial({color: 0xf1f5f9, roughness: 0.6});
  const darkDeskMat = new THREE.MeshStandardMaterial({color: 0x1e293b, roughness: 0.5});
  const chairMat = new THREE.MeshStandardMaterial({color: 0x475569, roughness: 0.7});
  const screenGlowMat = new THREE.MeshStandardMaterial({color: 0x38bdf8, emissive: 0x0284c7, emissiveIntensity: 0.45});

  function addGlassWall(group, x, y, z, w, h, d, glassMat) {
    const pane = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), glassMat);
    pane.position.set(x, y + h / 2, z);
    group.add(pane);
    const topBar = new THREE.Mesh(new THREE.BoxGeometry(w + 0.08, 0.14, d + 0.08), frameMat);
    topBar.position.set(x, y + h, z);
    group.add(topBar);
    glassWallObjects.push(pane, topBar);
  }

  function addDeskUnit(group, dx, dz, rotY, accentColor, isManager, zone) {
    const dg = new THREE.Group();
    const mat = isManager ? darkDeskMat : deskWoodMat;
    const topW = isManager ? 3.4 : 2.5;
    const topD = isManager ? 1.7 : 1.25;

    const top = new THREE.Mesh(new THREE.BoxGeometry(topW, 0.16, topD), mat);
    top.position.y = 1.05;
    top.castShadow = true;
    top.receiveShadow = true;
    dg.add(top);

    [[-topW / 2 + 0.2, -topD / 2 + 0.2], [topW / 2 - 0.2, -topD / 2 + 0.2], [-topW / 2 + 0.2, topD / 2 - 0.2], [topW / 2 - 0.2, topD / 2 - 0.2]].forEach(([lx, lz]) => {
      const leg = new THREE.Mesh(new THREE.BoxGeometry(0.12, 1.0, 0.12), frameMat);
      leg.position.set(lx, 0.5, lz);
      dg.add(leg);
    });

    const monCount = isManager ? 1 : 2;
    for (let m = 0; m < monCount; m++) {
      const mx = monCount === 1 ? 0 : (m === 0 ? -0.58 : 0.58);
      const mon = new THREE.Mesh(new THREE.BoxGeometry(isManager ? 1.5 : 0.95, 0.62, 0.08), darkDeskMat);
      mon.position.set(mx, 1.52, -0.25);
      dg.add(mon);
      const scr = new THREE.Mesh(new THREE.PlaneGeometry(isManager ? 1.38 : 0.84, 0.5), screenGlowMat);
      scr.position.set(mx, 1.52, -0.205);
      dg.add(scr);
    }

    const seat = new THREE.Mesh(new THREE.BoxGeometry(0.85, 0.14, 0.85), chairMat);
    seat.position.set(0, 0.65, 0.85);
    dg.add(seat);
    const back = new THREE.Mesh(new THREE.BoxGeometry(0.85, 0.85, 0.12), chairMat);
    back.position.set(0, 1.1, 1.24);
    dg.add(back);

    const puck = new THREE.Mesh(
      new THREE.CylinderGeometry(0.16, 0.16, 0.08, 10),
      new THREE.MeshStandardMaterial({color: accentColor, emissive: accentColor, emissiveIntensity: 0.45})
    );
    puck.position.set(topW / 2 - 0.35, 1.16, -0.35);
    dg.add(puck);

    dg.position.set(dx, 0.15, dz);
    dg.rotation.y = rotY;
    group.add(dg);

    const sinR = Math.sin(rotY);
    const cosR = Math.cos(rotY);
    const seatWorldX = zone.x + dx + sinR * 0.85;
    const seatWorldZ = zone.z + dz + cosR * 0.85;

    deskAnchors.push({
      x: seatWorldX,
      z: seatWorldZ,
      rotY: rotY + Math.PI,
      zoneId: zone.id,
      color: accentColor,
      isManager,
      label: isManager ? zone.manager : zone.short + ' Uzman'
    });
  }

  ZONES.forEach(zone => {
    const g = new THREE.Group();
    g.position.set(zone.x, 0, zone.z);
    zoneGroups[zone.id] = g;

    const colorObj = new THREE.Color(zone.color);
    const tintedFloor = colorObj.clone().lerp(new THREE.Color(0xf8fafc), zone.type === 'core' ? 0.68 : 0.84);
    const floorH = zone.type === 'core' ? 0.72 : 0.2;
    const floorMat = new THREE.MeshStandardMaterial({color: tintedFloor, roughness: 0.72, metalness: 0.05});
    floorMaterials.push({mat: floorMat, baseColor: tintedFloor.clone(), accentColor: colorObj.clone()});

    const floor = new THREE.Mesh(new THREE.BoxGeometry(zone.w, floorH, zone.d), floorMat);
    floor.position.y = floorH / 2;
    floor.receiveShadow = true;
    floor.userData = {zoneId: zone.id};
    g.add(floor);
    clickableMeshes.push(floor);

    const stripMat = new THREE.MeshStandardMaterial({color: zone.color, emissive: zone.color, emissiveIntensity: 0.38});
    const stripFront = new THREE.Mesh(new THREE.BoxGeometry(zone.w, 0.16, 0.32), stripMat);
    stripFront.position.set(0, floorH + 0.06, zone.z < 0 ? zone.d / 2 - 0.16 : -zone.d / 2 + 0.16);
    g.add(stripFront);

    const wallH = zone.type === 'core' ? 4.6 : 3.6;
    const glassMat = new THREE.MeshStandardMaterial({
      color: colorObj.clone().lerp(new THREE.Color(0xe0f2fe), 0.72),
      transparent: true,
      opacity: zone.type === 'core' ? 0.28 : 0.24,
      roughness: 0.12,
      metalness: 0.15
    });

    const hw = zone.w / 2;
    const hd = zone.d / 2;
    const t = 0.16;

    if (zone.type === 'core') {
      addGlassWall(g, -hw / 2 - 1.5, floorH, -hd, hw - 3, wallH, t, glassMat);
      addGlassWall(g, hw / 2 + 1.5, floorH, -hd, hw - 3, wallH, t, glassMat);
      addGlassWall(g, -hw / 2 - 1.5, floorH, hd, hw - 3, wallH, t, glassMat);
      addGlassWall(g, hw / 2 + 1.5, floorH, hd, hw - 3, wallH, t, glassMat);
      addGlassWall(g, -hw, floorH, -hd / 2 - 1.2, t, wallH, hd - 2.4, glassMat);
      addGlassWall(g, -hw, floorH, hd / 2 + 1.2, t, wallH, hd - 2.4, glassMat);
      addGlassWall(g, hw, floorH, -hd / 2 - 1.2, t, wallH, hd - 2.4, glassMat);
      addGlassWall(g, hw, floorH, hd / 2 + 1.2, t, wallH, hd - 2.4, glassMat);

      const halo = new THREE.Mesh(
        new THREE.TorusGeometry(6.8, 0.22, 10, 42),
        new THREE.MeshStandardMaterial({color: 0x75d9d0, emissive: 0x14b8a6, emissiveIntensity: 0.65})
      );
      halo.rotation.x = Math.PI / 2;
      halo.position.y = wallH + 1.1;
      g.add(halo);

      const cmdDesk = new THREE.Mesh(new THREE.TorusGeometry(4.2, 0.72, 10, 28, Math.PI * 1.45), darkDeskMat);
      cmdDesk.rotation.x = Math.PI / 2;
      cmdDesk.position.y = floorH + 1.0;
      cmdDesk.castShadow = true;
      g.add(cmdDesk);

      const holo = new THREE.Mesh(
        new THREE.OctahedronGeometry(1.2, 1),
        new THREE.MeshStandardMaterial({color: 0x75d9d0, emissive: 0x06b6d4, emissiveIntensity: 0.8, wireframe: true})
      );
      holo.position.y = floorH + 2.5;
      holo.userData.spin = true;
      g.add(holo);
    } else {
      // Leave a real opening towards the corridor. The meeting suites face outward.
      const entrance = zone.type === 'meeting' ? Math.sign(zone.z) :
        zone.wing === 'north' ? 1 : zone.wing === 'south' ? -1 : 0;
      for (const side of [-1, 1]) {
        if (side === entrance) {
          for (const half of [-1, 1]) addGlassWall(g, half * (hw + 1.5) / 2, floorH, side * hd, hw - 1.5, wallH, t, glassMat);
        } else addGlassWall(g, 0, floorH, side * hd, zone.w, wallH, t, glassMat);
        if (!entrance && side === -Math.sign(zone.x)) {
          for (const half of [-1, 1]) addGlassWall(g, side * hw, floorH, half * (hd + 1.5) / 2, t, wallH, hd - 1.5, glassMat);
        } else addGlassWall(g, side * hw, floorH, 0, t, wallH, zone.d, glassMat);
      }
    }

    // Real-time Wall Performance KPI Screen
    const kpiTex = createKpiScreenTexture(zone);
    const kpiMat = new THREE.MeshBasicMaterial({map: kpiTex});
    const screenW = zone.type === 'meeting' ? 5.0 : 6.4;
    const screenH = zone.type === 'meeting' ? 2.5 : 3.1;
    const screenFrame = new THREE.Mesh(new THREE.BoxGeometry(screenW + 0.3, screenH + 0.3, 0.22), darkDeskMat);
    const screenFaceFront = new THREE.Mesh(new THREE.PlaneGeometry(screenW, screenH), kpiMat);
    screenFaceFront.position.z = 0.13;
    screenFrame.add(screenFaceFront);
    const screenFaceBack = new THREE.Mesh(new THREE.PlaneGeometry(screenW, screenH), kpiMat);
    screenFaceBack.position.z = -0.13;
    screenFaceBack.rotation.y = Math.PI;
    screenFrame.add(screenFaceBack);

    if (zone.wing === 'north') screenFrame.position.set(-4.9, floorH + 2.45, hd - 0.25);
    else if (zone.wing === 'south') {screenFrame.position.set(-4.9, floorH + 2.45, -hd + 0.25); screenFrame.rotation.y = Math.PI;}
    else if (zone.wing === 'west') {screenFrame.position.set(hw - 0.25, floorH + 2.45, -4.8); screenFrame.rotation.y = Math.PI / 2;}
    else if (zone.wing === 'east') {screenFrame.position.set(-hw + 0.25, floorH + 2.45, -4.8); screenFrame.rotation.y = -Math.PI / 2;}
    else if (zone.type === 'core') screenFrame.position.set(-6.7, floorH + 3.25, -hd + 0.35);
    else {
      screenFrame.position.set(0, floorH + 2.2, zone.z < 0 ? hd - 0.22 : -hd + 0.22);
      if (zone.z > 0) screenFrame.rotation.y = Math.PI;
    }
    g.add(screenFrame);
    kpiScreenObjects.push(screenFrame);

    // Volumetric heatmap intensity overlay (hidden until heatmap mode is enabled)
    const heatH = Math.max(0.45, Math.min(3.0, zone.backlog * 0.2));
    const heatCol = new THREE.Color(getHeatColorHex(zone.backlog));
    const heatMat = new THREE.MeshStandardMaterial({
      color: heatCol,
      emissive: heatCol,
      emissiveIntensity: 0.42,
      transparent: true,
      opacity: 0.34,
      depthWrite: false
    });
    const heatBox = new THREE.Mesh(new THREE.BoxGeometry(zone.w - 0.5, heatH, zone.d - 0.5), heatMat);
    heatBox.position.y = floorH + heatH / 2 + 0.04;
    heatBox.visible = false;
    g.add(heatBox);
    heatmapOverlays.push({zone, mesh: heatBox, mat: heatMat, floorMat, baseFloorColor: tintedFloor.clone(), accentColor: colorObj.clone(), floorH});

    if (zone.type === 'dept') {
      const mgrW = 6.2;
      const mgrD = 5.6;
      const mgrX = zone.wing === 'west' ? -hw + mgrW / 2 + 0.2 : hw - mgrW / 2 - 0.2;
      const mgrZ = zone.wing === 'north' ? -hd + mgrD / 2 + 0.2 : (zone.wing === 'south' ? hd - mgrD / 2 - 0.2 : -hd + mgrD / 2 + 0.2);

      const mgrFloor = new THREE.Mesh(
        new THREE.BoxGeometry(mgrW, 0.08, mgrD),
        new THREE.MeshStandardMaterial({color: colorObj.clone().lerp(new THREE.Color(0x0f172a), 0.55), roughness: 0.85, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1})
      );
      mgrFloor.position.set(mgrX, floorH + 0.05, mgrZ);
      g.add(mgrFloor);

      addGlassWall(g, mgrX + Math.sign(mgrX) * 1.1, floorH, mgrZ + (mgrZ < 0 ? mgrD / 2 : -mgrD / 2), mgrW - 2.2, wallH * 0.92, 0.12, glassMat);
      addGlassWall(g, mgrX + (mgrX < 0 ? mgrW / 2 : -mgrW / 2), floorH, mgrZ, 0.12, wallH * 0.92, mgrD, glassMat);
      addDeskUnit(g, mgrX, mgrZ, mgrZ < 0 ? 0 : Math.PI, zone.color, true, zone);

      const openX = mgrX > 0 ? -3.2 : 3.2;
      const openZ = mgrZ < 0 ? 2.8 : -2.8;

      // Department-specific details on the empty wall opposite the manager.
      const side = Math.sign(openX);
      const edge = side * (hw - .48);
      function fixture(x, y, z, w, h, d, material) {
        const item = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material);
        item.position.set(x, floorH + y, z);
        g.add(item);
        return item;
      }
      const accent = new THREE.MeshStandardMaterial({color: zone.color});
      if (['kanban', 'studio'].includes(zone.furnitureType)) {
        fixture(edge, 2, 0, .18, 2.5, 6, frameMat);
        for (let col = 0; col < 4; col++) {
          for (let row = 0; row < 1 + (col % 3); row++)
            fixture(edge - side * .11, 2.82 - row * .72, (col - 1.5) * 1.38, .08, .48, 1.16, row ? deskWoodMat : accent);
        }
      } else if (zone.id === 'finance' || zone.id === 'academic') {
        fixture(edge, 1.32, -3, .85, 2.64, 4, darkDeskMat);
        for (let i = 0; i < 4; i++) fixture(edge - side * .48, .37 + i * .62, -3, .12, .48, 3.7, deskWoodMat);
      } else if (zone.id === 'security') {
        for (let i = -2; i <= 2; i++) {
          const panel = fixture(edge + i * i * .22, 2.12, i * 1.5, .12, 1.8, 1.42, accent);
          panel.rotation.y = i * .24;
        }
      } else if (zone.id === 'support') {
        for (let i = -1; i <= 1; i++) fixture(openX + i * 1.9, 1.7, openZ - .8, 1.75, 1.1, .15, accent);
      } else if (zone.id === 'spatial' || zone.id === 'testing' || zone.id === 'healthcare') {
        for (const sign of [-1, 1]) {
          fixture(openX + sign * 2.36, 1.75, openZ - 1.2, .2, 1.16, .2, frameMat);
          fixture(openX + sign * 2.36, 2.4, openZ - 1.2, .46, .24, .42, accent);
        }
      } else if (zone.id === 'gamedev' || zone.id === 'marketing') {
        fixture(edge, 2, 0, .25, 2.65, 5, darkDeskMat);
        fixture(edge - side * .14, 2, 0, .08, 2.35, 4.7, accent);
      }

      if (zone.furnitureType === 'maptable' || zone.furnitureType === 'lab') {
        const table = new THREE.Mesh(new THREE.BoxGeometry(5.6, 0.2, 3.4), darkDeskMat);
        table.position.set(openX, floorH + 1.05, openZ);
        table.castShadow = true;
        g.add(table);
        const mapGlow = new THREE.Mesh(
          new THREE.PlaneGeometry(5.0, 2.8),
          new THREE.MeshStandardMaterial({color: zone.color, emissive: zone.color, emissiveIntensity: 0.36})
        );
        mapGlow.rotation.x = -Math.PI / 2;
        mapGlow.position.set(openX, floorH + 1.17, openZ);
        g.add(mapGlow);
        addDeskUnit(g, openX, -openZ * 0.9, 0, zone.color, false, zone);
      } else if (zone.furnitureType === 'engineering') {
        const rack = new THREE.Mesh(new THREE.BoxGeometry(1.4, 2.8, 1.4), darkDeskMat);
        rack.position.set(side * (hw - 1.2), floorH + 1.4, -hd + 1.2);
        rack.castShadow = true;
        g.add(rack);
        const led = new THREE.Mesh(new THREE.BoxGeometry(1.0, 2.2, 0.08), new THREE.MeshBasicMaterial({color: zone.color}));
        led.position.set(side * (hw - 1.2), floorH + 1.4, -hd + 1.92);
        g.add(led);
        addDeskUnit(g, openX - 1.85, openZ, 0, zone.color, false, zone);
        addDeskUnit(g, openX + 1.85, openZ, 0, zone.color, false, zone);
        addDeskUnit(g, openX, -openZ * 0.95, Math.PI, zone.color, false, zone);
      } else if (zone.furnitureType === 'design') {
        [0xf472b6, 0x38bdf8, 0xfbbf24, 0x34d399].forEach((sc, idx) => {
          const tile = new THREE.Mesh(new THREE.BoxGeometry(0.95, 1.2, 0.1), new THREE.MeshStandardMaterial({color: sc, roughness: 0.4}));
          tile.position.set(-hw + 1.5 + idx * 1.15, floorH + 2.1, -hd + 0.25);
          g.add(tile);
        });
        addDeskUnit(g, openX - 1.85, openZ, 0, zone.color, false, zone);
        addDeskUnit(g, openX + 1.85, openZ, 0, zone.color, false, zone);
        addDeskUnit(g, openX, -openZ * 0.95, Math.PI, zone.color, false, zone);
      } else if (zone.furnitureType === 'soc') {
        addDeskUnit(g, openX - 1.6, openZ, 0.25, zone.color, false, zone);
        addDeskUnit(g, openX + 1.8, openZ, -0.25, zone.color, false, zone);
        addDeskUnit(g, openX, -openZ * 0.75, Math.PI, zone.color, false, zone);
      } else if (zone.furnitureType === 'library') {
        const shelf = new THREE.Mesh(new THREE.BoxGeometry(0.9, 2.9, 6.2), new THREE.MeshStandardMaterial({color: 0x92400e, roughness: 0.85}));
        shelf.position.set(zone.wing === 'west' ? -hw + 0.8 : hw - 0.8, floorH + 1.45, 3.0);
        shelf.castShadow = true;
        g.add(shelf);
        addDeskUnit(g, openX, openZ, 0, zone.color, false, zone);
        addDeskUnit(g, openX, -openZ * 0.8, Math.PI, zone.color, false, zone);
      } else if (zone.furnitureType === 'callpods') {
        for (let b = 0; b < 2; b++) {
          const booth = new THREE.Mesh(new THREE.BoxGeometry(2.1, 2.6, 2.1), glassMat);
          booth.position.set(-hw + 1.8 + b * 2.5, floorH + 1.3, hd - 2.0);
          g.add(booth);
        }
        addDeskUnit(g, openX, openZ - 1.5, 0, zone.color, false, zone);
        addDeskUnit(g, openX, openZ + 2.2, Math.PI, zone.color, false, zone);
      } else {
        addDeskUnit(g, openX - 1.9, openZ, 0, zone.color, false, zone);
        addDeskUnit(g, openX + 1.9, openZ, 0, zone.color, false, zone);
        addDeskUnit(g, openX, -openZ * 0.95, Math.PI, zone.color, false, zone);
      }
    } else if (zone.type === 'meeting') {
      const confTable = new THREE.Mesh(new THREE.BoxGeometry(8.2, 0.18, 3.2), deskWoodMat);
      confTable.position.set(0, floorH + 1.0, 0);
      confTable.castShadow = true;
      g.add(confTable);
      for (let c = -2.8; c <= 2.8; c += 1.85) {
        [-2.1, 2.1].forEach(cz => {
          const ch = new THREE.Mesh(new THREE.BoxGeometry(0.75, 0.75, 0.75), chairMat);
          ch.position.set(c, floorH + 0.55, cz);
          g.add(ch);
          meetingSeats.push({
            x: zone.x + c,
            z: zone.z + cz,
            rotY: cz < 0 ? 0 : Math.PI,
            zoneId: zone.id,
            color: zone.color
          });
        });
      }
    }

    scene.add(g);
  });

  // =========================================================================
  // 6. CROSS-DEPARTMENT LUMINOUS HANDOFF FLOW ARCS
  // =========================================================================
  const flowGroup = new THREE.Group();
  const flowPulses = [];

  HANDOFF_PAIRS.forEach(pair => {
    const a = ZONES.find(z => z.id === pair.from);
    const b = ZONES.find(z => z.id === pair.to);
    if (!a || !b) return;
    const midX = (a.x + b.x) / 2;
    const midZ = (a.z + b.z) / 2;
    const dist = Math.hypot(a.x - b.x, a.z - b.z);
    const arcH = Math.min(13, 4.5 + dist * 0.14);

    const curve = new THREE.QuadraticBezierCurve3(
      new THREE.Vector3(a.x, 3.8, a.z),
      new THREE.Vector3(midX, arcH, midZ),
      new THREE.Vector3(b.x, 3.8, b.z)
    );
    const geom = new THREE.BufferGeometry().setFromPoints(curve.getPoints(24));
    const line = new THREE.Line(geom, new THREE.LineBasicMaterial({color: a.color, transparent: true, opacity: 0.36}));
    flowGroup.add(line);

    const packet = new THREE.Mesh(new THREE.SphereGeometry(0.42, 10, 10), new THREE.MeshBasicMaterial({color: a.color}));
    flowGroup.add(packet);
    flowPulses.push({a, b, line, curve, mesh: packet, t: Math.random(), speed: 0.16 + Math.random() * 0.14});
  });
  scene.add(flowGroup);

  // =========================================================================
  // 7. ARTICULATED AGENTS + INSTANCEDMESH (8 / 50 / 267) + STATE MACHINE
  // =========================================================================
  const articulatedGroup = new THREE.Group();
  scene.add(articulatedGroup);

  const MAX_AGENTS = 267;
  const HERO_LIMIT = 50; // Up to 50 full articulated avatars; 51..267 + LOD1 rendered via InstancedMesh

  // InstancedMesh pools for 60 FPS at 267 agents & LOD 1 overview
  const instTorsoGeo = new THREE.CylinderGeometry(0.32, 0.38, 1.05, 8);
  const instHeadGeo = new THREE.SphereGeometry(0.28, 8, 8);
  const instRingGeo = new THREE.RingGeometry(0.48, 0.68, 12);
  instRingGeo.rotateX(-Math.PI / 2);

  const instBodyMat = new THREE.MeshStandardMaterial({roughness: 0.45});
  const instHeadMat = new THREE.MeshStandardMaterial({color: 0xfde68a, roughness: 0.65});
  const instRingMat = new THREE.MeshBasicMaterial({side: THREE.DoubleSide, transparent: true, opacity: 0.75});

  const instTorsos = new THREE.InstancedMesh(instTorsoGeo, instBodyMat, MAX_AGENTS);
  const instHeads = new THREE.InstancedMesh(instHeadGeo, instHeadMat, MAX_AGENTS);
  const instRings = new THREE.InstancedMesh(instRingGeo, instRingMat, MAX_AGENTS);
  instTorsos.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  instHeads.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  instRings.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  scene.add(instTorsos);
  scene.add(instHeads);
  scene.add(instRings);

  const dummyObj = new THREE.Object3D();
  const tmpColor = new THREE.Color();

  let agents = [];
  let clickableAgentMeshes = [];
  const scalePresets = [8, 50, 267];
  let scalePresetIdx = 1; // default 50

  const STATE_META = {
    RUNNING: {label: 'RUNNING', color: '#10b981', badgeBg: 'bg-emerald-500/20 text-emerald-500'},
    HANDOFF: {label: 'HANDOFF', color: '#0ea5e9', badgeBg: 'bg-sky-500/20 text-sky-500'},
    MEETING: {label: 'MEETING', color: '#8b5cf6', badgeBg: 'bg-violet-500/20 text-violet-500'},
    APPROVAL_PENDING: {label: 'ONAY BEKLİYOR', color: '#f59e0b', badgeBg: 'bg-amber-500/20 text-amber-500'},
    BLOCKED: {label: 'REDDEDİLDİ', color: '#be123c', badgeBg: 'bg-rose-500/20 text-rose-500'},
    ERROR: {label: 'HATA / STALE', color: '#ef4444', badgeBg: 'bg-rose-500/20 text-rose-500'}
  };

  function createArticulatedAvatar(colorHex, state, isManager, agentId) {
    const root = new THREE.Group();
    const bodyMat = new THREE.MeshStandardMaterial({color: colorHex, roughness: 0.42});
    const darkTrimMat = new THREE.MeshStandardMaterial({color: 0x1e293b, roughness: 0.55});
    const headMat = new THREE.MeshStandardMaterial({color: 0xfde68a, roughness: 0.65});

    // Legs (pivoted at hip y = 0.72)
    const legGeo = new THREE.BoxGeometry(0.18, 0.68, 0.2);
    const leftLeg = new THREE.Mesh(legGeo, darkTrimMat);
    leftLeg.position.set(-0.14, 0.36, 0);
    leftLeg.castShadow = true;
    root.add(leftLeg);

    const rightLeg = new THREE.Mesh(legGeo, darkTrimMat);
    rightLeg.position.set(0.14, 0.36, 0);
    rightLeg.castShadow = true;
    root.add(rightLeg);

    // Torso
    const torso = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.76, 0.32), bodyMat);
    torso.position.y = 1.08;
    torso.castShadow = true;
    torso.userData = {agentId};
    root.add(torso);
    clickableAgentMeshes.push(torso);

    // Manager collar / executive shoulder accent
    if (isManager) {
      const collar = new THREE.Mesh(new THREE.BoxGeometry(0.64, 0.16, 0.36), darkTrimMat);
      collar.position.y = 1.42;
      root.add(collar);
    }

    // Head
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.27, 10, 10), headMat);
    head.position.y = 1.72;
    head.castShadow = true;
    head.userData = {agentId};
    root.add(head);
    clickableAgentMeshes.push(head);

    // Articulated Arms
    const armGeo = new THREE.BoxGeometry(0.15, 0.6, 0.16);
    const leftArm = new THREE.Mesh(armGeo, bodyMat);
    leftArm.position.set(-0.37, 1.06, 0);
    root.add(leftArm);

    const rightArm = new THREE.Mesh(armGeo, bodyMat);
    rightArm.position.set(0.37, 1.06, 0);
    root.add(rightArm);

    // Glowing Handoff Task Packet (visible during HANDOFF)
    const packet = new THREE.Mesh(
      new THREE.BoxGeometry(0.36, 0.24, 0.28),
      new THREE.MeshStandardMaterial({color: colorHex, emissive: colorHex, emissiveIntensity: 0.75})
    );
    packet.position.set(0, 1.08, 0.38);
    packet.visible = state === 'HANDOFF';
    root.add(packet);

    // Status Ring
    const ringColor = state === 'APPROVAL_PENDING' ? 0xf59e0b : (state === 'ERROR' ? 0xef4444 : colorHex);
    const ringMat = new THREE.MeshBasicMaterial({color: ringColor, side: THREE.DoubleSide, transparent: true, opacity: (state === 'APPROVAL_PENDING' || state === 'ERROR') ? 0.95 : 0.48});
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.45, 0.62, 14), ringMat);
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.06;
    root.add(ring);

    // Overhead Alert Beacon (APPROVAL_PENDING or ERROR)
    const beaconMat = new THREE.MeshBasicMaterial({color: state === 'ERROR' ? 0xef4444 : 0xf59e0b});
    const beacon = new THREE.Mesh(new THREE.OctahedronGeometry(0.3, 0), beaconMat);
    beacon.position.y = 2.46;
    beacon.visible = state === 'APPROVAL_PENDING' || state === 'ERROR';
    root.add(beacon);

    root.userData = {leftLeg, rightLeg, leftArm, rightArm, packet, ringMat, beacon, beaconMat};
    return root;
  }

  const instanceAgents = [];
  const byZone = new Map(ZONES.map(z => [z.id, z]));
  let activeWingFilter = 'all', showAgentsLayer = true;
  const inScope = item => matchesWing(byZone.get(item.zoneId), activeWingFilter);
  const visibleAgent = a => showAgentsLayer && inScope(a);
  const pendingInScope = () => APPROVALS.filter(a => a.status === 'pending' && inScope(a));
  const seating = [...deskAnchors].sort((a, b) => Number(b.isManager) - Number(a.isManager));
  const overflow = ZONES.filter(z => z.type === 'dept').flatMap(standingSpots);
  const halls = ZONES.filter(z => z.type === 'meeting').map(z => meetingSeats.filter(s => s.zoneId === z.id));
  const seats = halls[0].flatMap((_, i) => halls.map(hall => hall[i]));

  function disposeObjects(group) {
    const resources = new Set();
    group.traverse(node => {
      if (node.geometry) resources.add(node.geometry);
      if (node.material) {
        resources.add(node.material);
        if (node.material.map) resources.add(node.material.map);
      }
      if (node.isInstancedMesh) resources.add(node);
    });
    resources.forEach(r => r.dispose());
  }

  function makeAvatar(a) {
    if (!a.isHero) return;
    a.mesh = createArticulatedAvatar(a.color, a.state, a.isManager, a.id);
    a.mesh.position.copy(a.pos);
    a.mesh.rotation.y = a.rotY;
    articulatedGroup.add(a.mesh);
  }
  function buildAgents(totalCount) {
    disposeObjects(articulatedGroup);
    articulatedGroup.clear();
    agents = [];
    clickableAgentMeshes = [];

    const pendingApprovals = APPROVALS.filter(a => a.status === 'pending');
    let workIndex = 0;
    let meetingIndex = 0;
    if (company) {
      const used = new Map();
      for (const row of occupants) {
        const zone = byZone.get(row.zoneId);
        if (!zone) continue;
        const index = used.get(zone.id) ?? 0;
        used.set(zone.id, index + 1);
        const local = (zone.type === 'meeting' ? seats : seating).filter(a => a.zoneId === zone.id);
        const spot = local[index] ?? standingSpots(zone)[index - local.length];
        const position = spot ?? {x: zone.x + Math.cos(index) * zone.w * .38, z: zone.z + Math.sin(index) * zone.d * .38, standing: true};
        const agent = {
          ...row, color: zone.color, isHero: agents.length < HERO_LIMIT, isManager: false,
          pos: new THREE.Vector3(position.x, zone.type === 'core' ? 0.72 : 0.2, position.z),
          rotY: position.rotY ?? 0, standing: !!position.standing, phase: index, routeLabel: 'Konum temsili · ' + zone.short
        };
        makeAvatar(agent);
        agents.push(agent);
      }
      updateStateCounters();
      return;
    }
    const errorCount = totalCount >= 50 ? 2 : 1;
    const meetingCount = Math.min(meetingSeats.length, totalCount === 8 ? 1 : (totalCount === 50 ? 8 : 16));
    const handoffCount = Math.max(2, Math.floor(totalCount * 0.36));

    for (let i = 0; i < totalCount; i++) {
      let state = 'RUNNING';
      let ap = null;
      if (i < pendingApprovals.length) {
        state = 'APPROVAL_PENDING';
        ap = pendingApprovals[i];
      } else if (i < pendingApprovals.length + errorCount) {
        state = 'ERROR';
      } else if (i < pendingApprovals.length + errorCount + meetingCount) {
        state = 'MEETING';
      } else if (i < pendingApprovals.length + errorCount + meetingCount + handoffCount) {
        state = 'HANDOFF';
      }

      const id = 'hq-sim-ag-' + i;
      const isHero = i < HERO_LIMIT;
      let x = 0, z = 0, y = 0.2, rotY = 0;
      let zObj = ZONES[0];
      let isManager = false, standing = false;
      let task = '';
      let routeLabel = '';
      let pathPts = null;
      let pathIdx = 1;
      let speed = 3.8 + (i % 5) * 0.52;

      if (state === 'APPROVAL_PENDING' && ap) {
        zObj = ZONES.find(zz => zz.id === ap.zoneId) || ZONES[0];
        x = zObj.x + (zObj.type === 'meeting' ? 5.2 : 2.2);
        z = zObj.z + (zObj.type === 'dept' ? 6.1 : 1.8);
        y = zObj.type === 'core' ? 0.72 : 0.2;
        task = ap.title;
        routeLabel = `${zObj.short} · İnsan Onayı Bekliyor`;
      } else if (state === 'ERROR') {
        const anchor = seating[seating.length - 1 - (i - pendingApprovals.length)];
        zObj = ZONES.find(zz => zz.id === anchor.zoneId) || ZONES[5];
        x = anchor.x;
        z = anchor.z;
        rotY = anchor.rotY;
        task = `API zaman aşımı (ERR_TIMEOUT) · Yeniden deneme bekleniyor`;
        routeLabel = `${zObj.short} · Duraklatıldı`;
      } else if (state === 'MEETING') {
        const seat = seats[meetingIndex++];
        zObj = ZONES.find(zz => zz.id === seat.zoneId) || ZONES[1];
        x = seat.x;
        z = seat.z;
        rotY = seat.rotY;
        task = `${zObj.name} koordinasyon oturumu`;
        routeLabel = `${zObj.short} · Toplantıda`;
      } else if (state === 'HANDOFF') {
        const pair = HANDOFF_PAIRS[i % HANDOFF_PAIRS.length];
        const fromZ = ZONES.find(zz => zz.id === pair.from);
        const toZ = ZONES.find(zz => zz.id === pair.to);
        zObj = fromZ;
        pathPts = buildCorridorPath(fromZ, toZ);
        const segIdx = i % Math.max(1, pathPts.length - 1);
        const segA = pathPts[segIdx];
        const segB = pathPts[Math.min(pathPts.length - 1, segIdx + 1)];
        const tInit = ((i * 0.23) % 0.7) + 0.15;
        x = segA.x + (segB.x - segA.x) * tInit;
        z = segA.z + (segB.z - segA.z) * tInit;
        pathIdx = Math.min(pathPts.length - 1, segIdx + 1);
        y = 0.14;
        task = pair.task;
        routeLabel = `${fromZ.short} → ${toZ.short}`;
      } else {
        // RUNNING at desk (overflow spreads cleanly inside department floor)
        const capacity = seating.length - errorCount;
        const anchor = workIndex < capacity ? seating[workIndex] : overflow[workIndex - capacity];
        workIndex++;
        zObj = byZone.get(anchor.zoneId);
        isManager = !!anchor.isManager;
        standing = !!anchor.standing;
        x = anchor.x;
        z = anchor.z;
        rotY = anchor.rotY;
        task = isManager ? `${zObj.name} ekip koordinasyonu ve KPI denetimi` : `${zObj.short} aktif görev yürütümü`;
        routeLabel = `${zObj.short} · ${isManager ? 'Müdür Odası' : standing ? 'Ayakta' : 'Masada'}`;
      }

      const runHash = (1000 + i * 37).toString(16);
      agents.push({
        id,
        index: i,
        isHero,
        standing,
        state,
        isManager,
        approvalId: ap ? ap.id : null,
        color: zObj.color,
        zoneId: zObj.id,
        name: isManager ? zObj.manager : `${zObj.short} Ajan #${i + 1}`,
        roleLabel: isManager ? 'Departman Müdürü' : 'Operasyon Ajanı',
        task,
        routeLabel,
        runId: `run_${runHash}`,
        evidence: 'Örnek · ' + runHash,
        pos: new THREE.Vector3(x, y, z),
        rotY,
        pathPts,
        pathIdx,
        forward: true,
        speed,
        phase: Math.random() * Math.PI * 2
      });
      makeAvatar(agents.at(-1));
    }

    updateStateCounters();
  }

  function updateStateCounters() {
    const counts = {RUNNING: 0, HANDOFF: 0, MEETING: 0, APPROVAL_PENDING: 0, ERROR: 0, BLOCKED: 0};
    agents.filter(visibleAgent).forEach(a => {if (counts[a.state] !== undefined) counts[a.state]++;});
    el('st-running').textContent = counts.RUNNING;
    el('st-handoff').textContent = counts.HANDOFF;
    el('st-meeting').textContent = counts.MEETING;
    el('st-approval').textContent = counts.APPROVAL_PENDING;
    el('st-error').textContent = counts.ERROR;
    el('st-blocked').textContent = counts.BLOCKED;
    const total = agents.filter(visibleAgent).length;
    const other = total - Object.values(counts).reduce((a, b) => a + b, 0);
    el('st-other').textContent = other ? 'Diğer durumlar · ' + other : '';
    el('population').textContent = total + ' görünür / ' + agents.length + ' toplam';
  }

  buildAgents(scalePresets[scalePresetIdx]);

  // =========================================================================
  // 8. SMOOTH CAMERA CONTROLLER (ORBIT + PAN + WASD + FOLLOW AGENT)
  // =========================================================================
  const camState = {
    target: new THREE.Vector3(0, 0, 0),
    desiredTarget: new THREE.Vector3(0, 0, 0),
    radius: 158,
    desiredRadius: 158,
    theta: 0.42,
    desiredTheta: 0.42,
    phi: 0.92,
    desiredPhi: 0.92
  };
  let followedAgent = null;
  let selectedAgent = null;

  function updateCameraImmediate() {
    const sinPhi = Math.sin(camState.phi);
    camera.position.set(
      camState.target.x + camState.radius * sinPhi * Math.sin(camState.theta),
      camState.target.y + camState.radius * Math.cos(camState.phi),
      camState.target.z + camState.radius * sinPhi * Math.cos(camState.theta)
    );
    camera.lookAt(camState.target);
  }
  updateCameraImmediate();

  function flyTo(x, z, radius, phi) {
    if (currentMode === 'top') phi = 0.001;
    stopFollowAgent();
    camState.desiredTarget.set(x, 0, z);
    if (radius !== undefined) camState.desiredRadius = radius;
    if (phi !== undefined) camState.desiredPhi = phi;
  }

  function startFollowAgent(agent) {
    pushLog(agent.name + ' · Takip · ' + agent.routeLabel);
    followedAgent = agent;
    el('follow-banner').classList.remove('hidden');
    el('follow-agent-name').textContent = agent.name;
    el('follow-agent-route').textContent = agent.routeLabel;
    camState.desiredRadius = 30;
    camState.desiredPhi = currentMode === "top" ? 0.001 : 0.72;
  }

  function stopFollowAgent() {
    followedAgent = null;
    el('btn-follow-agent').textContent = 'Takip et';
    el('follow-banner').classList.add('hidden');
  }

  el('btn-stop-follow').addEventListener('click', stopFollowAgent);

  let isDragging = false;
  let dragMode = 'orbit';
  let lastX = 0;
  let lastY = 0;
  let dragDistance = 0;

  const pointers = new Map();
  const pinchDistance = () => {
    const [a, b] = pointers.values();
    return Math.hypot(a.x - b.x, a.y - b.y);
  };
  canvas.addEventListener('contextmenu', e => e.preventDefault());
  canvas.addEventListener('pointerdown', e => {
    pointers.set(e.pointerId, {x: e.clientX, y: e.clientY});
    canvas.setPointerCapture(e.pointerId);
    isDragging = true;
    dragMode = (currentMode === 'top' || e.button === 2 || e.shiftKey) ? 'pan' : 'orbit';
    lastX = e.clientX;
    lastY = e.clientY;
    dragDistance = 0;
  });

  window.addEventListener('pointermove', e => {
    if (!pointers.has(e.pointerId)) return;
    const old = pointers.size === 2 ? pinchDistance() : 0;
    pointers.set(e.pointerId, {x: e.clientX, y: e.clientY});
    if (old > 0) {
      camState.desiredRadius = Math.max(18, Math.min(500, camState.desiredRadius * old / Math.max(1, pinchDistance())));
      dragDistance = 10;
      isDragging = false;
      return;
    }
    if (!isDragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    lastX = e.clientX;
    lastY = e.clientY;
    dragDistance += Math.hypot(dx, dy);

    if (dragMode === 'orbit') {
      camState.desiredTheta -= dx * 0.006;
      camState.desiredPhi = Math.max(0.14, Math.min(1.38, camState.desiredPhi - dy * 0.006));
    } else {
      stopFollowAgent();
      const panScale = camState.desiredRadius * 0.0014;
      const forward = new THREE.Vector3(-Math.sin(camState.theta), 0, -Math.cos(camState.theta));
      const right = new THREE.Vector3(Math.cos(camState.theta), 0, -Math.sin(camState.theta));
      camState.desiredTarget.addScaledVector(right, -dx * panScale);
      camState.desiredTarget.addScaledVector(forward, dy * panScale);
      camState.desiredTarget.x = Math.max(-72, Math.min(72, camState.desiredTarget.x));
      camState.desiredTarget.z = Math.max(-50, Math.min(50, camState.desiredTarget.z));
    }
  });

  window.addEventListener('pointerup', e => {
    if (!pointers.delete(e.pointerId)) return;
    if (isDragging && dragDistance < 6) handleSceneClick(e.clientX, e.clientY);
    isDragging = false;
  });
  window.addEventListener('pointercancel', () => {pointers.clear(); isDragging = false;});
  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    camState.desiredRadius = Math.max(20, Math.min(960, camState.desiredRadius + e.deltaY * 0.09));
  }, {passive: false});

  const pressedKeys = {};
  window.addEventListener('keydown', e => {
    if (e.key === 'Escape') {closePanels(); clearSearch(); return;}
    if (document.activeElement === searchInput || e.target.tagName === 'SELECT' || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.code === 'Space' && (e.repeat || e.target.closest('button,input,summary,a'))) return;
    pressedKeys[e.code] = true;
    if (e.code === 'Digit1') el('btn-zoom-company').click();
    if (e.code === 'Digit2') el('btn-zoom-dept').click();
    if (e.code === 'Digit3') el('btn-zoom-desk').click();
    if (e.code === 'Space') {e.preventDefault(); el('btn-pause').click();}
  });
  window.addEventListener('keyup', e => {pressedKeys[e.code] = false;});
  window.addEventListener('blur', () => {for (const k in pressedKeys) delete pressedKeys[k];});
  const raycaster = new THREE.Raycaster();
  const pointerNdc = new THREE.Vector2();

  function handleSceneClick(clientX, clientY) {
    pointerNdc.x = (clientX / window.innerWidth) * 2 - 1;
    pointerNdc.y = -(clientY / window.innerHeight) * 2 + 1;
    raycaster.setFromCamera(pointerNdc, camera);
    if (flat) {
      const point = flatPoint(clientX, clientY);
      const a = agents.filter(visibleAgent).find(a => Math.hypot(point.x - a.pos.x, point.z - a.pos.z) < 1.3);
      if (a) return selectAgent(a);
      return navigateMap(point.x, point.z);
    }
    if (showAgentsLayer) {
      const meshes = articulatedGroup.visible ? clickableAgentMeshes.filter(m => m.parent.visible) : [];
      const hit = raycaster.intersectObjects([...meshes, instTorsos, instHeads, instRings], false)[0];
      if (hit) {
        const agent = hit.instanceId === undefined ? agents.find(a => a.id === hit.object.userData.agentId) : instanceAgents[hit.instanceId];
        if (agent && visibleAgent(agent)) return selectAgent(agent);
      }
    }
    const hits = raycaster.intersectObjects(clickableMeshes.filter(m => inScope(m.userData)), false);
    if (hits.length) selectZone(hits[0].object.userData.zoneId, true);
  }

  function renderAgentCard(ag) {
    el('agent-card').dataset.agentId = ag.id;
    const card = el('agent-card');
    card.classList.remove('hidden');
    const meta = STATE_META[ag.state] || STATE_META.RUNNING;

    el('ac-name').textContent = ag.name;
    const badge = el('ac-state-badge');
    badge.textContent = company ? ag.state : meta.label;
    badge.className = `text-[10px] font-bold px-1.5 py-0.5 rounded ${meta.badgeBg}`;
    el('ac-role-badge').textContent = ag.roleLabel;
    el('ac-task').textContent = ag.task;
    el('ac-route').textContent = ag.routeLabel;

    const policyLine = ag.state === 'BLOCKED' ? '> policy: DENIED' : ag.state === 'APPROVAL_PENDING'
      ? '> policy: WAIT_HUMAN_APPROVAL'
      : (ag.state === 'ERROR' ? '> error: ERR_TIMEOUT (stale 3m)' : '> policy: ALLOWED · scope: dept');
    const term = el('ac-terminal');
    term.textContent = company
      ? ag.id + ' · ' + ag.state + '\nİş: ' + (ag.workId ?? '—') + '\nPolitika ve QA kanıtı paylaşılmadı.'
      : 'Örnek · ' + ag.id + '\n> run: ' + ag.runId + ' · ' + ag.state + '\n' + policyLine + '\n> qa_evidence: ' + ag.evidence;

    const retryBtn = el('btn-retry-agent');
    retryBtn.classList.toggle('hidden', company || ag.state !== 'ERROR');
  }

  function selectAgent(ag) {
    if (!visibleAgent(ag)) return;
    openDetail();
    pushLog(ag.name + ' · ' + ag.routeLabel);
    selectedAgent = ag;
    selectZone(ag.zoneId, false);
    renderAgentCard(ag);
    el('insp-body').classList.remove('hidden');
    el('inspector-panel').scrollTop = 0;
    el('btn-toggle-insp').textContent = '−';
    flyTo(ag.pos.x, ag.pos.z, 32, 0.72);
  }

  el('btn-follow-agent').addEventListener('click', () => {
    if (followedAgent) stopFollowAgent();
    else if (selectedAgent) startFollowAgent(selectedAgent);
  });

  el('btn-retry-agent').addEventListener('click', () => {
    if (company || !selectedAgent || selectedAgent.state !== 'ERROR') return;
    selectedAgent.state = 'RUNNING';
    selectedAgent.task = `${selectedAgent.name} yeniden başlatıldı · Aktif yürütüm`;
    selectedAgent.routeLabel = selectedAgent.routeLabel.replace('Duraklatıldı', 'Masada');
    if (selectedAgent.mesh) {
      selectedAgent.mesh.userData.beacon.visible = false;
      selectedAgent.mesh.userData.ringMat.color.set(selectedAgent.color);
    }
    updateStateCounters();
    selectZone(selectedZoneId, false);
    if (followedAgent) el('follow-agent-route').textContent = followedAgent.routeLabel;
    renderAgentCard(selectedAgent);
    pushLog(`${selectedAgent.name} hata durumundan kurtarıldı → RUNNING.`);
  });

  // =========================================================================
  // 9. SEMANTIC LOD LABELS & MINIMAP
  // =========================================================================
  const labelLayer = el('label-layer');
  const zoneLabelEls = [];
  const deskLabelEls = [];

  ZONES.forEach(z => {
    const div = document.createElement('button');
    div.type = 'button';
    div.dataset.zone = z.id;
    div.className = 'float-label';
    div.innerHTML = `<span style="width:8px;height:8px;border-radius:50%;background:${z.color};display:inline-block;"></span><span>${z.short}</span>`;
    div.addEventListener('click', () => {
      selectedAgent = null;
      el('agent-card').classList.add('hidden');
      selectZone(z.id, true);
    });
    labelLayer.appendChild(div);
    zoneLabelEls.push({zone: z, el: div});
  });

  deskAnchors.forEach(d => {
    const div = document.createElement('div');
    div.className = 'desk-label';
    div.textContent = d.label;
    div.style.display = 'none';
    labelLayer.appendChild(div);
    deskLabelEls.push({anchor: d, el: div});
  });

  const projVec = new THREE.Vector3();
  const hudZoomTier = el('hud-zoom-tier');
  const hudLabels = el('hud-labels');

  function updateSemanticLabels() {
    const r = camState.radius;
    const tier = r > 96 ? 'company' : (r > 48 ? 'dept' : 'desk');

    if (tier === 'company') hudZoomTier.textContent = 'LOD 1 · Şirket';
    else if (tier === 'dept') hudZoomTier.textContent = 'LOD 2 · Departman';
    else hudZoomTier.textContent = 'LOD 3 · Masa';

    el('btn-zoom-company').classList.toggle('active', tier === 'company');
    el('btn-zoom-dept').classList.toggle('active', tier === 'dept');
    el('btn-zoom-desk').classList.toggle('active', tier === 'desk');

    // Resolve labels in priority order. Test rectangles without forcing a DOM layout per label.
    const taken = ['tools', 'inspector-panel', 'mini', 'log'].map(id => el(id).getBoundingClientRect()).filter(r => r.width);
    let visibleCount = 0;
    function place(node, x, y, z, enabled) {
      let sx, sy;
      if (enabled && !flat) {
        projVec.set(x, y, z).project(camera);
        enabled = Math.abs(projVec.z) < 1;
        sx = (projVec.x * .5 + .5) * window.innerWidth;
        sy = (.5 - projVec.y * .5) * window.innerHeight;
      } else if (enabled) {
        [sx, sy] = flatPixels(x, z);
      }
      if (enabled) {
        const half = node.textContent.length * 3.55 + 17;
        const left = sx - half, right = sx + half;
        const nearby = wide() && tier === 'company' ? [0, -26, 26] : [0];
        const y = nearby.map(delta => sy + delta).find(cy => left > 3 && right < window.innerWidth - 3 &&
          cy - 13 > panelTop && cy + 13 < window.innerHeight - 5 &&
          !taken.some(b => b.left < right && b.right > left && b.top < cy + 13 && b.bottom > cy - 13));
        enabled = y !== undefined;
        if (enabled) {
          sy = y;
          taken.push({left, right, top: y - 13, bottom: y + 13});
          node.style.left = sx + 'px';
          node.style.top = sy + 'px';
          visibleCount++;
        }
      }
      node.style.display = enabled ? 'flex' : 'none';
    }
    deskLabelEls.forEach(({anchor, el: node}) => place(node, anchor.x, 2.2, anchor.z,
      tier === 'desk' && inScope(anchor) && Math.hypot(anchor.x - camState.target.x, anchor.z - camState.target.z) < 24));
    zoneLabelEls.forEach(({zone, el: node}) => place(node, zone.x, zone.type === 'core' ? 6.4 : 4.8, zone.z,
      matchesWing(zone, activeWingFilter) && (tier === 'company' || zone.id === selectedZoneId || tier === 'dept' && Math.hypot(zone.x - camState.target.x, zone.z - camState.target.z) < 42)));
    hudLabels.textContent = `${visibleCount} Etiket`;
    return tier;
  }

  const miniCanvas = el('minimap-canvas');
  const miniCtx = miniCanvas.getContext('2d');

  function worldToMini(wx, wz) {
    return [
      ((wx + WORLD_W / 2) / WORLD_W) * miniCanvas.width,
      ((wz + WORLD_D / 2) / WORLD_D) * miniCanvas.height
    ];
  }

  function drawMinimap() {
    const isDark = !document.body.classList.contains('light-mode');
    miniCtx.fillStyle = isDark ? '#0f172a' : '#f1f5f9';
    miniCtx.fillRect(0, 0, miniCanvas.width, miniCanvas.height);

    const [ax, az] = worldToMini(-23, -17);
    const aw = (46 / WORLD_W) * miniCanvas.width;
    const ah = (34 / WORLD_D) * miniCanvas.height;
    miniCtx.fillStyle = isDark ? 'rgba(16, 185, 129, 0.28)' : 'rgba(16, 185, 129, 0.26)';
    miniCtx.fillRect(ax, az, aw, ah);

    ZONES.forEach(z => {
      if (!matchesWing(z, activeWingFilter)) return;
      const [zx, zz] = worldToMini(z.x - z.w / 2, z.z - z.d / 2);
      const zw = (z.w / WORLD_W) * miniCanvas.width;
      const zh = (z.d / WORLD_D) * miniCanvas.height;
      miniCtx.fillStyle = heatmapActive ? getHeatColorHex(z.backlog) : z.color;
      miniCtx.globalAlpha = z.id === selectedZoneId ? 0.95 : (heatmapActive ? 0.68 : 0.42);
      miniCtx.fillRect(zx, zz, zw, zh);
      miniCtx.globalAlpha = 1;
      if (z.id === selectedZoneId) {
        miniCtx.strokeStyle = isDark ? '#ffffff' : '#0f172a';
        miniCtx.lineWidth = 1.6;
        miniCtx.strokeRect(zx, zz, zw, zh);
      }
    });

    agents.filter(visibleAgent).forEach(a => {
      const [px, py] = worldToMini(a.pos.x, a.pos.z);
      const isAlert = a.state === 'APPROVAL_PENDING' || a.state === 'ERROR';
      miniCtx.fillStyle = a.state === 'ERROR' ? '#ef4444' : (a.state === 'APPROVAL_PENDING' ? '#f59e0b' : (isDark ? '#f8fafc' : '#0f172a'));
      miniCtx.beginPath();
      miniCtx.arc(px, py, isAlert ? 2.8 : 1.3, 0, Math.PI * 2);
      miniCtx.fill();
    });

    const [tx, ty] = worldToMini(camState.target.x, camState.target.z);
    const boxW = Math.max(18, (camState.radius / 160) * miniCanvas.width * 0.65);
    const boxH = Math.max(14, (camState.radius / 160) * miniCanvas.height * 0.65);
    miniCtx.strokeStyle = '#0ea5e9';
    miniCtx.lineWidth = 1.5;
    miniCtx.strokeRect(tx - boxW / 2, ty - boxH / 2, boxW, boxH);
  }

  miniCanvas.addEventListener('click', e => {
    const rect = miniCanvas.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / rect.width;
    const ny = (e.clientY - rect.top) / rect.height;
    navigateMap(nx * WORLD_W - WORLD_W / 2, ny * WORLD_D - WORLD_D / 2);
  });

  // =========================================================================
  // 10. UI STATE, HUMAN APPROVALS, EVENT LOG, MODES & FILTERS
  // =========================================================================
  let selectedZoneId = 'ceo';
  let currentMode = 'atelier';
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  let isPaused = reduced.matches;
  let showFlows = !company;
  let heatmapActive = false;

  function applyHeatmapVisuals() {
    const isCyber = currentMode === 'cyber';
    heatmapOverlays.forEach(h => {
      const hex = getHeatColorHex(h.zone.backlog);
      const height = Math.max(.45, Math.min(3, (h.zone.backlog ?? 0) * .2));
      h.mesh.scale.y = height / h.mesh.geometry.parameters.height;
      h.mesh.position.y = h.floorH + height / 2 + .04;
      const hc = new THREE.Color(hex);
      h.mesh.visible = heatmapActive;
      h.mat.color.copy(hc);
      h.mat.emissive.copy(hc);
      if (heatmapActive) {
        h.floorMat.color.copy(hc.clone().lerp(new THREE.Color(isCyber ? 0x0f172a : 0xffffff), isCyber ? 0.52 : 0.62));
      } else {
        h.floorMat.color.copy(isCyber ? h.accentColor.clone().lerp(new THREE.Color(0x0f172a), 0.72) : h.baseFloorColor);
      }
    });
    el('btn-heatmap').classList.toggle('active', heatmapActive);
    el('lyr-heatmap').checked = heatmapActive;
    el('heatmap-legend').classList.toggle('hidden', !heatmapActive);
    selectZone(selectedZoneId, false);
  }

  const eventLog = company ? [] : [
    'Engineering → Testing (QA): PR #418 görev paketiyle test odasına devredildi.',
    '4 ortak toplantı odasında 8 ajan koordinasyon oturumunda (MEETING).',
    'CEO & Orchestrator: 3 istisna/onay kaydı insan kararı bekliyor.'
  ];

  function pushLog(msg) {
    const stamp = new Date().toTimeString().slice(0, 5);
    if (!company) msg = 'Örnek · ' + msg;
    eventLog.unshift(`[${stamp}] ${msg}`);
    if (eventLog.length > 20) eventLog.pop();
    el('live-ticker').textContent = msg;
    renderEventLog();
  }

  function renderEventLog() {
    const box = el('event-log-drawer');
    box.innerHTML = '';
    eventLog.forEach(line => {
      const div = document.createElement('div');
      div.className = 'py-1 border-b border-slate-400/15 last:border-0 leading-snug';
      div.textContent = line;
      box.appendChild(div);
    });
  }
  renderEventLog();

  el('btn-toggle-log').addEventListener('click', () => {
    const hidden = el('event-log-drawer').classList.toggle('hidden');
    el('btn-toggle-log').setAttribute('aria-expanded', String(!hidden));
  });

  function refreshApprovalCounter() {
    const openCount = pendingInScope().length;
    el('approval-count-label').textContent = `Onay (${openCount})`;
    el('approval-dot').className = openCount > 0
      ? 'w-2 h-2 rounded-full bg-amber-500 animate-pulse'
      : 'w-2 h-2 rounded-full bg-emerald-500';
  }
  refreshApprovalCounter();

  function resolveCurrentApproval(decision) {
    if (company) return;
    approvalCursor = 0;
    const ap = APPROVALS.find(a => a.zoneId === selectedZoneId && a.status === 'pending');
    if (!ap) return;
    ap.status = decision;
    const z = ZONES.find(item => item.id === ap.zoneId);
    if (z) {z.pending = APPROVALS.filter(a => a.zoneId === z.id && a.status === 'pending').length; z.backlog = Math.max(0, z.backlog - 1); if (heatmapActive) applyHeatmapVisuals();}

    agents.forEach(a => {
      if (a.approvalId === ap.id) {
        a.state = decision === 'approved' ? 'RUNNING' : 'BLOCKED';
        a.task = ap.id + (decision === 'approved' ? ' onaylandı · Aktif yürütüm' : ' reddedildi · İş engellendi');
        a.routeLabel = z.short + (decision === 'approved' ? ' · Onaylandı' : ' · Reddedildi');
        if (followedAgent === a) el('follow-agent-route').textContent = a.routeLabel;
        if (a.mesh) {
          a.mesh.userData.beacon.visible = false;
          a.mesh.userData.ringMat.color.setHex(decision === 'approved' ? 0x10b981 : 0xf43f5e);
        }
        if (selectedAgent && selectedAgent.id === a.id) renderAgentCard(a);
      }
    });

    const scr = kpiScreens.find(s => s.zone.id === ap.zoneId);
    if (scr) drawKpiScreen(scr);

    updateStateCounters();
    pushLog(`${ap.id} (${z ? z.short : ''}) insan tarafından ${decision === 'approved' ? 'ONAYLANDI' : 'REDDEDİLDİ'}.`);
    refreshApprovalCounter();
    selectZone(selectedZoneId, false);
  }

  el('btn-ap-approve').addEventListener('click', () => resolveCurrentApproval('approved'));
  el('btn-ap-reject').addEventListener('click', () => resolveCurrentApproval('rejected'));

  function selectZone(zoneId, shouldFly) {
    const z = ZONES.find(item => item.id === zoneId);
    if (!matchesWing(z, activeWingFilter)) return;
    if (shouldFly || selectedAgent && selectedAgent.zoneId !== z.id) clearAgent();
    const here = agents.filter(a => a.zoneId === z.id && visibleAgent(a));
    const seated = here.filter(a => a.state === 'MEETING').length;
    el('activity').textContent = (z.type === 'meeting' ? seated + ' / 8 toplantı koltuğu' : z.manager)
      + ' · ' + here.length + ' görünür ajan · ' + reading;
    el('inspector-panel').dataset.zone = zoneId;
    if (shouldFly) {openDetail(); pushLog(z.name + ' seçildi.');}
    selectedZoneId = z.id;

    el('insp-dot').style.background = z.color;
    el('insp-title').textContent = z.name;
    el('insp-sub').textContent = `${z.badge} · ${z.color.toUpperCase()}`;
    el('insp-runs').textContent = z.runs ?? '—';
    el('insp-backlog').textContent = z.backlog ?? '—';
    el('insp-slo').textContent = z.slo ?? '—';
    el('insp-pending').textContent = z.pending ?? '—';
    el('insp-backlog').style.color = heatmapActive ? getHeatColorHex(z.backlog) : '';
    el('insp-backlog').title = z.backlog == null ? 'Veri yok' : z.backlog >= 9 ? 'Yüksek' : z.backlog >= 4 ? 'Orta' : 'Düşük';
    el('insp-arch').textContent = z.arch;
    el('insp-furn').textContent = z.furn;
    el('insp-kpi').textContent = z.kpi;
    el('insp-adj').textContent = z.adj;

    const ap = APPROVALS.find(a => a.zoneId === z.id && a.status === 'pending');
    const apCard = el('approval-card');
    if (ap) {
      apCard.classList.remove('hidden');
      el('ap-id').textContent = ap.id;
      el('ap-title').textContent = ap.title;
      el('ap-detail').textContent = ap.detail;
    } else {
      apCard.classList.add('hidden');
    }

    if (shouldFly) {
      flyTo(z.x, z.z, z.type === 'core' ? 54 : 58, currentMode === 'top' ? 0.14 : 0.82);
    }
  }

  function setVisualMode(mode) {
    currentMode = mode;
    el('btn-mode-atelier').classList.toggle('active', mode === 'atelier');
    el('btn-mode-cyber').classList.toggle('active', mode === 'cyber');
    el('btn-mode-top').classList.toggle('active', mode === 'top');

    const isCyber = mode === 'cyber';
    document.body.classList.toggle('light-mode', !isCyber);

    const bgHex = isCyber ? 0x090f1d : 0xeef2f6;
    scene.background.setHex(bgHex);
    scene.fog.color.setHex(bgHex);
    baseSlab.material.color.setHex(isCyber ? 0x0f172a : 0xe2e8f0);
    ringFloor.material.color.setHex(isCyber ? 0x1e293b : 0xf8fafc);
    atriumCourt.material.color.setHex(isCyber ? 0x064e3b : 0xa7f3d0);
    hemiLight.intensity = 1.65 * (isCyber ? 0.43 : 0.89);
    sunLight.intensity = 1.92 * (isCyber ? 0.38 : 0.91);
    atriumGlow.intensity = isCyber ? 1.45 : 0.72;

    floorMaterials.forEach(item => {
      item.mat.color.copy(isCyber ? item.accentColor.clone().lerp(new THREE.Color(0x0f172a), 0.72) : item.baseColor);
    });
    if (heatmapActive) applyHeatmapVisuals();

    if (mode === 'top') {
      camState.desiredPhi = .001;
      camState.desiredTheta = 0;
    } else if (camState.desiredPhi < 0.3) {
      camState.desiredPhi = .92;
      camState.desiredTheta = .42;
    }
  }

  for (const btn of document.querySelectorAll('button.pill-btn')) {
    const reflect = () => btn.setAttribute('aria-pressed', String(btn.classList.contains('active')));
    if (btn.classList.contains('wing-btn') || /btn-(mode-|zoom-|flows|heatmap|pause)/.test(btn.id)) {
      reflect();
      new window.MutationObserver(reflect).observe(btn, {attributes: true, attributeFilter: ['class']});
    }
  }
  el('btn-mode-atelier').addEventListener('click', () => setVisualMode('atelier'));
  el('btn-mode-cyber').addEventListener('click', () => setVisualMode('cyber'));
  el('btn-mode-top').addEventListener('click', () => setVisualMode('top'));

  el('btn-zoom-company').addEventListener('click', overview);
  el('btn-zoom-dept').addEventListener('click', () => {
    const z = ZONES.find(i => i.id === selectedZoneId) || ZONES[0];
    flyTo(z.x, z.z, 62, currentMode === 'top' ? 0.14 : 0.85);
  });
  el('btn-zoom-desk').addEventListener('click', () => {
    const z = selectedAgent?.pos ?? byZone.get(selectedZoneId);
    flyTo(z.x, z.z, 28, currentMode === 'top' ? 0.14 : 0.68);
  });
  el('btn-toggle-insp').addEventListener('click', () => {
    const hidden = el('insp-body').classList.toggle('hidden');
    el('btn-toggle-insp').setAttribute('aria-expanded', String(!hidden));
    el('btn-toggle-insp').textContent = hidden ? '+' : '−';
  });
  el('btn-fly-desk').addEventListener('click', () => {
    const z = selectedAgent?.pos ?? byZone.get(selectedZoneId);
    flyTo(z.x, z.z, 28, currentMode === 'top' ? 0.14 : 0.68);
  });

  function syncFlowsLayer(on) {
    showFlows = on;
    flowGroup.visible = showFlows;
    flowPulses.forEach(p => {p.mesh.visible = p.line.visible = matchesWing(p.a, activeWingFilter) && matchesWing(p.b, activeWingFilter);});
    el('btn-flows').classList.toggle('active', showFlows);
    el('lyr-flows').checked = showFlows;
  }

  el('btn-flows').addEventListener('click', () => syncFlowsLayer(!showFlows));
  el('btn-heatmap').addEventListener('click', () => {
    heatmapActive = !heatmapActive;
    applyHeatmapVisuals();
    pushLog(heatmapActive ? 'Isı haritası açıldı: departman bazlı bekleyen iş yoğunluğu gösteriliyor.' : 'Isı haritası kapatıldı: departman renk kimliğine dönüldü.');
  });

  el('lyr-glass').addEventListener('change', e => {
    const vis = e.target.checked;
    glassWallObjects.forEach(obj => {obj.visible = vis;});
  });
  el('lyr-kpi').addEventListener('change', e => {
    const vis = e.target.checked;
    kpiScreenObjects.forEach(obj => {obj.visible = vis;});
  });
  el('lyr-flows').addEventListener('change', e => syncFlowsLayer(e.target.checked));
  el('lyr-agents').addEventListener('change', e => {
    showAgentsLayer = e.target.checked;
    if (!showAgentsLayer) clearAgent();
    clearSearch();
    updateStateCounters();
    selectZone(selectedZoneId, false);
    if (!showAgentsLayer) {
      articulatedGroup.visible = false;
      instTorsos.visible = false;
      instHeads.visible = false;
      instRings.visible = false;
    } else {
      instTorsos.visible = true;
      instHeads.visible = true;
      instRings.visible = true;
    }
  });
  el('lyr-atrium').addEventListener('change', e => {
    const vis = e.target.checked;
    skylightGroup.visible = vis;
    atriumFoliageGroup.visible = vis;
  });
  el('lyr-heatmap').addEventListener('change', e => {
    heatmapActive = e.target.checked;
    applyHeatmapVisuals();
  });

  el('btn-scale').addEventListener('click', e => {
    scalePresetIdx = (scalePresetIdx + 1) % scalePresets.length;
    const count = scalePresets[scalePresetIdx];
    clearAgent();
    if (company) return;
    buildAgents(count);
    approvalCursor = 0;
    clearSearch();
    selectZone(selectedZoneId, false);
    e.currentTarget.textContent = `${count} Ajan`;
    pushLog(`Ölçek testi: ${count} ajan (InstancedMesh + 3-kademeli LOD) aktif.`);
  });

  el('btn-pause').addEventListener('click', e => {
    isPaused = !isPaused;
    e.currentTarget.textContent = isPaused ? 'Devam et' : 'Duraklat';
    e.currentTarget.classList.toggle('active', isPaused);
  });

  let approvalCursor = 0;
  el('btn-approvals').addEventListener('click', () => {
    if (company) return;
    const pending = pendingInScope();
    if (pending.length === 0) {
      const errAg = agents.find(a => visibleAgent(a) && a.state === 'ERROR');
      if (errAg) {selectAgent(errAg); return;}
      pushLog('Bu kapsamda görüntülenecek başka talep yok.');
      return;
    }
    const ap = pending[approvalCursor % pending.length];
    approvalCursor++;
    el('insp-body').classList.remove('hidden');
    el('btn-toggle-insp').textContent = '−';
    clearAgent();
    openDetail();
    const owner = agents.find(a => a.approvalId === ap.id && visibleAgent(a));
    if (owner) {selectedAgent = owner; renderAgentCard(owner);}
    selectZone(ap.zoneId, false);
    const z = ZONES.find(item => item.id === ap.zoneId);
    if (z) flyTo(z.x, z.z, 36, 0.74);
  });

  document.querySelectorAll('.wing-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      activeWingFilter = btn.dataset.wing;
      document.querySelectorAll('.wing-btn').forEach(b => b.classList.toggle('active', b === btn));
      clearAgent();
      clearSearch();
      closePanels();
      approvalCursor = 0;
      syncScope();
      selectZone(matchesWing(byZone.get(selectedZoneId), activeWingFilter) ? selectedZoneId :
        ZONES.find(z => z.wing === activeWingFilter)?.id ?? 'ceo', false);
      pushLog('Kanat · ' + btn.textContent.trim());
      if (activeWingFilter === 'all') return overview();
      const wingCam = {all: [0, 0, 158], core: [0, 0, 56], north: [0, -34, 78], west: [-54, 0, 82], east: [54, 0, 82], south: [0, 34, 78]}[activeWingFilter] || [0, 0, 158];
      flyTo(wingCam[0], wingCam[1], wingCam[2], currentMode === 'top' ? 0.14 : 0.88);
    });
  });

  const searchInput = el('search-input');
  const searchResults = el('search-results');

  function clearSearch() {
    searchInput.value = '';
    searchResults.replaceChildren();
    searchResults.classList.add('hidden');
  }
  searchInput.addEventListener('keydown', event => {
    if (event.key === 'Enter') searchResults.querySelector('button')?.click();
  });
  searchInput.addEventListener('input', () => {
    const q = normalize(searchInput.value.trim());
    if (!q) return clearSearch();
    const matches = values => values.some(v => normalize(v).includes(q));
    const zMatches = ZONES.filter(z => matchesWing(z, activeWingFilter) && matches([z.id, z.name, z.short, z.wing, z.badge, z.manager]));
    const aMatches = agents.filter(a => visibleAgent(a) && matches([a.id, a.name, a.state, a.task, a.runId, a.roleLabel, a.routeLabel, STATE_META[a.state]?.label]))
      .sort((a, b) => Number(normalize(b.id) === q) - Number(normalize(a.id) === q));
    searchResults.replaceChildren();
    if (!zMatches.length && !aMatches.length) {
      searchResults.innerHTML = '<div class="text-xs sub-text px-2.5 py-2">Eşleşme bulunamadı</div>';
    } else {
      zMatches.forEach(m => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'w-full text-left px-2.5 py-1.5 rounded-lg hover:bg-sky-500/20 flex items-center gap-2 text-xs';
        b.innerHTML = `<span style="width:8px;height:8px;border-radius:50%;background:${m.color};display:inline-block;"></span><span class="font-medium truncate">${m.name}</span><span class="text-[10px] sub-text ml-auto">${m.badge.split(' · ')[0]}</span>`;
        b.addEventListener('click', () => {
          selectZone(m.id, true);
          searchResults.classList.add('hidden');
          searchInput.value = '';
        });
        searchResults.appendChild(b);
      });
      aMatches.forEach(ag => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'w-full text-left px-2.5 py-1.5 rounded-lg hover:bg-sky-500/20 flex items-center gap-2 text-xs';
        const dot = document.createElement('span');
        dot.style.cssText = 'width:8px;height:8px;border-radius:2px;background:' + ag.color;
        const name = document.createElement('span');
        name.className = 'font-medium truncate';
        name.textContent = ag.name;
        const state = document.createElement('span');
        state.className = 'text-[10px] sub-text ml-auto';
        state.textContent = ag.state;
        b.append(dot, name, state);
        b.dataset.agentId = ag.id;
        b.addEventListener('click', () => {
          selectAgent(ag);
          searchResults.classList.add('hidden');
          searchInput.value = '';
        });
        searchResults.appendChild(b);
      });
    }
    searchResults.classList.remove('hidden');
  });

  document.addEventListener('click', e => {
    if (!searchInput.contains(e.target) && !searchResults.contains(e.target)) searchResults.classList.add('hidden');
  });

  const timer = window.setInterval(() => {
    if (isPaused || company || document.hidden) return;
    for (let i = 0; i < 4; i++) {
      const pick = kpiScreens[Math.floor(Math.random() * kpiScreens.length)];
      if (pick) drawKpiScreen(pick);
    }
  }, 1200);

  // =========================================================================
  // 11. ANIMATION LOOP (SEPARATION STEERING + ARTICULATED + INSTANCED LOD)
  // =========================================================================
  const clock = new THREE.Clock();
  let fpsFrames = 0;
  let fpsLast = performance.now();

  let elapsed = 0, animation = 0, stopped = false;
  function animate() {
    if (stopped) return;
    animation = window.requestAnimationFrame(animate);
    const dt = Math.min(clock.getDelta(), 0.05);
    if (!isPaused) elapsed += dt;

    fpsFrames++;
    const now = performance.now();
    if (now - fpsLast >= 600) {
      const fps = Math.round((fpsFrames * 1000) / (now - fpsLast));
      el('hud-fps').textContent = `${fps} FPS`;
      fpsFrames = 0;
      fpsLast = now;
    }

    const panSpeed = camState.radius * 0.65 * dt;
    if (pressedKeys.KeyW || pressedKeys.ArrowUp) {stopFollowAgent(); camState.desiredTarget.x -= Math.sin(camState.theta) * panSpeed; camState.desiredTarget.z -= Math.cos(camState.theta) * panSpeed;}
    if (pressedKeys.KeyS || pressedKeys.ArrowDown) {stopFollowAgent(); camState.desiredTarget.x += Math.sin(camState.theta) * panSpeed; camState.desiredTarget.z += Math.cos(camState.theta) * panSpeed;}
    if (pressedKeys.KeyA || pressedKeys.ArrowLeft) {stopFollowAgent(); camState.desiredTarget.x -= Math.cos(camState.theta) * panSpeed; camState.desiredTarget.z += Math.sin(camState.theta) * panSpeed;}
    if (pressedKeys.KeyD || pressedKeys.ArrowRight) {stopFollowAgent(); camState.desiredTarget.x += Math.cos(camState.theta) * panSpeed; camState.desiredTarget.z -= Math.sin(camState.theta) * panSpeed;}
    camState.desiredTarget.x = Math.max(-72, Math.min(72, camState.desiredTarget.x));
    camState.desiredTarget.z = Math.max(-50, Math.min(50, camState.desiredTarget.z));

    if (followedAgent) camState.desiredTarget.set(followedAgent.pos.x, 0, followedAgent.pos.z);

    const damp = reduced.matches ? 1 : 1 - Math.exp(-7.5 * dt);
    camState.target.lerp(camState.desiredTarget, damp);
    camState.radius += (camState.desiredRadius - camState.radius) * damp;
    camState.theta += (camState.desiredTheta - camState.theta) * damp;
    camState.phi += (camState.desiredPhi - camState.phi) * damp;
    updateCameraImmediate();

    scene.fog.density = Math.min(.002, .32 / camState.radius);
    const useFullInstanced = camState.radius > 102; // LOD 1 switches all agents to lightweight InstancedMesh
    articulatedGroup.visible = showAgentsLayer && !useFullInstanced;

    skylightGroup.visible = el('lyr-atrium').checked && currentMode !== 'top' && camState.radius > 48;
    if (!isPaused) {
      waterMat.emissiveIntensity = 0.14 + Math.sin(elapsed * 2.1) * 0.05;
      if (heatmapActive) {
        heatmapOverlays.forEach((h, idx) => {
          h.mat.opacity = 0.26 + Math.sin(elapsed * 2.2 + idx * 0.5) * 0.08;
        });
      }
      zoneGroups.ceo.children.forEach(c => {
        if (c.userData.spin) {c.rotation.y += dt * 0.9; c.rotation.x += dt * 0.35;}
      });

      if (showFlows) {
        flowPulses.forEach(p => {
          p.t = (p.t + p.speed * dt) % 1;
          p.curve.getPoint(p.t, p.mesh.position);
        });
      }

    }
    agents.forEach(a => {
      if (a.mesh) a.mesh.visible = visibleAgent(a);
      if (!isPaused && a.state === 'HANDOFF' && a.pathPts) {
        const targetPt = a.pathPts[a.pathIdx];
        let dx = targetPt.x - a.pos.x;
        let dz = targetPt.z - a.pos.z;
        const dist = Math.hypot(dx, dz);

        if (dist < .15) {
          if (a.forward) {
            if (a.pathIdx < a.pathPts.length - 1) a.pathIdx++;
            else {a.forward = false; a.pathIdx--;}
          } else {
            if (a.pathIdx > 0) a.pathIdx--;
            else {a.forward = true; a.pathIdx++;}
          }
        } else {
          // Keep the feet on the clear centreline even when multiple packets share a path.
          const vx = dx / dist * a.speed, vz = dz / dist * a.speed;
          const step = Math.min(dt, dist / a.speed);
          a.pos.x += vx * step;
          a.pos.z += vz * step;
          a.rotY = Math.atan2(vx, vz);
          a.pos.y = 0.14 + Math.abs(Math.sin(elapsed * 7.5 + a.phase)) * 0.1;
        }
      }

      // Animate articulated limbs for hero agents when visible
      if (a.isHero && a.mesh && !useFullInstanced) {
        a.mesh.position.copy(a.pos);
        a.mesh.rotation.y = a.rotY;
        const ud = a.mesh.userData;

        if (a.state === 'HANDOFF') {
          const swing = Math.sin(elapsed * 8.5 + a.phase) * 0.65;
          ud.leftLeg.rotation.x = swing;
          ud.rightLeg.rotation.x = -swing;
          ud.leftArm.rotation.x = -0.45 + swing * 0.25;
          ud.rightArm.rotation.x = -0.45 - swing * 0.25;
        } else if (!a.standing && (a.state === 'RUNNING' || a.state === 'MEETING')) {
          // Seated typing / meeting posture
          ud.leftLeg.rotation.x = -1.1;
          ud.rightLeg.rotation.x = -1.1;
          const typeOsc = Math.sin(elapsed * 10 + a.phase) * 0.14;
          ud.leftArm.rotation.x = -0.95 + typeOsc;
          ud.rightArm.rotation.x = -0.95 - typeOsc;
          a.mesh.position.y = a.pos.y - 0.14;
        } else {
          ud.leftLeg.rotation.x = 0;
          ud.rightLeg.rotation.x = 0;
          ud.leftArm.rotation.x = 0;
          ud.rightArm.rotation.x = 0;
        }

        if (ud.beacon && ud.beacon.visible) {
          ud.beacon.rotation.y += (isPaused ? 0 : dt) * 2.8;
          ud.beacon.position.y = 2.46 + Math.sin(elapsed * 4.5 + a.phase) * 0.22;
        }
      }
    });

    // Sync InstancedMesh matrices for crowd agents (and all agents at LOD 1)
    let instCount = 0;
    for (let i = 0; i < agents.length; i++) {
      const a = agents[i];

      if (!visibleAgent(a) || (!useFullInstanced && a.isHero)) continue;
      instanceAgents[instCount] = a;

      dummyObj.position.set(a.pos.x, a.pos.y + 0.72, a.pos.z);
      dummyObj.rotation.set(0, a.rotY, 0);
      dummyObj.scale.set(1, 1, 1);
      dummyObj.updateMatrix();
      instTorsos.setMatrixAt(instCount, dummyObj.matrix);

      dummyObj.position.set(a.pos.x, a.pos.y + 1.48, a.pos.z);
      dummyObj.updateMatrix();
      instHeads.setMatrixAt(instCount, dummyObj.matrix);

      dummyObj.position.set(a.pos.x, a.pos.y + 0.08, a.pos.z);
      dummyObj.rotation.set(0, 0, 0);
      dummyObj.scale.setScalar(a.state === 'APPROVAL_PENDING' || a.state === 'ERROR' ? 1.45 : 1.0);
      dummyObj.updateMatrix();
      instRings.setMatrixAt(instCount, dummyObj.matrix);

      tmpColor.set(a.color);
      instTorsos.setColorAt(instCount, tmpColor);

      const ringHex = a.state === 'RUNNING' ? a.color : STATE_META[a.state]?.color ?? a.color;
      tmpColor.set(ringHex);
      instRings.setColorAt(instCount, tmpColor);
      instCount++;
    }

    instTorsos.count = instCount;
    instHeads.count = instCount;
    instRings.count = instCount;
    instTorsos.instanceMatrix.needsUpdate = true;
    instHeads.instanceMatrix.needsUpdate = true;
    instRings.instanceMatrix.needsUpdate = true;
    if (instTorsos.instanceColor) instTorsos.instanceColor.needsUpdate = true;
    if (instRings.instanceColor) instRings.instanceColor.needsUpdate = true;

    instanceAgents.length = instCount;
    for (const batch of [instTorsos, instHeads, instRings]) batch.boundingSphere = null;
    if (flat) drawFlatPlan();
    else renderer.render(scene, camera);
    updateSemanticLabels();
    drawMinimap();
  }

  function syncViewportSize() {
    const w = Math.max(1, container.clientWidth || window.innerWidth);
    const h = Math.max(1, container.clientHeight || window.innerHeight);
    camera.aspect = w / h;
    const inset = wide() ? 65 : 0;
    camera.setViewOffset(w, h, inset, 0, w, h);
    scene.fog.density = Math.min(.002, .34 / Math.max(1, camState.radius));
    camera.updateProjectionMatrix();
    renderer?.setSize(w, h, false);
    fallback.width = w;
    fallback.height = h;
    panelTop = document.querySelector('header').getBoundingClientRect().bottom + 8;
    document.body.style.setProperty('--panel-top', panelTop + 'px');
    if (camState.desiredRadius > 96) overview(true);
  }
  const wide = () => window.innerWidth > 1190 && window.innerHeight > 690;
  function overview(immediate = false) {
    const top = currentMode === 'top';
    const aspect = (window.innerWidth - (wide() ? 540 : 14)) / window.innerHeight;
    const radius = Math.max(top ? 168 : 201, (top ? 197 : 248) / aspect + 8);
    camState.desiredTheta = top ? 0 : .42;
    flyTo(0, 0, radius, top ? .001 : .92);
    if (immediate === true) {
      camState.radius = radius;
      camState.phi = camState.desiredPhi;
      camState.theta = camState.desiredTheta;
      updateCameraImmediate();
    }
  }
  function navigateMap(x, z) {
    const zone = ZONES.find(r => matchesWing(r, activeWingFilter) && Math.abs(r.x - x) <= r.w / 2 && Math.abs(r.z - z) <= r.d / 2);
    if (zone) selectZone(zone.id, true);
    else {
      flyTo(x, z, Math.min(camState.desiredRadius, 68));
      pushLog('Haritada kamera taşındı.');
    }
  }
  function clearAgent() {
    stopFollowAgent();
    selectedAgent = null;
    el('agent-card').classList.add('hidden');
    delete el('agent-card').dataset.agentId;
  }
  function panel(id, on) {
    el(id).classList.toggle('open', on);
    el(id === 'tools' ? 'tools-open' : 'inspect-open').setAttribute('aria-expanded', String(on));
  }
  function closePanels() {panel('tools', false); panel('inspector-panel', false);}
  function openDetail() {
    closePanels();
    panel('inspector-panel', true);
    el('inspector-panel').scrollTop = 0;
    el('insp-body').classList.remove('hidden');
    el('btn-toggle-insp').textContent = '−';
    el('btn-toggle-insp').setAttribute('aria-expanded', 'true');
  }
  el('close-detail').onclick = closePanels;
  el('tools-open').onclick = () => {
    const show = !el('tools').classList.contains('open');
    closePanels();
    panel('tools', show);
  };
  el('inspect-open').onclick = () => el('inspector-panel').classList.contains('open') ? closePanels() : openDetail();
  el('map-go').onchange = e => {
    if (e.target.value) selectZone(e.target.value, true);
    e.target.value = '';
  };
  el('btn-follow-agent').addEventListener('click', () => {
    if (followedAgent) {closePanels(); el('btn-follow-agent').textContent = 'Takibi durdur';}
  });
  function syncScope() {
    el('rooms').replaceChildren();
    const select = el('map-go');
    select.replaceChildren(new window.Option('Tıkla ve git', ''));
    for (const z of ZONES) {
      zoneGroups[z.id].visible = matchesWing(z, activeWingFilter);
      if (!zoneGroups[z.id].visible) continue;
      const button = document.createElement('button');
      button.textContent = z.name;
      button.onclick = () => selectZone(z.id, true);
      el('rooms').append(button);
      select.add(new window.Option(z.short, z.id));
    }
    updateStateCounters();
    refreshApprovalCounter();
    syncFlowsLayer(showFlows);
  }

  // A WebGL failure preserves filters, camera, selection and the inspection actions.
  function enableFlatPlan() {
    if (stopped) return;
    flat = true;
    fallback.hidden = false;
    fallback.style.display = 'block';
    setVisualMode('top');
    for (const id of ['btn-mode-atelier', 'btn-mode-cyber', 'lyr-kpi', 'lyr-atrium', 'lyr-glass']) {
      el(id).disabled = true;
      el(id).style.opacity = '.52';
    }
    el('source').textContent += ' · 2D yedek';
    pushLog('WebGL kullanılamıyor. Etkileşimli 2D plan açık.');
  }
  const unit = () => fallback.height / (camState.radius * .76);
  function flatPixels(x, z) {
    return [fallback.width / 2 + (x - camState.target.x) * unit(), fallback.height / 2 + (z - camState.target.z) * unit()];
  }
  function flatPoint(x, y) {
    return {x: camState.target.x + (x - fallback.width / 2) / unit(), z: camState.target.z + (y - fallback.height / 2) / unit()};
  }
  function drawFlatPlan() {
    const ctx = fallback.getContext('2d');
    ctx.fillStyle = '#eaf1f7';
    ctx.fillRect(0, 0, fallback.width, fallback.height);
    for (const r of ZONES) {
      if (!matchesWing(r, activeWingFilter)) continue;
      const [x, y] = flatPixels(r.x - r.w / 2, r.z - r.d / 2);
      const color = heatmapActive ? getHeatColorHex(r.backlog) : r.color;
      ctx.fillStyle = color + '60';
      ctx.fillRect(x, y, r.w * unit(), r.d * unit());
      ctx.strokeStyle = selectedZoneId === r.id ? '#0f172a' : color;
      ctx.strokeRect(x, y, r.w * unit(), r.d * unit());
    }
    if (showFlows) for (const p of flowPulses) {
      if (!p.line.visible) continue;
      ctx.strokeStyle = p.a.color;
      ctx.beginPath();
      ctx.moveTo(...flatPixels(p.a.x, p.a.z));
      ctx.lineTo(...flatPixels(p.b.x, p.b.z));
      ctx.stroke();
    }
    for (const a of agents.filter(visibleAgent)) {
      ctx.fillStyle = STATE_META[a.state]?.color ?? '#475569';
      ctx.beginPath();
      ctx.arc(...flatPixels(a.pos.x, a.pos.z), Math.max(3, unit() * .45), 0, 2 * Math.PI);
      ctx.fill();
      ctx.strokeStyle = '#334155';
      ctx.stroke();
    }
  }

  let panelTop = 0;
  function updateCompany(snapshot) {
    clearAgent();
    clearSearch();
    reading = snapshot.label;
    occupants = snapshot.agents.slice(0, MAX_AGENTS);
    if (snapshot.agents.length > MAX_AGENTS) reading += ' · İlk ' + MAX_AGENTS + '/' + snapshot.agents.length;
    el('source').textContent = reading + (flat ? ' · 2D yedek' : '');
    for (const z of ZONES) {
      const data = snapshot.metrics[z.id];
      z.backlog = data?.backlog ?? null;
      z.slo = data?.slo ?? null;
      z.pending = data?.pending ?? null;
      z.runs = data?.runs ?? null;
    }
    buildAgents(occupants.length);
    el('btn-scale').textContent = occupants.length + ' Ajan';
    for (const screen of kpiScreens) drawKpiScreen(screen);
    applyHeatmapVisuals();
    syncScope();
    selectZone(selectedZoneId, false);
    pushLog(reading);
  }
  el('source').textContent = reading;
  for (const button of document.querySelectorAll('#btn-ap-approve,#btn-ap-reject,#btn-retry-agent')) {
    button.title = 'Sadece yerel örneği değiştirir';
  }
  if (company) {
    el('switch-source').textContent = 'Örnek HQ';
    el('switch-source').href = '/office?preview=atrium3d';
    const refresh = document.createElement('a');
    refresh.textContent = 'Şirket verisini yenile';
    refresh.href = '/office?view=company';
    refresh.target = '_top';
    refresh.className = el('switch-source').className;
    el('switch-source').before(refresh);
    el('btn-scale').textContent = '— Ajan';
    for (const id of ['btn-scale', 'btn-flows', 'lyr-flows', 'btn-approvals']) {
      el(id).disabled = true;
      el(id).style.opacity = '.55';
    }
    el('approval-count-label').textContent = 'Onay —';
    el('btn-approvals').style.display = 'none';
    el('btn-flows').title = 'Şirket akış verisi paylaşılmadı';
  }
  if (isPaused) {
    el('btn-pause').textContent = 'Devam et';
    el('btn-pause').classList.add('active');
  }
  syncScope();
  setVisualMode('atelier');
  selectZone('ceo', false);
  pushLog(company ? reading : '50 ajan · 18 departman · 4 toplantı odası · 3 onay bekliyor');
  if (flat) enableFlatPlan();
  const observer = new window.ResizeObserver(syncViewportSize);
  observer.observe(container);
  observer.observe(document.querySelector('header'));
  window.addEventListener('resize', syncViewportSize);
  syncViewportSize();
  animate();
  return {
    updateCompany,
    dispose() {
      stopped = true;
      observer.disconnect();
      window.clearInterval(timer);
      window.cancelAnimationFrame(animation);
      disposeObjects(scene);
      sunLight.shadow.dispose();
      renderer?.dispose();
      renderer?.forceContextLoss();
    }
  };
}
