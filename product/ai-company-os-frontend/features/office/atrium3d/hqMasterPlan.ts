import type {Office3DAgent, Office3DFloorLayer, Office3DRoom, Office3DStation} from '../office3dEngine';

export type HqWingId = 'core' | 'north' | 'west' | 'east' | 'south';
export type HqWingFilter = 'all' | HqWingId;
export type HqScalePreset = 8 | 50 | 267;

export type HqZoneDefinition = {
  id: string;
  wing: HqWingId;
  name: string;
  targetColor: string;
  catalogKey: string;
  catalogCode: string;
  catalogColor: string;
  roleCapacity: number;
  roomType: string;
  furnitureSpec: string;
  kpiSpec: string;
  x: number;
  y: number;
  w: number;
  h: number;
};

export type HqHandoffLink = {
  id: string;
  fromZoneId: string;
  toZoneId: string;
  label: string;
  isSyntheticSample: boolean;
};

export const HQ_BOUNDS_WIDTH = 26;
export const HQ_BOUNDS_HEIGHT = 18;

/**
 * Canonical 23-Zone Single-Plane HQ Master Plan (Bolgeler.csv + ATRIUM-UI-20261226).
 * Core (5) + North (5) + West (5) + East (4) + South (4) = 23 zones, 267 catalog roles.
 */
