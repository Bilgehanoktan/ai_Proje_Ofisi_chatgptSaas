# B. PostgreSQL çalışma ortamı — %22,22 tamamlandı

5 Aralık 2026 · Codex · CL-06 izole yerel DEV. Kullanıcının açık onayı sonrası önceki HOLD, aşağıdaki altı görevin yürütülmesi için kaldırıldı.

| No | Görev | Ağırlık | Sonuç |
| --- | --- | ---: | --- |
| 8 | İzole PostgreSQL ortamı | %3,70 | PASS. PostgreSQL 16.16, ayrı Docker bridge ağı, yalnız IPv4 loopback portu, geçici tmpfs ve `--pull never`. |
| 9 | Çalışma zamanı ABI testi | %3,70 | PASS. CPython 3.13.17 x64, psycopg 3.3.9 saf Python, `PQlibVersion=180007`, yüklenen beş DLL’nin tümü EDB 18.7-3 dizininden. `OpenSSL_version(0)` sonucu 3.5.10. |
| 10 | İki test veritabanı | %3,70 | PASS, 2/2. İki ayrı geçici veritabanına bağlanıldı. Test rolünde SUPERUSER, BYPASSRLS, CREATEDB ve CREATEROLE yoktu. |
| 11 | 0194 PostgreSQL testleri | %3,70 | PASS, 5/5 |
| 12 | 0196L Lifecycle testleri | %3,70 | PASS, 5/5 |
| 13 | 0200S Snapshot testleri | %3,70 | PASS, 3/3 |
| | **Tamamlanan B ağırlığı** | **%22,22** | **6/6 görev, 13/13 test** |

Satır ağırlıkları yuvarlanmıştır. Testlerin tamamında 0 başarısızlık, 0 hata ve 0 atlama görüldü.

## Doğrulama kanıtı

- Kaynak commit’i `4c4589c18f9c2386b03296ce398f4027574a06c3`. Manifest `117b88ef661eabf30b3f731a1f28a7ff5d0911c6` üzerinden 594 kaynak dosyası ve özgün runner üzerinden beş DDL pini doğrulandı. Runner blob’u `7cde2a62eee46ce4e682451f82a1c6b3245cf94a`.
- PostgreSQL 16.16 Linux/amd64 manifesti `sha256:d755a91aff87574a57060f86ecc0d55f83ccb51ceec6ec6f904c1210d018d998`. Mevcut OCI index, manifest, config ve 13 katman tekrar hash kontrolünden geçirildi. Docker yükleme sonrası manifest eşleşti. İki yerel wheel’in hash ve boyutları doğrulandı. OCI veya wheel yeniden indirilmedi.
- EDB 18.7-3 arşiv SHA-256 `94467cc84fef454fd38706fe22596065bf3deab6e45e3514e8aeae5111db6523`. Beş DLL için Authenticode `Valid`, imzalayan EDB Corporation. Önceki EDB 18.7-2 ve fiziksel kanıtlar korundu.
- Python NuGet SHA-256 `dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5`. Mevcut sabitlenmiş paketten ayrı dizine çıkarıldı.
- İlk denemede Docker’ın internal ağı ana makineye port yayımlamadı. Container ve ağ kaldırıldı. Başarılı deneme ayrı bridge ağı ve `127.0.0.1` port eşlemesiyle yürütüldü. İkinci container ve ağ da kaldırıldı.
- Önceki D2 raporunun SHA-256 değeri `79085656ad4d782a012642518d9d8724514976082af0c5734c5d04dcfb82cf05`. Bu kayıttaki 13/13, CL-06 ortamında yeniden çalıştırılan özgün testlerin sonucudur.

## Özgün runner çıktısı

Yerel `B-PG13-RESULT.json` SHA-256 `5bff33c7fefdf6503426bb35efa1526544a5acaf33468a935733bad3cf0d4cf3`.

```json
{
  "revision": "0215",
  "status": "D0_PG_DIAGNOSTIC_PASS",
  "source_verified": true,
  "ddl_verified": true,
  "actual_pg": "13/13_PASS",
  "rls": "NOT_RUN",
  "independent_acceptance": "HOLD",
  "suites": [
    {
      "suite": "0194",
      "expected": 5,
      "status": "PASS",
      "ran": 5,
      "failures": 0,
      "errors": 0,
      "skips": 0,
      "expected_failures": 0,
      "unexpected_successes": 0
    },
    {
      "suite": "0196L",
      "expected": 5,
      "status": "PASS",
      "ran": 5,
      "failures": 0,
      "errors": 0,
      "skips": 0,
      "expected_failures": 0,
      "unexpected_successes": 0
    },
    {
      "suite": "0200S",
      "expected": 3,
      "status": "PASS",
      "ran": 3,
      "failures": 0,
      "errors": 0,
      "skips": 0,
      "expected_failures": 0,
      "unexpected_successes": 0
    }
  ],
  "source_files": 594
}
```

Ayrı RLS kabul testi çalıştırılmadı. Bağımsız kabul ile tam güvenlik ve lisans onayı HOLD. CL-02 ve AI-BRAIN checkpoint değişmedi.
