# CL-06 HOLD takip kanıtı · 2026-12-06

Merkezi referans `cd0ea78778df42e8308f7fcc7ecd3dfbd4b9b40e`. Önceki kanıt commit'i `7d2052c499978257183a49d41b434fc19736caea`. Yeni dar kontroller kullanıcı onayıyla yürütüldü.

| Kontrol | Durum | Sonuç |
| --- | --- | --- |
| WIN-05 · normal yükleme | PASS | Windows 26H2 26300.9818, mevcut Python 3.13.17 ve exact EDB 18.7-3 dosya dizini. Belgeli `PQlibVersion` çağrısı 180007 döndürdü. Beş EDB modülü beklenen dizinden yüklendi. Süreç içi modül listesinin önceki ve sonraki farkı kaydedildi. Veritabanı bağlantısı kurulmadı. |
| WIN-05 · 13 delay-import | HOLD | Normal yükleme bu satırları tetiklemedi. Passive modül listesi, fonksiyon çağrısı ve loader çözümleme olayı sağlamaz. Kapanış için ilgili desteklenen istemci senaryosunda her satırın etkinleştiğini gösteren onaylı loader izi gerekiyor. |
| WIN-06 · UID/GID geçişi | PASS | Ağsız, salt okunur exact imajda Gosu binary hash'i yeniden eşleşti. `gosu postgres /usr/bin/id` UID/GID 999/999 ve ek `101(ssl-cert)` grubunu gösterdi. Doğrudan `--user 999:999` aynı UID/GID ile yalnız 999 grubunu verdi. |
| WIN-06 · güvenlik ve bootstrap | HOLD | Aynı offline snapshot ile mevcut govulncheck yeniden çalıştı. Önceki finding kayıtları birebir eşleşti. 59 benzersiz advisory kimliği, 64 modül ve 3 paket finding'i, 0 sembol finding'i. Go 1.24.6 destek dışı, sembol görünürlüğü güvenlik kabulünü kapatmıyor. Gerçek non-root bootstrap NOT_RUN. |

Gosu 1.20, upstream'in güncel yayın olarak gösterdiği sürüm. `GO-2026-6686` için `github.com/moby/sys/user v0.4.1` düzeltme eşiğini karşılıyor. Bu tek advisory sonucu diğer bulguları kapatmıyor. [Go sürüm politikası](https://go.dev/doc/devel/release#policy) · [Advisory](https://pkg.go.dev/vuln/GO-2026-6686) · [Gosu upstream](https://github.com/tianon/gosu/releases/tag/1.20)

Gosu alt süreci yalnız `id` çalıştırdı. PostgreSQL giriş noktası, sunucu başlatma, kurulum, RLS ve RESEARCH çalışma zamanı NOT_RUN. Tarihsel B grubu tekrarlanmadı.
