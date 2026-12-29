"use client";
import styles from './ExecutiveSectionOverview.module.css';

export type ExecutiveTone = 'ready' | 'guarded' | 'pending';

export type ExecutiveCardItem = {
  title: string;
  summary: string;
  stateLabel: string;
  tone: ExecutiveTone;
};

export type ExecutiveViewSpec = {
  eyebrow: string;
  title: string;
  subtitle: string;
  badgeLabel: string;
  badgeTone: ExecutiveTone;
  cards: readonly ExecutiveCardItem[];
  quickLinks: readonly {label: string; targetView: string}[];
};

export const EXECUTIVE_VIEW_SPECS: Readonly<Record<string, ExecutiveViewSpec>> = {
  Beceriler: {
    eyebrow: 'AJAN YETENEK VE ARAÇ MERKEZİ',
    title: 'Beceriler, Araçlar ve Hafıza',
    subtitle:
      'Ajanların kullanabildiği yerel araçlar, kontrollü pazar araştırması kapısı ve departman bazlı hafıza sınırları tek yerde toplanır.',
    badgeLabel: 'Kontrollü Sandbox Aktif',
    badgeTone: 'ready',
    cards: [
      {
        title: 'Yerel Araçlar (Sandbox)',
        summary: 'Metin analizi, yönetici raporu biçimlendirme ve yapısal veri ayıklama araçları ajan yetkisiyle çalışır.',
        stateLabel: 'Aktif',
        tone: 'ready',
      },
      {
        title: 'Pazar Araştırması & Belge Okuma',
        summary: 'Salt-okunur web izin listesi ve PDF/Excel/Word okuma modülleri hazır; canlı izin listesi PC başında açılır.',
        stateLabel: 'Hazır · İzin Bekliyor',
        tone: 'guarded',
      },
      {
        title: 'Departman Hafızası',
        summary: 'Her departman yalnızca kendi kiracısı ve izinli projeleri içindeki sürümlü bilgiyi okuyabilir.',
        stateLabel: 'İzole',
        tone: 'ready',
      },
    ],
    quickLinks: [
      {label: '267 Uzman Ajan Kataloğu', targetView: 'AI Çalışanlar'},
      {label: 'Komuta Merkezi', targetView: 'Genel Bakış'},
    ],
  },
  WorkType: {
    eyebrow: 'İŞ TİPLERİ VE ONAY AKIŞI',
    title: 'Standart İş Akışları (WorkType)',
    subtitle:
      'Araştırma, Excel veri analizi ve yükümlülük takibi işleri QA + teknik kanıt doğrulamasının ardından H01 (İnsan CEO) onayıyla yayınlanır.',
    badgeLabel: 'H01 Karar Modeli (IV N/A)',
    badgeTone: 'ready',
    cards: [
      {
        title: 'Araştırma & Belge Analizi',
        summary: 'Kaynaklı özet, pazar notu ve rakip karşılaştırma akışı yerel model ve QA kontrolüyle çalışır.',
        stateLabel: 'Pilot Hazır',
        tone: 'ready',
      },
      {
        title: 'Excel & Tablo İşlemleri (W1)',
        summary: 'Kaynak okuma, geçici hazırlık (staging) ve formül doğrulama sonrası H01 onayına sunulur.',
        stateLabel: 'Onay Kapılı',
        tone: 'guarded',
      },
      {
        title: 'Yükümlülük ve Termin Takibi',
        summary: 'Sözleşme, teslim tarihi ve kritik aksiyonların takip hattı aşağıdaki canlı WorkType çalıştırıcısından başlatılır.',
        stateLabel: 'H01 Onay Kapılı',
        tone: 'guarded',
      },
    ],
    quickLinks: [
      {label: 'Karar Kutusu', targetView: 'Karar Kutusu'},
      {label: 'İş ve Denetim', targetView: 'İş ve Denetim'},
    ],
  },
  Hedefler: {
    eyebrow: 'STRATEJİK HEDEFLER',
    title: 'Şirket Hedefleri ve Dönem Takibi',
    subtitle:
      'Gelir ve tahsilat hedefleri birbirinden ayrı izlenir; doğrulanmamış rakamlar sıfır veya gerçekleşmiş gibi gösterilmez.',
    badgeLabel: 'Doğrulama Korumalı',
    badgeTone: 'guarded',
    cards: [
      {
        title: 'Kasım 2026 (Tarihsel Dönem)',
        summary: '1.000.000 TRY referans hedef dönemi kapandı; kesin gerçekleşme verisi muhasebe entegrasyonu bekliyor.',
        stateLabel: 'Dönem Kapandı',
        tone: 'pending',
      },
      {
        title: 'Nisan 2027 Hedefi',
        summary: '10.000.000 TRY büyüme hedefi; ürünleşme, SaaS paketleri ve kurumsal aktivasyon ile izlenir.',
        stateLabel: 'Aktif Hedef',
        tone: 'ready',
      },
      {
        title: 'Gelir vs. Tahsilat Ayrımı',
        summary: 'Kesilen fatura ile kasaya giren tahsilat ayrı metriklerde tutulur; canlı bağlanana kadar “—” görünür.',
        stateLabel: 'Bağlantı Bekliyor',
        tone: 'guarded',
      },
    ],
    quickLinks: [
      {label: 'SaaS ve Finans', targetView: 'SaaS ve Finans'},
      {label: 'Komuta Merkezi', targetView: 'Genel Bakış'},
    ],
  },
  Güvenlik: {
    eyebrow: 'YETKİ, İZOLASYON VE GÜVENLİK',
    title: 'Güvenlik ve H01 Otorite Merkezi',
    subtitle:
      '14.12.2026 H01 kararıyla ayrı IV onayı kaldırıldı; ancak kiracı izolasyonu (RLS), bütçe kilidi ve geri-sarma koruması aktif olarak korunuyor.',
    badgeLabel: 'Fail-Closed Koruma',
    badgeTone: 'guarded',
    cards: [
      {
        title: 'H01 Nihai Onay Kapısı',
        summary: 'Dış gönderim, bütçe artışı ve kritik yayın kararları yalnızca İnsan CEO (H01) onayıyla açılır.',
        stateLabel: 'Aktif',
        tone: 'ready',
      },
      {
        title: 'D-01..D-04 Geri Sarma Koruması',
        summary: 'Tek kullanımlık işlem kilidi ve yedekten dönme (restore replay) karantinası hazır; dış witness bağlantısı bekliyor.',
        stateLabel: 'Hazır · Witness Bekliyor',
        tone: 'guarded',
      },
      {
        title: 'PostgreSQL Zorunlu RLS',
        summary: '8 şema ve 53+ tablo için kiracı izolasyonu (RLS) yerel PostgreSQL üzerinde aktiftir; canlıya geçiş kapısı aşağıdan izlenir.',
        stateLabel: 'Aktif · RLS Zorunlu',
        tone: 'ready',
      },
    ],
    quickLinks: [
      {label: 'Karar Kutusu', targetView: 'Karar Kutusu'},
      {label: 'Raporlar', targetView: 'Raporlar'},
    ],
  },
  'SaaS ve Finans': {
    eyebrow: 'FİNANS, BÜTÇE VE ABONELİK',
    title: 'Finans, Token Sayacı ve SaaS Paketleri',
    subtitle:
      'Model harcamaları tavan limitiyle (hard cap) kontrol edilir; gerçek ödeme ve abonelik bağlanmadan sahte ciro gösterilmez.',
    badgeLabel: 'Yerel Model · $0 Harcama',
    badgeTone: 'ready',
    cards: [
      {
        title: 'Anlık Bütçe & Token Limiti',
        summary: 'Departman ve ajan bazlı kullanım sayacı (LiveUsageMeter) hazır; tavan dolduğunda işlem otomatik durur.',
        stateLabel: 'Limit Korumalı',
        tone: 'ready',
      },
      {
        title: 'SaaS Paket ve Aktivasyon',
        summary: 'Kiracı bazlı paket, kota ve kurumsal aktivasyon ekranları aşağıda yönetilir.',
        stateLabel: 'Hazır',
        tone: 'ready',
      },
      {
        title: 'Canlı Ödeme / Fatura Akışı',
        summary: 'Gerçek banka veya ödeme sağlayıcısı bağlanmadığı için gelir/tahsilat alanları bilinçli olarak “—” kalır.',
        stateLabel: 'Entegrasyon Bekliyor',
        tone: 'pending',
      },
    ],
    quickLinks: [
      {label: 'Hedefler', targetView: 'Hedefler'},
      {label: 'Komuta Merkezi', targetView: 'Genel Bakış'},
    ],
  },
  Raporlar: {
    eyebrow: 'ÇIKTI ARŞİVİ VE KANITLAR',
    title: 'Raporlar ve Versiyonlu Çıktı Arşivi',
    subtitle:
      'Ajanların ürettiği pazar raporları, teklif taslakları ve teknik kanıtlar SHA-256 özetiyle versiyonlanarak H01 onayına sunulur.',
    badgeLabel: 'Versiyonlu Arşiv Hazır',
    badgeTone: 'ready',
    cards: [
      {
        title: 'Yönetici Raporları',
        summary: 'Komuta Merkezi üzerinden üretilen araştırma ve aksiyon raporları formatlı olarak görüntülenir.',
        stateLabel: 'Aktif',
        tone: 'ready',
      },
      {
        title: 'Kalıcı Çıktı Arşivi',
        summary: 'Yeni sürüm kaydedildiğinde önceki sürüm otomatik arşivlenir; onay yetkisi yalnızca H01’dedir.',
        stateLabel: 'Hazır',
        tone: 'ready',
      },
      {
        title: 'Dışa Aktarım (PDF / Paylaşım)',
        summary: 'Resmî dış paylaşım kanalları canlı ortam doğrulamasından sonra açılır.',
        stateLabel: 'Kontrollü',
        tone: 'guarded',
      },
    ],
    quickLinks: [
      {label: 'Komuta Merkezi', targetView: 'Genel Bakış'},
      {label: 'Güvenlik', targetView: 'Güvenlik'},
    ],
  },
  Tercihler: {
    eyebrow: 'SİSTEM AYARLARI VE MODEL SEÇİMİ',
    title: 'Görünüm, Model ve Bildirim Tercihleri',
    subtitle:
      'Arayüz teması, yerel model varsayılanı ve H01 bildirim kanallarının mevcut durumu burada özetlenir.',
    badgeLabel: 'Yerel Mod · Güvenli',
    badgeTone: 'ready',
    cards: [
      {
        title: 'Tema ve Görünüm',
        summary: 'Sağ üstteki tema düğmesiyle açık ve koyu Executive Obsidian görünümü arasında anında geçiş yapılır.',
        stateLabel: 'Aktif',
        tone: 'ready',
      },
      {
        title: 'Yapay Zeka Modeli',
        summary: 'Şu an yerel Ollama (qwen2.5-coder:3b · $0) aktif. OpenAI/Gemini bulut API’leri harcama kilidiyle kapalı.',
        stateLabel: 'Yerel Ollama',
        tone: 'ready',
      },
      {
        title: 'Bildirim Kanalları',
        summary: 'Telegram, Slack ve mobil uyarı yönlendiricisi hazır; canlı gönderim siz onaylayana kadar kapalı durur.',
        stateLabel: 'Kapalı · Hazır',
        tone: 'guarded',
      },
    ],
    quickLinks: [
      {label: 'Sanal Ofis', targetView: 'Sanal Ofis'},
      {label: 'Güvenlik', targetView: 'Güvenlik'},
    ],
  },
  Olaylar: {
    eyebrow: 'CANLI AKIŞ VE MÜDAHALE',
    title: 'Şirket Olay Akışı ve Uyarılar',
    subtitle:
      'Ajan durum geçişleri, çoklu ajan dalga koşuları ve H01 direktif kayıtları aşağıdaki canlı zaman çizgisinde izlenir.',
    badgeLabel: 'Canlı Olay Akışı Aktif',
    badgeTone: 'ready',
    cards: [
      {
        title: 'Ofis ve Ajan Olayları',
        summary: 'Gerçek outbox olayları, çoklu ajan dalga koşuları ve CEO geçmişi aşağıdaki filtreli akışta birleştirilir.',
        stateLabel: 'Aktif',
        tone: 'ready',
      },
      {
        title: 'Proaktif Öneri Uyarıları',
        summary: 'Bütçe sapması, hatalı ajan veya 24 saati aşan görevlerde H01 Karar Kutusu’na öneri kartı üretilir.',
        stateLabel: 'Modül Hazır',
        tone: 'guarded',
      },
      {
        title: 'Güvenli Durdurma',
        summary: 'Kritik hata veya geri-sarma şüphesinde sistem otomatik olarak salt-okunur moda geçer.',
        stateLabel: 'Korumalı',
        tone: 'ready',
      },
    ],
    quickLinks: [
      {label: 'Sanal Ofis', targetView: 'Sanal Ofis'},
      {label: 'Karar Kutusu', targetView: 'Karar Kutusu'},
    ],
  },
};

