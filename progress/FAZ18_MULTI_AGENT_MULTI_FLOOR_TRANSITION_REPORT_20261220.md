# Faz 18 — Çoklu Ajan Sistemi ve Mimariye Uygun Çok Katlı Ofis Geçişi Raporu (20 Aralık 2026)

## 1. Kapsam ve Mimari Dayanak (`DESIGN_MASTER` DEC-28B & R05)

Bu geçiş, `AI_Company_OS_DESIGN_MASTER_DOC_REV_0158_RECOVERY_ADAY.md` içindeki **R05 (Çok Katlı Office Engine Yerleşim Grafı)**, **DEC-28B (B-00..B-16 Çok Katlı, Çok Departmanlı AI Şirketi Büyüme Mimarisi)** ve **GROW-11 (Çoklu Ajan Eşzamanlı Görev Yürütme)** şartnamelerine uygun olarak uçtan uca tamamlanmıştır:

1. **R05 Çok Katlı Graf, Portal Rota ve Yaşam Döngüsü Motoru (`product/ai-company-os-backend/app/engines/office_engine/multi_floor_graph.py`):**
   - Kesin `(floor_id, layout_revision, node_id)` kapsam anahtarı (`REC148-O01`).
   - Yönlü `PathEdge` + engel kontrolü + tek yön/kapalı `DoorPortal` reddi (`REC148-O02`, `B-AT-18`).
   - Revizyon sapmasında hareket durdurma ve resync zorunluluğu (`REVISION_DRIFT_RESYNC_REQUIRED`, `REC148-O03`).
   - Yetkisiz kat reddi (`UNAUTHORIZED_FLOOR_DENY`) ve lisanssız varlık engeli (`ASSET_LICENSE_HOLD`, `REC148-O04`, `B-AT-27`).
   - `OfficeFloorPortal` katlar arası A*/Dijkstra rota bulucu (`PLANNED`/`DRAFT`/`DRAINING`/`ARCHIVED` katlar canlı rota olamaz — `B-AT-17`).
   - Kat yaşam döngüsü durum makinesi (`PLANNED → DRAFT → VALIDATING → APPROVAL_PENDING → PUBLISHED → ACTIVE → DRAINING → ARCHIVED`; `VALIDATING → PUBLISHED` atlama yasak, aktif yerleşimli kat arşivlenemez — `B-06.1`, `B-AT-08`, `B-AT-24`) ve 7 sürümlü `FloorTemplateVersion` kataloğu (`B-03.1`).

2. **Fiziksel PostgreSQL 14 Tablolu `ENABLE+FORCE RLS` Çok Katlı Depo (`product/ai-company-os-backend/app/engines/office_engine/postgres_multi_floor_store.py`):**
   - `office_engine_candidate` şemasında 14 tablo (`office_worlds`, `office_buildings`, `office_floors`, `office_departments`, `office_teams`, `office_rooms`, `office_room_department_bindings`, `office_stations`, `office_agent_registry`, `office_agent_placements`, `office_floor_portals`, `office_layout_revisions`, `office_outbox_events`, `office_audit_log`) — tamamı gömülü `ENABLE + FORCE ROW LEVEL SECURITY` ve `product_rls_*` politikalarıyla `PRODUCT_RLS_CATALOG` içine kaydedildi (toplam 8 şema / 53 ürün tablosu).
   - Ajan başına tek aktif birincil yerleşim kısmi benzersiz indeksi (`uq_office_agent_primary_placement`, `B-AT-13`), atomik `FOR UPDATE` istasyon kapasite kilidi (`B-AT-10`), `409 REVISION_CONFLICT` iyimser kilidi (`B-AT-09`), yeni revizyon üreten geri alma (`B-AT-25`), sunucu tarafı `visibility_scope` süzmesi (`B-AT-26/36`), `RESYNC_REQUIRED` outbox tutma sınırı (`B-AT-38`) ve 267 ajanlı `G5` katalog ölçek doğrulaması (`B-AT-31`).