export const HQ_ZONES_23: readonly HqZoneDefinition[] = [
  // CORE (5)
  {
    id: 'ceo',
    wing: 'core',
    name: 'CEO & Orchestrator',
    targetColor: '#75d9d0',
    catalogKey: '',
    catalogCode: 'orchestration',
    catalogColor: '#f59e0b',
    roleCapacity: 0,
    roomType: 'CONTROL_HUB',
    furnitureSpec: 'Yarım daire komuta konsolu, insan CEO onay masası, 4 yönlü cam korkuluklu köprüler.',
    kpiSpec: 'Global run kuyruğu, insan onayı bekleyen istisnalar, şirket SLO nabzı.',
    x: 10.6,
    y: 7.4,
    w: 4.8,
    h: 3.2,
  },
  {
    id: 'mtg_nw',
    wing: 'core',
    name: 'Mimari & Proje Odası',
    targetColor: '#85b5ff',
    catalogKey: '',
    catalogCode: '',
    catalogColor: '',
    roleCapacity: 0,
    roomType: 'BRIEFING',
    furnitureSpec: 'Uzun sprint konferans masası, 8 sandalye, duvar beyaz tahtası.',
    kpiSpec: 'Aktif sprint burndown, mimari karar ve blokaj listesi.',
    x: 6.0,
    y: 4.6,
    w: 3.8,
    h: 2.4,
  },
  {
    id: 'mtg_ne',
    wing: 'core',
    name: 'Büyüme & Lansman Salonu',
    targetColor: '#f0c780',
    catalogKey: '',
    catalogCode: '',
    catalogColor: '',
    roleCapacity: 0,
    roomType: 'BRIEFING',
    furnitureSpec: 'Geniş sunum masası, dev KPI projeksiyon duvarı, brifing koltukları.',
    kpiSpec: 'Lansman takvimi, QA geçiş oranı ve kampanya hazırlığı.',
    x: 16.2,
    y: 4.6,
    w: 3.8,
    h: 2.4,
  },
  {
    id: 'mtg_sw',
    wing: 'core',
    name: 'İnovasyon & Lab Odası',
    targetColor: '#a78bfa',
    catalogKey: '',
    catalogCode: '',
    catalogColor: '',
    roleCapacity: 0,
    roomType: 'BRIEFING',
    furnitureSpec: 'Modüler deney tezgâhları, 3D/harita projeksiyon masası.',
    kpiSpec: 'Prototip benchmark, sahne FPS ve model gecikme ölçümleri.',
    x: 6.0,
    y: 11.0,
    w: 3.8,
    h: 2.4,
  },
  {
    id: 'mtg_se',
    wing: 'core',
    name: 'Kurul & Denetim Salonu',
    targetColor: '#6ee7b7',
    catalogKey: '',
    catalogCode: '',
    catalogColor: '',
    roleCapacity: 0,
    roomType: 'BRIEFING',
    furnitureSpec: 'Oval kurul masası, çift duvar denetim ekranı.',
    kpiSpec: 'Bütçe/maliyet özeti, politika ihlal ve SLA denetimi.',
    x: 16.2,
    y: 11.0,
    w: 3.8,
    h: 2.4,
  },

  // NORTH WING (5)
  {
    id: 'product',
    wing: 'north',
    name: 'Product',
    targetColor: '#60a5fa',
    catalogKey: 'dept-product',
    catalogCode: 'product',
    catalogColor: '#8b5cf6',
    roleCapacity: 16,
    roomType: 'WORK',
    furnitureSpec: 'Yol haritası çalışma adaları + arka köşede camlı Product Müdür odası.',
    kpiSpec: 'Özellik teslim hızı, kapsam onayları ve backlog sağlığı.',
    x: 0.5,
    y: 0.5,
    w: 4.8,
    h: 3.4,
  },
  {
    id: 'design',
    wing: 'north',
    name: 'Design',
    targetColor: '#f472b6',
    catalogKey: 'dept-design',
    catalogCode: 'design',
    catalogColor: '#f43f5e',
    roleCapacity: 10,
    roomType: 'WORK',
    furnitureSpec: 'Çizim masaları, moodboard duvarı + camlı Design Müdür odası.',
    kpiSpec: 'Tasarım sistemi uyumu, açık UI inceleme ve revizyon süresi.',
    x: 5.55,
    y: 0.5,
    w: 4.8,
    h: 3.4,
  },
  {
    id: 'engineering',
    wing: 'north',
    name: 'Engineering',
    targetColor: '#c3a7f9',
    catalogKey: 'dept-engineering',
    catalogCode: 'engineering',
    catalogColor: '#06b6d4',
    roleCapacity: 65,
    roomType: 'WORK',
    furnitureSpec: 'Çift monitörlü kodlama adaları, test sunucu rafı + Engineering Müdür odası.',
    kpiSpec: 'CI/CD build sağlığı, açık PR ve aktif kod run sayısı.',
    x: 10.6,
    y: 0.5,
    w: 4.8,
    h: 3.4,
  },
  {
    id: 'testing',
    wing: 'north',
    name: 'Testing (QA)',
    targetColor: '#f0c780',
    catalogKey: 'dept-testing',
    catalogCode: 'testing',
    catalogColor: '#10b981',
    roleCapacity: 14,
    roomType: 'VERIFICATION',
    furnitureSpec: 'Doğrulama istasyonları + bağımsız camlı QA Müdür odası.',
    kpiSpec: 'Test geçme oranı, açık hata ve QA kanıt doğrulama kuyruğu.',
    x: 15.65,
    y: 0.5,
    w: 4.8,
    h: 3.4,
  },
  {
    id: 'pm',
    wing: 'north',
    name: 'Project Management',
    targetColor: '#fb923c',
    catalogKey: 'dept-project-management',
    catalogCode: 'project_management',
    catalogColor: '#3b82f6',
    roleCapacity: 14,
    roomType: 'WORK',
    furnitureSpec: 'Ayakta scrum masaları + köşede camlı PM Müdür odası.',
    kpiSpec: 'Kilometre taşı gecikmeleri, bağımlılık ve ekip kapasite yükü.',
    x: 20.7,
    y: 0.5,
    w: 4.8,
    h: 3.4,
  },

  // WEST WING (5)
  {
    id: 'research',
    wing: 'west',
    name: 'Research',
    targetColor: '#85b5ff',
    catalogKey: 'dept-research',
    catalogCode: 'research',
    catalogColor: '#a855f7',
    roleCapacity: 14,
    roomType: 'WORK',
    furnitureSpec: 'Geniş okuma/analiz masaları, kitaplık + camlı Research Müdür odası.',
    kpiSpec: 'Aktif kaynak taraması, sentez raporu ve doğruluk skoru.',
    x: 0.5,
    y: 4.3,
    w: 4.4,
    h: 1.72,
  },
  {
    id: 'academic',
    wing: 'west',
    name: 'Academic',
    targetColor: '#38bdf8',
    catalogKey: 'dept-academic',
    catalogCode: 'academic',
    catalogColor: '#6366f1',
    roleCapacity: 10,
    roomType: 'WORK',
    furnitureSpec: 'Arşiv rafları, çalışma bölmeleri + camlı Academic Müdür odası.',
    kpiSpec: 'Literatür derleme, referans doğrulama ve yayın takibi.',
    x: 0.5,
    y: 6.19,
    w: 4.4,
    h: 1.72,
  },
  {
    id: 'spatial',
    wing: 'west',
    name: 'Spatial Computing',
    targetColor: '#818cf8',
    catalogKey: 'dept-spatial',
    catalogCode: 'spatial_computing',
    catalogColor: '#a3e635',
    roleCapacity: 4,
    roomType: 'WORK',
    furnitureSpec: 'Açık 3D test alanı, sensör tezgâhı + camlı Spatial Müdür odası.',
    kpiSpec: 'Sahne FPS, render bütçesi ve uzamsal kalibrasyon.',
    x: 0.5,
    y: 8.08,
    w: 4.4,
    h: 1.72,
  },
  {
    id: 'gamedev',
    wing: 'west',
    name: 'Game Development',
    targetColor: '#e879f9',
    catalogKey: 'dept-game-dev',
    catalogCode: 'game_development',
    catalogColor: '#22c55e',
    roleCapacity: 6,
    roomType: 'WORK',
    furnitureSpec: 'Güçlü iş istasyonları, playtest köşesi + camlı Game Dev Müdür odası.',
    kpiSpec: 'Asset build durumu, playtest geri bildirimi ve frame süresi.',
    x: 0.5,
    y: 9.97,
    w: 4.4,
    h: 1.72,
  },
  {
    id: 'gis',
    wing: 'west',
    name: 'GIS',
    targetColor: '#2dd4bf',
    catalogKey: 'dept-gis',
    catalogCode: 'gis',
    catalogColor: '#38bdf8',
    roleCapacity: 4,
    roomType: 'WORK',
    furnitureSpec: 'Geniş ışıklı harita masası, katman monitörleri + GIS Müdür odası.',
    kpiSpec: 'Katman işleme süresi, coğrafi veri güncelliği.',
    x: 0.5,
    y: 11.86,
    w: 4.4,
    h: 1.72,
  },

  // EAST WING (4)
  {
    id: 'marketing',
    wing: 'east',
    name: 'Marketing',
    targetColor: '#fb7185',
    catalogKey: 'dept-marketing',
    catalogCode: 'marketing',
    catalogColor: '#ec4899',
    roleCapacity: 37,
    roomType: 'WORK',
    furnitureSpec: 'Beyin fırtınası adası, içerik masaları + Marketing Müdür odası.',
    kpiSpec: 'Kampanya erişimi, içerik üretim hızı ve dönüşüm.',
    x: 21.1,
    y: 4.3,
    w: 4.4,
    h: 2.18,
  },
  {
    id: 'paidmedia',
    wing: 'east',
    name: 'Paid Media',
    targetColor: '#f97316',
    catalogKey: 'dept-paid-media',
    catalogCode: 'paid_media',
    catalogColor: '#d946ef',
    roleCapacity: 9,
    roomType: 'WORK',
    furnitureSpec: 'Borsa/teklif tipi çift ekran masalar + Paid Media Müdür odası.',
    kpiSpec: 'ROAS, harcama hızı (pacing) ve CPA anomalileri.',
    x: 21.1,
    y: 6.68,
    w: 4.4,
    h: 2.18,
  },
  {
    id: 'sales',
    wing: 'east',
    name: 'Sales',
    targetColor: '#22c55e',
    catalogKey: 'dept-sales',
    catalogCode: 'sales',
    catalogColor: '#f97316',
    roleCapacity: 9,
    roomType: 'WORK',
    furnitureSpec: 'Akustik görüşme podları, hızlı etkileşim masaları + Sales Müdür odası.',
    kpiSpec: 'Pipeline hacmi, günlük kapanış ve teklif onay süresi.',
    x: 21.1,
    y: 9.06,
    w: 4.4,
    h: 2.18,
  },
  {
    id: 'support',
    wing: 'east',
    name: 'Support',
    targetColor: '#14b8a6',
    catalogKey: 'dept-support',
    catalogCode: 'support',
    catalogColor: '#14b8a6',
    roleCapacity: 6,
    roomType: 'WORK',
    furnitureSpec: 'Ergonomik destek istasyonları + camlı Support Müdür odası.',
    kpiSpec: 'İlk yanıt süresi (FRT), açık bilet ve CSAT skoru.',
    x: 21.1,
    y: 11.44,
    w: 4.4,
    h: 2.18,
  },

  // SOUTH WING (4)
  {
    id: 'security',
    wing: 'south',
    name: 'Security',
    targetColor: '#ef4444',
    catalogKey: 'dept-security',
    catalogCode: 'security',
    catalogColor: '#ef4444',
    roleCapacity: 12,
    roomType: 'VERIFICATION',
    furnitureSpec: 'Kavisli SOC izleme konsolları + izole Security Müdür odası.',
    kpiSpec: 'Politika engelleri, güvenlik uyarısı ve yetki denetimi.',
    x: 0.5,
    y: 14.1,
    w: 6.0,
    h: 3.4,
  },
  {
    id: 'finance',
    wing: 'south',
    name: 'Finance',
    targetColor: '#10b981',
    catalogKey: 'dept-finance',
    catalogCode: 'finance',
    catalogColor: '#eab308',
    roleCapacity: 5,
    roomType: 'WORK',
    furnitureSpec: 'Geniş analiz masaları, arşiv dolabı + camlı Finance Müdür odası.',
    kpiSpec: 'Model/API maliyeti, bütçe kullanımı ve ödeme onayları.',
    x: 6.83,
    y: 14.1,
    w: 6.0,
    h: 3.4,
  },
  {
    id: 'healthcare',
    wing: 'south',
    name: 'Healthcare',
    targetColor: '#06b6d4',
    catalogKey: 'dept-healthcare',
    catalogCode: 'healthcare',
    catalogColor: '#0ea5e9',
    roleCapacity: 6,
    roomType: 'WORK',
    furnitureSpec: 'Temiz hatlı modüler masalar + izole Healthcare Müdür odası.',
    kpiSpec: 'Mevzuat uyum kontrolü ve hassas veri izolasyon durumu.',
    x: 13.16,
    y: 14.1,
    w: 6.0,
    h: 3.4,
  },
  {
    id: 'specialized',
    wing: 'south',
    name: 'Specialized',
    targetColor: '#a855f7',
    catalogKey: 'dept-specialized',
    catalogCode: 'specialized',
    catalogColor: '#f59e0b',
    roleCapacity: 26,
    roomType: 'WORK',
    furnitureSpec: 'Yeniden dizilebilir proje masaları + Specialized Müdür odası.',
    kpiSpec: 'Özel görev SLA’sı ve aktif modül kullanımı.',
    x: 19.5,
    y: 14.1,
    w: 6.0,
    h: 3.4,
  },
];

