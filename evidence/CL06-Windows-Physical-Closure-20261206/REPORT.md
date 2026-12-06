# CL-06 Windows fiziksel kanıtları · 2026-12-06

Merkezi çalışma başı `cd0ea78778df42e8308f7fcc7ecd3dfbd4b9b40e`. Kanonik ürün başı `c5e904d568a03b592575645158b3f452731a0b1a`.

| İş | Durum | Kanıt |
| --- | --- | --- |
| WIN-05 | HOLD | Windows 26H2 26300.9818 üzerinde 13/13 kaynak delay-import satırı fiziksel olarak gözlendi. 10 satırda etkili API-set host eşlemesi bulunmadı. Üç `hvsifiletrust.dll` sembolü için System32 kökünde hedef yok. Önceki bağımlılık zincirleri ve güncel API-set pinleri kaydedildi. Runtime izi açık. |
| WIN-06 | HOLD | Exact Gosu 1.20 binary, OCI layer, Go 1.24.6 build-info, iki modül pini, offline advisory veritabanı ve mevcut scanner tanımlandı. OCI Gosu ve entrypoint girişleri 0755, UID/GID 0/0. `postgres` hesabı 999/999 ve root dalındaki `exec gosu postgres` statik kanıta bağlı. Güncel destek ve erişilebilirlik kararı ile gerçek non-root bootstrap kanıtı açık. |
| WIN-07 | PASS | Sabit 155 paketli PostgreSQL 16.16 tabanında yalnız `--preflight-only` ile yedi exact yükseltme; 0 ekleme ve 0 kaldırma. Manifest, config, önceki ve öngörülen envanter, overlay paket hash ve notice pinleri doğrulandı. EDB 18.7-3 için beş DLL bileşen eşlemesi, Psycopg ve tzdata wheel notice metinleri kaydedildi. EDB dağıtım yükümlülükleri merkezi incelemede. |

- WIN-05 runtime izi için aynı Windows sürümü ve exact EDB dosya setiyle onaylı, tecrit edilmiş işlem gerekir. Desteklenen istemci akışı sırasında yüklenen DLL yolları ve loader sonuçları kaydedilmeli. Çağrılan yol gözlenmezse ilgili delay-import satırı açık kalır.
- WIN-06 offline tarama önceki ham kanıtın geri okumasıdır. 64 modül, 3 paket düzeyinde finding, 0 sembol düzeyinde finding. Bu dağılım bir erişilebilirlik veya güvenlik kabulü sağlamaz. Exact advisory snapshot ve scanner hash'leri ile yerinde dosya değerleri kanıtta. Gosu ve govulncheck çalıştırılmadı.
- WIN-07 wheel metinleri arasında Psycopg `LGPL-3.0-only`, tzdata `LICENSE` ve `LICENSE_APACHE` bulunur. EDB dağıtım metinleri ile OpenSSL 3.5.10 upstream lisans metni ayrı kaynak kimlikleriyle saklandı.
- Yeni PostgreSQL çalıştırması, paket kurulumu, RLS ve RESEARCH kabulü NOT_RUN. Önceki B grubu 13/13 tarihsel olarak korundu.
