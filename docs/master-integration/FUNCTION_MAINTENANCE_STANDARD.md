# Projeler için fonksiyon, entegrasyon ve bakım kayıt standardı v1.0 | 07.12.2026

H01 çalışma tercihi: Bu yapı AI Company OS ve diğer yazılım projelerinde varsayılan olarak kullanılacaktır. Bu dosya taşınabilir şablondur; başka depolara otomatik yazma, yeni güvenlik/yürütme yetkisi, mimari karar veya kabul paydası vermez.

## Tek ana kayıt
Her projede mevcut takip dosyası varsa genişlet; yoksa progress/FUNCTION_REGISTRY.json (AI Company OS'ta mevcut progress/GOAL_INTEGRATION.json). MD/CSV/Excel yalnız türetilmiş görünüm; tek yazıcı, stable ID, repo/branch/base/head/source pin, history ve rollback. Aynı fonksiyonu iki kere kaydetme. Ürün fonksiyonu ve kod sembolü ayrı seviyelerdir; bir işlev birçok sembole bağlanabilir. Bağımlılık işlerini ayrı ID ile referansla. Bakım kaydı ilerleme/kabul metriği değildir.

## Fonksiyon şablonu
- function_id, feature/module, Turkish purpose, technical name, owner, priority, lifecycle status
- connections, dependencies (function IDs), exact source path/class/method/API/DB/event, source commit/blob/hash, mapping verification status
- input/output contracts, invariant, negative cases, error codes, observability/log anchors, expected behavior and acceptance oracle
- known valid evidence, residual task, gates, exact regression test ID/command, environment, raw log and artifact hashes
- possible symptoms, first diagnostic, proposed repair, security/authority boundaries, rollback method, maintenance status
- incident references, last verified version/date, next action. Unknown fields explicitly NOT_MAPPED/NOT_RUN; do not invent exact endpoints, symbols, tests or observed errors.

## Incident / tamir akışı
1. Kullanıcı belirtisi veya telemetry ile incident ID oluştur; exact environment, version, timestamps, redacted logs and reproduction. Never mark a hypothetical symptom as an actual failure.
2. Function ID and dependency graph: locate first failing boundary; distinguish upstream failure, authority HOLD, stale projection and real defect. Preserve current valid evidence.
3. Exact path/symbol/API/schema/event/test mapping; inspect current owner, branch/HEAD, scope, preimage and change impact. Unknown mapping → review/HOLD, not automatic execution.
4. Reproduce only in permitted isolated environment. Keep customer data/secrets out; no production experiment. If a protected permission is denied do not bypass or fake success.
5. Record confirmed root cause. Fix existing component only; minimal patch, explicit expected parent, peer/owner review and rollback. No blind dependency upgrade, DB destructive reset, unconditional retry of UNKNOWN or fabricated grant.
6. Run affected original positive/negative tests plus necessary integration gates on reviewed lock. Record PASS/FAIL/NOT_RUN/BLOCKED/HOLD separately, raw evidence and fix commit. Independent decisions remain separate.
7. Authorized rollback: preserve durable evidence, use scoped normal revert for source; approved migration/restore and fencing plan for data; validate after rollback. Never reset production data or erase audit to make a test pass.
8. Close incident only with reproduced-before/verified-after evidence or documented disposition. Link fix, regression, rollback outcome, version and remaining risk to original function. Avoid duplicate test credit.

## Template for actual incident
```json
{
  "incident_id": null,
  "function_id": null,
  "status": "NOT_RECORDED",
  "observed_symptom": null,
  "environment_and_source_pin": null,
  "redacted_evidence_refs": [],
  "reproduction": null,
  "first_failing_boundary": null,
  "root_cause": null,
  "owner_and_authority": null,
  "fix_commit": null,
  "affected_original_tests": [],
  "verification_evidence": [],
  "rollback_plan_and_result": null,
  "remaining_risk": null,
  "closure_decision": null
}
```

AI Company OS: preserve INT-E01–10, T01–12, CL01–07, 125 operational function IDs and existing acceptance denominators. Initial maintenance text is proposed diagnostic guidance. Exact symbol/API/DB/event and test command binding remain incomplete, so not yet an executable repair catalog.


## AI Company OS özel H01 IV revizyonu (14.12.2026)
[Normatif karar](https://github.com/Bilgehanoktan/ai_Proje_Ofisi_chatgptSaas/blob/a0eff7ed1836ba84a94a24436acbfe2345279811/decisions/CEO/H01_IV_REQUIREMENT_REMOVAL_20261214.md). Bu projede ayrı IV onayı artık zorunlu değildir. Teknik kanıt ve QA/H01; gerçek Security, lisans, root custody, IAM/ORG, tenant/fencing/T1, rollback ve negatif doğrulama korunur. Aktif envanter 141 stable function ID, 179 iş ID. GOAL JSON tek ana kayıt; tüm 12 görünüm `sheets` altında, nested workbook_views JSON Pointer alias. Excel/CSV mevcut türetme motorundan üretilir. Diğer projelere otomatik kabul politikası değişikliği yok.

## 17.12.2026 — Tarihsel/güncel durum
Özgün durum ve task.action tarihsel olarak korunur. Güncel görev durumu ve güncel kuyruk işlemi ayrı; DONE satırının güncel işlemi kapalıdır. Kaynak bildirimi, statik test seçicisi, gerçek koşum ve tam özgün oracle ayrı kaydedilir. Tekil eşlemeler ana JSON bakım alanında, ilgili kanıt CSV görünümünde saklanır.


## 18.12.2026 — Mimari kaynak ile uygulama seçimi ayrımı
Her fonksiyon değişikliğinde tam Design Master ve yürürlükteki onaylı kararın exact revizyon/satır/hash bağını, kaynak kod ve test oracle eşlemesini ayrı doğrula. Öneri/taslak, D0 veri modeli veya mevcut kodun varlığı normatif gereksinim değildir. Uygulama algoritması ve DB kilit/izolasyon seçimi ancak mevcut sözleşme ve etkilenmiş test kanıtıyla aktarılır; varsayım mimari karar olarak yazılmaz. İlgili özgün RT regresyonu, doğrudan ürün oracle yerine geçirilmez. Scoped DEV DONE, gerçek ürün HOLD ve NOT_RUN ayrımı korunur. E10-16 örneği ana GOAL kaydındaki `h01_e10_16_architecture_reconciliation_20261218`. Bu bakım kuralı yeni mimari, yetki, payda veya kabul hükmü değildir.