export const HQ_ZONE_BY_ID: ReadonlyMap<string, HqZoneDefinition> = new Map(
  HQ_ZONES_23.map(z => [z.id, z])
);

/** 12 visual sample handoff lines (shown ONLY in synthetic preview mode; never faked as live tasks). */
export const HQ_SAMPLE_HANDOFFS_12: readonly HqHandoffLink[] = [
  {id: 'ho-1', fromZoneId: 'research', toZoneId: 'engineering', label: 'Analiz raporu → Mimari uygulama', isSyntheticSample: true},
  {id: 'ho-2', fromZoneId: 'engineering', toZoneId: 'testing', label: 'Build #418 → Bağımsız QA doğrulama', isSyntheticSample: true},
  {id: 'ho-3', fromZoneId: 'product', toZoneId: 'design', label: 'Kapsam özeti → Arayüz prototipi', isSyntheticSample: true},
  {id: 'ho-4', fromZoneId: 'design', toZoneId: 'engineering', label: 'Tasarım tokenları → Bileşen üretimi', isSyntheticSample: true},
  {id: 'ho-5', fromZoneId: 'testing', toZoneId: 'ceo', label: 'QA kanıt özeti → CEO yayın onayı', isSyntheticSample: true},
  {id: 'ho-6', fromZoneId: 'marketing', toZoneId: 'paidmedia', label: 'Kampanya kreatifleri → Medya yayını', isSyntheticSample: true},
  {id: 'ho-7', fromZoneId: 'paidmedia', toZoneId: 'sales', label: 'Nitelikli talep → Satış pipeline devri', isSyntheticSample: true},
  {id: 'ho-8', fromZoneId: 'sales', toZoneId: 'support', label: 'Yeni müşteri → Onboarding devri', isSyntheticSample: true},
  {id: 'ho-9', fromZoneId: 'security', toZoneId: 'finance', label: 'Uyum denetimi → Bütçe doğrulama', isSyntheticSample: true},
  {id: 'ho-10', fromZoneId: 'spatial', toZoneId: 'gamedev', label: '3D sahne kalibrasyonu → Playtest', isSyntheticSample: true},
  {id: 'ho-11', fromZoneId: 'gis', toZoneId: 'spatial', label: 'Mekânsal katman → 3D sahne aktarımı', isSyntheticSample: true},
  {id: 'ho-12', fromZoneId: 'pm', toZoneId: 'mtg_ne', label: 'Lansman takvimi → Brifing salonu', isSyntheticSample: true},
];

