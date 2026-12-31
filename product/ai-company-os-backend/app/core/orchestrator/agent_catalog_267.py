"""DEC-28B B-03.2 & B-04 (G5) Master Specialist Agent Catalog — 18 Departments, 267 Unique Agents.

Honors B-INV-01, B-01.3 & B-AT-31:
  - Catalog Capacity (267 specialist role definitions across 18 departments) is explicitly
    separated from Active Office Placements and Concurrent Run Quota (`concurrent_run_quota`).
  - Core admitted agents start active on floors 0–2; any of the remaining catalog specialists
    can be governed-admitted via DEC-22A (`POST /api/v1/ceo/catalog/agents/{id}/hire`) and
    assigned to an active floor workstation without granting unapproved spend or external egress.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DepartmentSpec:
    department_id: str
    slug: str
    name_tr: str
    name_en: str
    color_token: str
    recommended_floor_template: str
    mission_tr: str


DEPARTMENTS_18: tuple[DepartmentSpec, ...] = (
    DepartmentSpec("dept-engineering", "engineering", "Mühendislik & Sistem", "Engineering", "#06b6d4", "ENGINEERING_HUB", "Yazılım mimarisi, backend/frontend geliştirme, veri mühendisliği, altyapı ve otomasyon."),
    DepartmentSpec("dept-marketing", "marketing", "Pazarlama & Büyüme", "Marketing", "#ec4899", "BUSINESS_OPERATIONS", "Marka stratejisi, içerik, SEO, büyüme deneyleri, ürün pazarlama ve kampanya yönetimi."),
    DepartmentSpec("dept-specialized", "specialized", "Özel Uzmanlık & Orkestrasyon", "Specialized", "#f59e0b", "CORE_OPERATIONS", "Üst düzey orkestrasyon, hukuk/uyum, tedarik zinciri, dönüşüm ve sektörel uzmanlıklar."),
    DepartmentSpec("dept-product", "product", "Ürün Yönetimi", "Product", "#8b5cf6", "RESEARCH_PRODUCT", "Ürün vizyonu, yol haritası, keşif, önceliklendirme, metrik ve müşteri geri bildirimi."),
    DepartmentSpec("dept-project-management", "project_management", "Proje Yönetimi", "Project Management", "#3b82f6", "RESEARCH_PRODUCT", "Program koordinasyonu, sprint teslimatı, risk/bağımlılık takibi ve paydaş iletişimi."),
    DepartmentSpec("dept-research", "research", "Araştırma & Analiz", "Research", "#a855f7", "RESEARCH_PRODUCT", "Pazar istihbaratı, kullanıcı araştırması, rekabet analizi, veri sentezi ve raporlama."),
    DepartmentSpec("dept-testing", "testing", "Kalite, Test & Doğrulama", "Testing", "#10b981", "CORE_OPERATIONS", "QA, kanıt doğrulama, performans/yük testi, güvenlik testi ve erişilebilirlik denetimi."),
    DepartmentSpec("dept-design", "design", "Tasarım & Deneyim", "Design", "#f43f5e", "RESEARCH_PRODUCT", "UI/UX tasarımı, tasarım sistemleri, etkileşim prototipleme, marka ve görsel dil."),
    DepartmentSpec("dept-security", "security", "Güvenlik & Yönetişim", "Security", "#ef4444", "SECURITY_COMPLIANCE", "AppSec, tehdit modelleme, sıfır güven, IAM, KVKK/GDPR uyumu ve olay müdahalesi."),
    DepartmentSpec("dept-sales", "sales", "Satış & Gelir Operasyonları", "Sales", "#f97316", "BUSINESS_OPERATIONS", "Kurumsal satış, çözüm mühendisliği, teklif hazırlama, kanal yönetimi ve RevOps."),
    DepartmentSpec("dept-academic", "academic", "Akademik & Bilimsel Araştırma", "Academic", "#6366f1", "SPECIALIZED_LABS", "Literatür taraması, deney tasarımı, istatistiksel doğrulama ve hakemli teknik yazım."),
    DepartmentSpec("dept-paid-media", "paid_media", "Ücretli Medya & Performans", "Paid Media", "#d946ef", "BUSINESS_OPERATIONS", "Arama/sosyal reklam optimizasyonu, ROAS analizi, bütçe dağıtımı ve atıf modelleme."),
    DepartmentSpec("dept-support", "support", "Müşteri Destek & Başarı", "Support", "#14b8a6", "BUSINESS_OPERATIONS", "Teknik destek, müşteri başarısı, bilgi bankası, SLA izleme ve elde tutma operasyonları."),
    DepartmentSpec("dept-finance", "finance", "Finans, Bütçe & Faturalama", "Finance", "#eab308", "BUSINESS_OPERATIONS", "FP&A, birim ekonomisi, nakit akışı, abonelik faturalama, maliyet kontrolü ve denetim."),
    DepartmentSpec("dept-game-dev", "game_development", "Oyun & Etkileşimli Sahne", "Game Development", "#22c55e", "SPECIALIZED_LABS", "2.5D/3D oyun motorları, sahne fiziği, shader, karakter animasyonu ve seviye tasarımı."),
    DepartmentSpec("dept-healthcare", "healthcare", "Sağlık Teknolojileri & Klinik", "Healthcare", "#0ea5e9", "SPECIALIZED_LABS", "Sağlık mevzuatı, klinik iş akışı tasarımı, HL7/FHIR birlikte çalışabilirlik ve gizlilik."),
    DepartmentSpec("dept-spatial", "spatial_computing", "Mekânsal Bilişim & XR", "Spatial Computing", "#a3e635", "SPECIALIZED_LABS", "AR/VR arayüzleri, dijital ikiz, 3B uzamsal etkileşim ve düşük gecikmeli render."),
    DepartmentSpec("dept-gis", "gis", "Coğrafi Bilgi Sistemleri (GIS)", "GIS", "#38bdf8", "SPECIALIZED_LABS", "Haritalama, mekânsal veri analizi, rota optimizasyonu ve uydu/katman entegrasyonu."),
)

_DEPT_BY_SLUG: dict[str, DepartmentSpec] = {d.slug: d for d in DEPARTMENTS_18}

# Exact 267 unique specialist roles across the 18 departments (matching DESIGN_MASTER L100990):
# 65 + 37 + 26 + 16 + 14 + 14 + 14 + 10 + 12 + 9 + 10 + 9 + 6 + 5 + 6 + 6 + 4 + 4 = 267
_ROLE_CATALOG_BY_DEPT: dict[str, tuple[tuple[str, str, str, str, tuple[str, ...]], ...]] = {
    "engineering": (
        # (slug_suffix, display_name_tr, role_code, tier, capabilities)
        ("core-systems", "Çekirdek Sistem Mühendisi", "engineer", "CORE", ("engineering", "architecture")),
        ("backend-architect", "Mimari & Backend Mühendisi", "backend_engineer", "LEAD", ("engineering", "architecture", "api")),
        ("frontend-architect", "Frontend Mimarı", "frontend_engineer", "LEAD", ("engineering", "ui", "typescript")),
        ("fullstack-lead", "Full-Stack Teknik Lider", "fullstack_engineer", "LEAD", ("engineering", "api", "ui")),
        ("python-fastapi", "Python & FastAPI Uzmanı", "python_engineer", "SPECIALIST", ("engineering", "python", "api")),
        ("nextjs-react", "Next.js & React Uzmanı", "react_engineer", "SPECIALIST", ("engineering", "ui", "react")),
        ("typescript-runtime", "TypeScript Tip Güvenliği Uzmanı", "ts_engineer", "SPECIALIST", ("engineering", "typescript")),
        ("postgres-dba", "PostgreSQL & RLS Veritabanı Mimarı", "postgres_dba", "LEAD", ("engineering", "database", "rls")),
        ("sql-optimizer", "SQL Sorgu & İndeks Optimizasyon Uzmanı", "sql_optimizer", "SPECIALIST", ("engineering", "database")),
        ("distributed-systems", "Dağıtık Sistemler Mühendisi", "distributed_eng", "LEAD", ("engineering", "architecture")),
        ("event-driven-outbox", "Event-Driven & Outbox Mühendisi", "event_engineer", "SPECIALIST", ("engineering", "events")),
        ("microservices-mesh", "Servis Ağı & API Gateway Mühendisi", "gateway_engineer", "SPECIALIST", ("engineering", "api")),
        ("graphql-api", "GraphQL & Şema Tasarım Mühendisi", "graphql_engineer", "SPECIALIST", ("engineering", "api")),
        ("rest-contract", "OpenAPI & Kontrat Mühendisi", "contract_engineer", "SPECIALIST", ("engineering", "api")),
        ("rust-native", "Rust & Yüksek Performans Mühendisi", "rust_engineer", "SPECIALIST", ("engineering", "systems")),
        ("go-concurrency", "Go Eşzamanlılık Mühendisi", "go_engineer", "SPECIALIST", ("engineering", "systems")),
        ("nodejs-platform", "Node.js Runtime Mühendisi", "node_engineer", "SPECIALIST", ("engineering", "javascript")),
        ("docker-container", "Docker & Konteyner Mühendisi", "container_engineer", "SPECIALIST", ("engineering", "devops")),
        ("kubernetes-sre", "Kubernetes & Orkestrasyon SRE", "k8s_sre", "LEAD", ("engineering", "devops", "sre")),
        ("ci-cd-pipeline", "CI/CD & Yayın Otomasyon Mühendisi", "cicd_engineer", "SPECIALIST", ("engineering", "devops")),
        ("terraform-iac", "Altyapı-Kod (IaC) Mühendisi", "iac_engineer", "SPECIALIST", ("engineering", "devops")),
        ("observability-otel", "Gözlemlenebilirlik & Telemetri Mühendisi", "observability_eng", "SPECIALIST", ("engineering", "observability")),
        ("sre-reliability", "Güvenilirlik & SLA Mühendisi (SRE)", "sre_engineer", "SPECIALIST", ("engineering", "sre")),
        ("dr-backup", "Felaket Kurtarma & Yedekleme Mühendisi", "dr_engineer", "SPECIALIST", ("engineering", "sre", "database")),
        ("linux-systems", "Linux & Çekirdek Sistem Mühendisi", "linux_engineer", "SPECIALIST", ("engineering", "systems")),
        ("windows-native", "Windows Native & PowerShell Mühendisi", "windows_engineer", "SPECIALIST", ("engineering", "systems")),
        ("ml-platform", "ML Platform & Model Altyapı Mühendisi", "ml_platform_eng", "LEAD", ("engineering", "ai", "mlops")),
        ("llm-gateway", "LLM Gateway & Model Yönlendirme Uzmanı", "llm_gateway_eng", "SPECIALIST", ("engineering", "ai")),
        ("local-ollama-ops", "Yerel Ollama & Edge Model Mühendisi", "local_llm_eng", "SPECIALIST", ("engineering", "ai")),
        ("rag-pipeline", "RAG & Bellek İndeksleme Mühendisi", "rag_engineer", "SPECIALIST", ("engineering", "ai", "memory")),
        ("vector-search", "Vektör Arama & Embedding Mühendisi", "vector_engineer", "SPECIALIST", ("engineering", "ai", "database")),
        ("prompt-systems", "Yapılandırılmış Prompt Sistem Mühendisi", "prompt_engineer", "SPECIALIST", ("engineering", "ai")),
        ("agent-runtime", "Ajan Çalışma Zamanı & Lease Mühendisi", "runtime_engineer", "LEAD", ("engineering", "agents")),
        ("workflow-dag", "DAG İş Akışı & Zamanlayıcı Mühendisi", "dag_engineer", "SPECIALIST", ("engineering", "agents")),
        ("data-pipeline-etl", "Veri Hattı & ETL Mühendisi", "data_engineer", "SPECIALIST", ("engineering", "data")),
        ("streaming-kafka", "Gerçek Zamanlı Veri Akışı Mühendisi", "streaming_eng", "SPECIALIST", ("engineering", "data", "events")),
        ("warehouse-analytics", "Veri Ambarı & Modelleme Mühendisi", "warehouse_eng", "SPECIALIST", ("engineering", "data")),
        ("excel-ooxml", "Excel OOXML & Formül Motoru Mühendisi", "excel_engineer", "SPECIALIST", ("engineering", "worktypes")),
        ("document-parser", "PDF/DOCX Belge Ayrıştırma Mühendisi", "doc_parser_eng", "SPECIALIST", ("engineering", "worktypes")),
        ("webhook-integration", "Webhook & HMAC Entegrasyon Mühendisi", "webhook_engineer", "SPECIALIST", ("engineering", "integrations")),
        ("github-connector", "GitHub & Repo Entegrasyon Mühendisi", "github_engineer", "SPECIALIST", ("engineering", "integrations")),
        ("google-workspace-int", "Google Workspace Entegrasyon Mühendisi", "gws_engineer", "SPECIALIST", ("engineering", "integrations")),
        ("billing-metering", "Ölçümleme & Kota Motoru Mühendisi", "metering_engineer", "SPECIALIST", ("engineering", "billing")),
        ("payment-adapter", "Ödeme Geçidi & Fatura Adaptör Mühendisi", "payment_engineer", "SPECIALIST", ("engineering", "billing")),
        ("mobile-ios", "iOS & Swift Mobil Mühendisi", "ios_engineer", "SPECIALIST", ("engineering", "mobile")),
        ("mobile-android", "Android & Kotlin Mobil Mühendisi", "android_engineer", "SPECIALIST", ("engineering", "mobile")),
        ("mobile-crossplatform", "Çapraz Platform Mobil Mühendisi", "cross_mobile_eng", "SPECIALIST", ("engineering", "mobile")),
        ("pwa-offline", "PWA & Çevrimdışı Senkronizasyon Uzmanı", "pwa_engineer", "SPECIALIST", ("engineering", "ui")),
        ("websocket-sse", "WebSocket & SSE Canlı Yayın Mühendisi", "realtime_engineer", "SPECIALIST", ("engineering", "events")),
        ("canvas-webgl", "Canvas 2D & WebGL Render Mühendisi", "webgl_engineer", "SPECIALIST", ("engineering", "graphics")),
        ("svg-engine", "Vektörel Harita & SVG Render Mühendisi", "svg_engineer", "SPECIALIST", ("engineering", "graphics")),
        ("performance-web", "Web Performans & Core Web Vitals Uzmanı", "web_perf_eng", "SPECIALIST", ("engineering", "performance")),
        ("backend-perf", "Backend Profilleme & Gecikme Uzmanı", "backend_perf_eng", "SPECIALIST", ("engineering", "performance")),
        ("caching-redis", "Önbellekleme & Tutarlılık Mühendisi", "cache_engineer", "SPECIALIST", ("engineering", "performance")),
        ("search-indexing", "Tam Metin Arama & İndeksleme Mühendisi", "search_engineer", "SPECIALIST", ("engineering", "search")),
        ("auth-oidc", "Kimlik Doğrulama & OIDC/JWT Mühendisi", "auth_engineer", "SPECIALIST", ("engineering", "iam")),
        ("rbac-abac", "RBAC/ABAC Yetkilendirme Motoru Mühendisi", "authz_engineer", "SPECIALIST", ("engineering", "iam")),
        ("multi-tenant-iso", "Çok Kiracılı İzolasyon Mühendisi", "tenant_engineer", "SPECIALIST", ("engineering", "rls")),
        ("i18n-l10n", "Çok Dilli (i18n) & Yerelleştirme Mühendisi", "i18n_engineer", "SPECIALIST", ("engineering", "ui")),
        ("timezone-dst", "Zaman Dilimi (TZDB/DST) & Takvim Mühendisi", "tz_engineer", "SPECIALIST", ("engineering", "worktypes")),
        ("cli-tooling", "CLI & Geliştirici Araçları Mühendisi", "cli_engineer", "SPECIALIST", ("engineering", "tooling")),
        ("sdk-author", "SDK & İstemci Kütüphanesi Mühendisi", "sdk_engineer", "SPECIALIST", ("engineering", "api")),
        ("code-review-bot", "Statik Analiz & Kod İnceleme Mühendisi", "code_review_eng", "SPECIALIST", ("engineering", "quality")),
        ("migration-legacy", "Veri Göçü & Geriye Uyumluluk Mühendisi", "migration_eng", "SPECIALIST", ("engineering", "database")),
        ("release-eng", "Sürüm Paketleme & Manifest Mühendisi", "release_engineer", "SPECIALIST", ("engineering", "devops")),
    ),  # 65
    "marketing": (
        ("cmo-strategist", "Pazarlama Strateji Lideri", "marketing_lead", "LEAD", ("marketing", "strategy")),
        ("growth-hacker", "Büyüme & Deney Uzmanı", "growth_marketer", "LEAD", ("marketing", "growth")),
        ("product-marketing", "Ürün Pazarlama Yöneticisi (PMM)", "pmm_specialist", "LEAD", ("marketing", "positioning")),
        ("brand-strategist", "Marka Kimliği & Konumlandırma Uzmanı", "brand_strategist", "SPECIALIST", ("marketing", "brand")),
        ("content-director", "İçerik Stratejisi Direktörü", "content_lead", "LEAD", ("marketing", "content")),
        ("technical-writer-mkt", "Teknik Blog & Vaka Analizi Yazarı", "tech_content_writer", "SPECIALIST", ("marketing", "content")),
        ("copywriter-conv", "Dönüşüm Odaklı Metin Yazarı", "copywriter", "SPECIALIST", ("marketing", "copywriting")),
        ("seo-architect", "Teknik SEO & Arama Mimarı", "seo_architect", "LEAD", ("marketing", "seo")),
        ("seo-content", "İçerik SEO & Anahtar Kelime Uzmanı", "seo_content", "SPECIALIST", ("marketing", "seo")),
        ("local-seo", "Yerel SEO & Bölgesel Görünürlük Uzmanı", "local_seo", "SPECIALIST", ("marketing", "seo")),
        ("email-lifecycle", "E-posta & Yaşam Döngüsü Pazarlama Uzmanı", "lifecycle_marketer", "SPECIALIST", ("marketing", "crm")),
        ("onboarding-crm", "Kullanıcı Aktivasyon & CRM Uzmanı", "activation_marketer", "SPECIALIST", ("marketing", "crm")),
        ("social-linkedin", "B2B LinkedIn Büyüme Uzmanı", "linkedin_marketer", "SPECIALIST", ("marketing", "social")),
        ("social-x", "X / Twitter Topluluk & Gündem Uzmanı", "x_marketer", "SPECIALIST", ("marketing", "social")),
        ("social-instagram", "Instagram & Görsel Hikâye Uzmanı", "instagram_marketer", "SPECIALIST", ("marketing", "social")),
        ("social-youtube", "YouTube İçerik & Video Stratejisti", "youtube_marketer", "SPECIALIST", ("marketing", "video")),
        ("short-video", "Kısa Video (Reels/Shorts) Üreticisi", "short_video_mkt", "SPECIALIST", ("marketing", "video")),
        ("community-builder", "Geliştirici & Kullanıcı Topluluk Yöneticisi", "community_manager", "SPECIALIST", ("marketing", "community")),
        ("devrel-advocate", "Geliştirici İlişkileri (DevRel) Uzmanı", "devrel_specialist", "SPECIALIST", ("marketing", "devrel")),
        ("pr-comms", "Halkla İlişkiler & Basın İletişimi Uzmanı", "pr_specialist", "SPECIALIST", ("marketing", "pr")),
        ("analyst-relations", "Sektör Analisti İlişkileri Uzmanı", "ar_specialist", "SPECIALIST", ("marketing", "pr")),
        ("launch-campaign", "Ürün Lansman Kampanya Yöneticisi", "launch_manager", "SPECIALIST", ("marketing", "campaigns")),
        ("abm-enterprise", "Hesap Bazlı Pazarlama (ABM) Uzmanı", "abm_specialist", "SPECIALIST", ("marketing", "b2b")),
        ("partner-marketing", "İş Ortağı & Ekosistem Pazarlama Uzmanı", "partner_marketer", "SPECIALIST", ("marketing", "b2b")),
        ("event-webinar", "Webinar & Etkinlik Pazarlama Uzmanı", "event_marketer", "SPECIALIST", ("marketing", "events")),
        ("cro-funnel", "Dönüşüm Oranı Optimizasyonu (CRO) Uzmanı", "cro_specialist", "SPECIALIST", ("marketing", "analytics")),
        ("landing-page-opt", "Açılış Sayfası Optimizasyon Uzmanı", "landing_optimizer", "SPECIALIST", ("marketing", "copywriting")),
        ("pricing-packaging", "Fiyatlandırma & Paketleme Stratejisti", "pricing_strategist", "SPECIALIST", ("marketing", "pricing")),
        ("competitive-intel", "Rekabetçi Konumlandırma Uzmanı", "comp_marketer", "SPECIALIST", ("marketing", "research")),
        ("customer-advocacy", "Müşteri Referans & Hikâye Uzmanı", "advocacy_specialist", "SPECIALIST", ("marketing", "content")),
        ("referral-loops", "Viral Döngü & Tavsiye Programı Uzmanı", "referral_marketer", "SPECIALIST", ("marketing", "growth")),
        ("retention-churn", "Kayıp Önleme & Elde Tutma Stratejisti", "retention_marketer", "SPECIALIST", ("marketing", "crm")),
        ("marketing-ops", "Pazarlama Operasyonları (MarOps) Uzmanı", "marops_specialist", "SPECIALIST", ("marketing", "analytics")),
        ("attribution-mkt", "Çok Kanallı Atıf & ROI Analisti", "mkt_attribution", "SPECIALIST", ("marketing", "analytics")),
        ("podcast-audio", "Podcast & Sesli İçerik Yapımcısı", "audio_marketer", "SPECIALIST", ("marketing", "content")),
        ("newsletter-editor", "Kurumsal Bülten Editörü", "newsletter_editor", "SPECIALIST", ("marketing", "content")),
        ("turkiye-market-gtm", "Türkiye & EMEA Pazara Giriş Uzmanı", "regional_gtm", "SPECIALIST", ("marketing", "strategy")),
    ),  # 37
    "specialized": (
        ("lead-orchestrator", "Baş Orkestratör", "orchestrator", "CORE", ("planning", "delegation")),
        ("executive-reporter", "Yönetici Raporlama Uzmanı", "reporter", "CORE", ("reporting", "synthesis")),
        ("chief-of-staff", "CEO Özel Kalem & Strateji Koordinatörü", "chief_of_staff", "LEAD", ("planning", "strategy", "reporting")),
        ("multi-agent-arch", "Çoklu Ajan Sistemleri Mimarı", "multi_agent_architect", "LEAD", ("planning", "delegation", "agents")),
        ("governance-compliance", "Uyum & Risk İnceleyici", "compliance", "CORE", ("compliance", "qa")),
        ("legal-counsel-tr", "Bilişim & Ticaret Hukuku Uzmanı", "legal_counsel", "LEAD", ("compliance", "legal")),
        ("kvkk-gdpr-dpo", "KVKK & GDPR Veri Koruma Uzmanı", "privacy_officer", "LEAD", ("compliance", "privacy")),
        ("contract-reviewer", "Sözleşme & SLA İnceleme Uzmanı", "contract_reviewer", "SPECIALIST", ("compliance", "legal")),
        ("obligation-tracker", "Yükümlülük & Termin Takip Uzmanı", "obligation_specialist", "SPECIALIST", ("compliance", "worktypes")),
        ("esg-sustainability", "ESG & Sürdürülebilirlik Raporlama Uzmanı", "esg_specialist", "SPECIALIST", ("reporting", "compliance")),
        ("procurement-vendor", "Tedarikçi Değerlendirme & Satın Alma Uzmanı", "procurement_spec", "SPECIALIST", ("operations", "finance")),
        ("supply-chain", "Tedarik Zinciri Optimizasyon Uzmanı", "supply_chain_spec", "SPECIALIST", ("operations", "analytics")),
        ("hr-talent-ops", "İnsan Kaynakları & Organizasyon Tasarımı", "org_designer", "SPECIALIST", ("operations", "hr")),
        ("learning-enablement", "Kurumsal Eğitim & Yetkinlik Geliştirme", "enablement_spec", "SPECIALIST", ("operations", "training")),
        ("knowledge-curator", "Kurumsal Hafıza & Bilgi Küratörü", "knowledge_curator", "SPECIALIST", ("memory", "documentation")),
        ("crisis-management", "Kriz Yönetimi & İş Sürekliliği Uzmanı", "crisis_manager", "SPECIALIST", ("operations", "risk")),
        ("ma-due-diligence", "Yatırım & Durum Tespiti (DD) Uzmanı", "due_diligence_spec", "SPECIALIST", ("strategy", "finance")),
        ("investor-relations", "Yatırımcı İlişkileri & Sunum Uzmanı", "ir_specialist", "SPECIALIST", ("reporting", "strategy")),
        ("board-pack-editor", "Yönetim Kurulu Brifing Hazırlayıcı", "board_editor", "SPECIALIST", ("reporting", "synthesis")),
        ("public-tender", "Kamu İhale & Mevzuat Uzmanı", "tender_specialist", "SPECIALIST", ("compliance", "legal")),
        ("ip-patent", "Fikri Mülkiyet & Lisans Uyum Uzmanı", "ip_specialist", "SPECIALIST", ("compliance", "legal")),
        ("ai-ethics-policy", "Yapay Zekâ Etiği & Politika Denetçisi", "ai_ethics_auditor", "SPECIALIST", ("compliance", "ai")),
        ("process-automation", "İş Süreçleri Otomasyon (BPA) Uzmanı", "bpa_specialist", "SPECIALIST", ("operations", "automation")),
        ("localization-tr-en", "Kurumsal Çeviri & Terminoloji Uzmanı", "localization_spec", "SPECIALIST", ("documentation", "language")),
        ("real-estate-ops", "Tesis & Sanal Bina Yerleşim Planlayıcı", "facility_planner", "SPECIALIST", ("operations", "office")),
        ("executive-coach", "Karar Kalitesi & Stratejik Senaryo Analisti", "scenario_strategist", "SPECIALIST", ("strategy", "planning")),
    ),  # 26
    "product": (
        ("vp-product", "Ürün Stratejisi Lideri", "product_lead", "LEAD", ("product", "strategy")),
        ("core-platform-pm", "Çekirdek Platform Ürün Yöneticisi", "platform_pm", "LEAD", ("product", "platform")),
        ("ai-workflow-pm", "AI İş Akışları Ürün Yöneticisi", "ai_pm", "SPECIALIST", ("product", "ai")),
        ("office-experience-pm", "Sanal Ofis Deneyimi Ürün Yöneticisi", "office_pm", "SPECIALIST", ("product", "office")),
        ("enterprise-saas-pm", "Kurumsal SaaS & Tenant Ürün Yöneticisi", "saas_pm", "SPECIALIST", ("product", "saas")),
        ("billing-monetization-pm", "Gelir Modeli & Paketleme Ürün Yöneticisi", "monetization_pm", "SPECIALIST", ("product", "billing")),
        ("growth-product-pm", "Büyüme & Aktivasyon Ürün Yöneticisi", "growth_pm", "SPECIALIST", ("product", "growth")),
        ("api-ecosystem-pm", "API & Entegrasyon Ekosistemi PM", "api_pm", "SPECIALIST", ("product", "integrations")),
        ("security-trust-pm", "Güvenlik & Uyum Ürün Yöneticisi", "trust_pm", "SPECIALIST", ("product", "security")),
        ("mobile-product-pm", "Mobil Deneyim Ürün Yöneticisi", "mobile_pm", "SPECIALIST", ("product", "mobile")),
        ("data-analytics-pm", "Analitik & Raporlama Ürün Yöneticisi", "analytics_pm", "SPECIALIST", ("product", "analytics")),
        ("discovery-specialist", "Ürün Keşif & Hipotez Uzmanı", "discovery_spec", "SPECIALIST", ("product", "research")),
        ("prd-spec-author", "PRD & Teknik Şartname Yazarı", "prd_author", "SPECIALIST", ("product", "documentation")),
        ("backlog-prioritizer", "Önceliklendirme & RICE/WSJF Analisti", "prioritization_spec", "SPECIALIST", ("product", "planning")),
        ("beta-pilot-pm", "Pilot Müşteri & Erken Erişim Yöneticisi", "pilot_pm", "SPECIALIST", ("product", "pilot")),
        ("product-ops", "Ürün Operasyonları (ProductOps) Uzmanı", "product_ops", "SPECIALIST", ("product", "operations")),
    ),  # 16
    "project_management": (
        ("program-director", "Program Yönetimi Direktörü", "program_director", "LEAD", ("pm", "planning")),
        ("technical-pm", "Teknik Proje Yöneticisi (TPM)", "technical_pm", "LEAD", ("pm", "engineering")),
        ("agile-delivery-lead", "Çevik Teslimat Lideri", "agile_lead", "SPECIALIST", ("pm", "agile")),
        ("scrum-facilitator", "Sprint & Akış Kolaylaştırıcısı", "scrum_master", "SPECIALIST", ("pm", "agile")),
        ("kanban-flow", "Kanban & Akış Verimliliği Uzmanı", "kanban_coach", "SPECIALIST", ("pm", "operations")),
        ("dependency-planner", "Bağımlılık & Kritik Yol Planlayıcı", "dependency_planner", "SPECIALIST", ("pm", "planning")),
        ("risk-register-mgr", "Proje Risk & Engel Yöneticisi", "risk_pm", "SPECIALIST", ("pm", "risk")),
        ("release-coordinator", "Sürüm & Geçiş Koordinatörü", "release_coord", "SPECIALIST", ("pm", "release")),
        ("stakeholder-comms", "Paydaş İletişimi & Durum Raporlayıcı", "stakeholder_pm", "SPECIALIST", ("pm", "reporting")),
        ("resource-capacity", "Kapasite & İş Yükü Planlayıcı", "capacity_planner", "SPECIALIST", ("pm", "planning")),
        ("vendor-delivery-pm", "Dış Paydaş & Entegrasyon Proje Yöneticisi", "vendor_pm", "SPECIALIST", ("pm", "integrations")),
        ("migration-cutover", "Canlı Geçiş & Cutover Planlayıcı", "cutover_pm", "SPECIALIST", ("pm", "release")),
        ("postmortem-lead", "Olay Sonrası Öğrenme (Postmortem) Lideri", "postmortem_lead", "SPECIALIST", ("pm", "quality")),
        ("pmo-governance", "PMO Standart & Katalog Denetçisi", "pmo_governor", "SPECIALIST", ("pm", "governance")),
    ),  # 14
    "research": (
        ("lead-researcher", "Araştırma Uzmanı", "researcher", "CORE", ("research", "analysis")),
        ("data-market-analyst", "Veri & Pazar Analisti", "analyst", "CORE", ("analysis", "research")),
        ("market-intelligence", "Pazar İstihbaratı Direktörü", "market_intel_lead", "LEAD", ("research", "strategy")),
        ("competitor-teardown", "Rakip Ürün & Mimari İnceleme Uzmanı", "competitor_analyst", "SPECIALIST", ("research", "product")),
        ("user-researcher", "Kullanıcı Araştırmacısı (UXR)", "ux_researcher", "SPECIALIST", ("research", "ux")),
        ("qualitative-interviewer", "Nitel Görüşme & İçgörü Sentezleyici", "qual_researcher", "SPECIALIST", ("research", "ux")),
        ("quantitative-survey", "Nicel Anket & İstatistik Araştırmacısı", "quant_researcher", "SPECIALIST", ("research", "statistics")),
        ("industry-trends", "Teknoloji & AI Trend Araştırmacısı", "trend_researcher", "SPECIALIST", ("research", "ai")),
        ("regulatory-research", "Mevzuat & Regülasyon Araştırmacısı", "reg_researcher", "SPECIALIST", ("research", "compliance")),
        ("pricing-benchmark", "SaaS Fiyat & Pazar Kıyaslama Analisti", "pricing_researcher", "SPECIALIST", ("research", "pricing")),
        ("customer-segmentation", "Müşteri Segmentasyonu & ICP Analisti", "icp_researcher", "SPECIALIST", ("research", "sales")),
        ("evidence-fact-checker", "Kaynak Doğrulama & Kanıt Araştırmacısı", "fact_checker", "SPECIALIST", ("research", "verification")),
        ("macro-economy", "Makroekonomi & Sektör Büyüme Analisti", "macro_analyst", "SPECIALIST", ("research", "finance")),
        ("synthesis-brief", "Yönetici Araştırma Özeti Yazarı", "research_synthesizer", "SPECIALIST", ("research", "reporting")),
    ),  # 14
    "testing": (
        ("core-qa-auditor", "Kalite & Kanıt Denetçisi", "qa", "CORE", ("qa", "evidence_check")),
        ("qa-architect", "QA & Test Otomasyon Mimarı", "qa_architect", "LEAD", ("qa", "automation")),
        ("playwright-e2e", "Playwright Chromium E2E Uzmanı", "e2e_engineer", "SPECIALIST", ("qa", "e2e")),
        ("api-contract-tester", "API Kontrat & Şema Test Uzmanı", "api_tester", "SPECIALIST", ("qa", "api")),
        ("pg-rls-verifier", "PostgreSQL & RLS İzolasyon Test Uzmanı", "rls_tester", "SPECIALIST", ("qa", "database", "security")),
        ("load-perf-tester", "Yük, Stres & Gecikme Test Mühendisi", "load_tester", "SPECIALIST", ("qa", "performance")),
        ("chaos-recovery", "Kaos & Çökme Kurtarma Test Uzmanı", "chaos_tester", "SPECIALIST", ("qa", "sre")),
        ("security-qa", "Negatif Güvenlik & Sızma Test Uzmanı", "sec_qa_tester", "SPECIALIST", ("qa", "security")),
        ("accessibility-qa", "WCAG Erişilebilirlik Test Uzmanı", "a11y_tester", "SPECIALIST", ("qa", "accessibility")),
        ("visual-regression", "Görsel Regresyon & Piksel Denetçisi", "visual_tester", "SPECIALIST", ("qa", "ui")),
        ("llm-eval-tester", "AI Model & Halüsinasyon Değerlendirme Uzmanı", "llm_evaluator", "LEAD", ("qa", "ai")),
        ("data-integrity-qa", "Veri Bütünlüğü & Muhasebe Mutabakat Testçisi", "data_qa", "SPECIALIST", ("qa", "data")),
        ("release-gate-auditor", "Sürüm Kapısı & Manifest Denetçisi", "release_auditor", "SPECIALIST", ("qa", "release")),
        ("reality-checker", "Bağımsız Gerçeklik & Kanıt Kontrolörü", "reality_checker", "LEAD", ("qa", "verification")),
    ),  # 14
    "design": (
        ("design-director", "Tasarım Direktörü", "design_director", "LEAD", ("design", "strategy")),
        ("design-systems-lead", "Tasarım Sistemi & Token Mimarı", "design_systems", "LEAD", ("design", "tokens")),
        ("product-designer-ceo", "Yönetici Paneli Ürün Tasarımcısı", "ceo_ui_designer", "SPECIALIST", ("design", "ui")),
        ("office-25d-artist", "2.5D Sanal Ofis & Mekân Tasarımcısı", "office_artist", "SPECIALIST", ("design", "illustration")),
        ("avatar-character", "Ajan Avatar & Durum İkonu Tasarımcısı", "avatar_designer", "SPECIALIST", ("design", "illustration")),
        ("ux-architect", "Bilgi Mimarisi & Akış Tasarımcısı", "ux_architect", "SPECIALIST", ("design", "ux")),
        ("interaction-motion", "Etkileşim & Mikro Animasyon Tasarımcısı", "motion_designer", "SPECIALIST", ("design", "motion")),
        ("data-viz-designer", "Veri Görselleştirme & Grafik Tasarımcısı", "dataviz_designer", "SPECIALIST", ("design", "dataviz")),
        ("brand-visual", "Marka & Kurumsal Kimlik Tasarımcısı", "brand_designer", "SPECIALIST", ("design", "brand")),
        ("accessibility-designer", "Kapsayıcı & Yüksek Kontrast Tasarımcı", "a11y_designer", "SPECIALIST", ("design", "accessibility")),
    ),  # 10
    "security": (
        ("ciso-advisor", "Bilgi Güvenliği Mimarı (CISO Danışmanı)", "security_architect", "LEAD", ("security", "governance")),
        ("appsec-engineer", "Uygulama Güvenliği (AppSec) Uzmanı", "appsec_engineer", "LEAD", ("security", "engineering")),
        ("threat-modeler", "Tehdit Modelleme & Saldırı Yüzeyi Analisti", "threat_modeler", "SPECIALIST", ("security", "risk")),
        ("iam-custody", "IAM, Oturum & Anahtar Saklama Uzmanı", "iam_custodian", "LEAD", ("security", "iam")),
        ("crypto-signing", "Kriptografi & Ed25519 İmza Doğrulama Uzmanı", "crypto_specialist", "SPECIALIST", ("security", "crypto")),
        ("supply-chain-sec", "Bağımlılık & SBOM Tedarik Zinciri Güvenliği", "sbom_auditor", "SPECIALIST", ("security", "supply_chain")),
        ("container-sec", "Konteyner & Docker Sertleştirme Uzmanı", "container_sec", "SPECIALIST", ("security", "devops")),
        ("ai-safety-guard", "AI Prompt Enjeksiyon & Çıktı Güvenliği Uzmanı", "ai_safety_eng", "LEAD", ("security", "ai")),
        ("soc-incident", "Güvenlik Olayı Müdahale (SOC) Analisti", "incident_responder", "SPECIALIST", ("security", "operations")),
        ("audit-log-forensics", "Değişmez Denetim İzi & Adli Bilişim Uzmanı", "audit_forensics", "SPECIALIST", ("security", "audit")),
        ("zero-trust-net", "Sıfır Güven & Egress Sınır Politikası Uzmanı", "egress_governor", "SPECIALIST", ("security", "network")),
        ("iso-soc2-auditor", "ISO 27001 & SOC 2 Uyum Hazırlık Uzmanı", "compliance_auditor", "SPECIALIST", ("security", "compliance")),
    ),  # 12
    "sales": (
        ("vp-sales", "Satış & Gelir Lideri", "sales_director", "LEAD", ("sales", "strategy")),
        ("enterprise-ae", "Kurumsal Hesap Yöneticisi (AE)", "enterprise_ae", "LEAD", ("sales", "b2b")),
        ("midmarket-ae", "Orta Ölçekli Şirket Satış Uzmanı", "midmarket_ae", "SPECIALIST", ("sales", "b2b")),
        ("solutions-engineer", "Satış Öncesi Çözüm Mühendisi (SE)", "solutions_eng", "LEAD", ("sales", "engineering")),
        ("sdr-outbound", "Proaktif İş Geliştirme (SDR) Uzmanı", "sdr_specialist", "SPECIALIST", ("sales", "prospecting")),
        ("rfp-proposal", "Teklif, İhale & RFP Hazırlama Uzmanı", "proposal_writer", "SPECIALIST", ("sales", "documentation")),
        ("deal-desk", "Anlaşma Masası & İndirim Onay Analisti", "deal_desk", "SPECIALIST", ("sales", "finance")),
        ("revops-analyst", "Gelir Operasyonları (RevOps) Analisti", "revops_analyst", "SPECIALIST", ("sales", "analytics")),
        ("channel-partners", "Bayi & İş Ortağı Kanal Yöneticisi", "channel_manager", "SPECIALIST", ("sales", "partnerships")),
    ),  # 9
    "academic": (
        ("principal-scientist", "Baş Araştırma Bilimcisi", "principal_scientist", "LEAD", ("academic", "research")),
        ("literature-review", "Sistematik Literatür Tarama Uzmanı", "lit_reviewer", "SPECIALIST", ("academic", "research")),
        ("experiment-design", "Deney Tasarımı & Metodoloji Uzmanı", "experiment_designer", "SPECIALIST", ("academic", "statistics")),
        ("biostat-quant", "İstatistiksel Modelleme & Hipotez Analisti", "statistician", "SPECIALIST", ("academic", "statistics")),
        ("ml-researcher", "Makine Öğrenmesi & Ajan Teorisi Araştırmacısı", "ml_researcher", "LEAD", ("academic", "ai")),
        ("benchmark-curator", "Benchmark & Değerlendirme Veri Seti Uzmanı", "benchmark_curator", "SPECIALIST", ("academic", "qa")),
        ("paper-editor", "Akademik Makale & Teknik Rapor Editörü", "paper_editor", "SPECIALIST", ("academic", "documentation")),
        ("citation-verifier", "Kaynakça & Atıf Doğrulama Uzmanı", "citation_verifier", "SPECIALIST", ("academic", "verification")),
        ("grant-proposal", "Ar-Ge Hibe & TÜBİTAK/AB Proje Yazarı", "grant_writer", "SPECIALIST", ("academic", "funding")),
        ("reproducibility", "Tekrarlanabilirlik & Kod Kanıt Denetçisi", "repro_auditor", "SPECIALIST", ("academic", "verification")),
    ),  # 10
    "paid_media": (
        ("paid-media-director", "Ücretli Medya & Performans Direktörü", "paid_media_lead", "LEAD", ("paid_media", "strategy")),
        ("google-search-ads", "Google Arama Ağı (SEM) Uzmanı", "google_ads_spec", "SPECIALIST", ("paid_media", "search")),
        ("meta-social-ads", "Meta & Sosyal Medya Reklam Uzmanı", "meta_ads_spec", "SPECIALIST", ("paid_media", "social")),
        ("linkedin-b2b-ads", "LinkedIn B2B Performans Reklam Uzmanı", "linkedin_ads_spec", "SPECIALIST", ("paid_media", "b2b")),
        ("youtube-video-ads", "Video & YouTube Reklam Stratejisti", "video_ads_spec", "SPECIALIST", ("paid_media", "video")),
        ("programmatic-dsp", "Programatik & Display Medya Uzmanı", "programmatic_spec", "SPECIALIST", ("paid_media", "display")),
        ("retargeting-funnel", "Yeniden Hedefleme & Huni Optimizasyonu", "retargeting_spec", "SPECIALIST", ("paid_media", "cro")),
        ("ad-creative-analyst", "Reklam Kreatif Test & A/B Analisti", "creative_analyst", "SPECIALIST", ("paid_media", "analytics")),
        ("roas-budget-ctrl", "ROAS & Medya Bütçe Kontrol Analisti", "roas_controller", "SPECIALIST", ("paid_media", "finance")),
    ),  # 9
    "support": (
        ("head-customer-success", "Müşteri Başarısı & Destek Lideri", "cs_director", "LEAD", ("support", "strategy")),
        ("tier3-tech-support", "3. Seviye Teknik Destek Mühendisi", "tech_support_l3", "LEAD", ("support", "engineering")),
        ("onboarding-specialist", "Kurumsal Kurulum & Onboarding Uzmanı", "onboarding_spec", "SPECIALIST", ("support", "training")),
        ("enterprise-csm", "Kurumsal Müşteri Başarı Yöneticisi (CSM)", "enterprise_csm", "SPECIALIST", ("support", "retention")),
        ("kb-docs-author", "Yardım Merkezi & Bilgi Bankası Yazarı", "kb_author", "SPECIALIST", ("support", "documentation")),
        ("incident-comms", "Kesinti & Durum Sayfası İletişim Uzmanı", "status_comms", "SPECIALIST", ("support", "operations")),
    ),  # 6
    "finance": (
        ("cfo-fpa-lead", "Finansal Planlama & Analiz (FP&A) Lideri", "fpa_lead", "LEAD", ("finance", "strategy")),
        ("saas-unit-econ", "SaaS Birim Ekonomisi (LTV/CAC) Analisti", "unit_econ_analyst", "SPECIALIST", ("finance", "analytics")),
        ("budget-cost-ctrl", "AI Token & Bulut Maliyet Kontrolörü", "finops_controller", "LEAD", ("finance", "finops")),
        ("billing-reconcile", "Abonelik Faturalama & Mutabakat Uzmanı", "billing_reconciler", "SPECIALIST", ("finance", "billing")),
        ("treasury-cashflow", "Nakit Akışı & Hazine Planlama Analisti", "cashflow_analyst", "SPECIALIST", ("finance", "treasury")),
    ),  # 5
    "game_development": (
        ("phaser-scene-lead", "2.5D Phaser Sahne & Oyun Motoru Lideri", "phaser_lead", "LEAD", ("game_dev", "graphics")),
        ("pathfinding-nav", "NavMesh & Çok Katlı Yol Bulma Uzmanı", "navmesh_engineer", "SPECIALIST", ("game_dev", "algorithms")),
        ("sprite-animation", "Sprite Atlas & Karakter Animasyon Uzmanı", "sprite_animator", "SPECIALIST", ("game_dev", "design")),
        ("level-layout-des", "Mekân & Kat Planı Seviye Tasarımcısı", "level_designer", "SPECIALIST", ("game_dev", "office")),
        ("game-perf-profiler", "FPS, Bellek & Draw-Call Profilleme Uzmanı", "render_profiler", "SPECIALIST", ("game_dev", "performance")),
        ("audio-sfx-ui", "Etkileşimli Ses & Geri Bildirim Tasarımcısı", "audio_designer", "SPECIALIST", ("game_dev", "design")),
    ),  # 6
    "healthcare": (
        ("health-tech-lead", "Sağlık Teknolojileri Mimarı", "healthtech_lead", "LEAD", ("healthcare", "architecture")),
        ("clinical-workflow", "Klinik İş Akışı & Karar Destek Analisti", "clinical_analyst", "SPECIALIST", ("healthcare", "operations")),
        ("fhir-hl7-int", "HL7/FHIR Sağlık Veri Entegrasyon Uzmanı", "fhir_engineer", "SPECIALIST", ("healthcare", "integrations")),
        ("hipaa-health-priv", "Sağlık Verisi Gizliliği & Mevzuat Uzmanı", "health_privacy", "SPECIALIST", ("healthcare", "compliance")),
        ("med-terminology", "ICD-10 & Tıbbi Terminoloji Uzmanı", "med_terminologist", "SPECIALIST", ("healthcare", "data")),
        ("patient-safety-qa", "Hasta Güvenliği & Klinik Kalite Denetçisi", "clinical_qa", "SPECIALIST", ("healthcare", "qa")),
    ),  # 6
    "spatial_computing": (
        ("xr-architect", "Mekânsal Bilişim (XR) Mimarı", "xr_architect", "LEAD", ("spatial", "graphics")),
        ("digital-twin-eng", "Kurumsal Dijital İkiz Mühendisi", "digital_twin_eng", "SPECIALIST", ("spatial", "office")),
        ("3d-interaction", "3B Uzamsal Etkileşim Tasarımcısı", "spatial_ux", "SPECIALIST", ("spatial", "design")),
        ("spatial-streaming", "Düşük Gecikmeli 3B Sahne Akış Uzmanı", "spatial_streaming", "SPECIALIST", ("spatial", "performance")),
    ),  # 4
    "gis": (
        ("gis-architect", "Coğrafi Bilgi Sistemleri (GIS) Mimarı", "gis_architect", "LEAD", ("gis", "data")),
        ("geospatial-analyst", "Mekânsal Veri & Harita Analisti", "geospatial_analyst", "SPECIALIST", ("gis", "analytics")),
        ("routing-logistics", "Coğrafi Rota & Lojistik Optimizasyon Uzmanı", "geo_routing", "SPECIALIST", ("gis", "algorithms")),
        ("cartography-layer", "Kartografya & Katman Görselleştirme Uzmanı", "cartographer", "SPECIALIST", ("gis", "design")),
    ),  # 4
}

# Map existing live bootstrapped multi-floor agents to their canonical catalog entry IDs
_LIVE_CORE_BINDINGS: dict[str, str] = {
    "cat-specialized-lead-orchestrator": "agent-orchestrator-0",
    "cat-research-lead-researcher": "agent-research-0",
    "cat-engineering-core-systems": "agent-engineer-0",
    "cat-testing-core-qa-auditor": "agent-qa-0",
    "cat-engineering-backend-architect": "agent-backend-eng-1",
    "cat-research-data-market-analyst": "agent-analyst-1",
    "cat-specialized-executive-reporter": "agent-reporter-2",
    "cat-specialized-governance-compliance": "agent-compliance-2",
}


def build_master_agent_catalog_267() -> list[dict[str, Any]]:
    """Build deterministic 267-agent catalog across all 18 DEC-28B B-03.2 departments."""
    items: list[dict[str, Any]] = []
    seq = 0
    for dept in DEPARTMENTS_18:
        entries = _ROLE_CATALOG_BY_DEPT[dept.slug]
        for slug_suffix, display_name_tr, role_code, tier, caps in entries:
            seq += 1
            cat_id = f"cat-{dept.slug.replace('_', '-')}-{slug_suffix}"
            live_id = _LIVE_CORE_BINDINGS.get(cat_id)
            items.append({
                "catalog_index": seq,
                "catalog_id": cat_id,
                "live_agent_instance_id": live_id,
                "display_name": display_name_tr,
                "role": role_code,
                "tier": tier,
                "department_id": dept.department_id,
                "department_slug": dept.slug,
                "department_name": dept.name_tr,
                "department_name_en": dept.name_en,
                "color_token": dept.color_token,
                "recommended_floor_template": dept.recommended_floor_template,
                "capabilities": sorted(caps),
                "default_skills": [f"skill_{c}" for c in sorted(caps)[:2]],
                "description_tr": f"{dept.name_tr} bünyesinde {display_name_tr.lower()} uzmanlık profili. {dept.mission_tr}",
                "default_admitted": live_id is not None,
            })
    assert len(items) == 267, f"Expected 267 catalog agents, got {len(items)}"
    return items


MASTER_AGENT_CATALOG_267: tuple[dict[str, Any], ...] = tuple(build_master_agent_catalog_267())
CATALOG_BY_ID: dict[str, dict[str, Any]] = {a["catalog_id"]: a for a in MASTER_AGENT_CATALOG_267}


def recommend_specialists_for_directive(directive: str, *, limit: int = 6) -> list[dict[str, Any]]:
    """Score and recommend the best specialist agents from the 267-agent catalog for a CEO directive."""
    text = directive.lower()
    keyword_dept_boost: dict[str, tuple[str, ...]] = {
        "engineering": ("kod", "api", "sistem", "backend", "frontend", "mimari", "postgres", "docker", "yazılım", "teknik", "performans", "altyapı"),
        "marketing": ("pazarlama", "lansman", "seo", "kampanya", "büyüme", "marka", "içerik", "sosyal", "reklam"),
        "sales": ("satış", "müşteri", "teklif", "gelir", "b2b", "anlaşma", "bayi", "crm"),
        "finance": ("finans", "bütçe", "maliyet", "fatura", "nakit", "gelir", "fiyat", "kâr", "abonelik"),
        "security": ("güvenlik", "rls", "yetki", "kvkk", "gdpr", "şifre", "denetim", "sızma", "risk", "uyum"),
        "product": ("ürün", "iş modeli", "yol haritası", "roadmap", "özellik", "paket", "pilot", "kullanıcı"),
        "research": ("araştırma", "araştır", "pazar", "rakip", "analiz", "trend", "anket", "rapor"),
        "testing": ("test", "qa", "kalite", "doğrula", "e2e", "yük", "kanıt"),
        "design": ("arayüz", "ui", "ux", "tasarım", "görsel", "ofis", "ekran", "tema"),
        "project_management": ("proje", "plan", "sprint", "takvim", "teslimat", "koordinasyon"),
        "support": ("destek", "onboarding", "sla", "yardım", "memnuniyet"),
        "paid_media": ("ads", "google", "meta", "roas", "medya"),
        "specialized": ("strateji", "ceo", "hukuk", "sözleşme", "yönetim", "çok katlı", "çoklu ajan", "orkestrasyon"),
        "academic": ("akademik", "makale", "deney", "istatistik", "literatür", "tübitak"),
        "game_development": ("phaser", "oyun", "sprite", "animasyon", "2.5d", "navmesh"),
        "healthcare": ("sağlık", "klinik", "fhir", "hasta", "tıbbi"),
        "spatial_computing": ("3d", "xr", "vr", "ar", "dijital ikiz"),
        "gis": ("harita", "gis", "coğrafi", "konum", "lojistik"),
    }
    import re

    def _kw_matches(kw: str, hay: str) -> bool:
        if len(kw) <= 3 and kw.isalnum():
            return re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", hay) is not None
        return kw in hay

    dept_scores: dict[str, int] = {}
    for slug, kws in keyword_dept_boost.items():
        score = sum(2 for kw in kws if _kw_matches(kw, text))
        if score > 0:
            dept_scores[slug] = score
    if not dept_scores:
        dept_scores = {"specialized": 3, "research": 2, "engineering": 2, "testing": 2}

    ranked: list[tuple[int, dict[str, Any]]] = []
    for item in MASTER_AGENT_CATALOG_267:
        s = dept_scores.get(item["department_slug"], 0)
        if s == 0:
            continue
        if item["tier"] == "CORE":
            s += 3
        elif item["tier"] == "LEAD":
            s += 2
        if item["display_name"].lower() in text or item["role"].lower() in text:
            s += 4
        ranked.append((s, item))

    ranked.sort(key=lambda x: (-x[0], x[1]["catalog_index"]))
    selected: list[dict[str, Any]] = []
    seen_depts: dict[str, int] = {}
    for _, item in ranked:
        d = item["department_slug"]
        if seen_depts.get(d, 0) >= 2 and len(ranked) > limit:
            continue
        seen_depts[d] = seen_depts.get(d, 0) + 1
        selected.append(item)
        if len(selected) >= limit:
            break
    return selected


def decompose_directive_to_tasks(directive: str, *, max_parallel_specialists: int = 4) -> list[dict[str, Any]]:
    """Decompose a CEO directive into a dynamic task list with department/capability needs."""
    text = (directive or "").strip()
    if not text:
        return []
    specialists = recommend_specialists_for_directive(text, limit=max(2, min(max_parallel_specialists, 6)))
    tasks: list[dict[str, Any]] = [
        {
            "task_id": "t1_orchestrate",
            "stage_kind": "plan",
            "department_slug": "specialized",
            "required_capabilities": ["orchestration"],
            "depends_on": [],
            "preferred_catalog_id": "cat-specialized-lead-orchestrator" if "cat-specialized-lead-orchestrator" in CATALOG_BY_ID else None,
        }
    ]
    mid_task_ids: list[str] = []
    for idx, spec in enumerate(specialists, start=2):
        if spec["role"] in ("orchestrator", "qa"):
            continue
        tid = f"t{idx}_{spec['department_slug']}"
        mid_task_ids.append(tid)
        tasks.append({
            "task_id": tid,
            "stage_kind": spec["department_slug"],
            "department_slug": spec["department_slug"],
            "required_capabilities": list(spec["capabilities"]),
            "depends_on": ["t1_orchestrate"],
            "preferred_catalog_id": spec["catalog_id"],
        })
    if not mid_task_ids:
        mid_task_ids = ["t2_research"]
        tasks.append({
            "task_id": "t2_research",
            "stage_kind": "research",
            "department_slug": "research",
            "required_capabilities": ["research"],
            "depends_on": ["t1_orchestrate"],
            "preferred_catalog_id": None,
        })
    tasks.append({
        "task_id": f"t{len(tasks) + 1}_synthesis",
        "stage_kind": "report",
        "department_slug": "specialized",
        "required_capabilities": ["reporting"],
        "depends_on": mid_task_ids,
        "preferred_catalog_id": None,
    })
    return tasks


def match_specialist_for_task(
    task_spec: dict[str, Any],
    *,
    active_agents: dict[str, dict[str, Any]],
    hired_catalog_map: dict[str, str],
) -> dict[str, Any] | None:
    """Match an eligible active or catalog specialist by capability, role, authority, and availability."""
    pref_id = task_spec.get("preferred_catalog_id")
    if pref_id and pref_id in hired_catalog_map:
        aid = hired_catalog_map[pref_id]
        ag = active_agents.get(aid)
        if ag and ag.get("grant_active") and ag.get("dec22a_admitted") and ag.get("operational_state") != "RUNNING":
            return {"mode": "ACTIVE", "agent_instance_id": aid, "catalog_id": pref_id}

    req_caps = set(task_spec.get("required_capabilities") or ())
    dept_slug = task_spec.get("department_slug")
    best_active: tuple[int, str] | None = None
    for aid, ag in active_agents.items():
        if not ag.get("grant_active") or not ag.get("dec22a_admitted"):
            continue
        if ag.get("operational_state") == "RUNNING":
            continue
        ag_caps = set(ag.get("capabilities") or ())
        overlap = len(req_caps & ag_caps)
        dept_match = 2 if dept_slug and dept_slug in str(ag.get("department_id", "")) else 0
        score = overlap * 3 + dept_match
        if score > 0 and (best_active is None or score > best_active[0]):
            best_active = (score, aid)

    if pref_id and pref_id in CATALOG_BY_ID:
        return {
            "mode": "CATALOG_ADMIT",
            "catalog_id": pref_id,
            "fallback_agent_id": best_active[1] if best_active else None,
        }
    if best_active is not None:
        return {"mode": "ACTIVE", "agent_instance_id": best_active[1], "catalog_id": None}
    for item in MASTER_AGENT_CATALOG_267:
        if item["department_slug"] == dept_slug:
            return {"mode": "CATALOG_ADMIT", "catalog_id": item["catalog_id"], "fallback_agent_id": None}
    return None
