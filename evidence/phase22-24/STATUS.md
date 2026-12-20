# Faz 22–24 | Yerel geliştirme adayı R1

20 Aralık 2026 · Codex · integration/product-dev a3133110 · main 1a6f3c71

Geliştirme commit'i ortak ata. Ana dal farkı yalnızca Rev43 kanıt metni. Birleştirme, push, uzak CI, canlı veritabanı değişikliği ve bağımsız kabul yapılmadı. Tüm maddelerin dal entegrasyonu ve birleşik ürün kabulü açık.

## Faz 22

| Madde | Durum | Kanıt ve kalan işlem |
|---|---|---|
| 01 Linux CI | Kısmi | ci-linux.yml güncellendi. Linux koşusu bekliyor. |
| 02 CSS tipleri | Yerel geçti | Üç TS2307 yeniden üretildi. Next typegen ve typecheck geçti. |
| 03 tsc | Yerel geçti | Kilitli npm kurulumu eklendi. 7 proxy testi geçti. |
| 04 PG dump/restore | Kısmi | PG16 istemcisi ve sürüm kontrolü eklendi. Fiziksel geri yükleme açık. |
| 05 Docker motoru | Engelli | Desktop başlatılamadı. Önceki EOF/500 kök nedeni doğrulanmadı. |
| 06 Production build | Yerel geçti | Temiz npm ci, Next build uyarılı başarılı. Tanı testleri 17 geçti, 1 atlandı. |
| 07 Compose | Kısmi | Sentetik değerle config --quiet geçti. Servis sağlığı açık. |
| 08 Chromium | Kısmi | unified ofis iki genişlikte HTTP 200. Yetkili uçtan uca akış açık. |
| 09 Atelier | Kısmi | 1440 ve 390 pikselde sabit zamanlı canvas yeniden yükleme karşılaştırması eşleşti. Onaylı görsel referans yok. |
| 10 İki dal CI | Engelli | Dal uçları doğrulandı. Güncellenen iş akışı uzak dallarda çalıştırılmadı. |

## Faz 23

Aşağıdaki değişiklikler kaynak adayıdır. PostgreSQL üzerinde doğrulanmadı.

| Madde | Durum | Kanıt ve kalan işlem |
|---|---|---|
| 01 PostgreSQL | Kısmi | company_session.sql ve company_session.py ile proje kapsamlı JSONB ve satır kilidi. |
| 02 Ajanlar | Kısmi | Durum kaydı ve yeniden okuma testi. İlişkisel ofis tablolarıyla eşleme açık. |
| 03 Kat ve yerleşim | Kısmi | Oda ve istasyon anahtarları dahil serileştirme geçti. |
| 04 Direktif | Kısmi | Bekleyen iş ve biten direktif ayrıldı. |
| 05 T1/WorkItem | Kısmi | T02/T03 atomik çağrı eklendi. Güvenilir plan bağlama sağlayıcısı ve T1 kapanışı açık. |
| 06 Orchestrator | Kısmi | Makbuz kimliği mevcut yürütme işlevine aktarılıyor. HOLD yürütmeyi engelliyor. |
| 07 DAG | Kısmi | Görev, ajan, bağımlılık ve aşama kaydı eklendi. Fiziksel yeniden okuma açık. |
| 08 Runtime | Kısmi | Proje kimliği ve dalga bütçesi ayrıldı. Gerçek admission ve dağıtık yürütme açık. |
| 09 Event Store | Kısmi | Ofis outbox kaydına kısıtlı referans aktarımı. Nihai tüketim ve replay açık. |
| 10 Audit | Kısmi | Aynı işlemde günlük ve ofis audit referansları. |
| 11 Restart | Engelli | Bellekte serileştirme geçti. Gerçek yeniden başlatma denenmedi. |
| 12 Worker | Engelli | FOR UPDATE mevcut. Çoklu süreç testi açık. |

## Faz 24

