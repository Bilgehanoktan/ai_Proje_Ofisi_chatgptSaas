# Sıradaki Adımlar ve Toplu Test Kontrol Listesi (26.12.2026)

Bu dosya, bilgisayar başına geçildiğinde hiçbir adımın atlanmaması için oluşturulmuştur.

## 1. Bilgisayar Başında Çalıştırılacak Toplu Test (Güncel — 27.12.2026)

```powershell
# 1) Backend testleri (8 paket: gorev akisi + Faz 19 + CEO operations + 6 adaptor + web egress + KS/NS sozlesme sicili + D-01..D-04 guard + Faz 5 QA policy)
cd E:\Projeler\AiOs\product\ai-company-os-backend
E:\Projeler\AiOs\.venv\Scripts\python.exe -m unittest tests/test_agent_task_flow_upgrade.py tests/test_faz19_ceo_command_and_catalog_267.py tests/test_ceo_operations_router.py tests/test_company_operational_adapters.py tests/test_research_web_egress.py tests/test_ks_ns_contract_registry.py tests/test_authority_witness_guard_d01_d04.py tests/test_faz5_agent_action_policy.py -v

# 2) Frontend: once calisan pilotu durdur, sonra typecheck + 21 test + build
E:\Projeler\AiOs\durdur.bat
cd E:\Projeler\AiOs\product\ai-company-os-frontend
npm.cmd run typecheck
node --test tests/agent-task-flow-viewer.test.cjs tests/atrium3d-hq-masterplan.test.cjs tests/executive-section-overview.test.cjs tests/executive-operational-panels.test.cjs
npm.cmd run build

# 3) Git durumu kontrol
cd E:\Projeler\AiOs
git status -s
```

## 2. Commit Bekleyen Değişiklikler (Bu Oturumda Tamamlananlar)

- [ ] **Atrium 3D 23 Bölgeli Tek HQ Planı**: `hqMasterPlan.ts`, `layoutSchema.ts`, `sceneBuilder.ts`, `AtriumCanvas.tsx`, `tests/atrium3d-hq-masterplan.test.cjs`
- [ ] **Faz 5 QA Policy Test Düzeltmesi**: `tests/test_faz5_agent_action_policy.py`
- [ ] **UI H01 (IV N/A), Sürüm Temizliği ve Yönetici Sadeleştirmesi**: `features/uiCatalog.json`, `features/ceo-dashboard/Dashboard.tsx`, `features/security/SecurityStudio.tsx`, `features/ceo-dashboard/ExecutiveSectionOverview.tsx`, `features/ceo-dashboard/ExecutiveSectionOverview.module.css`, `tests/executive-section-overview.test.cjs`
- [ ] **Ajan Görev Akışı & Operasyon Köprüleri (%100 Backend ↔ UI Eşleşmesi)**: `app/engines/integrations/document_readonly_intake.py`, `app/engines/knowledge_engine/artifact_archive.py`, `app/core/orchestrator/multi_agent_system.py`, `app/core/orchestrator/ceo_command_engine.py`, `app/api/ceo_command_router.py`, `app/api/ceo_operations_router.py`, `tests/test_agent_task_flow_upgrade.py`, `app/api/ceo/[...path]/route.ts`, `features/ceo-dashboard/AgentTaskFlowViewer.tsx`, `AgentTaskFlowViewer.module.css`, `CeoCommandHeroPanel.tsx`, `CeoDecisionBoxPanel.tsx`, `ArtifactArchivePanel.tsx`, `CommsDraftsPanel.tsx`, `Dashboard.tsx`, `features/finance/LiveBudgetMeterPanel.tsx`, `features/security/AuthorityGuardPanel.tsx`, `features/office/atrium3d/AtriumCanvas.tsx`, `features/office/MultiFloorOfficeCenter.tsx`, `tests/agent-task-flow-viewer.test.cjs`
- [ ] **Faz 20 Tamamlanan 6 Yükseltme + Master Yol Haritası**: `FAZ20_22_MASTER_YOL_HARITASI.md`, `app/engines/security/pii_and_injection_guard.py` (KVKK/PII + Prompt Injection), `POST /api/v1/ceo/directives/simulate` (Ön Simülasyon / Dry-Run), `GET /api/v1/ceo/operations/scorecard` + `AgentScorecardPanel.tsx` (Ajan Performans Karnesi), `GET /api/v1/ceo/directives/stream` (SSE Canlı Dalga Akışı), `app/core/orchestrator/critic_review_loop.py` (Eleştirmen / Critic Çapraz Kontrol), `app/engines/knowledge_engine/artifact_exporter.py` + `GET /api/v1/ceo/operations/artifacts/export` (Tek Tıkla MD / CSV / PDF Yazdır)
- [ ] **Yeni Yetenek UI Panelleri & Canlı Backend Köprüsü**: `app/api/ceo_operations_router.py`, `app/api/demo.py`, `tests/test_ceo_operations_router.py`, `app/api/ceo/[...path]/route.ts`, `features/ceo-dashboard/ProactiveAdvisorPanel.tsx`, `OperationalControlsPanel.tsx`, `tests/executive-operational-panels.test.cjs`
- [ ] **3D Ofis Atmosferi + 267 Ajan Avatarları + Tek Tık Görev Şablonları**: `features/office/atrium3d/sceneBuilder.ts` (masa lambaları, kahve kupaları, klavyeler + geliştirilmiş ajan avatarları), `features/ceo-dashboard/AgentAvatarBadge.tsx`, `AgentCatalog267Panel.tsx`, `CeoCommandHeroPanel.tsx`
- [ ] **D-01..D-04 Yetki / Geri Sarma Koruması + PG DDL**: `app/core/transaction/authority_witness_guard.py`, `tests/test_authority_witness_guard_d01_d04.py`
- [ ] **Salt-Okunur Pazar Araştırması Adaptörü**: `app/engines/skill_engine/research_web_egress.py` (yerel birim testi `tests/test_research_web_egress.py` PC başında eklenecek)
- [ ] **6 Operasyonel Şirket Adaptörü + Testleri**:
  - `app/engines/integrations/document_readonly_intake.py`
  - `app/engines/integrations/comms_readonly_adapter.py`
  - `app/core/orchestrator/proactive_advisor_loop.py`
  - `app/engines/budget_engine/live_usage_meter.py`
  - `app/engines/integrations/h01_alert_notifier.py`
  - `app/engines/knowledge_engine/artifact_archive.py`
  - `tests/test_company_operational_adapters.py`

