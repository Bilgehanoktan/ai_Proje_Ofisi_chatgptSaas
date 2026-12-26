# Sıradaki Adımlar ve Toplu Test Kontrol Listesi (26.12.2026)

Bu dosya, bilgisayar başına geçildiğinde hiçbir adımın atlanmaması için oluşturulmuştur.

## 1. Bilgisayar Başında Çalıştırılacak Toplu Test (`NOT_RUN`)

```powershell
# 1) Backend testleri (gorev akisi + Faz 19 + CEO operations router + 6 adaptor + D-01..D-04 guard + Faz 5 QA policy)
cd C:\AIOS\ag-prod-multi-floor-20261220\product\ai-company-os-backend
pytest tests/test_agent_task_flow_upgrade.py tests/test_faz19_ceo_command_and_catalog_267.py tests/test_ceo_operations_router.py tests/test_company_operational_adapters.py tests/test_authority_witness_guard_d01_d04.py tests/test_faz5_agent_action_policy.py -v

# 2) Frontend: typecheck + gorev akisi + 23 bolgeli HQ + yonetici & kontrol paneli testleri + build
cd C:\AIOS\ag-prod-multi-floor-20261220\product\ai-company-os-frontend
npm.cmd run typecheck
node --test tests/agent-task-flow-viewer.test.cjs tests/atrium3d-hq-masterplan.test.cjs tests/executive-section-overview.test.cjs tests/executive-operational-panels.test.cjs
npm.cmd run build

# 3) Git durumu kontrol
cd C:\AIOS\ag-prod-multi-floor-20261220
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

- [ ] **Canlı PostgreSQL (`pg16`) & RLS Doğrulaması**: `test_h01_hold_*_pg16.py` serisini canlı PostgreSQL üzerinde çalıştır ve `authority_witness_candidate` DDL'ini uygula.
- [ ] **Gerçek Dış Witness / KMS**: `authority_witness_guard.py` içindeki `external_custody_verified` için ayrı yönetim alanlı dış witness bağlantısını kur.
- [ ] **Pazar Araştırması Web İzin Listesi**: `research_web_egress.py` için izinli alan adlarını (`allowed_domains`) belirle, HTTP `transport` bağla ve `egress_enabled=True` aç; yerel testini (`test_research_web_egress.py`) ekle.
- [ ] **Proaktif Öneri Döngüsünü CEO Router'a Bağla**: `proactive_advisor_loop.py` çıktılarını `ceo_command_router.py` ve `learning_policy_proposals` ile bağla.
- [ ] **Canlı Maliyet Sayacı → FinanceStudio**: `live_usage_meter.py` çıktısını `FinanceStudio` ekranına bağla.
- [ ] **H01 Bildirim Kanalı**: `h01_alert_notifier.py` için tercih edilen kanalı (Telegram / Slack / mobil bildirim) seçip `live_dispatch_enabled=True` ile aç.
- [ ] **Belge Okuma & E-posta/Takvim Taslak Köprüsü**: `document_readonly_intake.py` ve `comms_readonly_adapter.py` için izinli klasör ve salt-okunur okuma bağlayıcısını ekle (gönderim daima H01 onaylı kalacak).
- [ ] **3D Ofis Canlı Görsel İnceleme**: `Atrium3D_Baslat.bat` ile tarayıcıda açıp etiket okunabilirliği, ışık dengesi ve kamera açılarını kontrol et.
- [ ] **GitHub Push**: Tüm testler yeşil olunca `feature/faz18-multi-agent-multi-floor-20261220` dalına commit + push yap.
