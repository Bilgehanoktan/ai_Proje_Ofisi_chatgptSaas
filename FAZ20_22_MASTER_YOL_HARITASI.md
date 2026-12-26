# AI Company OS — Faz 20–22 Master Yol Haritası (12 Geliştirme Hattı)

Bu dosya `C:\AIOS\ag-prod-multi-floor-20261220` deposunda kalıcı referans olarak saklanır.

## Faz 20 — Hemen Uygulanabilir Çekirdek & Güvenlik Yükseltmeleri
- [x] **#8 Prompt Injection & KVKK/PII Maskeleme Kalkanı**: `app/engines/security/pii_and_injection_guard.py` + direktif belge taraması (EKLENDİ — `NOT_RUN`)
- [x] **#9 Ön Maliyet & Süre Simülatörü (Dry-Run)**: `POST /api/v1/ceo/directives/simulate` + `CeoCommandHeroPanel` ön izleme (EKLENDİ — `NOT_RUN`)
- [x] **#10 Ajan Performans Karnesi & ROI**: `GET /api/v1/ceo/operations/scorecard` + Raporlar ekranı karne kartı (EKLENDİ — `NOT_RUN`)
- [ ] **#5 Canlı Akış (SSE/WebSocket) & Acil Durdurma**: Dalga çalışırken satır satır canlı akış ve H01 durdurma butonu.
- [ ] **#6 Otomatik İç Düzeltme (Critic / Debate Döngüsü)**: QA/Uyum uyarısında H01'e gelmeden 1-2 tur iç revizyon.
- [ ] **#1b Tek Tıkla PDF / Excel / Markdown İndirme**: Arşiv ve görev akışı kartlarından dosya dışa aktarma.

## Faz 21 — Gerçek Araçlar, Hafıza & Otomasyon
- [ ] **#1a Hibrit AI Model Yönlendirme**: `.env` + sert bütçe tavanlı yerel Ollama + opsiyonel Gemini/OpenAI yönlendirici.
- [ ] **#2 Kalıcı Şirket Hafızası (Kurumsal RAG)**: Yalnızca H01 onaylı raporlar ve salt-okunur belgelerden otomatik referans.
- [ ] **#3 Zamanlanmış Şirket Rutinleri + Canlı Telegram/Slack H01 Bildirimi**: Haftalık otomatik taslak + cepten bildirim.
- [ ] **#11 Kodsuz Süreç Tasarımcısı (Playbook Builder)**: Özel departman iş akışları oluşturma ve kaydetme.
- [ ] **#1 (Rakip Açığı) MCP & A2A Protokol Köprüsü**: Harici SaaS/CRM/GitHub araçlarına standart MCP bağlantısı.
- [ ] **#2 (Rakip Açığı) İzole Python Analiz Sandbox'ı**: Analist ve mühendis ajanların izole ortamda gerçek hesap/test çalıştırması.

## Faz 22 — Üretim Sertleştirme & Ölçekleme
- [ ] **#4 Canlı PostgreSQL (`pg16` + 53 Tablo RLS) + Canlı Web Araştırması (`transport`)**: Kalıcı veritabanı ve canlı TÜİK/TCMB/Resmî Gazete taraması.
- [ ] **#3 (Rakip Açığı) Aşama Bazlı Checkpoint & Time-Travel Replay**: Revizyonlarda yalnızca ilgili aşamadan devam etme.
- [ ] **#4 (Rakip Açığı) Sürekli Kalite Ölçümü (Golden Dataset Evals + OpenTelemetry GenAI)**.
- [ ] **#7 Gerçek Kullanıcı Girişi, SSO & RBAC (Multi-Tenant)**: CEO / Departman Yöneticisi / Denetçi rolleri.
- [ ] **#12 Türkçe Sesli Komut (Voice-to-Directive) & Şifreli Yedekleme/Geri Yükleme (DR)**.
