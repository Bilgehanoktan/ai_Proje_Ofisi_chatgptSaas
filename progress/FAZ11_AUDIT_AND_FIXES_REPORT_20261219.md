# Faz 11 — Bağımsız Denetim, Docker Ağ Düzeltmeleri ve Canlı Ollama/Ofis Köprüsü Raporu (19 Aralık 2026)

## 1. Giderilen Kritik Bulgular

1. **Frontend → Backend Container Ağı (`localBackend.ts` + 12 proxy `route.ts` + `organizationProxy.ts`):**
   - `AICOS_D0_BACKEND_HOST` yalnızca `127.0.0.1` ve `backend` allowlist'i ile desteklendi (diğer tüm değerler fail-closed 503 reddedilir).
   - 12 API proxy rotası + `organizationProxy.ts` `localBackendOrigin()` / `localBackendHost()` üzerinden geçirildi.
   - `tests/mvpProxy.test.cjs` içine `backend` allowlist + geçersiz host reddi testi eklendi (`18/18 PASS, 0 SKIP`).
2. **Backend → PostgreSQL & Ollama Container Ağı (`research_workitem_router.py`, `pilot_local_ai_router.py`, `docker-compose.pilot.yml`):**
   - `AICOS_DOCKER_INTERNAL_PG=1` iken `postgres` servis adı izinli host listesine eklendi; varsayılan ve uzak IP (`10.20.30.40`) fail-closed `RESEARCH_PG_LOCAL_ONLY_HOLD` korundu.
   - `product/ai-company-os-backend/Dockerfile` içine `psycopg[binary]==3.3.10` + `cryptography==51.0.1`, `product/ai-company-os-frontend/Dockerfile` içindeki geçersiz `COPY ... 2>/dev/null || true` sözdizimi temizlendi.
3. **Frontend → Backend → Gerçek Yerel Ollama → Sanal Ofis Köprüsü:**
   - `app/api/pilot_local_ai_router.py` (`POST /api/v1/pilot/run`, `GET /api/v1/pilot/tasks`, `GET /api/v1/pilot/office-state`) ve Next.js proxy rotaları (`/api/pilot/run`, `/api/pilot/office-state`) eklendi.
   - Canlı 4'lü yığında `POST http://127.0.0.1:3000/api/pilot/run` → gerçek yerel Ollama (`qwen2.5-coder:3b`) `HTTP 200` (`all_real=True`, `mock=False`, `364` token, `qa=PASS`) ve `GET http://127.0.0.1:3000/api/pilot/office-state` → `HTTP 200` (`completed=1`, `agents=3`, aynı `workitem_id`) doğrulandı.

## 2. 59 Atlanan Testin Tam Dökümü (Faz 10 → Faz 11)

| Adet | Atlama Nedeni | Durum |
|---:|---|---|
| 37 | `AIOS_PG16_DSN not set` | Canlı PG 17.12 ile **37/37 PASS** doğrulandı |
| 13 | `PG_NOT_CONFIGURED_DISPOSABLE_LOCAL_ONLY` | Disposable lokal PG (`0194`, `0196`, `0200`) |
| 2 | `AIOS_LIVE_OLLAMA_TEST!=1` | Canlı yerel Ollama ile **2/2 PASS** doğrulandı (+1 yeni = **3/3 PASS**) |
| 2 | `AIOS_LIVE_FRONTEND_URL` / `AIOS_PG16_ADMIN_DSN` | Canlı 3'lü yığınla **2/2 PASS** doğrulandı |
| 5 | POSIX / Windows symlink ayrıcalığı | Windows işletim sistemi yapısal sınırı |

## 3. Doğrulama Sonuçları

- **Birleşik Backend Regresyonu (Canlı PG 17.12 + Canlı Yerel Ollama açık):** **1.804 test: 1.784 PASS, 0 FAIL, 0 ERROR, 20 SKIP** (`67,87 sn`, `E10-15` `1596.1 rps, p95=4.55ms, 0 error`, `C:\AIOS\faz11-unified-regression.log`).
- **Frontend Build, Typecheck & Live Loopback:** `Next.js 15.5.29` build PASS, `tsc --noEmit` PASS, `MVP_LOOPBACK_TEST=1` **18/18 PASS, 0 SKIP** (`C:\AIOS\faz11-live-fe-ollama.log`).
- **Canlı Frontend → Ollama → Sanal Ofis E2E:** `POST /api/pilot/run` HTTP 200 (`all_real=True`, `364` token, `qa=PASS`) + `GET /api/pilot/office-state` HTTP 200 (`agents=3`).
- **Docker Container Doğrulaması (Dürüst Durum):** BuildKit üzerinde hem `product-backend` hem `product-frontend` (`next build` dahil) `#32 naming to docker.io/library/product-frontend:latest done` aşamasına kadar derlendi (`C:\AIOS\faz11-docker-e2e.log`); ancak son `unpacking` aşamasında host Docker Desktop Linux motoru EOF/`500` verdi ve yeniden başlatmada `DOCKER_NOT_READY` kaldı. Canlı `docker compose up` koşumu host Docker Desktop motoru sağlıklı duruma geldiğinde Faz 12'de tekrarlanacaktır.
