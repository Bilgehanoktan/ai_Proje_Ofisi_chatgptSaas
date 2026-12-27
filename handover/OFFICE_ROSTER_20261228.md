# HQ kadrosu · 28 Aralık 2026

`codex/office-roster-1228` tabanı `530276b70364a7bef7c4e6f5bb6154c2e39bc8b7`. Ana dal, yetkiler, canlı yerleşimler ve görevlendirme akışları korunur.

## Kapsam

- `/office` → Atrium 3D → Tek HQ Planı, atanmış ajanları ve atanmamış katalog rollerini ayrı gösterir. Kaydedilmiş görünüm tercihi korunur. Tek kat ve kule fiziksel yerleşimleri kullanır.
- Kat görüntüleri yalnızca kullanıcının görebildiği atanmış ajanları sağlar. Katalog en fazla 100 kayıtlık sayfalarla okunur. Etkin kaydı olan roller ikinci defa eklenmez. Yetki eksikse, sayfalar tutarsızsa veya istek reddedilirse yalnızca kat verileri gösterilir.
- Katalogdaki şablonlar 18 departmana temsili olarak yerleştirilir. İstasyon, pavyon, iş, transfer ve onay hakları yoktur. Görev sayaçları bu rolleri boşta saymaz. Katalog rolü görünürlüğü panelden kapatılabilir.
- 8 başlangıç ajanı ve 259 atanmamış rol, yerel başlangıç senaryosuna aittir. Canlı atama sayısını artırmak bu değişikliğin kapsamı dışındadır.

## Doğrulama

| Kaynak | Dal | Yerel kontrol | Birleşik sürüm ve kabul |
|---|---|---|---|
| hqRoster ve HqRosterPanel | UI | Sayfalama, eksik sayfa, çakışan kimlik, filtre, arama | Ana dala birleştirilmedi |
| AtriumCanvas ve sceneBuilder | UI | Birleşik görünüm, mini harita, görünürlük, salt okunur kart | Canlı kabul yok |
| MultiFloorOfficeCenter | UI | Kule ve kat verisinden ayrılmış kadro, önizleme yalıtımı | Canlı kabul yok |

- Next.js üretim derlemesi geçti. Ara derlemede Windows klasör oluşturma izni hatası alındı. İzole tekrarda geçti.
- Node ile `tests/atrium3d-*.test.cjs` ve `tests/atrium_triage.test.mjs` çalıştırıldı. 39 geçti, 0 başarısız, 0 atlandı. 18 departmanın her biri için rol sayısı sınandı. Atanmış ajanlar görünür kat kaydından alınır ve katalog kimliği ile departmanına eşlenir.
- Başsız Chrome yerel üretim derlemesinde katalog tanımları ve temsili kat yanıtları kullanıldı. Ağ istekleri gerçek servise iletilmedi. 23 bölge, 267 toplam, 8 atanmış ve 259 katalog rolü doğrulandı. WebGL sayacı 8 detaylı ve 259 toplu çizim kaydı gösterdi. Katalog gizlenince 8, tek katta 4, HQ'ya dönüşte 267 görüldü.
- Katalog erişimi 403 döndüğünde kullanıcıya tekrar deneme seçeneği ve 8 atanmış ajan gösterildi. İlk kontrol, sahne yüklenmeden sayacı okudu. Hazır olma koşuluyla yinelendi ve geçti.
- Ürün manifesti 842 kaynak için yeniden hesaplandı. Tabanın sürümlü dosyalarındaki eski envanter farklılıkları yalnızca manifestte işlendi. Üretilen tsbuildinfo kapsam dışıdır. Alan bazında kayıt `progress/INTEGRATION_MATRIX_UI_ROSTER_20261228.json` dosyasındadır.
- Geri dönüş için arayüzde atanmamış rolleri gizle veya geliştirme değişikliğini ayrı dalda revert et. Veritabanı değişikliği yok.
