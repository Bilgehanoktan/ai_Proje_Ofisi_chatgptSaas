# AI CEO · 267 rol ve test kapsamı
1 Ocak 2027 · Codex · Yerel doğrulama

Bu sürümde önceki AI CEO planlama, tartışma, kuyruk ve model seçimi birlikte çalışıyor. Başlangıç sürümü d198a7eb, önceden mevcut 18 ürün dosyasının birebir kaydı 3aef9691, ürün kodu c95de5b4. Yerel tasarım belgeleri ve derleyici önbelleğindeki değişiklikler kapsam dışında.

## Kadro ve iş devri

“Tüm ajanlar sayaç projesi için sırayla görev devretsin” isteğiyle iki ayrı çalışma yapıldı. Tam kadro kontrolü, gerçek planlayıcı ve kuyruk kodunu sentetik şirket oturumuyla çalıştırdı. Her adımın şirket durumu SQLite test günlüğüne kaydedildi ve sonraki adımdan önce yeniden okundu. Yerel llama-server, kurulu Qwen Coder ağırlıklarıyla üretim yaptı. Bu koşuda gerçek kullanıcı girişi, T03 ve PostgreSQL devrede değildi.

- 240 üretim rolü CEO iş akışına katıldı. Her bölümde uzman kendi liderinin talimatını ve kendisinden önceki uzmanın çıktısını alır. 206 uzman bağlantısı ve 15 bölümler arası devir doğrulandı.
- 27 bağımsız rol, geçici şirketteki kayıtlar üzerinden ayrı bir test yürütücüsüyle çalıştı. 12 güvenlik, 13 test ve 2 kalite/uyum rolü rapora sırayla değerlendirme üretti. Her grupta önceki inceleme bir sonraki katılımcıya iletildi. Bu deneme ayrıcalıklı üretim yetkisi veya resmî Security onayı sağlamaz.
- CPU koşusunda toplam 323 kuyruk adımı kaydedildi. 3B 321, 7B 2 adım yürüttü. 27 bağımsız görüş ayrıca 3B ile üretildi. Kuyruk sonucu REVISION_REQUIRED. QUEUE_REQUEST_DENIED nedeniyle insan incelemesi gerekiyor. Bu çalışma teknik kontrolleri kapsar ve son kullanıcı onayı vermez. Üç geçerli devirden biri proje yönetiminden mühendisliğe geçti. Diğer iki devir kendi birimleri içinde gerçekleşti.
- Üretim zincirinin her çağrısı en fazla 24 çıktı tokeni ile sınırlandı. Bu test aktarım ve kuyruk davranışını ölçer. Modelle üretilen her önerinin doğruluğu ve 267 eşzamanlı çağrının performansı ölçülmedi.

## Tekrar çalıştırma

Kök dizinden “python tests/integration/run_frontend_fixtures.py” komutu TypeScript kaynaklarını geçici klasöre derler, sentetik SQLite verisini ve olay akışlarını üretir. 70 dosya için gereken argümanları, geçici yerel sunucuları ve verileri hazırlar. Bağımsız 28 CJS dosyası ve atrium MJS dosyası ayrıca 199 testle geçti. 70 ek dosyada başarısızlık ve atlama yok. Bunlar test dosyası sayılarıdır. Tek tek doğrulamaların sayıları farklıdır.

Backend dizininden “python tests/live_roster_native.py --server <llama-server> --checkpoint <yeni-test-dosyası>” komutu kurulu model bilgilerini yerel Ollama'dan alır. Bir seferde tek model çalışır. Yalnızca kendi oluşturduğunuz sentetik test dosyasıyla kaldığınız noktadan devam etmek için --resume kullanılabilir. Veritabanı kullanıcı belgeleri veya oturum belirteçleri içermez. Test günlüğünü kaynak kontrolüne eklemeyin.

## PostgreSQL ve API kapsamı

Ayrı HTTP testinde “python tests/live_roster_267.py --pg-bin <PostgreSQL-bin>” ile geçici PostgreSQL üzerinde sentetik H01 oturumu açıldı. İlk adımdan sonra PostgreSQL ve API yeniden başlatıldı. 240 rol 324 adım yürüttü. 3B ile 56 adım, 7B ile 268 adım, 15 bölüm devri ve 206 uzman bağlantısı doğrulandı. Bir talep reddedildi, iş insan değerlendirmesine ayrıldı. Bağımsız inceleme başlarken testte bir parametre hatası tespit edilip düzeltildi. Ardından bütün rolleri tek PostgreSQL koşusunda bitirme girişimleri oturum kesintisi, bellek yetersizliği ve model yükleme hataları nedeniyle tamamlanmadı. Daha küçük tarayıcı testleri ve ayrı 27 rol denemesi bu eksik kapsamı kapatmaz.

Geçici bir CPU Ollama sunucusunda --cpu-origin kullanılabilir. PostgreSQL testinde 8 MB paylaşılan tampon ve yalnızca geçici model sunucusuna uygun boşaltma kontrolü bulunur. Olağan uygulama ve canlı veritabanı ayarları değiştirilmedi. Gerçek PostgreSQL üzerinde kesintisiz 267 rol koşusu için yeterli kullanılabilir sanal bellekle tekrar doğrulama gerekir.

Hedefli backend kontrolünde 122 testten 119'u geçti. Üç isteğe bağlı canlı test bu hızlı koşuda atlandı. Gerçek modellerin kanıtı ayrı uçtan uca çalışmadan geliyor. Bağımsız doğrulama araçları 885 kaynak kaydını kontrol etti. Dosya listesi, CI ve yerel doğrulayıcıların okuduğu göreli yol, bayt sayısı ve SHA-256 düzenine getirildi.

## Entegrasyon sınırı

Git geçmişi yalnız ileri yönde birleştirme için hazırlandı. Önceki çalışmalar, kanıt dosyaları ve 24 alanın kayıtları korundu. Uygulama veya yayın onayları, müşteri verileri ve canlı dağıtım bu teslimata dahil değildir. Geri alma gerekirse son entegrasyon commitlerini ters sırayla ayrı bir dalda geri alan değişiklik hazırlayın. Önceden mevcut kaynak anlık görüntüsünü ve ilgisiz çalışmaları koruyun.

## GitHub regresyon kontrolü

5440d84a ana dala alındı. İlk GitHub kontrolünde frontend geçti. Backend testlerinden üç eski işlem politikası testi oturum eksikliği nedeniyle 401 aldı. Test ortamına istek gövdesinden bağımsız bir sentetik aktör eklendi. Güncel kanıt değeri her durum değişikliğinin ardından mevcut sunucu uç noktasından okunuyor. Kimlik doğrulaması olmayan isteklerin ve operatörün H01 adına işlem girişiminin reddedildiği ayrıca doğrulandı. Uygulama yetkileri değiştirilmedi. Düzeltme sonrası yerel kapsamda 130 testin 127'si geçti, 3 isteğe bağlı test atlandı.
