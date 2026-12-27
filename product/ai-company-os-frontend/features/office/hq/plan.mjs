export function createPlan() {
  const WORLD_W = 148;
  const WORLD_D = 104;

  const ZONES = [
    {
      id: 'ceo', type: 'core', wing: 'core', name: 'CEO & Orchestrator', short: 'CEO · Orchestrator',
      x: 0, z: 0, w: 22, d: 18, color: '#75d9d0', badge: 'Merkez Komuta',
      furnitureType: 'command', manager: 'CEO (İnsan) & Orchestrator',
      runs: 14, slo: '99.4%', pending: 1,
      arch: 'Yükseltilmiş 360° çerçevesiz cam kontrol köprüsü, çift katlı bitkili atrium ve yansıma havuzu ortasında.',
      furn: 'Yarım daire komuta konsolu, insan CEO onay masası, 4 yönlü cam korkuluklu köprüler.',
      kpi: 'Global run kuyruğu, insan onayı bekleyen istisnalar, şirket SLO nabzı.',
      adj: '4 kanada ve 4 ortak proje odasına eşit yürüme mesafesi; animasyon yetki vermez.'
    },
    {
      id: 'mtg_nw', type: 'meeting', wing: 'core', name: 'Mimari & Proje Odası', short: 'Proje KB',
      x: -27, z: -16, w: 16, d: 11, color: '#85b5ff', badge: 'Ortak Proje Odası',
      furnitureType: 'meeting', manager: 'Ortak Rezervasyon',
      runs: 3, slo: '100%', pending: 0,
      arch: 'Yarı mat akustik cam, bitkili atrium manzaralı köşe proje salonu.',
      furn: 'Uzun sprint konferans masası, 8 sandalye, duvar beyaz tahtası.',
      kpi: 'Aktif sprint burndown, mimari karar ve blokaj listesi.',
      adj: 'Research ↔ Product ↔ Design ↔ Engineering kesişimi.'
    },
    {
      id: 'mtg_ne', type: 'meeting', wing: 'core', name: 'Büyüme & Lansman Salonu', short: 'Lansman KD',
      x: 27, z: -16, w: 16, d: 11, color: '#f0c780', badge: 'Ortak Toplantı Salonu',
      furnitureType: 'meeting', manager: 'Ortak Rezervasyon',
      runs: 2, slo: '98.8%', pending: 0,
      arch: 'Katlanır cam duvarlı sunum ve ürün lansman salonu.',
      furn: 'Geniş sunum masası, dev KPI projeksiyon duvarı, brifing koltukları.',
      kpi: 'Lansman takvimi, QA geçiş oranı ve kampanya hazırlığı.',
      adj: 'Testing (QA) ↔ Project Management ↔ Marketing ↔ Paid Media kesişimi.'
    },
    {
      id: 'mtg_sw', type: 'meeting', wing: 'core', name: 'İnovasyon & Lab Odası', short: 'Lab GB',
      x: -27, z: 16, w: 16, d: 11, color: '#a78bfa', badge: 'Ortak Proje Labı',
      furnitureType: 'lab', manager: 'Ortak Rezervasyon',
      runs: 4, slo: '97.9%', pending: 0,
      arch: 'Koyu akıllı camlı prototip ve simülasyon test kabini.',
      furn: 'Modüler deney tezgâhları, 3D/harita projeksiyon masası.',
      kpi: 'Prototip benchmark, sahne FPS ve model gecikme ölçümleri.',
      adj: 'Spatial Computing ↔ Game Development ↔ GIS ↔ Security kesişimi.'
    },
    {
      id: 'mtg_se', type: 'meeting', wing: 'core', name: 'Kurul & Denetim Salonu', short: 'Kurul GD',
      x: 27, z: 16, w: 16, d: 11, color: '#6ee7b7', badge: 'Yönetişim Salonu',
      furnitureType: 'meeting', manager: 'Ortak Rezervasyon',
      runs: 2, slo: '100%', pending: 1,
      arch: 'Ses yalıtımlı buzlu cam yönetim kurulu ve denetim odası.',
      furn: 'Oval kurul masası, çift duvar denetim ekranı.',
      kpi: 'Bütçe/maliyet özeti, politika ihlal ve SLA denetimi.',
      adj: 'Sales ↔ Support ↔ Finance ↔ Security ↔ Healthcare kesişimi.'
    },

    // NORTH WING
    {id: 'product', type: 'dept', wing: 'north', name: 'Product', short: 'Product', x: -38, z: -38, w: 17, d: 16, color: '#60a5fa', badge: 'Kuzey · Ürün', furnitureType: 'studio', manager: 'Product Müdürü', runs: 5, slo: '99.1%', pending: 0, arch: 'Çerçevesiz şeffaf cam bölme, yol haritası pin-up duvarı.', furn: 'Yol haritası çalışma adaları + arka köşede camlı Product Müdür odası.', kpi: 'Özellik teslim hızı, kapsam onayları ve backlog sağlığı.', adj: 'Design, Engineering ve Research arasında stratejik köprü.'},
    {id: 'design', type: 'dept', wing: 'north', name: 'Design', short: 'Design', x: -19, z: -38, w: 17, d: 16, color: '#f472b6', badge: 'Kuzey · Ürün', furnitureType: 'design', manager: 'Design Müdürü', runs: 6, slo: '99.5%', pending: 0, arch: 'Galeri tipi aydınlık cam stüdyo, sıcak açık meşe zemin ve renk panosu.', furn: 'Çizim masaları, moodboard duvarı + camlı Design Müdür odası.', kpi: 'Tasarım sistemi uyumu, açık UI inceleme ve revizyon süresi.', adj: 'Product ve Engineering arasında doğrudan geçiş.'},
    {id: 'engineering', type: 'dept', wing: 'north', name: 'Engineering', short: 'Engineering', x: 0, z: -38, w: 17, d: 16, color: '#c3a7f9', badge: 'Kuzey · Ürün', furnitureType: 'engineering', manager: 'Engineering Müdürü', runs: 11, slo: '98.7%', pending: 0, arch: 'Endüstriyel siyah profilli cam bölme, sunucu kabini ve akustik tavan.', furn: 'Çift monitörlü kodlama adaları, test sunucu rafı + Engineering Müdür odası.', kpi: 'CI/CD build sağlığı, açık PR ve aktif kod run sayısı.', adj: 'Research ↔ Engineering ↔ Testing (QA) ana üretim hattı.'},
    {id: 'testing', type: 'dept', wing: 'north', name: 'Testing (QA)', short: 'Testing QA', x: 19, z: -38, w: 17, d: 16, color: '#f0c780', badge: 'Kuzey · Ürün', furnitureType: 'lab', manager: 'QA Müdürü', runs: 7, slo: '99.8%', pending: 1, arch: 'Bağımsız girişli cam test laboratuvarı, net sarı sınır çizgisi.', furn: 'Doğrulama istasyonları + bağımsız camlı QA Müdür odası.', kpi: 'Test geçme oranı, açık hata ve QA kanıt doğrulama kuyruğu.', adj: 'Engineering’den test devri alır; operasyonel karar bağımsızlığı korunur.'},
    {id: 'pm', type: 'dept', wing: 'north', name: 'Project Management', short: 'Project Mgt', x: 38, z: -38, w: 17, d: 16, color: '#fb923c', badge: 'Kuzey · Ürün', furnitureType: 'kanban', manager: 'PM Müdürü', runs: 4, slo: '99.0%', pending: 0, arch: 'Şeffaf Kanban cam panolu koordinasyon istasyonu.', furn: 'Ayakta scrum masaları + köşede camlı PM Müdür odası.', kpi: 'Kilometre taşı gecikmeleri, bağımlılık ve ekip kapasite yükü.', adj: 'Testing, Lansman Salonu ve Marketing’e doğrudan komşu.'},

    // WEST WING
    {id: 'research', type: 'dept', wing: 'west', name: 'Research', short: 'Research', x: -60, z: -36, w: 18, d: 15, color: '#85b5ff', badge: 'Batı · Ar-Ge', furnitureType: 'library', manager: 'Research Müdürü', runs: 6, slo: '99.3%', pending: 0, arch: 'Sessiz kütüphane tipi akustik cam bölme.', furn: 'Geniş okuma/analiz masaları, kitaplık + camlı Research Müdür odası.', kpi: 'Aktif kaynak taraması, sentez raporu ve doğruluk skoru.', adj: 'Product ve Engineering’e en yakın analiz ve keşif üssü.'},
    {id: 'academic', type: 'dept', wing: 'west', name: 'Academic', short: 'Academic', x: -60, z: -18, w: 18, d: 15, color: '#38bdf8', badge: 'Batı · Ar-Ge', furnitureType: 'library', manager: 'Academic Müdürü', runs: 3, slo: '99.6%', pending: 0, arch: 'Seminer tarzı yüksek kitaplıklı cam bölme.', furn: 'Arşiv rafları, çalışma bölmeleri + camlı Academic Müdür odası.', kpi: 'Literatür derleme, referans doğrulama ve yayın takibi.', adj: 'Research ile doğrudan iç kapı bağlantısı.'},
    {id: 'spatial', type: 'dept', wing: 'west', name: 'Spatial Computing', short: 'Spatial Comp', x: -60, z: 0, w: 18, d: 15, color: '#818cf8', badge: 'Batı · Ar-Ge', furnitureType: 'lab', manager: 'Spatial Müdürü', runs: 4, slo: '98.4%', pending: 0, arch: 'Yüksek tavanlı optik izleme cam stüdyosu.', furn: 'Açık 3D test alanı, sensör tezgâhı + camlı Spatial Müdür odası.', kpi: 'Sahne FPS, render bütçesi ve uzamsal kalibrasyon.', adj: 'Batı atrium köprüsü, Game Dev ve GIS laboratuvarlarına komşu.'},
    {id: 'gamedev', type: 'dept', wing: 'west', name: 'Game Development', short: 'Game Dev', x: -60, z: 18, w: 18, d: 15, color: '#e879f9', badge: 'Batı · Ar-Ge', furnitureType: 'engineering', manager: 'Game Dev Müdürü', runs: 5, slo: '97.8%', pending: 0, arch: 'Karartılabilir akıllı camlı yaratıcı üretim stüdyosu.', furn: 'Güçlü iş istasyonları, playtest köşesi + camlı Game Dev Müdür odası.', kpi: 'Asset build durumu, playtest geri bildirimi ve frame süresi.', adj: 'Spatial Computing ve Lab GB odasına doğrudan bağlı.'},
    {id: 'gis', type: 'dept', wing: 'west', name: 'GIS', short: 'GIS', x: -60, z: 36, w: 18, d: 15, color: '#2dd4bf', badge: 'Batı · Ar-Ge', furnitureType: 'maptable', manager: 'GIS Müdürü', runs: 3, slo: '99.2%', pending: 0, arch: 'Harita duvarlı cam kartografya ve coğrafi veri odası.', furn: 'Geniş ışıklı harita masası, katman monitörleri + GIS Müdür odası.', kpi: 'Katman işleme süresi, coğrafi veri güncelliği.', adj: 'Game Dev, Lab GB ve Güney Security kanadına geçiş.'},

    // EAST WING
    {id: 'marketing', type: 'dept', wing: 'east', name: 'Marketing', short: 'Marketing', x: 60, z: -30, w: 18, d: 18, color: '#fb7185', badge: 'Doğu · Büyüme', furnitureType: 'design', manager: 'Marketing Müdürü', runs: 6, slo: '99.0%', pending: 0, arch: 'Sıcak tonlu açık cam kampanya stüdyosu.', furn: 'Beyin fırtınası adası, içerik masaları + Marketing Müdür odası.', kpi: 'Kampanya erişimi, içerik üretim hızı ve dönüşüm.', adj: 'PM, Lansman Salonu ve Paid Media ile bitişik.'},
    {id: 'paidmedia', type: 'dept', wing: 'east', name: 'Paid Media', short: 'Paid Media', x: 60, z: -10, w: 18, d: 18, color: '#f97316', badge: 'Doğu · Büyüme', furnitureType: 'soc', manager: 'Paid Media Müdürü', runs: 8, slo: '98.9%', pending: 0, arch: 'Yüksek görünürlüklü canlı performans ekranlı cam ofis.', furn: 'Borsa/teklif tipi çift ekran masalar + Paid Media Müdür odası.', kpi: 'ROAS, harcama hızı (pacing) ve CPA anomalileri.', adj: 'Marketing ↔ Paid Media ↔ Sales büyüme hattının merkezi.'},
    {id: 'sales', type: 'dept', wing: 'east', name: 'Sales', short: 'Sales', x: 60, z: 10, w: 18, d: 18, color: '#22c55e', badge: 'Doğu · Büyüme', furnitureType: 'callpods', manager: 'Sales Müdürü', runs: 7, slo: '99.1%', pending: 0, arch: 'Enerjik açık cam satış katı + akustik görüşme kabinleri.', furn: 'Akustik görüşme podları, hızlı etkileşim masaları + Sales Müdür odası.', kpi: 'Pipeline hacmi, günlük kapanış ve teklif onay süresi.', adj: 'Paid Media, Support ve Kurul Salonu ile komşu.'},
    {id: 'support', type: 'dept', wing: 'east', name: 'Support', short: 'Support', x: 60, z: 30, w: 18, d: 18, color: '#14b8a6', badge: 'Doğu · Büyüme', furnitureType: 'pods', manager: 'Support Müdürü', runs: 9, slo: '99.7%', pending: 0, arch: 'Sakin akustik cam müşteri destek merkezi.', furn: 'Ergonomik destek istasyonları + camlı Support Müdür odası.', kpi: 'İlk yanıt süresi (FRT), açık bilet ve CSAT skoru.', adj: 'Sales’tan müşteri devri alır; Specialized birimine yakın.'},

    // SOUTH WING
    {id: 'security', type: 'dept', wing: 'south', name: 'Security', short: 'Security', x: -33, z: 38, w: 20, d: 16, color: '#ef4444', badge: 'Güney · Uyum', furnitureType: 'soc', manager: 'CISO / Security Müdürü', runs: 5, slo: '100%', pending: 0, arch: 'Kontrollü girişli yarı mat cam SOC güvenlik odası.', furn: 'Kavisli SOC izleme konsolları + izole Security Müdür odası.', kpi: 'Politika engelleri, güvenlik uyarısı ve yetki denetimi.', adj: 'Finance ile koordineli; veri erişimi yalnızca Policy Engine’de.'},
    {id: 'finance', type: 'dept', wing: 'south', name: 'Finance', short: 'Finance', x: -11, z: 38, w: 20, d: 16, color: '#10b981', badge: 'Güney · Uyum', furnitureType: 'executive', manager: 'Finance Müdürü', runs: 4, slo: '99.9%', pending: 0, arch: 'Klasik cam bölmeli sakin finans ve bütçe ofisi.', furn: 'Geniş analiz masaları, arşiv dolabı + camlı Finance Müdür odası.', kpi: 'Model/API maliyeti, bütçe kullanımı ve ödeme onayları.', adj: 'Security ve Kurul Salonu’na komşu; veri erişimi rol bazlı izole.'},
    {id: 'healthcare', type: 'dept', wing: 'south', name: 'Healthcare', short: 'Healthcare', x: 11, z: 38, w: 20, d: 16, color: '#06b6d4', badge: 'Güney · Uyum', furnitureType: 'lab', manager: 'Healthcare Müdürü', runs: 2, slo: '100%', pending: 0, arch: 'Yüksek gizlilikli buzlu cam klinik/uyum bölmesi.', furn: 'Temiz hatlı modüler masalar + izole Healthcare Müdür odası.', kpi: 'Mevzuat uyum kontrolü ve hassas veri izolasyon durumu.', adj: 'Finance ve Security uyum şeridi üzerinde izole çalışma.'},
    {id: 'specialized', type: 'dept', wing: 'south', name: 'Specialized', short: 'Specialized', x: 33, z: 38, w: 20, d: 16, color: '#a855f7', badge: 'Güney · Uyum', furnitureType: 'kanban', manager: 'Specialized Müdürü', runs: 3, slo: '98.5%', pending: 0, arch: 'Esnek modüler cam bölmeli özel görev atölyesi.', furn: 'Yeniden dizilebilir proje masaları + Specialized Müdür odası.', kpi: 'Özel görev SLA’sı ve aktif modül kullanımı.', adj: 'Support, Kurul Salonu ve atrium güney girişine yakın.'}
  ];

  const APPROVALS = [
    {id: 'REQ-418', zoneId: 'testing', title: 'PR #418 Prod Dağıtım Onayı', detail: 'QA kanıt paketi %99.8 geçti; canlı ortama geçiş için insan onayı bekleniyor.', status: 'pending'},
    {id: 'REQ-421', zoneId: 'ceo', title: 'Yeni Dış API Policy İstisnası', detail: 'Orchestrator yeni dış veri bağlantısı için Policy Engine insan istisnası talep etti.', status: 'pending'},
    {id: 'REQ-425', zoneId: 'mtg_se', title: 'Q1 Paid Media Ek Bütçe Onayı', detail: 'Finance & Kurul denetimi tamamlandı; üst limit artırımı insan CEO onayı bekliyor.', status: 'pending'}
  ];

  const HANDOFF_PAIRS = [
    {from: 'research', to: 'engineering', task: 'Analiz raporu → Mimari uygulama'},
    {from: 'engineering', to: 'testing', task: 'Build #418 → Bağımsız QA doğrulama'},
    {from: 'product', to: 'design', task: 'Kapsam özeti → Arayüz prototipi'},
    {from: 'design', to: 'engineering', task: 'Tasarım tokenları → Bileşen üretimi'},
    {from: 'testing', to: 'ceo', task: 'QA kanıt özeti → CEO yayın onayı'},
    {from: 'marketing', to: 'paidmedia', task: 'Kampanya kreatifleri → Medya yayını'},
    {from: 'paidmedia', to: 'sales', task: 'Nitelikli talep → Satış pipeline devri'},
    {from: 'sales', to: 'support', task: 'Yeni müşteri → Onboarding devri'},
    {from: 'security', to: 'finance', task: 'Uyum denetimi → Bütçe doğrulama'},
    {from: 'spatial', to: 'gamedev', task: '3D sahne kalibrasyonu → Playtest'},
    {from: 'gis', to: 'spatial', task: 'Mekânsal katman → 3D sahne aktarımı'},
    {from: 'pm', to: 'mtg_ne', task: 'Lansman takvimi → Brifing salonu'}
  ];
  const BACKLOG_SEED = {
    ceo: 5, mtg_nw: 2, mtg_ne: 3, mtg_sw: 1, mtg_se: 4,
    product: 6, design: 4, engineering: 14, testing: 11, pm: 7,
    research: 5, academic: 2, spatial: 3, gamedev: 8, gis: 2,
    marketing: 6, paidmedia: 12, sales: 9, support: 13,
    security: 4, finance: 3, healthcare: 1, specialized: 2
  };
  for (const z of ZONES) {
    z.backlog = BACKLOG_SEED[z.id] ?? null;
    z.pending = APPROVALS.filter(a => a.zoneId === z.id).length;
  }
  return {WORLD_W, WORLD_D, ZONES, APPROVALS, HANDOFF_PAIRS};
}

