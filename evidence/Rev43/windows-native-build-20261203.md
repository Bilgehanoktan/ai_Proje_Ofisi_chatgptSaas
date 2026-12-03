# Windows native derleme kanıtı · 3 Aralık 2026

Ürün kaynak tabanı Rev54 `c5e904d568a03b592575645158b3f452731a0b1a`. İzole geliştirme kanıtı.

## CL-01 · Araçlar ve girdiler

- Ağ kapalı Windows Sandbox'ta Strawberry Perl 5.42.3, sabit OpenSSL kaynağından Text::Template 1.56'yı yükledi. Gerekli beş native bileşenin yolu doğrulandı. Çıktı `42`, işlem kodu `0`. İki ek DLL arşivin `perl/bin` üyelerinden alındı.
- NASM 3.02 konukta x64 COFF nesnesi üretti. MSVC 14.52.37025 nesneyi bağladı ve `nasm_smoke` dışa aktarımı doğrulandı.
- Maturin 1.16.0 Windows x64 wheel'inin Sigstore doğrulaması yayın iş akışını, sürüm etiketini, kaynak commit'ini ve SHA-256 değerini eşleştirdi. Kaynak incelemesi eşleşen MSVC host ve hedefle yapılan sabit çevrimdışı wheel komutuna bağlı.
- CFFI 2.1.0 resmi kaynak arşivindeki 13 derleme girdisi yayın commit'iyle eşleşti. CPython 3.13.17 için izole x64 wheel üretildi. RECORD 30 dosyayı doğruladı. Sentetik C çağrısı ve callback ayrı ayrı `42` döndürdü. Wheel SHA-256 `e102b029690e850ebba3e75d5df278c50f4bd0414ab010ea1db7d42dba203409`.
- Cargo vendor ağacındaki 2.488 dosya ve 32 paket özeti doğrulandı. Geçmiş Rev42-H kilidinin kapsamı korundu ve ayrı yerel CL-02 geliştirme kilidi üretildi.

## CL-02 · OpenSSL ve Cryptography

- Resmi OpenSSL 4.0.4 arşivi SHA-256 ile doğrulandı ve ağ kapalı Windows Sandbox'ta MSVC `VC-WIN64A no-shared` yapılandırması geçti.
- Paylaşılan dizinde üretilen yedi COFF arşivinin başlangıç başlığı sıfırlanmıştı. Konuk diskine alınan 6.052 kaynak ve 1.393 çalışma dosyası yeniden doğrulandı. Yedi arşiv doğrulanmış AMD64 COFF nesnelerinden konuk diskinde yeniden üretildi. `legacy.dll` bağlama adımı geçildi. Taşınan nesnelerde eksik PDB uyarıları gözlendi.
- Tam OpenSSL ve upstream test sonucu, Cryptography 50.0.2 wheel'i ve wheel içindeki OpenSSL çalışma zamanı bu kayıtta onaylanmış durumda değil.

## CL-03/04 · İmzalı regresyonlar

Rev54 tabanındaki 12 aday dosyanın başlangıç sürümleri eşleşti. İzole kaynak arşivindeki 593 ürün dosyası manifestle doğrulandı. Signed History, Signed Consumer ve ilgili CL-03/04 regresyonları için 12 modülde 159 test yöntemi bağlandı. Çalıştırma doğrulanmış wheel'i bekliyor.

## CL-05 ve C07/C08 · Windows frontend

- İki Expat yaması resmi arşiv üzerinde doğrulandı. GLib GVDB girdisi sabit GNOME commit'inden hazırlandı. Windows Sharp 0.35.6 eklentisi, libvips 8.18.8 DLL'lerini kendi paketinde taşıyor. W8'de yüklenen DLL'ler paket içeriğine ve yamalı dosya özetlerine bağlanmalı.
- Sharp 0.35.6 npm grafiği paket kurulumu veya kurulum betiği çalıştırmadan çözüldü. Yayıncı taban kilidi SHA-256 `a231d3b4af04d091c5a4cea6e308a6121f92e5fc180ac7139ea434d461d44d4c`. Yamalı native paket, tam Windows derlemesi ve Chromium testi açık.

## CL-07 · Birleştirme

Proje sahibinin onayı alındı. Teknik sonuçlar doğrulanana kadar `main` birleştirmesi açık.
