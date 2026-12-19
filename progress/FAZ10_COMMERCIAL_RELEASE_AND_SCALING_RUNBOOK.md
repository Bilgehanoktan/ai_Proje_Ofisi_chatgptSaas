# Faz 10 — Ticari Yayın, Dağıtım ve Ölçeklendirme Runbook'u

## 1. Varsayılan Çalışma Modu (H01 Kararı: 19 Aralık 2026)

- **Aktif Mod:** Ücretsiz Yerel Pilot (`FREE_LOCAL`, yerel Ollama `qwen2.5-coder:3b`/`7b`, `AICOS_PAID_BILLING_ENABLED=0`, `AICOS_CLOUD_LLM_ENABLED=0`).
- **Ücretli Altyapı Hazırlığı:**
  - `app/engines/billing/commercial_billing_gate.py`: `FREE_LOCAL`, `STARTER_PILOT`, `PRO_TEAM`, `ENTERPRISE` plan kataloğu, upgrade/downgrade proje sınırı kontrolü, deterministik SHA-256 fatura taslağı, `StripeBillingHoldStub` (`COMMERCIAL_BILLING_HOLD`).
  - `app/engines/model_gateway/local_adapters.py`: `CloudAdapterHoldStub` (OpenAI & Gemini, `EXTERNAL_PROVIDER_EGRESS_HOLD`).
  - `app/core/platform/postgres_e10_platform_ops_store.py`: `E10-08` abonelik yaşam döngüsü (`E10_08_LIFECYCLE_REQUIRED`), `E10-09` aylık kota, `E10-13` telemetri/alarm.

## 2. Container & Dağıtım (`product/docker-compose.pilot.yml`)

```powershell
# Yerel/Staging başlatma (şifre ortam değişkeniyle verilir, dosyaya gömülmez)
$env:POSTGRES_PASSWORD = "<strong-local-password>"
docker compose -f product/docker-compose.pilot.yml up --build -d
```

- Backend ve Frontend imajları non-root (`USER aios`) ve `HEALTHCHECK` tanımlıdır.
- Portlar yalnızca loopback (`127.0.0.1:8000`, `127.0.0.1:3000`) üzerine bağlıdır; üretimde TLS sonlandırmalı reverse proxy arkasına alınmalıdır.

## 3. Ölçeklendirme, Yedekleme ve Kurtarma

- **Doğrulanmış PG Yük Kapasitesi (`E10-15`):** 8 eşzamanlı worker × 25 RLS transaction = 200 ops, `1454.5 rps`, `p50=1.23ms`, `p95=2.56ms`, `0 hata`.
- **Yedekleme & DR (`E10-14`):** `pg_dump --format=custom` → SHA-256 bütünlük doğrulaması → izole hedefe `pg_restore` → non-superuser RLS doğrulaması.
- **Çökme Kurtarma (`Faz 3`):** `list_in_flight_runs_for_recovery` → `revoke_agent_run_lease` → `reopen_dag_task_for_retry` → `reconcile_budget_ledger_and_runs`.

## 4. Ücretli Ticari Mod Aktivasyon Kapısı (H01 Yetkisi)

Ücretli bulut LLM veya Stripe tahsilatı açılmadan önce:
1. H01 yazılı aktivasyon onayı ve bütçe üst sınırı belirlenir.
2. Gizli anahtarlar yalnızca HSM/KMS veya güvenli secret manager üzerinden enjekte edilir (repo/log/env dosyasına yazılmaz).
3. `CloudAdapterHoldStub` ve `StripeBillingHoldStub` yerine yetkili canlı adaptörler devreye alınır ve bağımsız güvenlik/regresyon testi koşulur.