## 3. Toplu Test Geçtikten Sonra Canlıya Bağlanacaklar (Unutulmayacaklar)

- [x] **Canlı PostgreSQL (`pg16`) & RLS Doğrulaması**: `test_h01_hold_01_02`..`12` + `test_h01_multi_floor_office_pg16.py` (19/19 OK) ve `authority_witness_candidate` DDL (3/3 `FORCE RLS`) `127.0.0.1:55432` üzerinde doğrulandı.
- [ ] **Gerçek Dış Witness / KMS**: `authority_witness_guard.py` içindeki `external_custody_verified` için ayrı yönetim alanlı dış witness bağlantısını kur.
- [x] **Pazar Araştırması Web İzin Listesi & Güvenli Taşıyıcı**: `research_web_egress.py` için DNS/redirect SSRF korumalı `build_safe_http_get_transport` ve `tests/test_research_web_egress.py` eklendi (canlıda `egress_enabled=True` H01 opt-in ile açılır).
- [x] **Proaktif Öneri Döngüsü → CEO Router**: `ceo_operations_router.py` dinamik `errored_agents` / `stale_tasks_over_24h` okumalarıyla bağlandı.
- [x] **Canlı Maliyet Sayacı → FinanceStudio**: `LiveBudgetMeterPanel` + güncellenmiş `FinanceStudio.tsx` başlığı bağlandı.
- [x] **H01 Bildirim Kanalı (Telegram / Slack)**: `h01_alert_notifier.py` env göndericileri ve `ceo_operations_router.py` `_NOTIFIER` / `notify_h01_event` bağlandı (canlı gönderim için `AICOS_H01_LIVE_ALERT_DISPATCH=1` + env anahtarları gerekir).
- [x] **KS-C1..C8 / NS-C1..C8 Sözleşme Çakışması**: `contracts/registry/KS_NS_COLLISION_RESOLUTION_V1.json`, `app/core/contracts/ks_ns_registry.py` ve `tests/test_ks_ns_contract_registry.py` eklendi.
- [ ] **Belge Okuma & E-posta/Takvim Taslak Köprüsü**: `document_readonly_intake.py` ve `comms_readonly_adapter.py` için ikili dosya metin çıkarımı ve salt-okunur kutu bağlayıcısını ekle (gönderim daima H01 onaylı kalacak).
- [ ] **3D Ofis Canlı Görsel İnceleme**: `baslat.bat` sonrası tarayıcıda açıp (`localStorage.removeItem('aios.atrium.prefs')` ile bir kez sıfırlayarak) Aşama 2–4 düzeltmelerini doğrula.
- [ ] **GitHub Push**: Tüm testler ve build yeşil olunca `feature/faz18-multi-agent-multi-floor-20261220` dalına commit + push yap.
