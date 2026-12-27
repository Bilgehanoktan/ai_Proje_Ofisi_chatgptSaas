# Dış Witness / KMS Mimari Taslağı (D-01..D-04)

Bu belge, `product/ai-company-os-backend/app/core/transaction/authority_witness_guard.py` içindeki `external_custody_verified` ve `production_grant` bayraklarını `False` (güvenli varsayılan) durumundan canlı üretim onayına taşıyacak dış Witness ve KMS/HSM mimarisini tanımlar.

## 1. Güven Sınırı ve Ayrı Yönetim Alanı (Separate Admin Domain)

Aynı PostgreSQL kümesi veya aynı VM/hesap üzerinde çalışan bir witness, geri sarma (snapshot rollback) veya yönetici yetki ihlaline karşı bağımsız kanıt üretmez. Bu nedenle hedef mimari üç ayrı güven alanına bölünür:

| Alan | Bileşen | Yetki / İzolasyon |
| --- | --- | --- |
| **Çalışma Alanı (App / DB)** | AI Company OS backend + PG16 (`authority_witness_candidate`) | `authority_root_ledger`, `effect_sink_consumptions`, `restore_quarantine_events` tablolarını RLS altında tutar; witness imzalama anahtarına erişemez. |
| **Dış Witness Alanı** | Ayrı bulut hesabı veya bağımsız host üzerinde çalışan append-only Witness servisi (`witness_domain_id`) | Monotonik `seq`, `root_sha`, `key_sha` ve `recovery_epoch` değerlerini saklar; yalnızca mTLS + imzalı CAS isteklerini kabul eder. |
| **KMS / HSM Alanı** | Donanım veya yönetilen KMS (Ed25519 / ECDSA P-256) | Özel anahtar dışarı çıkarılmaz (non-exportable); yalnızca özet (`sha256`) imzalama ve açık anahtar özeti (`key_sha`) doğrulama API'si sunar. |

## 2. Monotonik Kök Defteri ve CAS Akışı

`AuthorityRootState` alanları:
- `witness_domain_id`: Benzersiz witness alanı kimliği.
- `seq`: Her kök ilerlemesinde kesinlikle `+1` artan pozitif tamsayı (`1 <= seq < 2^63`).
- `root_sha`: 64 haneli hex SHA-256 kök özeti.
- `key_sha`: İmzayı üreten KMS/HSM açık anahtarının SHA-256 özeti.
- `recovery_epoch`: Her yedekten dönüşte (restore) monotonik olarak artırılan dönem numarası.

Her yan etki (effect) gönderimi öncesinde `EffectDispatchRequest` akışı:
1. Uygulama yerel PG16 `authority_root_ledger` durumunu okur ve `expected_root_seq`, `expected_root_sha`, `expected_epoch` alanlarını doldurur.
2. Dış Witness servisine güncel `external_witness_epoch` ve `root_sha` sorgusu yapılır.
3. `expected_root_seq` / `expected_root_sha` uyuşmazsa `GUARD_ROOT_CAS_CONFLICT` veya `GUARD_STALE_ROOT` ile işlem reddedilir.
4. `external_witness_epoch > expected_epoch` ise geri sarma (restore replay) tespit edilir; `GUARD_RESTORE_REPLAY_DETECTED` fırlatılır ve sistem `GUARD_RECOVERY_READ_ONLY` moduna alınır.
5. `effect_sink_consumptions` üzerinde `(scope_sha, binding_sha, tx_ref)` daha önce tüketilmişse `GUARD_ALREADY_CONSUMED` döner ve tekrar (`retry_allowed=False`) engellenir.
6. Dış sonuç belirsizse kayıt `restore_quarantine_events` / karantina durumuna alınır ve sonraki çağrılar `GUARD_QUARANTINED_UNKNOWN` ile durdurulur.

## 3. KMS / HSM Zarf İmzalama ve `key_sha` Rotasyonu