3. **Çoklu Ajan Paralel Dalga & Çok Katlı Orkestrasyon Motoru (`product/ai-company-os-backend/app/core/orchestrator/multi_agent_system.py`):**
   - Mantıksal şirket hiyerarşisi (`Organization → Department → Team → AgentInstance ↔ Skill`) fiziksel katlardan ayrıldı (`B-INV-01`, `B-AT-14`).
   - `core_4` (G0: Kat 0'da 4 çekirdek ajan) ve `multi_floor_company` (G1: 3 aktif katta 6 ajan, 4 dalga, Dalga 2'de 3 paralel ajan) şablonları `concurrent_run_quota` sınırıyla yürütülür.
   - Katlar arası her delegasyon R05 `OfficeFloorPortal` rotasıyla doğrulanır ve yetkili `OfficeOutboxEvent` (`run.started`, `portal.transit`, `run.completed`, `verification.decided`) kayıtları üretilir (`B-INV-02`, `B-AT-21`).
   - Bağımsız QA görevler ayrılığı (`QA_SEPARATION_OF_DUTIES_DENY`), `iv_verified=False` (`B-AT-22`), `human_approval_required=True` ve dürüst yerel AI kanıtı (`spend_allowed=False`, `external_egress=False`) korunur.

4. **FastAPI Yönlendiricisi, Next.js Proxy ve İnteraktif Çok Katlı Arayüz:**
   - Backend: `app/api/multi_floor_office_router.py` (`/api/v1/office/*` 12 uç nokta) + `app/api/demo.py` kaydı.
   - Frontend Proxy: `app/api/office/[...path]/route.ts` (sıkı yol allowlist + `localBackendOrigin()` loopback/Docker allowlist + fail-closed 503).
   - Frontend UI: `features/office/MultiFloorOfficeCenter.tsx` (Bina → Kat → Departman/Oda → Ajan breadcrumb, tembel kat yükleyici, interaktif SVG kat planı + R05 portal rotası, çok katlı paralel dalga yürütücüsü, kat yaşam döngüsü yükseltme, katlar arası ajan transferi, yetkili sunucu araması) — `/`, `/office` ve `/office/premium/unified` sayfalarına bağlandı.

## 2. Doğrulama Sonuçları

- **Hedefli R05 + DEC-28B + Fiziksel PG 17.12 RLS (53 tablo) + 267 Ajan Katalog + Canlı Yerel Ollama (`qwen2.5-coder:3b`) Testleri:** **16/16 PASS** (`11,92 sn`, `0 fail, 0 error, 0 skip`).
- **Tam Birleşik Backend Regresyonu (Canlı PG 17.12 + Canlı Yerel Ollama):** **1.819 test: 1.799 PASS, 0 FAIL, 0 ERROR, 20 SKIP** (`74,24 sn`, `E10-15` `1248.7 rps, p95=3.63ms, 0 error`, log `C:\AIOS\faz18_backend_regression.log`).
- **Frontend Build, Strict TypeScript & Live Loopback Diagnostics:** `Next.js 15.5.29` build PASS, `tsc --noEmit` exit 0, `MVP_LOOPBACK_TEST=1` **18/18 PASS, 0 SKIP**.
- **Canlı Playwright Chromium E2E (`/`, `/office`, `/office/premium/unified`):**
  - `ALL_FAZ18_MULTI_FLOOR_CHROMIUM_E2E_PASS`: Kısıtlı kat sızıntısız (`floor-sec` gizli), Kat 0→1 tembel geçiş, Kat 3 tam yaşam döngüsü (`PLANNED → ACTIVE`, `rev-2`), R05 portal rotası, canlı yerel Ollama 6 ajanlı 3 katlı paralel dalga koşumu (`wi-ma-1797716163467`, `4 Dalga`, `3 Kat`, `5` portal devri, `1702` token, `QA: PASS`, `IV Verified: false`, `Gerçek Yerel AI: true`), katlar arası ajan transferi (`agent-research-0: floor-0 → floor-1`), 0 sayfa hatası, 0 5xx yanıtı.
  - `ALL_FAZ13_17_CHROMIUM_E2E_PASS`: Mevcut pilot ve ticari preflight akışlarında sıfır regresyon.

## 3. Korunan Yetki Sınırları

- Ücretsiz yerel Ollama modu aktiftir (`spend_allowed=False`, `external_egress=False`, `commercial_charging_allowed=False`).
- Ücretli bulut LLM, gerçek ticari tahsilat, gerçek PROD dağıtımı ve `main` dalına birleştirme ayrı H01 onayı gerektirir (`HOLD`).