/**
 * Resolves catalog codes, room names, or legacy slugs to canonical 23-zone HQ IDs.
 * Fixes the 4 naming mismatches (pm, spatial, gamedev, paidmedia) + qa/testing mapping.
 */
export function resolveHqZoneId(raw: string | undefined | null): string {
  const s = (raw ?? '').trim().toLocaleLowerCase('tr-TR');
  if (!s) return 'ceo';
  if (HQ_ZONE_BY_ID.has(s)) return s;
  if (s.includes('special') || s.includes('özel uzmanlık') || s.includes('ozel uzmanlik')) return 'specialized';
  if (s.includes('project_management') || s.includes('project-management') || s.includes('proje yönetimi') || s.includes('proje yonetimi') || s === 'pm') return 'pm';
  if (s.includes('spatial') || s.includes('mekânsal') || s.includes('mekansal') || s.includes(' xr')) return 'spatial';
  if (s.includes('game') || s.includes('oyun')) return 'gamedev';
  if (s.includes('paid_media') || s.includes('paid-media') || s.includes('paidmedia') || s.includes('ücretli medya') || s.includes('ucretli medya')) return 'paidmedia';
  if (s.includes('academic') || s.includes('akademik') || s.includes('bilimsel')) return 'academic';
  if (s.includes('gis') || s.includes('coğrafi') || s.includes('cografi')) return 'gis';
  if (s.includes('qa') || s.includes('test') || s.includes('verif') || s.includes('evidence') || s.includes('kalite') || s.includes('doğrulama') || s.includes('kanıt')) return 'testing';
  if (s.includes('eng') || s.includes('mühendislik') || s.includes('muhendislik') || s.includes('backend') || s.includes('frontend') || s.includes('platform') || s.includes('arch')) return 'engineering';
  if (s.includes('research') || s.includes('araştırma') || s.includes('arastirma') || s.includes('anal')) return 'research';
  if (s.includes('product') || s.includes('ürün') || s.includes('urun')) return 'product';
  if (s.includes('design') || s.includes('tasarım') || s.includes('tasarim') || s.includes('deneyim')) return 'design';
  if (s.includes('market') || s.includes('pazarlama')) return 'marketing';
  if (s.includes('sales') || s.includes('satış') || s.includes('satis') || s.includes('gelir') || s.includes('growth')) return 'sales';
  if (s.includes('support') || s.includes('destek') || s.includes('müşteri') || s.includes('musteri') || s.includes('customer')) return 'support';
  if (s.includes('sec') || s.includes('güvenlik') || s.includes('guvenlik') || s.includes('comp') || s.includes('gov')) return 'security';
  if (s.includes('fin') || s.includes('bütçe') || s.includes('butce') || s.includes('faturalama') || s.includes('bill') || s.includes('report')) return 'finance';
  if (s.includes('health') || s.includes('sağlık') || s.includes('saglik') || s.includes('klinik')) return 'healthcare';
  if (s.includes('orch') || s.includes('orkestrat') || s.includes('koordinasyon') || s.includes('ceo') || s.includes('command')) return 'ceo';
  return 'ceo';
}

