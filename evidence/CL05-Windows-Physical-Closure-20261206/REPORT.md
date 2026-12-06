# CL-05 Windows fiziksel kanıtları · 2026-12-06

Merkezi çalışma başı `cd0ea78778df42e8308f7fcc7ecd3dfbd4b9b40e`. Kanonik ürün başı `c5e904d568a03b592575645158b3f452731a0b1a`.

| İş | Durum | Kanıt |
| --- | --- | --- |
| WIN-01 | HOLD | Özgün kilitten Linux host ve GNU Windows target grafikleri çıktı. Libz aday kilidi, fiziksel `libz-sys 1.1.33` eksikliğiyle offline çözümlemede 101 döndürdü. SQLite successor arşivleri de yok. Cargo 0.100.0 manifest ön görüntüsü fiziksel arşivle doğrulandı. |
| WIN-02 | PASS | Önceki dosya adı kuralında eksik olan 23/23 crate için exact kimlik, manifest lisans alanları, mevcut paket içi metinler ve mevcut exact upstream metinleri toplandı. Üç yeni Debian paketinin telif metni kendi DEB arşivinden çıkarıldı. Merkezi lisans uygunluğu açık. |
| WIN-03 | PASS | Tam MXE tabanında salt okunur, ağsız APT simülasyonu. Status hash ve 39/39 paket kontrolü, 36 yükseltme, 3 ekleme, 0 kaldırma, 512 → 515. Yalnız yerel paketler görünürken exact plan eşleşti. |
| WIN-04 | PASS | Exact MXE kaynak commit'inde merkezi staging başarılı. Temiz Expat arşivi üzerinde 6 yama, 17 hunk, 5/5 postimage ve Rev68 kopyasıyla 188/188 dosya SHA-256 eşleşti. |

- Linux host metadata 359 düğüm ve 1116 bağlantı, GNU Windows target metadata 361 düğüm ve 1104 bağlantı. Her iki grafikte `curl-sys`, `libgit2-sys` ve `libssh2-sys` özgün `libz-sys 1.1.29` paketine bağlı. `cargo 0.100.0 → rusqlite 0.40.2 → libsqlite3-sys 0.38.2`; özgün SQLite native özellikleri `bundled` ve `bundled_bindings`.
- `faster-hex 0.10.1 → heapless 0.8.0` kenarının `cfg(not(feature = "alloc"))` kaydı her iki metadata çıktısında duruyor. `faster-hex` için `alloc` ve `std` açık. Bu çözümleme gerçek derleme birimi veya link haritası ölçmedi.
- Tam Rust registry aday satırları, ön görüntü/SHA bilgileri, taranan cache köklerinin anonim kimlikleri ve mevcut transitif lock kayıtları JSON dosyalarında. `sqlcipher-src` isteğe bağlı bir feature gereksinimi. İki özgün grafikte seçilmedi. SQLite override, registry arşivi değişmeden ayrıca onaylanmalı.
- İlk MXE teşhisinde salt okunur dosya sistemi geçici dizin açılmasına izin vermedi. İzole tmpfs sonraki denemeyi mümkün kıldı. İmajın varsayılan APT yapılandırmasıyla ikinci deneme `exit 100` verdi. Başarılı denemede geçici yapılandırma ile uzak depo kaynakları ve listeleri görünür kapsamdan çıkarıldı. APT ve dpkg imajın kendi çalıştırılabilir dosyalarıydı.
- Apple SDK türevi paketlerde upstream lisans politikası kanıt olarak mevcut. Dağıtım yükümlülükleri merkezi incelemede. Ham metadata içindeki yazar/yerel yol alanları yayın paketine alınmadı. Orijinal çözümleme çıktılarının SHA-256 değerleri grafiklerde.
