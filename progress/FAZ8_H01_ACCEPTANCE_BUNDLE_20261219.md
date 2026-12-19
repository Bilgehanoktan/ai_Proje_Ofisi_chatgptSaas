# Faz 8 — H01 Ürün Kabul Kanıt Paketi (19 Aralık 2026)

- **Hedef Dal & Sürüm:** `origin/integration/product-dev` @ `776bc1e1`
- **Ürün Manifest Bütünlüğü:** `product/SOURCE_MANIFEST.json` — **681/681 dosya, 0 eksik, 0 SHA-256 uyuşmazlığı**
- **Kabul Akışı:** QA → Teknik Kanıt Doğrulaması → **H01 Nihai Karar**
- **Kapsam:** İzole DEV / Kontrollü Pilot Adayı (**READY FOR H01 DECISION**). `main` dalına birleştirme, gerçek PROD dağıtımı, ücretli bulut harcaması (`spend_allowed=False`) ve harici veri aktarımı (`external_egress=False`) **H01 açık onayı olmadan kapalı/`HOLD`** korunur.

---

## 1. Faz 0–7 Teslim ve Doğrulama Zinciri

| Faz | Commit | Özet |
|---|---|---|
| Faz 0 / 1A–1B | `be7c2c99` | Güncel kaynak doğrulaması (`672/672`), izole ortam kurulumu |
| Faz 1C | `313e7b5e` | Windows `tzdata==2025.3; sys_platform == "win32"` + dinamik `AICOS_D0_BACKEND_PORT` |
| Faz 1D | `7cb8be6b` | FastAPI `0.163.0` OpenAPI rota kontrolü + 6-tuple sahte cursor düzeltmesi |
| Faz 2 | `f6610b6f` | Fiziksel PostgreSQL 17.12 (`47/47 PASS`, 39 RLS tablosu, `pg_dump`/`pg_restore` DR, yük testi) |
| Faz 3 | `f2c293ef` | `fail_run`, `reopen_dag_task_for_retry`, `list_in_flight_runs_for_recovery` ve çok ajanlı PG kurtarma |
| Faz 4–5 | `f2c293ef` | Canlı 3'lü yığın (PG + FastAPI + Next.js + Playwright Chromium) Line A→G + 6 sayfa & Sanal Ofis E2E |
| Faz 6 (PR #63) | `788186f3` | Abonelik `SUSPENDED`/`HOLD` durum koruması (`E10_08_LIFECYCLE_REQUIRED`) + PG restore izolasyonu |
| Faz 7A–7D | `e349d5b1` | Ortak model adaptörü, mock, bulut HOLD stub, loopback-only yerel Ollama (`qwen2.5-coder:3b`), fallback & bütçe |
| Faz 7E–7I | `776bc1e1` | GitHub/Webhook/GDrive salt okunur adaptörler + 3 ajanlı gerçek yerel Ollama AI iş akışı |

---

## 2. Faz 8 Birleşik Kabul Koşumu Kanıtları (`776bc1e1` Üzerinde)

| Doğrulama | Sonuç | Detay |
|---|---|---|
| **Tam Backend Regresyonu (Canlı PG 17.12 + Canlı Yerel Ollama açık)** | **1.797 test: 1.777 PASS, 0 FAIL, 0 ERROR, 20 SKIP** (`46,74 sn`) | Fiziksel PG 47/47 + Faz 3 5/5 + Faz 7 canlı yerel Ollama 12/12 dahil (`C:\AIOS\faz8-unified-regression.log`) |
| **Fiziksel PG Eşzamanlı Yük (`E10-15`)** | **200 ops, 8 worker, 1454.5 rps, p50=1.23ms, p95=2.56ms, 0 error** | Non-superuser `aios_rls_app`, `ENABLE+FORCE RLS` |
| **Fiziksel PG Backup & DR (`E10-14`)** | **PASS** | Gerçek `pg_dump --format=custom` → SHA-256 → tamper tespiti → taze DB `pg_restore` → RLS readback |
| **Canlı 3'lü Yığın — Line A→G RESEARCH E2E** | **1/1 PASS** | Zero-GUC direct-login RLS (`t03_run_a`/`t03_run_b`), CEO WorkItem, `/execute/agent`, 5 Live Studio, Chromium |
| **Canlı 3'lü Yığın — Live MVP Chromium E2E** | **2/2 PASS** | Canlı FastAPI + Next.js + XW1/OBL WorkTypes + Playwright Chromium |
| **Canlı Loopback Frontend Diagnostics** | **17/17 PASS, 0 SKIP** | `real local backend readback` canlı `127.0.0.1:8000` (`14,69 ms`) |
| **Tüm 6 Next.js Sayfası & Sanal Ofis Chromium E2E** | **6/6 PASS** | `/`, `/office`, `/office/premium`, `/office/premium/hybrid` (`canvas=1`), `/office/premium/native` (`canvas=1`), `/office/premium/unified` — hepsi HTTP 200, 0 `pageerror`, 0 `5xx` |
| **Ürün Manifest Bütünlüğü** | **681/681 PASS** | 0 eksik, 0 SHA-256 uyuşmazlığı |

---

## 3. Güncel 24 Alanlık İlerleme ve Kabul Matrisi (`776bc1e1`)

| No | Alan | Durum | Kanıt / Açık H01 Kapısı |
|---:|---|---|---|
| 01 | Frontend | 🟢 VERIFIED | Next 15.5.29 build (`9/9`), `tsc`, `17/17` live loopback, 6/6 Chromium E2E |
| 02 | UI/UX | 🟢 VERIFIED | 6 sayfa render + 0 `pageerror` (erişilebilirlik audit'i pilot sonrası) |
| 03 | Office Engine | 🟢 VERIFIED | `/office` + `/office/premium/*` HTTP 200, Phaser `canvas=1` render |
| 04 | API & Contracts | 🟢 VERIFIED | FastAPI OpenAPI, demo + research + studios + worktypes HTTP 200/403/503 |
| 05 | Backend | 🟢 VERIFIED | 1.797 test: 1.777 PASS, 0 FAIL, 0 ERROR |
| 06 | Orchestrator | 🟢 VERIFIED | 3 ajanlı DAG, paralel kapasite, çökme kurtarma ve gerçek yerel Ollama akışı |
| 07 | Task Engine & DAG | 🟢 VERIFIED | Döngü reddi, bağımlılık, `reopen_dag_task_for_retry`, `list_ready_tasks` |
| 08 | Agent Runtime | 🟢 VERIFIED | Lease/fence, `fail_run`, `retry_run`, snapshot recovery, rol/yetki sınırları |
| 09 | AI Model Gateway | 🟢 VERIFIED *(Yerel)* | Canlı yerel Ollama (`qwen2.5-coder:3b`) + fallback + bütçe limiti; bulut `HOLD` |
| 10 | Skill & Tool Engine | 🟢 VERIFIED *(İzole)* | Skill izin/scope kontrolü; dış araç egress `HOLD` |
| 11 | Database | 🟢 VERIFIED | Fiziksel PG 17.12, 39 tabloda `ENABLE+FORCE RLS`, 2-conn kilit yarışı |
| 12 | Event Store & Messaging | 🟢 VERIFIED *(İzole)* | Outbox sıralama/dedup/idempotency + imzalı loopback webhook |
| 13 | Memory & Knowledge | 🟢 VERIFIED *(Metadata)* | Metadata-only checkpoint (`retrieval_allowed=False`), tenant izolasyonu |
| 14 | Security & IAM | 🟢 VERIFIED *(İzole)* | Ed25519 custody rotasyonu, DB-clock pre-commit fence, cross-tenant 0-row |
| 15 | QA & H01 Kabulü | 🟡 READY FOR H01 | QA/SoD + teknik kanıt tam; **H01 nihai karar bekleniyor** |
| 16 | SaaS & Multi-Tenant | 🟢 VERIFIED *(İzole)* | Abonelik yaşam döngüsü (`E10_08_LIFECYCLE_REQUIRED`), aylık kota, tenant izolasyonu |
| 17 | İş Modülleri | 🟢 VERIFIED *(İzole)* | RESEARCH (canlı yerel AI + PG E2E), XW1 Excel (10 fixture), OBL (G01–G04) |
| 18 | Dış Entegrasyonlar | 🟡 HAZIR / HOLD | GitHub/Webhook/GDrive salt okunur adaptörler test edildi; dış egress `HOLD` |
| 19 | Finans & Billing | 🟡 İZOLE PASS / HOLD | Bütçe rezervasyon/mutabakat/kota PASS; gerçek ticari tahsilat `HOLD` |
| 20 | Test & QA | 🟢 VERIFIED | 1.797 backend + 17 live diagnostics + 6 sayfa Chromium + 47 fiziksel PG |
| 21 | DevOps & Infra | 🟢 VERIFIED *(Yerel)* | Tekrarlanabilir venv + PG 17.12 + Next build + 681/681 manifest |
| 22 | Monitoring & Observability | 🟢 VERIFIED *(İzole)* | PG sunucu saati telemetri ve alarm değerlendirmesi PASS |
| 23 | Backup & DR | 🟢 VERIFIED | Gerçek `pg_dump` → SHA-256 → tamper → `pg_restore` → RLS readback PASS |
| 24 | Dokümantasyon & Katalog | 🟢 VERIFIED | 681/681 manifest + Faz 6 denetim + Faz 8 H01 kabul paketi |

---

## 4. H01 Nihai Karar Kapıları

- **Kapı 1 — Kontrollü Yerel Pilot Başlatma (Faz 9):** Teknik tüm önkoşullar **PASS** (H01 onayıyla başlatılabilir).
- **Kapı 2 — `integration/product-dev` → `main` Merge:** Ayrı H01 onayı gerekir (`main` değiştirilmedi).
- **Kapı 3 — Ücretli Bulut LLM / Harici Egress / Ticari Tahsilat / PROD Deploy:** Varsayılan **HOLD** (`spend_allowed=False`, `external_egress=False`).