/**
 * Eksikler.csv #35 heat band thresholds:
 * 0-3 green (#10b981), 4-8 orange (#f59e0b), 9+ red (#ef4444), unknown/null slate (#64748b — never coerced to 0).
 */
export function computeHeatColorBand(pendingCount: number | null | undefined): {
  hex: string;
  num: number;
  label: string;
} {
  if (pendingCount === null || pendingCount === undefined || Number.isNaN(pendingCount)) {
    return {hex: '#64748b', num: 0x64748b, label: 'Bilinmiyor'};
  }
  if (pendingCount >= 9) {
    return {hex: '#ef4444', num: 0xef4444, label: 'Yüksek (9+)'};
  }
  if (pendingCount >= 4) {
    return {hex: '#f59e0b', num: 0xf59e0b, label: 'Orta (4–8)'};
  }
  return {hex: '#10b981', num: 0x10b981, label: 'Düşük (0–3)'};
}

export function isZoneVisibleForWing(zoneId: string, wingFilter: HqWingFilter): boolean {
  if (wingFilter === 'all') return true;
  const zone = HQ_ZONE_BY_ID.get(zoneId);
  if (!zone) return true;
  if (zone.wing === 'core') return true;
  return zone.wing === wingFilter;
}

/**
 * Builds a single unified 23-zone HQ Office3DFloorLayer from live multi-floor layers
 * (zero fabricated live agents; empty departments remain honestly empty with 0 live agents).
 * In synthetic preview mode, supports 8 / 50 / 267 scale presets without overlapping manager pods.
 */
