# B. PostgreSQL çalışma ortamı — %22,22

5 Aralık 2026 · Codex · CL-06 yerel DEV doğrulama kapsamı.

| No | Görev | Ağırlık | Bu tur | Önceki kanıt |
| --- | --- | ---: | --- | --- |
| 8 | İzole PostgreSQL ortamı | %3,70 | BLOCKED. Yerel Docker Linux motoru erişilemedi. | CL-06 OCI katmanları fiziksel olarak doğrulandı. |
| 9 | Çalışma zamanı ABI testi | %3,70 | NOT_RUN. Önceki CL-06 yükleme kapsamı HOLD. | EDB 18.7-3 ZIP ve OpenSSL 3.5.10 DLL sürümleri statik olarak doğrulandı. |
| 10 | İki test veritabanı | %3,70 | NOT_RUN. CL-06 kapsamında 0/2. | 0215 runner iki ayrı loopback DSN ve kısıtlı test rolü bekliyor. |
| 11 | 0194 PostgreSQL testleri | %3,70 | NOT_RUN | Önceki D2 raporu 5/5 PASS. |
| 12 | 0196L Lifecycle testleri | %3,70 | NOT_RUN | Önceki D2 raporu 5/5 PASS. |
| 13 | 0200S Snapshot testleri | %3,70 | NOT_RUN | Önceki D2 raporu 3/3 PASS. |
| | **Toplam hedef ağırlığı** | **%22,22** | **Bu tur doğrulanan tamamlanma %0,00** | |

Satır ağırlıkları yuvarlanmıştır. Önceki D2 raporunun SHA-256 değeri `79085656ad4d782a012642518d9d8724514976082af0c5734c5d04dcfb82cf05`. D2 raporu 13/13 PASS ve sıfır hata, başarısızlık veya atlama bildiriyor. CL-06 ortamında tekrar edilmedi. Runner `scripts/run_pg_acceptance_0215.py`, yerel kaynak commit'i `52219c7a222bae41735c9a9b9f7f7082462982b4` ve runner blob'u `7cde2a62eee46ce4e682451f82a1c6b3245cf94a`.

Docker Desktop başlatma çağrısı, önceki CL-06 HOLD yetkisinin açıkça kaldırılmadığı gerekçesiyle otomatik onay incelemesinde reddedildi. Container başlatılmadı, DLL yüklenmedi, veritabanı veya test çalıştırılmadı. OCI ve wheel yeniden indirilmedi. CL-02 ve AI-BRAIN checkpoint değişmedi. Önceki EDB kanıtı `9c80fb71743ff58ed20b545c790d354c6c829d7c`.
