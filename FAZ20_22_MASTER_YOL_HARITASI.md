# AI Company OS — Faz 20–22 Master Yol Haritası (12 Geliştirme Hattı)

Bu dosya `E:\Projeler\AiOs` deposunda kalıcı referans olarak saklanır.

## Faz 20 — Hemen Uygulanabilir Çekirdek & Güvenlik Yükseltmeleri (Tamamlandı)
- [x] **#8 Prompt Injection & KVKK/PII Maskeleme Kalkanı**: `app/engines/security/pii_and_injection_guard.py` + direktif belge taraması (DOĞRULANDI)
- [x] **#9 Ön Maliyet & Süre Simülatörü (Dry-Run)**: `POST /api/v1/ceo/directives/simulate` + `CeoCommandHeroPanel` ön izleme (DOĞRULANDI)
- [x] **#10 Ajan Performans Karnesi & ROI**: `GET /api/v1/ceo/operations/scorecard` + Raporlar ekranı karne kartı (DOĞRULANDI)
- [x] **#5 Canlı Akış (SSE/WebSocket) & Acil Durdurma**: `GET /api/v1/ceo/directives/stream` canlı dalga akışı (DOĞRULANDI)
- [x] **#6 Otomatik İç Düzeltme (Critic / Debate Döngüsü)**: `app/core/orchestrator/critic_review_loop.py` QA/Uyum iç revizyonu (DOĞRULANDI)
- [x] **#1b Tek Tıkla PDF / Excel / Markdown İndirme**: `app/engines/knowledge_engine/artifact_exporter.py` + `/api/v1/ceo/operations/artifacts/export` (DOĞRULANDI)

## Faz 21 — Gerçek Araçlar, Hafıza & Otomasyon
- [ ] **#1a Hibrit AI Model Yönlendirme**: `.env` + sert bütçe tavanlı yerel Ollama + opsiyonel Gemini/OpenAI yönlendirici.
- [ ] **#2 Kalıcı Şirket Hafızası (Kurumsal RAG)**: Yalnızca H01 onaylı raporlar ve salt-okunur belgelerden otomatik referans.
- [ ] **#3 Zamanlanmış Şirket Rutinleri + Canlı Telegram/Slack H01 Bildirimi**: Telegram/Slack env göndericileri ve router bağlantısı eklendi (`h01_alert_notifier.py`, `ceo_operations_router.py`); zamanlanmış rutinler açık.
- [ ] **#11 Kodsuz Süreç Tasarımcısı (Playbook Builder)**: Özel departman iş akışları oluşturma ve kaydetme.
- [ ] **#1 (Rakip Açığı) MCP & A2A Protokol Köprüsü**: Harici SaaS/CRM/GitHub araçlarına standart MCP bağlantısı.
- [ ] **#2 (Rakip Açığı) İzole Python Analiz Sandbox'ı**: Analist ve mühendis ajanların izole ortamda gerçek hesap/test çalıştırması.

## Faz 22 — Üretim Sertleştirme & Ölçekleme
- [ ] **#4 Canlı PostgreSQL (`pg16` + 53 Tablo RLS) + Canlı Web Araştırması (`transport`)**: Kalıcı veritabanı ve canlı TÜİK/TCMB/Resmî Gazete taraması.
- [ ] **#3 (Rakip Açığı) Aşama Bazlı Checkpoint & Time-Travel Replay**: Revizyonlarda yalnızca ilgili aşamadan devam etme.
- [ ] **#4 (Rakip Açığı) Sürekli Kalite Ölçümü (Golden Dataset Evals + OpenTelemetry GenAI)**.
- [ ] **#7 Gerçek Kullanıcı Girişi, SSO & RBAC (Multi-Tenant)**: CEO / Departman Yöneticisi / Denetçi rolleri.
- [ ] **#12 Türkçe Sesli Komut (Voice-to-Directive) & Şifreli Yedekleme/Geri Yükleme (DR)**.