export function buildUnifiedHqLayer(
  liveLayers: Office3DFloorLayer[],
  isSyntheticPreview: boolean,
  scalePreset: HqScalePreset = 50,
  catalogZones?: ReadonlyMap<string, string>
): Office3DFloorLayer {
  const rooms: Office3DRoom[] = HQ_ZONES_23.map(z => ({
    room_id: z.id,
    floor_id: 'hq-unified',
    name: z.name,
    room_type: z.roomType,
    department_slug: z.catalogCode || z.id,
    x: z.x,
    y: z.y,
    w: z.w,
    h: z.h,
    lifecycle: 'ACTIVE',
  }));

  const stations: Office3DStation[] = [];
  for (const z of HQ_ZONES_23) {
    if (z.roomType === 'BRIEFING') continue;
    const cols = z.w >= 4.8 ? 3 : 2;
    const rows = z.h >= 3.0 ? 2 : 1;
    let idx = 1;
    for (let r = 0; r < rows; r += 1) {
      for (let c = 0; c < cols; c += 1) {
        const sx = z.x + 0.65 + (c / (cols - 1)) * Math.max(0.8, z.w - 1.5);
        const sy = z.y + 0.72 + (rows === 1 ? 0 : (r / (rows - 1)) * Math.max(0.6, z.h - 1.45));
        stations.push({
          station_id: `hq-st-${z.id}-${idx}`,
          room_id: z.id,
          floor_id: 'hq-unified',
          station_type: 'DESK',
          anchor_x: Number(sx.toFixed(2)),
          anchor_y: Number(sy.toFixed(2)),
        });
        idx += 1;
      }
    }
  }

  const agents: Office3DAgent[] = [];
  const perZoneCounter = new Map<string, number>();

  if (!isSyntheticPreview) {
    // Map real live agents across all ACTIVE floors into their canonical HQ zones (no duplicates, no fake agents)
    const seenIds = new Set<string>();
    const liveByZone = new Map<string, Office3DAgent[]>();
    for (const fl of liveLayers) {
      for (const ag of fl.agents) {
        if (seenIds.has(ag.agent_instance_id)) continue;
        seenIds.add(ag.agent_instance_id);
        const zoneId = catalogZones?.get(ag.agent_instance_id) ?? resolveHqZoneId(
          `${ag.department_name ?? ''} ${ag.agent_instance_id ?? ''} ${ag.role ?? ''} ${ag.room_id ?? ''}`
        );
        const bucket = liveByZone.get(zoneId) ?? [];
        bucket.push(ag);
        liveByZone.set(zoneId, bucket);
      }
    }
    for (const [zoneId, zoneAgents] of liveByZone) {
      const z = HQ_ZONE_BY_ID.get(zoneId) ?? HQ_ZONES_23[0];
      const zoneStations = stations.filter(s => s.room_id === zoneId);
      const useGrid = zoneAgents.length > zoneStations.length;
      const cols = useGrid ? Math.max(2, Math.ceil(Math.sqrt((zoneAgents.length * z.w) / Math.max(0.5, z.h)))) : 1;
      const rows = useGrid ? Math.max(1, Math.ceil(zoneAgents.length / cols)) : 1;
      for (let i = 0; i < zoneAgents.length; i += 1) {
        const ag = zoneAgents[i];
        const st = zoneStations[i % Math.max(1, zoneStations.length)];
        const ax = useGrid
          ? Number((z.x + 0.22 + ((i % cols) + 0.5) * (Math.max(0.4, z.w - 0.44) / cols)).toFixed(2))
          : (st ? st.anchor_x : z.x + z.w / 2);
        const ay = useGrid
          ? Number((z.y + 0.22 + (Math.floor(i / cols) + 0.5) * (Math.max(0.4, z.h - 0.44) / rows)).toFixed(2))
          : (st ? st.anchor_y + 0.25 : z.y + z.h / 2);
        agents.push({
          ...ag,
          floor_id: 'hq-unified',
          room_id: zoneId,
          station_id: st?.station_id ?? `hq-st-${zoneId}-1`,
          department_color: z.targetColor,
          anchor_x: ax,
          anchor_y: ay,
        });
      }
      perZoneCounter.set(zoneId, zoneAgents.length);
    }
  } else {
    // Synthetic preview scale: 8, 50, or 267 (18 department managers placed first so Prototype Risk #2 never occurs)
    const deptZones = HQ_ZONES_23.filter(z => z.wing !== 'core');
    const states = ['RUNNING', 'RUNNING', 'IDLE', 'HANDOFF', 'MEETING', 'APPROVAL_PENDING', 'ERROR', 'COMPLETED'] as const;
    for (let i = 0; i < scalePreset; i += 1) {
      const z = i === 0 ? HQ_ZONES_23[0] : deptZones[(i - 1) % deptZones.length];
      const countInZone = perZoneCounter.get(z.id) ?? 0;
      perZoneCounter.set(z.id, countInZone + 1);
      const zoneStations = stations.filter(s => s.room_id === z.id);
      const st = zoneStations[countInZone % Math.max(1, zoneStations.length)];
      const isManager = i > 0 && i <= deptZones.length;
      const opState = i === 0 ? 'RUNNING' : states[i % states.length];
      agents.push({
        agent_instance_id: `hq-sim-ag-${i}`,
        display_name: i === 0 ? 'Baş Orkestratör' : isManager ? `${z.name} Müdürü` : `${z.name} Uzmanı #${countInZone}`,
        role: i === 0 ? 'orchestrator' : isManager ? 'manager' : z.id,
        department_name: z.name,
        department_color: z.targetColor,
        operational_state: opState,
        floor_id: 'hq-unified',
        room_id: z.id,
        station_id: st?.station_id ?? `hq-st-${z.id}-1`,
        anchor_x: st ? st.anchor_x : z.x + z.w / 2,
        anchor_y: st ? st.anchor_y + 0.25 : z.y + z.h / 2,
        last_tokens: 0,
      });
    }
  }

  return {
    floor_id: 'hq-unified',
    floor_index: 0,
    name: 'Tek HQ Planı (23 Bölge · 18 Departman)',
    lifecycle: 'ACTIVE',
    bounds_width: HQ_BOUNDS_WIDTH,
    bounds_height: HQ_BOUNDS_HEIGHT,
    portal_anchor: {x: HQ_BOUNDS_WIDTH / 2, y: HQ_BOUNDS_HEIGHT / 2},
    rooms,
    stations,
    agents,
  };
}