export function hasExecutiveOverview(view: string): boolean {
  return Object.hasOwn(EXECUTIVE_VIEW_SPECS, view);
}

export default function ExecutiveSectionOverview({
  view,
  onNavigate,
}: {
  view: string;
  onNavigate?: (targetView: string) => void;
}) {
  const spec = EXECUTIVE_VIEW_SPECS[view];
  if (!spec) return null;

  const badgeClass =
    spec.badgeTone === 'ready'
      ? styles.badgeReady
      : spec.badgeTone === 'guarded'
        ? styles.badgeGuarded
        : styles.badgePending;

  return (
    <section
      className={styles.hero}
      aria-label={`${spec.title} yönetici özeti`}
      data-testid={`executive-overview-${view}`}
    >
      <div className={styles.header}>
        <div>
          <div className="eyebrow">{spec.eyebrow}</div>
          <h2 className={styles.title}>{spec.title}</h2>
          <p className={styles.subtitle}>{spec.subtitle}</p>
        </div>
        <span className={`${styles.badge} ${badgeClass}`}>{spec.badgeLabel}</span>
      </div>

      <div className={styles.grid}>
        {spec.cards.map(card => {
          const stateClass =
            card.tone === 'ready'
              ? styles.stateReady
              : card.tone === 'guarded'
                ? styles.stateGuarded
                : styles.statePending;
          return (
            <article className={styles.card} key={card.title}>
              <div className={styles.cardTop}>
                <h3 className={styles.cardTitle}>{card.title}</h3>
                <span className={`${styles.cardState} ${stateClass}`}>{card.stateLabel}</span>
              </div>
              <p className={styles.cardDesc}>{card.summary}</p>
            </article>
          );
        })}
      </div>

      {onNavigate && spec.quickLinks.length > 0 && (
        <div className={styles.actions}>
          {spec.quickLinks.map(link => (
            <button type="button" key={link.targetView} onClick={() => onNavigate(link.targetView)}>
              {link.label} →
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