| Madde | Durum | Kanıt ve kalan işlem |
|---|---|---|
| 01 H01 | Kısmi | Sunucudaki politika ve T02 insan oturumu zorunlu. |
| 02 Gövde kimliği | Yerel geçti | İşlem sahibini oturum belirliyor. Sahte işe alım kimliği reddedildi. |
| 03 IAM/ORG | Kısmi | CEO ve ofis rotalarında T02 kontrolü. Çalışan sunucu yapılandırması açık. |
| 04 Kapsam | Kısmi | Tenant, şirket, ortam, proje ve RLS. Sentetik izolasyon testleri geçti. |
| 05 İptal | Kısmi | Commit öncesinde DB saatiyle kontrol. Simüle iptal reddedildi. |
| 06 İşe alım | Kısmi | H01 eşleşmesi zorunlu. Canlı grant doğrulanmadı. |
| 07 UI yetki | Kısmi | API gövdeden yetki vermiyor. Arayüzün doğrulanmış oturum taşıması açık. |
| 08 Karar audit | Kısmi | Karar ve audit aynı transaction içinde tasarlandı. |
| 09 Bütçe | Kısmi | Sunucu tavanı ve paralel dalga payı. Gerçek harcama ve şirket toplam kotası test edilmedi. |
| 10 İzolasyon | Kısmi | Yetkisiz istek, kapsam, rol, iptal, bütçe ve rollback sentetik testleri geçti. |
| 11 Security | Engelli | Bağımsız kabul verilmedi. |

## Test ve devir

- Python 3.14 ve Node 24. Hedefli 64 testte 56 geçti, 8 atlandı. CEO ve ofis işlev testleri sentetik dependency override kullanıyor. Ayrı 11 test erişim sınırlarını ve veri dönüşümünü kapsıyor.
- Tam backend ilk koşusunda 365 hata ve 64 atlama vardı. Proje içi geçici dizin ve kapalı Node derleme önbelleğiyle 1840 testten 1775 geçti, 65 atlandı. Tek başına kök neden belirlenmedi.
- Kaynak kontrolü ve backend tekrar koşusu için proje kökünde py scripts/verify_phase22_24.py kullanılır. Manifest 726 kayıt. Önbellekler teslimata dahil edilmez.
- Sunucuda app.state.company_policy tanımlanmadığı için oturumsuz istekler 401, politika olmadan Bearer gönderenler 503 alır. Bu durum mevcut pilot arayüzündeki CEO ve ofis işlevlerini sınırlar. Güvenilir bağlantı, kapsam, H01, yayımlanmış plan bağlayıcısı ve bütçeler gerçek sunucuda yapılandırılmadı. Adayı doğrudan canlıya taşımayın.
- Sonraki işlem izole PG16 üzerinde mevcut T02/T03 ve ofis şemalarıyla company_session.sql geçişini, uygulama rolünü, RLS ve rollback davranışını doğrulamaktır. Sonra restart, eşzamanlı worker, yetkili Chromium ve Linux CI koşuları gerekir.
- Geri dönüş için izole adayı devre dışı bırakıp değişmemiş a3133110 kaynağını kullanın. Paylaşılan çalışma kopyasına reset uygulanmadı.

## 24 alanlı durum matrisi R1

| Alan | Yerel kanıt |
|---|---|
| 01 Frontend | Build geçti |
| 02 UI/UX | Sabit zamanlı karşılaştırma geçti |
| 03 Office | Durum dönüşümü geçti |
| 04 API | Oturum zorunlu |
| 05 Backend | 65 atlama |
| 06 Orchestrator | HOLD |
| 07 DAG | Kaynak değişti |
| 08 Runtime | Bütçe değişti |
| 09 Model Gateway | Gerçek model denenmedi |
| 10 Skill ve araç | Kapsam dışı |
| 11 PostgreSQL | Fiziksel kabul açık |
| 12 Event Store | Outbox kısmi |
| 13 Knowledge | Kapsam dışı |
| 14 IAM | Sentetik testler geçti |
| 15 QA/H01 | Bağımsız kabul açık |
| 16 SaaS | Kapsam dışı |
| 17 İş modülleri | Kapsam dışı |
| 18 Dış entegrasyon | HOLD |
| 19 Billing | Gerçek harcama yok |
| 20 Test | Yerel kısmi |
| 21 DevOps | Docker engelli |
| 22 Monitoring | Kapsam dışı |
| 23 DR | PG16 fiziksel doğrulama açık |
| 24 Katalog | Manifest 726, ortak katalog entegrasyonu açık |