export function heatColor(backlog) {
  if (!Number.isFinite(backlog) || backlog < 0) return '#94a3b8';
  return backlog >= 9 ? '#ef4444' : backlog >= 4 ? '#f59e0b' : '#10b981';
}

export function matchesWing(zone, wing) {
  return !!zone && (wing === 'all' || zone.wing === wing || zone.wing === 'core');
}

export function normalize(text) {
  return String(text ?? '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replaceAll('ı', 'i');
}

// The circulation loop runs between the outer offices and the four meeting suites.
// Join a side perpendicularly at the door, avoiding diagonal shortcuts through a room.
function access(z) {
  if (z.type === 'core') return [{x: 0, z: -10}, {x: 0, z: -25}];
  if (z.type === 'meeting') {
    const sign = Math.sign(z.z);
    return [{x: z.x, z: z.z + sign * (z.d / 2 + 1)}, {x: z.x, z: sign * 25}];
  }
  if (z.wing === 'north' || z.wing === 'south') {
    const sign = Math.sign(z.z);
    return [{x: z.x, z: z.z - sign * (z.d / 2 + 1)}, {x: z.x, z: sign * 25}];
  }
  const sign = Math.sign(z.x);
  const door = {x: z.x - sign * (z.w / 2 + 1), z: z.z};
  return [door, {x: sign * 48.5, z: z.z}, {x: sign * 48.5, z: Math.min(25, Math.max(-25, z.z))}];
}

export function buildCorridorPath(from, to) {
  const a = access(from), b = access(to);
  const start = a.at(-1), end = b.at(-1);
  const corners = [{x: -48.5, z: -25}, {x: 48.5, z: -25}, {x: 48.5, z: 25}, {x: -48.5, z: 25}];
  const distance = p => p.z === -25 ? p.x + 48.5 : p.x === 48.5 ? 97 + p.z + 25
    : p.z === 25 ? 147 + 48.5 - p.x : 244 + 25 - p.z;
  const cw = (distance(end) - distance(start) + 294) % 294;
  const arc = p => ((distance(p) - distance(start)) * (cw <= 147 ? 1 : -1) + 294) % 294;
  const via = corners.filter(p => arc(p) > 0 && arc(p) < arc(end)).sort((p, q) => arc(p) - arc(q));
  return [...a, ...via, ...b.reverse()].filter((p, i, all) =>
    !i || p.x !== all[i - 1].x || p.z !== all[i - 1].z);
}

// Only occupied workstations receive seated poses. Overflow uses standing positions.
export function standingSpots(zone) {
  const sign = zone.wing === 'west' ? -1 : 1;
  const depth = zone.wing === 'south' ? -1 : 1;
  return [1.8, 3.6, 5.4].flatMap(x => [1.2, 3.15, 5.1].map(z => ({
    x: zone.x + sign * x, z: zone.z + depth * z, zoneId: zone.id, rotY: Math.PI, standing: true
  })));
}
