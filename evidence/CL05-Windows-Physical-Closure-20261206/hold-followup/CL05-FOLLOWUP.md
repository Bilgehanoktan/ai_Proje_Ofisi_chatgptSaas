# CL-05 HOLD takip kanıtı · 2026-12-06

Merkezi referans `cd0ea78778df42e8308f7fcc7ecd3dfbd4b9b40e`. Önceki kanıt commit'i `ec1e3d1b85f6e5a718e8b94455cc4762662bfc05`.

**WIN-01 · PASS, izole offline çözümleme.** Üç successor arşivi crates.io'dan alındı ve önceki sabit SHA-256 değerleriyle 3/3 eşleşti. Özgün 410 arşiv yeniden indirilmedi. Fiziksel Cargo 0.100.0 normalized manifestinin kopyasında yalnız `dependencies.rusqlite.version` alanı 0.40.0'dan 0.41.0'a değiştirildi. Cargo, bu kopyayı yol override'ı olarak seçti.

Exact Linux MXE imajında ağ kapalıyken üç successor seçildi. Aynı aday kilitle Linux host ve GNU Windows target `cargo metadata --locked --offline` çalıştırmaları PASS. Host 359 düğüm ve 1116 bağlantı, Windows target 361 düğüm ve 1104 bağlantı. `libz-sys 1.1.33` ilk aday kilitten korundu. Aday kilit delta'sı ayrıca `rusqlite 0.41.0`, `libsqlite3-sys 0.39.0` ve `cargo 0.100.0` yol override'ını gösteriyor. İlave transitif paket indirmesi gerekmedi. İsteğe bağlı SQLCipher dalı kullanılmadı.

Aday Cargo.lock SHA-256 `b2904e26fb1636924994e6dcbfc8b97c6f005b52d8b72ac16ba66f4744489195`. Paket, resolver logunu, iki grafiği, lock delta'sını ve native lisans metinlerini içerir. Arşiv başlıkları bundled zlib 1.4 ve SQLite 3.54.0 sürümlerini bildiriyor. Gerçek link seçimi, native build ve runtime NOT_RUN. Aday override ve lisans uygunluğu merkezi değerlendirmeye açık.
