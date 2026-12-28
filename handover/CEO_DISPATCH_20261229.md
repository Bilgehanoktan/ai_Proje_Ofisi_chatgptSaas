# Görev başlatmada COMPANY_LIMIT · 2026-12-29

Geliştirme dalı `codex/ceo-dispatch-1228` · taban ve ortak ata `9b4e55c886ac11fa250758212b7b846c586f4a38` · taban ağacı `fd38ad72ea230e2ca8a524d9881ab79760d27a21`.
Kod ve belge aynı teslimdedir. Kaynak envanteri `product/SOURCE_MANIFEST.json`, alan incelemesi `progress/INTEGRATION_MATRIX_CEO_DISPATCH_20261229.json`. Ana dal ve canlı ayarlar korunur.

## Teşhis ve kapsam

Varsayılan form paralellik için 0 gönderiyordu. Yerel oturum 1–4 paralel ajan ve aşama başına 16–256 token kabul ediyor. 0/192, 6/192 ve 4/384 istekleri iş kaydı bağlanmadan önce 403 COMPANY_LIMIT ile reddedildi. Kullanıcı ekranında sunucu ayrıntısı görünmediğinden o isteğin kesin ret kodu bilinmiyor.

Kimliği doğrulanmış CEO özetine dispatch_limits eklendi. Form, sunucunun uyguladığı üst sınırlarla dolduruluyor. Yerel varsayılan 4/192, önceki özet sürümü için 3/192. Daha küçük kotalar ve 16 token altındaki yetersiz kapasite dikkate alınıyor. Ekip seçimi dynamic_delegation olarak kalıyor. Paralel çalışma kotası katalog büyüklüğünden bağımsızdır. Başlatma ve revizyon aynı seçenekleri kullanıyor. 403 sonrası özet yenileniyor, otomatik gönderim yapılmıyor. 202 HOLD ayrı gösteriliyor. Sunucu kimlik, bütçe, iş kaydı ve yetki denetimleri korunuyor. Veri tabanı şeması ve olay sözleşmesi değişmedi.

## Yerel doğrulama

- Python 3.14.3, FastAPI 0.135.1, test_company_session.py -k "not phase" ile 17 geçti, 13 alt test geçti, 8 kapsam dışı. Yeni deneme modeli testi tamamlanmış görev kaydını yeniden okuyor.
- Node 24.14.0, seçili form ve yönlendirme testleri 4/4. U2 geçici yerel çalıştırıcısı 26/26. U2 için shared-snapshot, lifecycle ve lifecycle-prefix rotaları birlikte derlendi. İzole Next üretim derlemesi geçti.
- Chrome, Pazar & Rakip Analizi. Temsili 403 sonrası yeni 2/64 sınırı, 202 bekleme, elle 1/64 seçimi ve bilinmeyen ret ayrıntısının gizlenmesi doğrulandı. Ayrıca yerel Chrome → Next → FastAPI, sentetik IAM ve veritabanı, mock modeli ile tek 4/192 isteği HTTP 200 döndürdü. Yeniden okunan görev COMPLETED, sayfa hatası yok.
- Geniş Node karşılaştırması (agent-task-flow-viewer, ui-p10j17-ceo, ui02-ceo-provenance, ui02-ceo-source-summary) bu dalda 46 geçti, 2 başarısız. Tabanda 44 geçti, aynı 2 başarısız. Bunlar r05-route-button yokluğu ve SharedSnapshotPanel yerleşimi beklentileri. Konu dışı ekranlar ve bu iki test değiştirilmedi. 4 odaklı test geniş sayıya dahildir.
- İlk yalıtılmış soket denemesi zaman aşımına uğradı ve derleme EPERM verdi. İzinli geçici kopya tekrarları geçti. U2 doğrudan çalıştırmada eksik kurulum nedeniyle durdu, özel çalıştırıcı ve tam rota derlemesiyle geçti.

Canlı oturum, PostgreSQL, gerçek model, bağımsız kabul, CI ve dağıtım yapılmadı. Entegrasyon öncesi yetkili ortamda model ve oturum kabulü ayrı doğrulanmalı. Geri dönüş için bu teslimi ayrı dalda revert edin veya tabandan yeni dal açın.