- **İmza Yükü (Canonical Payload)**: `(witness_domain_id, seq, root_sha, recovery_epoch, scope_sha, binding_sha, request_sha, tx_ref, effect_kind)`.
- **Saklama**: Özel anahtar KMS/HSM içinde kalır; backend ve PG16 yalnızca `key_sha` ve açık anahtarı (JWKS / pinlenmiş sertifika) bilir.
- **Rotasyon**: Yeni anahtar üretilir → Witness servisi çift doğrulama penceresinde (eski + yeni `key_sha`) yeni `seq` kaydıyla geçişi imzalar → eski anahtar imzalama için kapatılır, yalnızca geçmiş makbuz doğrulaması için saklanır.
- **İptal (Revocation)**: Anahtar sızıntısı şüphesinde KMS anahtarı devre dışı bırakılır, `recovery_epoch` artırılır ve tüm açık effect talepleri karantinaya alınır.

## 4. Restore-Replay Karantina Protokolü

1. Veritabanı yedeği geri yüklendiğinde (`pg_restore` / snapshot), uygulama otomatik olarak **read-only** açılır (`GUARD_RECOVERY_READ_ONLY`).
2. Dış Witness servisinden en güncel `external_witness_epoch` ve son `seq` çekilir.
3. Yedekteki `recovery_epoch` daha düşükse `GUARD_RESTORE_REPLAY_DETECTED` olayı `restore_quarantine_events` tablosuna yazılır.
4. H01 insan onayıyla belirsiz (`UNKNOWN`) tüm `tx_ref` kayıtları dış sistemlerle uzlaştırılır.
5. Yeni `recovery_epoch` KMS/HSM ile imzalanarak Witness defterine işlenmeden yazma/etki izni açılmaz.

## 5. Tehdit ve Arıza Modları (Fail-Closed Matrisi)

| Durum | Tetiklenen Kod | Davranış |
| --- | --- | --- |
| Witness erişilemez / zaman aşımı | `GUARD_RECOVERY_READ_ONLY` | Yan etki gönderilmez; beklemeye alınır. |
| Eski yedekten dönüş | `GUARD_RESTORE_REPLAY_DETECTED` | Tüm dispatch durur, karantina kaydı açılır. |
| Çakışan eşzamanlı kök güncellemesi | `GUARD_ROOT_CAS_CONFLICT` | İkinci işlem reddedilir, yeniden okuma gerekir. |
| Yanlış witness alanı / tenant | `GUARD_DOMAIN_MISMATCH` | Anında ret (`retry_allowed=False`). |
| Aynı `tx_ref` tekrar denemesi | `GUARD_ALREADY_CONSUMED` | Çift yan etki (double-spend/send) engellenir. |
| Önceki çağrının sonucu belirsiz | `GUARD_QUARANTINED_UNKNOWN` | İnsan/H01 uzlaştırmasına kadar bloklanır. |
| Geçersiz özet / kimlik formatı | `GUARD_INVALID_INPUT` | Giriş doğrulamasında anında ret. |

## 6. `external_custody_verified = True` Geçiş Kriterleri

`GuardReceipt.external_custody_verified` ve `production_grant` yalnızca şu 5 koşulun tamamı canlı kanıtla doğrulandığında `True` yapılmalıdır:

1. Dış Witness servisi uygulama ve PG16 ile **ayrı yönetim hesabı / ayrı hata alanında** çalışıyor.
2. İmzalama anahtarı **non-exportable KMS/HSM** üzerinde tutuluyor ve `key_sha` rotasyon testi geçti.
3. Gerçek bir **yedekten dönüş (restore replay) tatbikatı** canlıda `GUARD_RESTORE_REPLAY_DETECTED` üretti.
4. Witness kesintisi sırasında sistemin **fail-closed** (`GUARD_RECOVERY_READ_ONLY`) kaldığı doğrulandı.
5. Tüm `KS-C1..C8` ve `NS-C1..C8` sahip imzaları (`OWNER_PENDING_HOLD` → `APPROVED`) tamamlandı.
