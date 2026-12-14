# Güncel H01 IV kabul politikası — 14.12.2026

[Normatif karar](https://github.com/Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas/blob/a0eff7ed1836ba84a94a24436acbfe2345279811/decisions/CEO/H01_IV_REQUIREMENT_REMOVAL_20261214.md). Aşağıdaki önceki planın ayrı IV onayı, IV reviewer zorunluluğu ve bağımsız IV kabul metriği hükümleri bu kararla değişmiştir. Güncel kritik zincir: kalıcı sonuç → QA/teknik kanıt → H01 kararı. T10, E08, MI-10 ve C05 stable ID korunur; Security, root custody, gerçek IAM/ORG, T1, C07, gerçek C08, C05 teknik şartları ve lisans korunur. Tarihsel 0/7 IV metriği N/A; eski kanıtlar korunur. Ürün davranışı değişikliği ve testleri ayrıca gerçekleştirilmelidir.

---

## Önceki plan (tarihsel metin)

# AI COMPANY OS — Detaylı ana entegrasyon ve geliştirme planı | 28.11.2026
Durum: H01'in planı kaydetme talebiyle sürümlenen uygulama planı. Yeni normatif mimari, yürütme izni, kabul, atama veya CI izni değildir. 21 alan, 63 alt modül, 24 teknik alan, 3 WorkType, 8 faz, özgün 8 hat, A–G ve MI-01–MI-10 korunur. Aşağıdaki 40 başlık ve T01–T12 yalnız plan içi takip etiketleridir; kanonik görev/kapı ID'lerini değiştirmez. Mevcut CEO/ADR/security kuralları üstündür.
 
## 0C. H01 — genişletilmiş iki araçlı yürütme planı | 06.12.2026

§0B ve WORKING_STANDARD §0.13–0.14'ün uygulama ayrıntısıdır. Mevcut §32–34, Rev57/59, H01 B, CEO-0174/0179=B yürürlükte. Aşağıdaki satırlar **mevcut** görevlerin yürütme ayrımıdır, yeni normatif görev veya kabul kriteri değildir. ChatGPT kaynak sahibi ve merkezi yazıcı; Codex tahsisli yerel kaynak geliştirici, fiziksel uygulama ve ham kanıt sahibi; Security/IV ve H01 bağımsız.

### Ürün bağlantıları — ayrıştırılmış çalışma paketleri

| Mevcut görünüm | Öncelik | Mevcut plan bağı | ChatGPT — kaynak/merkezi entegrasyon | Codex — tahsisli kod/yerel uygulama | Teslim ve gerçek bağımlılık |
|---|---|---|---|---|---|
| INT-E01 | P0 | T02–T05 / CL03,06 | Mevcut iam_session, intent_authority, identity_fence, ORG üyelik ve Project/WorkType/plan sözleşmelerini uzlaştır; HUMAN/AGENT ayrımı, typed WORKITEM_REQUEST ve POST/GET/readback bağlantılarını tamamla. | Tahsisli path'te fiziksel API/DB uyarlaması ve hata giderme; izinli özgün signed yöntemler, revocation/expiry/negative IAM, authorized readback ve restart koşumu. | A10 signed transfer için CL02; gerçek issuer/Project/WorkType yayını ve T1 yetkisi ayrı. Aynı-ID, dört alan ve idempotency; gerçek COMMIT yoksa HOLD. |
| INT-E02 | P0 | T03–T05,T09 / CL06 | Mevcut A1 Project/WorkItem/WorkType eşdeğerleri, T1 write set, Event/Outbox/immutable anchor, RLS/least privilege, CAS/rollback/UNKNOWN sözleşmesini uzlaştır; yeni DDL gerekiyorsa owner incelemesi. | Onaylı izole PG imajı, nonroot profil, fiziksel şema/transaction ve client adaptasyonu; özgün RLS/concurrency/recovery, restart ve outbox testleri, izinli kapsamda. | Residual güvenlik/lisans ve exact lock; gerçek PG/COMMIT/grant ayrı yetki. Kalıcı scoped kayıt, altı rol atomik, tenant izolasyonu. |
| INT-E03 | P0 | T06–T07 / CL06 | Mevcut engine/research_command_review, PR54 DAG ve scheduler_review ile aynı WorkItem/plan digest/revision, ready-task, predecessor HOLD ve dedup bağlarını tamamla. | Tahsisli scheduler/runtime entegrasyon kodu, yerel hata giderme; mevcut sentetik 7 task/6 wave referansı ve özgün bağımlılık/cancel/retry testleri. | Kaynak/DEV hazırlığı paralel; gerçek dispatch T05 + ayrı AGENT admission/budget/lease/fence ve signed kapılara bağlı. |
| INT-E04 | P0 | T07–T08 / CL04,06 | AgentDefinition/Instance, assignment, admission/lease/fence ile Runtime → mevcut Model Gateway registry/router/profile/fallback/standard output ve cost/evidence sözleşmesini bağla; sample adapter B2 exact incele. | Tahsisli runtime/model adapter kodu, izinli yerel synthetic adapter, timeout/cancel/lease/revoke ve signed tüketici testleri; runtime hatalarını gider. | B2 için CL02/signed kapı. Gerçek provider/harcama/agent yetkisi ayrı. Aynı WorkItem/Task/AgentRun ve provenance. |
| INT-E05 | P0 | T08–T09 / CL06 | PR55 resolver, Skill/ToolGateway policy ve MEM05E Memory/Model bağlarını mevcut kaynakla uzlaştır; version/provenance/license, scope, retrieval permission, result persistence. | Tahsisli adapter/resolver/retrieval kodu; izinli sentetik girişlerle tenant leakage, denied tool, memory snapshot/recovery, kalıcı sonuç ve mevcut regresyonlar. | T07 gerçek yetkisi; gerçek dış etki/grant ayrı. Firecrawl/Paperclip zorunlu değil; yeni motor yok. |
| INT-E06 | P0 | T02–T05,T11 / CL06 | Mevcut Dashboard/ResearchRequestPanel, dört alan + Idempotency-Key, API contract, HOLD/UNKNOWN/conflict state, yetkili same-ID readback ve stale/revision UI bağlarını tamamla. | Tahsisli frontend/backend bağlantı kodu; onaylı local Next/FastAPI çalıştırma, build/typecheck, browser reload, duplicate submit ve negatif durum kanıtı. | Gerçek POST yetkisi ve protected COMMIT olmadan buton etkinleştirme/201 yok. C1 native lock ayrı. Sözleşme/salt okunur UI paralel. |
| INT-E07 | P0 | T11 / CL06 | Mevcut shared replay/event projection, agent-workstation assignment, gerçek task/agent state, offline freshness, CEO/Office/Studio tek veri kaynağı. | Tahsisli 2.5D UI/animation/projection kodu, local SSE/Chromium ve replay/reconnect/out-of-order kontrolleri; UI hatalarını gider. | Read model yetki değil; sentetik görünüm ayrı etiketlenir. Gerçek running yalnız gerçek admission/runtime kanıtıyla. |
| INT-E08 | P0 | T09–T10,T12 / CL06,07 | Mevcut QA completion/claim/evidence, result binding, fail→no release, karar kalıcılığı, H01/IV ayrı state ve audit/read model bağlantısını tamamla; teknik preflight. | Tahsisli QA/evidence adapter ve fixture kodu, izinli özgün testler; exact raw logs/results, negative tamper/deny kanıtları; bağımsız review paketi hazırla. | QA != IV; MI10 bağımsız Security/IV kararını ChatGPT/Codex vermez; H01 nihai karar. W8 C07/C08/C05 ayrı. |
| INT-E09 | P1; MVP minimum P0 | T07–T09 / CL06 | Mevcut company/project/task/agent/model limit, reservation, admission, actual cost/settlement/release, dedup ve CEO cost görünümü sözleşmesini bağla. | Tahsisli budget/runtime kodu; sentetik quota, concurrent reservation, insufficient budget, settlement/release/idempotency testleri. | Gerçek harcama yok; MVP minimum budget fail-closed P0, ticari genişleme P1. |
| INT-E10 | P1; MVP minimum P0 | T02–T05, §38 / CL06 | Mevcut tenant/company/environment, üyelik/role, Project/WorkType entitlement, scope ve SaaS/IAM ortak sözleşmeleri; ticari genişleme planı MVP sonrası. | Tahsisli tenant/ORG adapter ve izinli izole multi-tenant fixture, cross-tenant deny/read/write/RLS testleri; sonrasında mevcut SaaS ekranları. | MVP izolasyonu P0; gerçek müşteri, billing, provider ve PROD ayrı. Yeni normatif şema/onay varsayılmaz. |

### Fiziksel kapanışlar — görev ayrımı

| Mevcut CL | ChatGPT | Codex | Sınır / durum |
|---|---|---|---|
| CL-01 | Önceki exact PASS kapsamı ve pinleri yeniden kullan; residual provenance/lock farklarını incele. | Mevcut MSVC/CFFI/Perl/NASM/maturin kanıtlarını koru; yalnız değişen/eksik özgün fiziksel kontrolü koş. | Tarihsel/izole PASS tam environment approval değildir. |
| CL-02 | OpenSSL/Cryptography source/patch/lock/advisory/license teknik incelemesi; Rev58 checkpoint ve signed test bağını koru. | Mevcut alan yeterliyse korunan exact checkpoint'ten devam; tam upstream test, physical wheel, ABI/runtime/RECORD, input/output hash ve raw logs. Yetersiz kapasitede yalnız bu iş BLOCKED; sistem ayarı değiştirme. | Approved lock ve zorunlu teknik kapılar olmadan yeni install/build yok; kapasiteyi varsayma. |
| CL-03 | A10 exact 10 path/symbol/API/DB/signed owner review, uygun durumda tek atomik transfer/manifest/readback. | CL02 sonrası tahsisli eksik kaynak/hata düzeltmesi ve özgün signed/etkilenen yöntemler (CL03/04 toplam 159 /12 modül) koşumu. | Mevcut Rev50/Rev55-R1 şartları; signed gate HOLD. |
| CL-04 | B2 sample adapter ve özgün tüketici testinin exact source review, A10'dan bağımsız mümkünse kendi kapısı sonrası atomik aktarım. | Tahsisli adapter onarımı ve signed tüketici test kanıtı; Rev50/Rev55-R1 koşulları. | CL02/signed bağımlılığı; mevcut güvenlik koşullarını koru. |
| CL-05 | Mevcut successor lock/verifier/offline MXE patch ve physical tree kanıtını incele; residual host Rust/librsvg/heapless/native link, advisory/license, provenance/SRI; C1 lock transfer. | 409 registry + 1 path parent + root fiziksel exact ağaç, archive/checksum/mount raporu; onay sonrası mevcut dört yama, native artifact, özgün upstream/native ve frontend build/typecheck/regression. | WIN01 offline resolver PASS yeniden çalışma yok; physical tree/recipe build NOT_RUN; final security/license HOLD. No download/bypass; build on approved lock only. |
| CL-06 | 7 package projected overlay/residual security/license, immutable updated image/entrypoint/nonroot plan; mevcut A1/T1/WorkItem ve INT-E bağlantıları, teknik review. | Mevcut 7 package fiziksel evidence; izin sonrası exact updated image/nonroot socket-only bootstrap, supported libpq/Psycopg trace (WIN05), WIN06 Go/bootstrap, yeni C10/D3 testleri yalnız izinli ortamda; yerel ürün kodu. | No forced undocumented calls; Go 1.24.6 unsupported; 13/13 B historical, C 0/10 D 0/3 NOT_RUN; actual runtime/COMMIT HOLD. |
| CL-07 | Tam C07 öncesi source owner ve zorunlu security/dependency/license preflight; exact source evidence, bağımsız review teslimi. | Onaylı exact ortamda tam resmî C07, sonra gerçek Chromium C08, raw evidence/full archive. | Bağımsız MI10 C05, H01 kabul; no CI/main/PROD expansion. |

### T01–T12 teslimat sırası ve paralel hazırlık

- T01: ChatGPT exact A10/B2/C1 uzlaştırma ve uygun transfer, Codex tahsisli patch/physical build/signed kanıt. CL02, CL05 ve CL06 paralel; geçerli kanıtı yeniden kullan.
- T02/T03: ChatGPT IAM/ORG/Project/WorkType kaynak sözleşmesi ve yayın inceleme paketi; Codex tahsisli yerel uyarlama ve izinli fiziksel ortam. Gerçek issuer/custody/release/entitlement kararları yetkili sahip/H01/IV'de.
- T04/T05: ChatGPT T1/PG/API/CEO kaynak zinciri; Codex fiziksel PG ve izinli same-ID create/readback/restart/deny kanıtları. Protected COMMIT gerçek yetkisi ayrı.
- T06/T07: ChatGPT Orchestrator/DAG/Scheduler/Runtime kaynak bağlantısı; Codex tahsisli local runtime kodu ve özgün sentetik execution/negative tests. T05 gerçek akış + ayrı AGENT admission olmadan gerçek dispatch yok.
- T08/T09: ChatGPT Model/Skill/Tool/Memory/Evidence/QA ortak sözleşme ve kalıcı sonuç; Codex tahsisli adapters ve izinli yerel test/çıktı. Gerçek provider/tool/spend/grant ayrı.
- T10/T11: ChatGPT QA/IV/H01 state/projection ve CEO/Office/Studio gerçek veri bağlantısı; Codex tahsisli browser/projection geliştirme ve fiziksel kanıt. Bağımsız IV kararını ve H01 nihai kararı bu araçlar vermez. UI kaynak hazırlığı başlangıçtan paralel.
- T12: ChatGPT exact manifest/source owner ve preflight, Codex approved runtime tam C07 → gerçek C08; bağımsız C05 → H01 kabul. MVP11/IV ve diğer kanonik kriterler ayrıca.

### Sekiz faz ve kapsam genişletme

1. Mimari ve altyapı: ChatGPT mevcut Design Master/ADR/catalog/contract, Codex yerel reproducible environment ve tahsisli altyapı kaynakları; yeni mimari değil.
2. Ürün çekirdeği: INT-E01/02/03/06; ilk gerçek RESEARCH kayıt/readback. 3. AI çalışanları: INT-E03/04/05/09; aynı WorkItem ve izinli yürütme. 4. Sanal şirket/ofis: INT-E06/07/08 ve diğer mevcut Studio bağlantıları, paralel kaynak. 5. İlk bütünleşik MVP: T01–12 ve 11 mevcut kabul kriteri; ChatGPT merkezi kaynak, Codex gerçek izinli fiziksel kanıt.
6. SaaS: mevcut tenant/IAM/ORG minimumu P0; MVP sonrası hesap/abonelik/kota/template/billing ve diğer iki WorkType. ChatGPT ürün sözleşmesi ve merkezi entegrasyon; Codex tahsisli yerel uygulama/ölçüm. 7. Güvenlik/ölçek/üretim: ChatGPT teknik risk, rollback/restore, observability ve release hazırlığı; Codex izinli izole yük/restore ve build kanıtı; bağımsız review/CI/PROD ayrı. 8. Denetimli otonom şirket: mevcut team/project, delegation/collaboration, öğrenme/performance, budget/policy; ChatGPT mimari/ürün bağlantısı, Codex tahsisli implementation ve synthetic doğrulama; gerçek autonomy/harcama ayrı. Faz 6–8 yeni feature'ları ilk RESEARCH kritik yolunu bekletmez ve MVP önceliğini aşmaz.

### Güncel ilk iş kuyruğu — bağımsız paralel görev seçimi

| Sıra | ChatGPT | Codex |
|---|---|---|
| 1 | Mevcut CL05 recipe, residual advisory/lisans ve CL06 updated-image/nonroot preflight; INT-E01/03/06 bağımsız mevcut kaynak gap'leri | CL05 mevcut 409 arşiv+parent physical tree raporu; CL02 kapasite yeterliyse checkpoint kapsamında yalnız izinli sonraki adım; CL06 fiziksel image/client prerequisites |
| 2 | INT-E02/04/05/07/08 bağımsız bağlantı eksiklerini düzelt; A10/B2/C1 hazır grubu exact transfer | Tahsisli yerel bağlantı kodu ve özgün etkilenen testler; approved native build ve signed test yalnız kapılarıyla |
| 3 | T02–05 kaynak bütünlüğü, ardından aynı WorkItem T06–11 ve mevcut budget/tenant minimumu | Onaylı gerçek fiziksel DEV/PG/frontend/backend/Chromium ve zorunlu sonuç kanıtı, yalnız ilgili izin |
| 4 | Tam source+manifest+archive/rollback ve kabul dosyasını bağımsız MI10/H01'e hazırla | Resmî C07/C08 yalnız ön koşullardan sonra; raw evidence |
Her satır birden çok bağımsız iş içerir; aynı path eşzamanlı tahsis edilmez. Önceki kayıtlı WIN01, recipe fixture 10/10, tarihsel D3/B ve diğer geçerli kanıtların tekrar sayımı yok. Disk yeterliyse mevcut alan, gerçek kapasite engelinde yalnız CL02 durur.

### Ortak devir protokolü

1. Merkezi görev ID ve mevcut MI/CL/T bağı, base/head, path/symbol/API/DB/event/lock, geçerli izin/scope, writer, bağımlılık ve beklenen exact sonuç belirlenir. Çakışma varsa tek writer belirlenene dek HOLD; bağımsız görev seç.
2. ChatGPT merkezi tahsisli kaynakta değişiklik yapar veya Codex'e açık path kapsamı bırakır; Codex yalnız o kapsamda mevcut dala patch/commit uygular. Ortak sözleşme/lock değişikliğini merkezi incelemeye geri getirir. Her ikisi gerçek ürün kodu yazar; aynı dosyaya eşzamanlı yazmaz.
3. Codex teslimi: task ID/base/head, changed paths, pre/post blob/SHA256, exact dependency lock/env, çalıştırılan komut/exit code, raw evidence path/hash, test PASS/FAIL/NOT_RUN/BLOCKED/HOLD, synthetic/real ayrımı, risk/rollback. Secret/kişisel gerçek veri loglanmaz. Yerel değişiklik GitHub'a ulaşmadıysa teslim tamamlandı sayılmaz.
4. ChatGPT GitHub exact readback, owner/çakışma, source/manifest/lock, dependency/security/license ve kanıt kapsamını kontrol eder; uygun grubu non-force expected-parent ile kontrollü aktarır; önceki/pin/rollback ve sonraki görev kaydını günceller. Eksik kanıt varsa sadece bağlı iş HOLD. MI10 bağımsız review ve H01 kabul ayrı. ChatGPT/Codex otomatik haberleşmez; devir erişilebilir commit veya açık kullanıcı aktarımıyla.
5. Her tur gerçek ürün kazanımı, source/test/runtime/acceptance ayrı delta, blocker/owner/next/rollback. 170 plan kriteri, 11 MVP, mevcut E01–E10, 24 ordinal alan ve 15/35/20/20/10 ağırlıklar değişmez; INT-E satırları ölçüm paydası değildir. Efor %50/25/15/7/3; zorunlu test/güvenlik gerektiğinde üstün.

## 0B. H01 — entegrasyon öncelikli çalışma görünümü | 06.12.2026

[WORKING_STANDARD §0.13](WORKING_STANDARD.md) uyarınca mevcut RESEARCH-first planı, bağımsız ürün bağlantılarının daha hızlı kontrollü entegrasyonu için yeniden önceliklendirilir. %50 entegrasyon / %25 eksik ürün fonksiyonu / %15 güvenlik ve teknik engel / %7 test-doğrulama / %3 raporlama hedefi çalışma eforudur; ölçüm veya zorunlu kontrol kotası değildir. Güvenlik ve zorunlu doğrulama gerekleri üstündür. Rev57/59 ve sonraki teknik kapılar/checkpoint'ler korunur; CL-02/05/06 engeli yalnız bağımlı kapsamı tutar.

| Görünüm | Bağlantı | Öncelik | İlgili MI kapsamı (owner devri değil) | Mevcut plan/CL referansı | Somut hedef / sınır |
|---|---|---|---|---|---|
| INT-E01 | Core – IAM – ORG – T1 | P0 | MI-02, MI-03, MI-04, MI-06 | T02–T05 / CL-03,06 | Mevcut kimlik/üyelik/işlem sözleşmesi ve aynı-ID yetkili readback; gerçek grant/COMMIT ayrı HOLD. |
| INT-E02 | PostgreSQL – Event Store – Outbox | P0 | MI-02, MI-04 | T03–T05,T09 / CL-06 | Mevcut şema, kalıcı kayıt/olay ve izolasyon; izinli DEV hazırlığı, fiziksel PG ve korumalı COMMIT kendi kapısına bağlı. |
| INT-E03 | Orchestrator – DAG – Scheduler | P0 | MI-02, MI-04 | T06–T07 / CL-06 | Aynı WorkItem/plan ile bağımlılık sırası ve görev atama; signed tüketici şartları korunur. |
| INT-E04 | Agent Runtime – Model Gateway | P0 | MI-03, MI-04, MI-07 | T07–T08 / CL-04,06 | Mevcut admission/lease/fence ve gateway tüketicisi; gerçek model/harcama izni ayrı. |
| INT-E05 | Skill – Tool – Memory – Knowledge | P0 | MI-08, MI-09, MI-07 | T08–T09 / CL-06 | Mevcut resolver, ToolGateway, bağlam/sonuç ve hafıza bağları; dış etkiler ve grant ayrı. |
| INT-E06 | CEO paneli – Backend – API | P0 | MI-05, MI-06, MI-02, MI-03 | T02–T05,T11 / CL-06 | Mevcut komut/readback ve UI projection sözleşmeleri; gerçek yetkili mutasyon kendi kapısına bağlı. |
| INT-E07 | Sanal ofis – Ajanlar – Görevler | P0 | MI-05, MI-06, MI-02 | T11 / CL-06 | Aynı kapsamlı event/read model ile dürüst Office projection; gerçek ajan durumunu simüle ederek kabul yok. |
| INT-E08 | QA – IV – Evidence | P0 | MI-02, MI-08, MI-10 | T09–T10,T12 / CL-06,07 | Kalıcı kanıt ve QA bağlantısı; MI-10 bağımsız karar/IV/H01 ayrı, otomatik kabul yok. |
| INT-E09 | Finans – Budget – Runtime | P1 | MI-02, MI-04, MI-07, MI-05 | T08–T09 / CL-06 | Mevcut bütçe/rezervasyon/settlement bağları; MVP bütçe sınırı P0 bağımlılığı olarak korunur, gerçek harcama yok. |
| INT-E10 | Tenant – SaaS – Organizasyon | P1 | MI-02, MI-03, MI-06 | T02–T05 ve §38 / CL-06 | Mevcut tenant/ORG scope ve izolasyon; zorunlu MVP izolasyonu P0, ticari genişleme MVP sonrası. |

**Uygulama:** Her tur güncel HEAD ve merkezi owner/çakışma kontrolü ile mevcut en kritik uygulanabilir bağlantıyı seç; aynı path için tek yazıcı. CL-05 mevcut 409 registry + parent fiziksel ağaç/reçete, residual güvenlik/lisans ve native artifact; CL-06 residual güvenlik/lisans, onaylı izole PG ve desteklenen client/nonroot kanıtları; CL-02 korunan checkpoint bağımsız ilerler. A10/B2/C1 kendi şartları geçtiğinde kontrollü exact transfer. İzinli salt okunur/izole DEV bağlantıları için bütün CL kapanışını bekleme; gerçek grant/COMMIT/provider/IV kapısını atlama. Öncelikli ürün hedefi aynı WorkItem ile CEO → IAM/ORG → T1/PG → Orchestrator/DAG → Runtime → Model/Skill/Memory → kalıcı sonuç/QA/IV → Office. MVP zorunlu bütçe ve tenant güvenliği P1 ticari genişleme olarak ertelenmez.

**İzleme:** INT-E etiketleri yeni görev, yeni kabul kriteri veya mevcut MVP-03 E01–E10'un yerine geçen ID değildir. 40 özgün başlık, T01–T12, 170 plan kriteri, MI-01–MI-10 ve diğer kanonik sınıflandırmalar korunur. Kaynak/kod, runtime entegrasyon, kabul ve ordinal olgunluk ayrı; mevcut paydalar ve kanıtlar korunur. Yeni karar nedeniyle ilerleme artışı yok.

## 0A. Rev59 — aktif çalışma sırası | 03.12.2026

H01'in yeni çalışma önceliği, aşağıdaki Rev57 tablosunun yürütme sırasını yalnız ilgili kapsamda günceller. [Çalışma standardı §0.12](WORKING_STANDARD.md) ve merkezi Rev59 kaydı uygulanır. Rev58 checkpoint/kanıt ve Rev56 dört yama aynen korunur.

| Öncelik | Görev | Uygulanabilir sonraki işlem |
|---|---|---|
| P0 paralel | CL-05 / T01,T12 | Mevcut dört exact yama; onaylı toolchain ile fiziksel artifact, özgün upstream/native test, SRI/provenance/license, etkilenen frontend doğrulaması; ardından C1 kontrollü transfer |
| P0 paralel | CL-06 / T02–T05 | Mevcut Project/WorkItem/WorkType ve PostgreSQL/T1 fiziksel DEV hazırlığı, exact şema ve test ortamı; gerçek yetki/COMMIT HOLD |
| P1 paralel | CL-06 / T06–T11 | Mevcut Orchestrator/DAG/Runtime/Model/Skill/Memory ve CEO/Office bağlantıları; yalnız bağımsız izinli kapsam |
| HOLD | CL-02, CL-03/04 | Disk kapasitesi; mevcut checkpoint korunur; bağımlı A10/B2 aktarımı ve signed tüketici kapıları HOLD |
| Kanıt korunur | CL-01 | Mevcut PASS kanıtları kendi kapsamıyla saklanır; blanket PASS yok |
| HOLD | CL-07 | Tam resmî C07 → gerçek Chromium C08 → bağımsız C05 ve mevcut MVP/IV/H01 kapıları |

Sanal bellek taşıma, yeni VM, sistem ayarı değişikliği veya disk temizliği yok. CL-02 uygun ortam oluştuğunda mevcut checkpoint'ten sürdürülür. Bağımsız CL-05/06 işleri CL-02'yi beklemez. Ürün kaynak/kabul kazanımı yalnız somut yeni kanıtla kaydedilir. Rev57'nin 40 bölüm, T01–T12 ve 170 kriteri değişmez.

## 0. Rev57 — yürütme ve kapanış önceliği | 03.12.2026

**Aktif uygulama sırası:** H01'in çalışan bütünleşik ürüne odaklanma yönü uyarınca aşağıdaki sıra, özgün §39–40 ve T01–T12'yi güncel CL-01–07 kapanış kuyruğuyla ilişkilendirir. 40 özgün bölüm, 12 teslimat etiketi, 170 plan kriteri, normatif mimari ve mevcut yetkiler değişmez. [Çalışma standardı §0.11](WORKING_STANDARD.md) ve [tek merkezi kayıt](../../progress/MASTER_INTEGRATION_CURRENT.json) geçerlidir. Rev45 B DEV teknik ön inceleme / nihai bağımsız kabul ayrımı korunur.

| Sıra | Mevcut görev/plan bağı | Somut çıkış | Sorumlu |
|---|---|---|---|
| 1A | CL-01/02 · T01/T12 | Approved immutable DEV lock; patched OpenSSL/Cryptography gerçek wheel, ABI/runtime/RECORD ve zorunlu signed test ortamı | Codex + merkezi teknik inceleme |
| 1B (paralel) | CL-05 · T01/T12 | Rev56 dört yama ile fiziksel native artifact, provenance/SRI/license ve etkilenen frontend doğrulaması | ChatGPT kaynak/lock, Codex build |
| 2 | CL-03/04/05 · T01 | A10+B2+C1 exact aktarım, kalan fark 0; Rev50/Rev55-R1 signed kapanışları kendi ayrı kanıtıyla; tek manifest/full archive/readback | Merkezi yazıcı + Codex |
| 3 | CL-06 · T02–T05 · E01–E10 | Yetkili HUMAN RESEARCH isteği, korumalı PostgreSQL COMMIT, restart sonrası aynı-ID yetkili geri okuma, negatif IAM/RLS/rollback/idempotency | MI02/03/04 + Codex + mevcut authority sahipleri |
| 4 | CL-06 · T06–T08 | Aynı WorkItem ve plan → DAG/Scheduler → ayrı AGENT admission → Runtime/Model/Skill/Tool/Memory; izinli yürütme ve izlenebilir çıktı | Mevcut MI sahipleri + Codex |
| 5 | CL-06 · T09–T11 | Kalıcı sonuç/Evidence/Event/QA, ayrı IV/H01, CEO/Office gerçek kapsamlı projection | MI02/05/06/08/10; QA/IV/H01 ayrı |
| 6 | CL-07 · T12 | Tam C07 → gerçek Chromium C08 → bağımsız C05; mevcut MVP11/IV ve H01 kabulü | MI01, bağımsız MI10, H01 |

**Uygulama ilkeleri:** 1A/1B bağımsız yürür; uygun A/B/C grubu kendi gerçek kapısı geçince bekletilmeden exact aktarılır. CL-06'nın bağımsız mevcut PG/authority/Runtime bağlantı hazırlığı paralel devam eder; tam bütünleşik kabul ve gerçek işlem yalnız kendi önkoşullarıyla. Rev50 ve Rev55-R1 yeni adayla değiştirilmez. Gerçek HUMAN kimliği/Project/WorkType yayını, protected COMMIT, F0/W-A, RLS, fencing, bütçe, grant, provider ve bağımsız Security/IV kapıları kaldırılmaz. DEV sentetik uçtan uca koşum gerçek kabul değildir. Yeni özellik ve kritik olmayan yama ertelenir; mevcut akışı çalıştırmak için gereken kod ve zorunlu doğrulama yapılır. Kalan 13 dosyanın kapanması MVP kabulü değildir.

**Rev57 başlangıç pinleri:** canonical `c5e904d568a03b592575645158b3f452731a0b1a`, candidate `4c4589c18f9c2386b03296ce398f4027574a06c3`, Codex `107d11ff050d88a9c1d09f6bf83037b82ff385d0`, governance parent `910ca4af40d029b3b52785bdd61dc737f216dcbc`. Manifest: 581/594 exact eş, 8 eksik + 5 farklı; A10/B2/C1. Ana plan 55/170 (%32,35), Core12/16, UI21/40, MVP0/11, W8 3/8, IV0/7. Bu uygulama yönü değişikliği kriter kapatmaz. Yeni turda canlı HEAD/kanıt kullanılır. §40'taki eski doğrudan product-dev yazmama ifadesi, daha sonraki H01 merkezi yazıcı §0.5/0.8 ve Rev45 B sınırlarında kontrollü exact transferi yasaklamaz; main ve diğer yasaklar aynen geçerlidir.

## 1. Başlangıç ve kaynak otoritesi
- [ ] Her tur canlı HEAD, sahiplik, etkilenen tam Design Master ve ekleri, AGENTS, katalog, ADR/CEO, manifest, CURRENT/NEXT_STEP ve kanıtları denetle.
- Başlangıç gözlemi: product-dev `9acf778bc71568cdb20ea4298ce86ac539afe07d` (576 dosya/575 manifest); tek aday `integration/h01-r6-research-unified-20261127@4245b569797a2742579e4619a0e546d25281c0ca` (593 dosya/592 manifest, blob `4e0bd2dfc2265e191b1a5f008f3e541174b81c12`); raporlama `b6983047430cecde80a02c6384a22fe80301ad93`.
- Son aday kaydı: W1-0198-P09 üç özgün kaynak aktarımı (admission_sample.py, paired_read_guard.py, task_budget_snapshot.py), 2 güncelleme/1 ek; D0 read guard. Tarihsel 39/39 raporlanmış; son aktarımda test NOT_RUN. Kaynak: adayın catalog/revisions/H01_UNIFIED_SOURCE_RECONCILIATION_20261128.json. 350 ref karşılaştırması kayıtlı; tüm farklı sürümlerin işlevsel incelemesi tamamlanmış değil.
- Bu sayılar başlangıç referansıdır; yeni turda canlı HEAD kullan.

## 2. Ana yön ve mimari
- Önce RESEARCH kritik kaynakları → CEO → API/IAM/ORG → WorkType/Project/WorkItem → mevcut T1/PostgreSQL → yetkili aynı-ID geri okuma/CEO.
- Ardından aynı WorkItem'a Orchestrator → DAG → Scheduler → ayrı AGENT admission/Runtime → Model/Skill/Tool/Memory → korumalı sonuç/Evidence → QA → bağımsız IV → H01/CEO/Office projection.
- Security/Policy/Budget/Audit/tenant izolasyonu tüm zinciri kapsar. Tüm tarihsel dallar, Studio ve SaaS tamamlanması ilk dilimin önkoşulu değildir. İlk kalıcı görev kayıt dilimi tam MVP kabulü değildir. Mevcut motorları yeniden kullan; ikinci runtime/transaction engine ve sahte başarı yok.

# A. Kaynak uzlaştırması — P0, merkezi yazıcı MI-01–09
## 3. Tek ürün ağacı
- [ ] Canlı aday/product-dev ve ilgili aktif PR başlarını, yetkili tek yazıcı ve çakışmaları denetle; yeni aday/dal açma.
- [ ] RESEARCH için Dashboard/ResearchRequestPanel, API, IAM/ORG, Project/WorkItem/WorkType, T1/Postgres/Event/Outbox, Orchestrator/DAG/Scheduler/Runtime, Model/Skill/Tool/Memory, Evidence/QA/IV/Projection bağımlılık envanterini oluştur.
- [ ] 350 ref mevcut envanterini tekrar sıfırdan üretme. Farklı sürümleri path/blob/byte/SHA256 ve sınıf/fonksiyon/API/DB/event/import/bağımlılık düzeyinde incele. Güncel Studio ve daha sıkı güvenliği koru; mükerrer ve superseded kaynakları ayıkla, eksik işlevleri tespit et.
- [ ] PR10 fiziksel authority; PR19/31 IAM/ORG/G2/G9; PR46 gerçek IAM/T1; PR47 API; PR45/48/49 CEO/Office; PR50/51 MIME; PR52 C50/R9; PR53/54 router/scheduler mevcut; PR55 resolver; 0172-R12 legacy readback; MEM05E Runtime/Memory/Authority sürümlerini ilgili kapsamda uzlaştır.
- [ ] Bağımsız uygun kaynakları aktar; zorunlu kanıtı eksik olan değişikliği HOLD tut; tarihsel/karantina kaynaklarını yanlışlıkla ürünleştirme.
- [ ] Tek SOURCE_MANIFEST, tam path/blob/byte/SHA256, bağımlılık ve mevcut kanıt pinleri; teknik katalog/devir, expected-parent non-force commit, GitHub SHA/tree readback, tam arşiv ve rollback. Tam arşiv yoksa açıkça HOLD/eksik yaz.
Çıkış: RESEARCH için uygun kaynak kapanışı, ayrıştırılmış HOLD ve doğrulanmış tek manifest.

# B. İlk ürün dilimi — CEO'nun yetkili görev kaydı
## 4. CEO talebi — MI-05/06
- [ ] Mevcut Dashboard ve ResearchRequestPanel; yetkili proje seçimi, RESEARCH, plan ve revizyon gösterimi, giriş doğrulaması, çift gönderim önleme, gönderim/geri okuma ve HOLD/hata durumları.
- [ ] Yalnız onaylı dört alan: worktype, project_ref, plan_ref, expected_plan_revision; ayrı Idempotency-Key header. Tenant/company/environment/principal/project_revision/worktype_version/workowner_ref/approval sunucu otoritesinden; tarayıcıdan güvenilir kabul edilmez.
- [ ] Yetkili komut ve geri okuma doğrulanmadan butonu etkinleştirme.
Çıkış: mevcut arayüzden doğru kapsamlı yetkili talep, sahte başarı yok.

## 5. HUMAN IAM — MI-03/04, PR46
- [ ] iam_session.py ve D5-G1/G2/G7 sözleşmelerini uzlaştır; gerçek issuer/root/custody, HUMAN ve AGENT ayrımı, H01 principal, session geçerlilik/expiry/revoke, scope ve role/grant/policy ilişkisi.
- [ ] Project create/read izinlerini ayrı doğrula; güncel üyelik ve yetki, iptal/expiry COMMIT ve readback'e yansısın; caller kimliği güvenilir sayılmasın; tenant/proje erişim sınırı korunsun. HUMAN'a sahte agent grant/lease yok.
Çıkış: gerçek sunucu doğrulamalı HUMAN ve proje yetkisi. Gerçek issuer/provenance ve bağımsız inceleme HOLD.

## 6. ORG ve Project — MI-02/03/06
- [ ] Tenant/Company/Environment ve üyelik/ORG revision; yetkili Project otoritesi, head/immutable revision, create/read yetkisi, tek WorkOwner ve onaylı proje politikası.
- [ ] Plan proje bağı, plan approval, stale revision reddi, Project revision ile ORG revision ayrımı; Project Studio ortak kimlikleri.
Çıkış: yetkili şirket/proje/WorkOwner kapsamı; gerçek otorite olmadan HOLD.

## 7. RESEARCH WorkType yayını — H01/katalog sahibi/QA/MI-10
- [ ] Mevcut research.worktype.publication_candidate.json, RESEARCH@mvp03-request-1-rc1, content/provenance digest, source commit/manifest ve sabit D0 plan referansı. D0 plan gerçek onay değildir.
- [ ] Dört giriş alanı ve scope; QA ve bağımsız IV exact version incelemesi; içerik değişirse immutable yeni sürüm önerisi.
- [ ] Gerçek yayın custody/decision kaydı, H01 exact sürüm yayın kararı, WorkTypeVersion; ayrı tenant entitlement/scope binding, gerektiğinde G8. Yayın, G7/G8, AGENT admission ayrı; silent upgrade yok.
Çıkış: yetkili yayımlanmış sürüm ve kapsam kullanım kanıtı. H01 dar yayın sahibi ataması tamam; specific release HOLD. Tekrar atama istenmez.

# C. Core/T1/PostgreSQL — P0
## 8. Fiziksel veri modeli — MI-02/03/04
- [ ] Mevcut yetkili eşdeğerleri ara ve yeniden kullan. A1 yönü onaylı; nihai DDL ve gerçek otorite onaylanmamış.
- [ ] Önerilen project_heads, project_revisions: kapsam PK/FK, immutable revision ve WorkOwner/policy, current head.
- [ ] Önerilen worktype_versions, worktype_scope_bindings: immutable version/content digest, publication/entitlement/activation, binding revision/digest, revoke.
- [ ] Önerilen workitem_heads: scoped request ID, Project revision, WorkType/version/binding, plan approval, HUMAN creator/issuer/session/authz, policy/witness, WorkOwner, immutable creation anchor ve transaction/digest.
- [ ] PK/FK/unique/CAS, ayrı RUN ve WORKITEM discriminated eşleme; mevcut run constraint'lerini zayıflatma; RLS ENABLE+FORCE, least privilege non-owner/non-BYPASSRLS, güvenilir server scope. Yetkili DBA/owner ve MI10 incelemesi, migration/rollback planı.
Çıkış: onaylı fiziksel ve otorite sözleşmesi; migration/real DB ayrı kapı.

## 9. Mevcut T1 Coordinator — MI-02/04
- [ ] review.py, port.py, intent_authority.py, readback_review.py; WorkItemRequestDraft'tan onaylı typed HUMAN WORKITEM_REQUEST işlemine geçiş. AGENT ADMISSION ayrı; sahte run/grant/lease/budget ve generic bypass yok.
- [ ] HEAD/MUTATION/FENCE/EVENT/OUTBOX/AUDIT operation-specific completeness, aynı transaction ve request digest/immutable creation anchor; kısmi kayıt yok.
- [ ] Gerçek COMMIT anında yetki, revoke/expiry, D03 dış race/D04 restore, bağımsız root/sink fencing ve W-A/F0. Strict transport fail-closed korunsun.
- [ ] Tek korumalı transaction; write set doğrula, mismatch rollback; COMMIT sonrası fresh authorized consistent readback; belirsizlik UNKNOWN/HOLD.
Çıkış: gerçek korumalı kalıcı WorkItem yazma ve geri okuma; PR10/MI10 bağımsız kapısı.

## 10. Idempotency/fencing/recovery
- [ ] Opaque Idempotency-Key kapsamı, canonical request digest, creator/scope/operation namespace eşleşmesi; aynı key/same payload orijinal receipt, farklı payload conflict.
- [ ] Fence reservation ve absent-head CAS, concurrency, tekrar/duplicate önleme; bağlantı kopması ve restart aynı ID; restore/revoke/expiry bağımsız uzlaştırma; UNKNOWN otomatik yeniden deneme değil.

## 11. Backend komut/geri okuma — MI-02/03/05
- [ ] Salt okunur demo API korunur; ayrı yetkili POST/GET mevcut sözleşmeye bağlanır, dört alan validate, server IAM/ORG/Project/WorkType/plan, digest/fence/T1.
- [ ] HTTP201 yalnız verified protected COMMIT ve authorized readback. HTTP200 replay öneri/onay bekliyor; HTTP202 yalnız ayrı kalıcı AGENT admission; deny/conflict/HOLD/UNKNOWN fail-closed.
- [ ] GET fresh HUMAN read permission, scoped request ID, immutable creation C, tutarlı altı rol, current head ayrı; normal yetkili reader creator olmak zorunda değil; replay creator eşlemesi ayrı. GET mutation yok, tenant/existence leak yok.

## 12. CEO paneli ilk gerçek geri okuma — MI-05/06
- [ ] Gerçek request ID, WorkType/version/project/WorkOwner/durum/audit ref; reload ve restart aynı kalıcı görev, revocation deny, D0/historical/live ayrımı. Admission olmadan running gösterme.
- Çıkış (ilk ürün teslimatı): gerçek HUMAN ile yetkili RESEARCH talebi → korumalı PostgreSQL kaydı → aynı ID'li yetkili panel readback. E01–E10 kanıtı ayrı; ajan çalıştırma, tam MVP veya release değildir. Yürütme kaynak hazırlığı paralel, gerçek dispatch bu dilime ve kendi yetkilerine bağlı.

# D. Orchestrator, DAG ve Scheduler
## 13. Orchestrator — MI-02/04
- [ ] Mevcut engine.py/research_command_review.py; kalıcı WorkItem ve approved plan ilişkilendirme; scope/WorkOwner/revision/digest; yetkili plan oluşturma/kullanma, duplicate plan yok; kalıcı durum/hata/CEO projection.
## 14. DAG
- [ ] PR54 mevcut DAG, Task/WorkItem, dependency/acyclic/plan digest, scheduling waves, paralel görevler, predecessor fail/HOLD, Event Store. Sabit D0 referansı 7 görev/6 dalga: plan → (draft,research) → merge → qa → iv → release. Gerçek plan approval ve release ayrı.
## 15. Scheduler
- [ ] scheduler_review.py, plan revision, ready task, agent capability/role, budget/capacity, dedup, ayrı AGENT admission, no dispatch before admission, retry/recovery, Orchestrator/CEO state.
Çıkış: aynı kalıcı WorkItem ile yetkili plan ve bağımlılık sıralı yürütme.

# E. AI çalışanları
## 16. Agent Runtime — MI-03/04/07
- [ ] AgentDefinition/Instance, şirket/departman/takım/rol/principal, current grant/assignment.
- [ ] WorkItem/Task/AgentRun ilişkisi, admission/lease/fence/budget/permission ve durable T1; HUMAN request ayrı.
- [ ] Başlat/ilerleme/timeout/stop/cancel/revoke/lease/retry/recovery, terminal sonucu T1 ve scheduler/CEO/Office. Fake running yok.
## 17. Model Gateway — MI-07
- [ ] Registry/router PR53, profile/capability/fallback, WorkType/agent role/policy, Runtime ve IAM; runtime_model_review.py ve sample adapter uzlaştırması.
- [ ] Yetkili Memory context, token/cost, standart çıktı, hata/timeout, Evidence; gerçek sağlayıcı/harcama ayrı izin.
## 18. Skill/Tool — MI-09
- [ ] Registry/manifest/resolver, PR55 ve daha sıkı güncel source pin kontrolleri, version/provenance/license, agent capability/permission, WorkType vs G7/G8 ayrımı.
- [ ] Runtime/Tool Gateway/Policy, parametre, dış etki ayrı yetki, hata/çıktı/Evidence/maliyet. Firecrawl/Paperclip zorunlu değil.
## 19. Memory/Knowledge — MI-08
- [ ] Tenant/company/project/workitem/task/agent scope, retrieval permission, provenance, snapshot/revision.
- [ ] MEM05E Runtime/Memory/Model context ve Witness/restore/anti-replay.
- [ ] Sonuç ve revizyon/kanıt kalıcı kayıt, T1, yetkisiz yazma yok; Memory Studio aynı veri.

# F. Finans/QA/IV
## 20. Finance/Budget (MVP minimum)
- [ ] Company/project/task/agent/model limitleri; admission budget/reservation/T1, gerçek maliyet/settlement/release, dedup, limit fail-closed, panel. H01 olmadan harcama yok.
## 21. QA
- [ ] Mevcut QA, WorkType completion, eksik çıktı, claim/source/evidence, sonuç kalite, WorkItem-bound karar, fail → no release, Orchestrator düzeltme, karar/kanıt kalıcılığı. QA != IV.
## 22. Security/Independent Verifier — MI-10 bağımsız
- [ ] Yetkili bağımsız reviewer, exact PR10/46/52; F0/W-A/Witness/D03/D04/root custody, tenant/COMMIT/restore, dependency/license/security.
- [ ] QA çıktısı ve kaynaklar, model/tool/evidence, yetki/bütçe, provenance, sonuç kalıcılığı, bağımsız PASS/FAIL/HOLD, olumsuz karar no release, H01 ayrı. Merkezi teknik yazıcı bağımsız kabul vermez.

# G. CEO/Office ve Studio
## 23. Event Store / Projection
- [ ] WorkItem vs AgentRun olayları, request-recorded non-dispatchable, Outbox consumer, event order/revision, stale/offline/timeouts; ortak gerçek read model, yetki kapsamı.
## 24. CEO Command Center
- [ ] Şirket/proje/WorkItem, DAG, görev/ajan/Runtime, maliyet, HOLD, sonuç, QA/IV/H01; gerçek hata ve provenance, sahte animasyon yok.
## 25. 2.5D Office
- [ ] Mevcut layout/kat/departman, AgentInstance-workstation, gerçek assignment/runtime/wait/HOLD/terminal/handoff/QA/IV, offline freshness. Read-only projection otorite değildir.
## 26. Diğer Studio (paralel, kritik yol değil)
- [ ] Project (WorkItem/plan), Workflow (DAG), Organization (hiyerarşi), Agent (rol/atama), Model (catalog/cost), Skill (version/permission), Memory (provenance), Finance (budget), Security (IAM/audit), QA/IV görünümü. Mevcut güncel ekranları koru.

# H. Ortam ve doğrulama
## 27. Çalışma ortamı — MI-01/MI-10/Codex
- [ ] PR52 25-row C50/R9 review-only lock, cryptography/native wheel/provenance/license/security; exact approved runtime/lock olmadan install/execute HOLD.
- [ ] Onaylı Python/Node ve npm lock, backend app.main:app/Next.js aynı loopback port sözleşmesi, izinli PostgreSQL ortamı; müşteri verisi/PROD/gerçek sağlayıcı izinsiz yok.
## 28. Doğrulama sınırı
- İlk kaynak birleştirmesinde yeni test ve rutin koşum yok; exact blob/byte/hash/manifest/arşiv/closure kontrolü, önceki geçerli kanıt yeniden kullanılır.
- Farklı kaynak sürümünde işlev/sözleşme incelemesi; API, IAM, DB/T1, Runtime, Model/Skill/Memory, UI davranışı değişirse etkilenen akışın zorunlu doğrulaması ayrı izinli kapsamda; doğrulanamayan kalem HOLD. Doğrulamaları sona yığma; bağımsız işi sürdür. Yeni test/koşum izni bu planla verilmez. PASS/FAIL/NOT_RUN/BLOCKED/HOLD ve tarihsel/sentetik/gerçek/bağımsız ayrımı korunur.
## 29. Mevcut MVP-03 E01–E10
| ID | Kapsam | Başlangıç |
|---|---|---|
| E01 | CEO arayüz | NOT_RUN |
| E02 | Gerçek HUMAN permission | HOLD |
| E03 | Plan ve request binding | NOT_RUN |
| E04 | Protected durable COMMIT | HOLD |
| E05 | Authorized same-ID readback | HOLD |
| E06 | Restart persistence | HOLD |
| E07 | Durable idempotency | HOLD |
| E08 | Negative IAM/RLS | HOLD |
| E09 | Rollback/revoke/UNKNOWN | HOLD |
| E10 | No unauthorized execution on request | NOT_RUN |
D0 kanıtları kendi kapsamındadır. E01–E10 mevcut oracle'dır, yeni genel MVP paydası değildir.
## 30. W8
- [ ] Kaynak sahibi → zorunlu güvenlik/bağımlılık/lisans ön inceleme → tam resmi C07 → gerçek Chromium C08 → bağımsız C05 → kabul. Tam arşiv ve rollback. Bağımsız kaynak çalışmasını durdurma.

# I. Teslimat ve bağımlılık sırası
## 31. Plan içi 12 teslimat noktası
| Etiket | Çıkış | Bağımlılık |
|---|---|---|
| T01 | RESEARCH kaynak uzlaştırması/tek manifest | mevcut aday |
| T02 | Gerçek HUMAN IAM/ORG | yetkili issuer/project |
| T03 | WorkType yayın/A1 fiziksel eşleme | owner/QA/IV/H01 |
| T04 | Korumalı T1/PostgreSQL/readback | T02/T03, approved runtime/protection |
| T05 | CEO create + same-ID readback | T02–T04 |
| T06 | Orchestrator/DAG/Scheduler | T05 gerçek akış; kaynak paralel |
| T07 | Agent Runtime/admission | T06 + gerçek grant/lease/budget |
| T08 | Model/Skill/Memory | T07 yetkisi; kaynak paralel |
| T09 | Kalıcı sonuç/QA | T08 |
| T10 | Independent IV/H01 | bağımsız, T09 çıktı kanıtı |
| T11 | CEO/Office/Studio | gerçek projection; kaynak paralel |
| T12 | Bütünleşik kabul | ilgili tüm normatif kriterler/W8 |
Kritik yol: RESEARCH kaynakları → HUMAN IAM/ORG + WorkType/Project/DB + Security/C50 (paralel) → T1 ve CEO readback → Orchestrator/Scheduler/Runtime → Model/Skill/Memory → kalıcı sonuç/QA/IV/H01 ve Office. QA/IV kaynak incelemesi başlangıçta, sonuç kabulü gerçek çıktıya bağlı.

# J. Görev paylaşımı
## 32. ChatGPT
- Merkezi kaynak uzlaştırma, teknik owner review, mevcut ürün bağlantıları, API/DB/event uyum, tek path yazıcı, isolated commit/manifest/readback, katalog/devir/rollback ve sonraki uygulanabilir görev; bağımsız MI10 değil.
## 33. Codex
- Exact checkout, approved lock/runtime, tahsisli kaynak, yerel hata/build/izinli zorunlu doğrulama, backend/frontend/PG, W8/Chromium kanıtları, SHA-bound devir. ChatGPT ile aynı path'e eşzamanlı yazma yok. Araçtır, ürün ajanı değildir.
## 34. H01
- Öncelik, gerçekten yeni normatif karar, bağımsız yetkili reviewer/custody, exact RESEARCH sürüm yayın kararı, gerçek execution/provider/spend, nihai kabul, gerektiğinde ayrı transfer/main/PROD kararı. Verilmiş kararları tekrar isteme.

# K. Ölçüm
## 35. Başlangıç resmî kabul
UI21/40 (%52,5), Core12/16 (%75), MVP0/11, W8 3/8 (%37,5), IV0/7; GOAL INTEGRATION ve ağırlıklı genel gelişim HESAPLANAMADI. Kaynak sayısı kabul değildir.
## 36. Mevcut 11 MVP kriteri
1. Şirket oluşturma.
2. Departman ve ajan tanımı.
3. Kullanıcı görev talebi.
4. Otomatik görev planı.
5. DAG bağımlılık sırasına uygun yürütme.
6. İzinli AI modeli kullanımı.
7. İzinli araç kullanımı.
8. Kalıcı hafıza/sonuç.
9. Ofisin gerçek durum projection'ı.
10. QA ve bağımsız IV.
11. İnsan onayları ve bütçe sınırları.
İlk WorkItem kaydı tüm kriterleri kapatmaz; her biri ayrı kanıt.
## 37. Geliştirme metrikleri
Tasarım15 + kaynak35 + fonksiyonel test20 + entegrasyon20 + nihai kabul10; onaylı stage kriter/payda ve kanıt olmadan HESAPLANAMADI. Ürün kabulü ayrı; 24 alan ordinal 0/25/50/75/100 ayrı. Mükerrer kanıt sayma. Plan checklist ilerlemesi normatif oran değil.

# L. MVP sonrası
## 38. Genişleme
- [ ] Diğer iki WorkType, otomatik proje/departman/takım, delegasyon, multi-agent collaboration, eşzamanlı projeler, performans/öğrenme, optimizasyon, Premium UI/çok katlı ofis, finans/risk, SaaS şablon/kota/abonelik/faturalandırma, ölçek, backup/restore, izleme ve denetimli otonom şirket. Zorunlu tenant/security/budget minimumu ilk MVP'de korunur. Bunlar ilk RESEARCH kaydını bekletmez.

# M. Operasyonel kuyruk
## 39. Hemen uygulanacak sıra ve engeller
1. Güncel tek adayda RESEARCH fonksiyon düzeyinde kaynak uzlaştırması.
2. PR10/46/52 exact teknik ve bağımsız reviewer kararları (başlangıçta üçünde de submitted review 0; canlı tekrar doğrula).
3. A1 Project/WorkItem fiziksel ve authority sözleşmesi.
4. RESEARCH exact version QA/IV yayın incelemesi ve H01 kararı.
5. Gerçek HUMAN IAM ve Project permission.
6. Mevcut T1 typed HUMAN WorkItem işlemi.
7. Protected PostgreSQL ve authorized readback.
8. CEO komut bağlantısı.
9. Aynı WorkItem'a Orchestrator/Scheduler.
10. Runtime/Model/Skill/Memory.
11. Kalıcı sonuç/QA/IV/Office.
12. Zorunlu doğrulama ve yetkili kabul.
P0 ortak engeller: bağımsız MI10 yetkili reviewer, PR10 physical/COMMIT, PR46 HUMAN issuer, PR52 C50/R9, final schema, actual publication/binding, PG/custody. P1 execution yetkileri/W8. Diğer Studio/SaaS ve eski kaynaklar paralel. HOLD yalnız bağımlı kapsam; sıradaki bağımsız işe geç.
## 40. Çalışma disiplini ve nihai hedef
- Tek ürün/tek mevcut aday, yeni prototip/mükerrer motor yok. Fonksiyon kazanımı > commit/test/rapor adedi. Önce RESEARCH kaynakları, sonra CEO gerçek kayıt/readback, ardından aynı kayda yürütme. Zorunlu doğrulama atlanmaz; tekrar test yok, HOLD ayrıştırılır.
- Her tur kaynak/commit/manifest/kanıt, önceki/yeni kriter-payda-delta, mimari/katalog, owner/blocker, rollback, sonraki somut görev ve yeni CEO kararı gereği raporlanır.
- Ortak product-dev ve main doğrudan yazılmaz; mevcut kullanıcının tek izole aday kısıtı korunur. Yeni CI, PROD, gerçek IAM/grant, protected COMMIT/migration, dış etki, harcama, müşteri verisi, bağımsız kabul izinleri değişmez. H01 karar ve mevcut policy sınırları geçerlidir.
- Nihai hedef: görev oluşturma, otomatik planlama, görev dağıtımı, yetkili araştırma, kalıcı sonuç, bağımsız denetim ve CEO/ofis üzerinden yönetim.
- Kaydetme turu yalnız yönetişim dokümanı; kod/test/ürün manifesti/kabul değişikliği yok. Tam Design Master ek uzlaştırması ve tam arşiv doğrulaması açık, bu plan normatif şema onayı değildir.

## Kaynaklar ve geri dönüş
- [WORKING_STANDARD.md](WORKING_STANDARD.md), [merkezi görev kaydı](../../progress/MASTER_INTEGRATION_CURRENT.json), [raporlama standardı](https://github.com/Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas/blob/b6983047430cecde80a02c6384a22fe80301ad93/progress/REPORTING_STANDARD_20261118.md).
- [Aday kaynak uzlaştırması](https://github.com/Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas/blob/4245b569797a2742579e4619a0e546d25281c0ca/catalog/revisions/H01_UNIFIED_SOURCE_RECONCILIATION_20261128.json).
- [A1 WorkItem eşleme incelemesi](https://github.com/Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas/blob/4245b569797a2742579e4619a0e546d25281c0ca/docs/architecture/H01_MVP03_PROTECTED_WORKITEM_MAPPING_REVIEW_20261127.md).
- Rollback: bu yönetişim commit'inin normal revert'i; önceki kararlar ve ürün dalları korunur.
