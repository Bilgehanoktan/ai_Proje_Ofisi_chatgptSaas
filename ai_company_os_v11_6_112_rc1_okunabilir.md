# AI Company OS — Mimari Ana Belge (v11.6.112-rc1 Otorite Katmanı)

> **Kaynak:** `AI_Company_OS_DESIGN_MASTER_V11_6_112_RC1.docx` (2.000 sayfa, 21.466 paragraf, 1.571 tablo)
> **Not:** Orijinal `.docx` dosyası append-only (üstüne eklemeli) olduğu için v111–v1 arası tarihsel katmanlar binlerce sayfa tekrar üretiyor. Bu dosya, yalnızca en güncel otorite katmanını (`v11.6.112-rc1 / DOC-REV-0112`, paragraf 0–388) temiz Markdown başlıklarıyla okunabilir hale getirir.

AI Company OS — Design Master v11.6.112-rc1 / DOC-REV-0112

Düzenleme tarihi: 2026-10-30 · Statü: A0_ONLY / ENGINEERING_SPEC_CANDIDATE / NO_RATIFICATION. Tek kanonik teslimat: Bu dosya; önceki v111 dosyası dosya sonunda byte-identical suffix olarak saklanır. Yürütme yasağı: A1_HOLD / A2-A3_DENY / NO_CODE / NO_REPO / NO_DEV / NO_REAL_TEST / NO_PROD / NO_SPEND / NO_EXTERNAL_MUTATION / NO_BID. Bu gövdedeki SQL ve Rego-benzeri parçalar yalnız insan incelemesi için durgun taslak metindir; çalıştırılmamış, deploy edilmemiş, veri tabanına uygulanmamış, onaylanmamıştır. Kaynak doğrulama: v111 9.274.004 bayt, 88.487 satır, SHA-256 b47590752aa07585d22e63afc7e009659f05d14d869276b7e9de59def2608e68 (girdi üzerinde bu turda yeniden hesaplandı).

## 00 — Çok seviyeli içindekiler

## 01 — Değişmez işletimsel gerçeklik

## 02 — Kanonik otorite ve tarihsel bağlam

## 03 — D1 Kaynak custody mühendislik şartnamesi

### 03.1 — Escrow ve soy ağacı

### 03.2 — v98 SHA uyuşmazlığı

### 03.3 — SourceCustodian sorumlulukları

## 04 — D2 Doğal kişi SoD / 35 boş slot

### 04.1 — COI, aynı kişi ve yetki grafı

### 04.2 — PKI / CRL / anahtar rollover

### 04.3 — 35 NULL slot sicili

## 05 — D3 izolasyon, T1 ve güven kökleri

### 05.1 — SQL DDL aday tablolar

### 05.2 — Dispatcher / UNKNOWN / idempotency

### 05.3 — PEP giriş-çıkış kontrol politikası

### 05.4 — W-A monotonic epoch

### 05.5 — Bağımsız IV ve CAS

## 06 — 15 A/B/C karar ve 15×15 matris

### 06.1 — 15 karar kartı

### 06.2 — 225 hücreli etki matrisi

## 07 — 30 NEG test fixture ve oracle

## 08 — Research, Excel W1, Obligation

## 09 — R27 66 tekil kural kaynak SHA/AST/WINDOW

## 10 — 16 KS/NS sözleşme pimi

## 11 — D01–D21 / 63 modül çapaları

## 12 — C01–C24 önkoşul listesi

## 13 — FZ/JOB/CFX ve H01 risk-only

## 14 — Tüm yeni çapa fiziksel satır indeksi

## 15 — Suffix ve bütünlük manifesti

## 16 — OTORİTE AYRIM SINIRI

Tarihsel v111 gövde

#### 06.1.01 — Karar kartı 01

#### 06.1.02 — Karar kartı 02

#### 06.1.03 — Karar kartı 03

#### 06.1.04 — Karar kartı 04

#### 06.1.05 — Karar kartı 05

#### 06.1.06 — Karar kartı 06

#### 06.1.07 — Karar kartı 07

#### 06.1.08 — Karar kartı 08

#### 06.1.09 — Karar kartı 09

#### 06.1.10 — Karar kartı 10

#### 06.1.11 — Karar kartı 11

#### 06.1.12 — Karar kartı 12

#### 06.1.13 — Karar kartı 13

#### 06.1.14 — Karar kartı 14

#### 06.1.15 — Karar kartı 15

### 07.01 — NEG-01 özgün fixture

### 07.02 — NEG-02 özgün fixture

### 07.03 — NEG-03 özgün fixture

### 07.04 — NEG-04 özgün fixture

### 07.05 — NEG-05 özgün fixture

### 07.06 — NEG-06 özgün fixture

### 07.07 — NEG-07 özgün fixture

### 07.08 — NEG-08 özgün fixture

### 07.09 — NEG-09 özgün fixture

### 07.10 — NEG-10 özgün fixture

### 07.11 — NEG-11 özgün fixture

### 07.12 — NEG-12 özgün fixture

### 07.13 — NEG-13 özgün fixture

### 07.14 — NEG-14 özgün fixture

### 07.15 — NEG-15 özgün fixture

### 07.16 — NEG-16 özgün fixture

### 07.17 — NEG-17 özgün fixture

### 07.18 — NEG-18 özgün fixture

### 07.19 — NEG-19 özgün fixture

### 07.20 — NEG-20 özgün fixture

### 07.21 — NEG-21 özgün fixture

### 07.22 — NEG-22 özgün fixture

### 07.23 — NEG-23 özgün fixture

### 07.24 — NEG-24 özgün fixture

### 07.25 — NEG-25 özgün fixture

### 07.26 — NEG-26 özgün fixture

### 07.27 — NEG-27 özgün fixture

### 07.28 — NEG-28 özgün fixture

### 07.29 — NEG-29 özgün fixture

### 07.30 — NEG-30 özgün fixture

## 08 — Research WorkType

## 08 — Excel W1 WorkType

## 08 — Obligation WorkType

## 09 — F01 R27 aile indeksi

## 09 — F02 R27 aile indeksi

## 09 — F03 R27 aile indeksi

## 09 — F04 R27 aile indeksi

## 09 — F05 R27 aile indeksi

## 09 — F06 R27 aile indeksi

## 09 — F07 R27 aile indeksi

## 09 — F08 R27 aile indeksi

## 09 — F09 R27 aile indeksi

## 09 — F10 R27 aile indeksi

## 09 — F11 R27 aile indeksi

## 09 — F12 R27 aile indeksi

## 09 — F13 R27 aile indeksi

## 09 — F14 R27 aile indeksi

## 09 — F15 R27 aile indeksi

Alt indeksler: 35 F0 slot · 15 karar · NEG-01..30 · 66 R27 · 16 KS/NS · 21×3 modül · 24 kontrol · FZ/JOB/CFX.

## 01 — İdari gerçeklik, korunan sayaçlar

Makbuzlar: H01, tek gerçek insan CEO olarak Security, Legal, Finance, F0, G7 veya IV yerine geçemez. AF02–AF12 model çıktısı insan imzası değildir. CEO-19-02=B dış güvence hakkında yalnız araştırma yönüdür; dış iletişim veya harcama izni vermez.

## 02 — Taslak otorite sınırları ve güvenli varsayımlar

Yorum kuralı: Bu ön gövdedeki tekil v112-* çapaları teknik taslak ve kaynak başvurusudur. Eski suffix tarihsel kanıttır, yeni icra otoritesi veya mevcut PASS olarak yorumlanamaz. Sözleşme tip adı C1 gibi tek başına kullanılamaz, KS/NS birlikte zorunludur.

## 03 — Hat 2 / D1: ham kaynak custody ve provenance mühendislik paketi

Kök: JOB-01 OPEN. Mevcut durum: SOURCE_PROVENANCE_HOLD / BOUNDED_PROVENANCE_DEBT. Nihai teslim sorumlusu tanımlı gerçek bağımsız SourceCustodian henüz atanmamıştır. Aşağıdaki aşamalar uygulama emri değil gelecekteki kanıt kabul şartlarıdır.

### 03.1 — Ham kaynak teslim/escrow ve Merkle soy ağacı

D1 kabul kuralı (öneri): source_received ∧ raw_bytes_independently_digest_verified ∧ custody_edge_complete ∧ signers_distinct ∧ escrow_immutable ∧ replay_root_valid. Bileşenlerden herhangi biri bilinmiyorsa sonuç UNKNOWN → HOLD; tek bir türetilmiş ana master özeti ham orijinal teslim kanıtı sayılmaz.

{
  "custody_package_id": null,
  "evidence_class": "A0_D1_CUSTODY_SPEC_NOT_COLLECTED",
  "source_revision": "Tur24|Tur95|v98",
  "source_uri": null,
  "source_byte_count": null,
  "source_sha256_observed": null,
  "source_sha256_claimed": null,
  "parent_revision_id": null,
  "parent_sha256": null,
  "child_sha256": null,
  "sealed_store_reference": null,
  "source_person_id": null,
  "custodian_person_id": null,
  "independent_witness_person_id": null,
  "timestamp_utc": null,
  "key_fingerprint": null,
  "source_signature": null,
  "custodian_signature": null,
  "witness_signature": null,
  "conflict_of_interest_check": "NOT_DONE",
  "acceptance": "HOLD"
}

### 03.2 — v98 çift hash ayrışmasının belirlenmesi

Önce her varyant için ayrı orijinal kaynak bayt ve immutable manifest edin; yalnız hash string’i veya kopyalanmış metin fark kanıtı değildir.

İki manifestin dosya uzunluğu, kodlama, satır-sonu, Unicode normalizasyonu ve prepend/append geçmişi bağımsız kaydedilir; hiçbir normalizasyon ham baytı değiştirmeye yetki vermez.

Bağımsız ekip özgün bayt eşitliğini, bayt ofsetli diff ve ekleme/silme bloğu ayrımını, parent-child Merkle DAG kenarlarını ve imza geçerliliğini doğrular.

Bir varyantın neden farklı olduğu açıklanıp güçlü bir zincire bağlanamazsa iki versiyon da birbirinin yerine kullanılmaz; BOUNDED_PROVENANCE_DEBT kapatılmaz.

Kapanış delili: ham iki SHA hesaplaması, bağımsız imzalar, COI kanıtı, provenans DAG, fark neden kodu ve Security/F0 kabul makbuzu. Fiilî sonuç NULL.

### 03.3 — SourceCustodian rol, koruma ve sınırları

Yetki ayrımı: SourceCustodian yalnız kaynağın fiziksel temini, emanet alınması ve değişmez delil kaydına sahiptir. D0 mimari karar verme, norm ratifikasyonu, repo açma, W-A/IV anahtarlarıyla imza atma, finansal tedarik veya F0 yetkisi yoktur. Kaynak sahibi, escrow saklayıcısı, verifikasyon görevlisi ve onaylayanların aynı gerçek kişi/kurumsal kontrol kökü olması ayrı ret sebebidir. | Kimlik kanıtı | Teknik güvenlik | Çıkar çatışması | Kabul niteliği | |---|---|---|---| | Legal name + person_id + issuer | Offline/WORM store inventory, access control | Kendi ürettiği belgeyi bağımsız doğrulamaz | SOURCE_CUSTODY_PENDING | | Organizasyon yetki yazısı | HSM/çıkarılabilir mühürlü anahtar; private key yayımlanmaz | CEO, AI veya kendi alt hesabıyla ikinci tanık olamaz | SOD_HOLD | | Emanet süre ve kapsamı | İptal, rotation, bağımsız fingerprint gözlemi | QA/IV/W-A anahtar köküyle birleştirilemez | ROOT_SEPARATION_HOLD | | Teslim ve tanık kimliği | Zamana bağlı imza, hash/manifest, rekey revocation | Denetleyen kişi kaynağı üretmiş olmamalı | RECEIPT_NULL |

## 04 — Hat 2 / D2: 35 bağımsız rol yuvası, doğal kişi ve PKI

Kök: JOB-04 OPEN. Kadro durumu: 7 beceri × 5 rol = 35 OPEN_NULL; açık imza, çalışan, işe alım veya Security/F0/G7 kabulü yoktur. Matematiksel görev ayrımı gerçek kişi kimliği üzerinde değerlendirilir, kullanıcı hesabı üzerinde değil.

### 04.1 — Görev ayrılığı ve anti-alias/COI koşulları

A0 aday ilişkisel tanım: person(account_i) = person(account_j) ise aynı skill/run/scope içinde role_i ≠ role_j iki bağımsız reviewer olarak kullanılamaz. NOT VERIFIED kişi eşleşmesi otomatik farklı kişi kabulü üretmez. independent(a,b) ancak doğrulanmış kişi, farklı kritik fonksiyon, farklı secret/admin key custody, COI temizliği ve issuer independence hepsi doğrulanırsa TRUE olur; aksi UNKNOWN → ERR_SOD_CONFLICT. | Çatışma örüntüsü | Zorunlu denetim | Fail-closed oraclesi | |---|---|---| | Same person / two accounts | Natural-person canonical ID eşitliği; hesap anti-alias; enrolment issuer | ERR_SOD_CONFLICT | | Author = Reviewer | Aynı iş artefaktına öz imza / kendini doğrulama reddi | ERR_SOD_CONFLICT | | H01 = Security/F0/G7/IV | Tek CEO diğer bağımsız makamın imza yerine geçemez | ERR_SOD_CONFLICT | | AI reviewer claim | Actor class AI/AF02–AF12 için doğal kişi receipt reject | ERR_AI_AS_HUMAN | | QA = IV signer admin | QA/Release/H2 ve IV root aynı kontrol kümesinde olamaz | ERR_IV_TRUST_ROOT_INVALID | | Two signer key accounts = one HSM control | Anahtar farklı olsa da tek kontrol sahibi ikinci imzacı olamaz | ERR_SIGNER_ROOT_COLLISION | | Signer expired/revoked | UTC valid-from/to, CRL/OCSP veya offline revocation root | ERR_SIGNER_REVOKED | | Unknown employer/subcontractor COI | COI verified olmadan rol grafı onaylanamaz | GATE_HOLD |

### 04.2 — X.509 / Ed25519, key binding ve revocation

A0 teknik profil seçimi değildir: Ed25519 imza ile X.509 sertifika zinciri desteği ayrı üst katmanlardır; X.509 üstbilgisi, algoritma OID, issuer doğrulaması, kullanım uzantıları ve revocation mekanizması için tek nihai profil H01/Security/PKI owner onayı bekler. Salt X.509/Ed25519 ifadesi kriptografik interoperabilite garantisi değildir. | PKI alanı | Kabul şartı | Yetersizlik halinde | |---|---|---| | Natural person binding | Verified person_id + role_id + skill_id + tenant_id + effective period, issuer | GATE_HOLD | | Certificate / key format | X.509 chain profile, Ed25519 public key SPKI/COSE/JWK seçenekli explicit binding; algorithm pinned | ERR_APPROVAL_SIGNATURE_MISSING | | Fingerprint | RFC-profile DER/SPKI encoded public key digest, SHA-256; key_id, issuer_ca, expiry | ERR_SIGNER_ROOT_COLLISION | | Private key custody | HSM veya fiziksel güvenli container; key export prohibited, least privilege | ERR_IV_TRUST_ROOT_INVALID | | CRL/OCSP offline | CRL serial, issuer, this_update, next_update; OCSP yerine izole offline signed revocation snapshot | ERR_SIGNER_REVOKED | | Key rollover | Old key revoke; new key independent approval; non-overlap or explicit transition expiry | GATE_HOLD | | Signature envelope | JCS RFC8785 aday: canonical payload hash, tenant/run/skill/epoch domain separation, nonce | VERIFY_HOLD | | Reconciliation | Current revocation epoch and W-A witness epoch for effect-time signature | ERR_WA_EPOCH_STALE |

{
  "receipt_class": "A0_F0_REVIEWER_UNASSIGNED",
  "slot_id": null,
  "skill_id": null,
  "role_id": null,
  "natural_person_id": null,
  "issuer_id": null,
  "independence_graph_digest": null,
  "certificate_or_spki_sha256": null,
  "public_key_fingerprint": null,
  "valid_from_utc": null,
  "valid_until_utc": null,
  "revocation_epoch": null,
  "conflict_of_interest_receipt": null,
  "signed_manifest_digest": null,
  "reviewer_signature": null,
  "verification_status": "OPEN_NULL"
}

### 04.3 — 35 OPEN_NULL F0 slotu (tek tek)

35 satır = 35 rol yuvası; otomatik 35 farklı çalışan ilanı değildir. Aynı skill içinde bağımsız beş doğal kişi gerekir; farklı skiller arasında tekrar, sadece gerçek COI/organizasyon grafı kanıtına bağlı olarak ayrıca değerlendirilir. Hepsi OPEN_NULL kalır.

## 05 — Hat 2 / D3: izole altyapı, ACID ve bağımsız güven kökleri

Kökler: JOB-06, JOB-07, JOB-09, JOB-12 OPEN. Ağdan izole tasarımda bile iç güven zonları ayrı olmalı: RunAdmission → local T1 DB → outbox dispatcher → egress PEP → dış sağlayıcı izni. F3 sentetik test için provider dış yazma koşulsuz kapalı; W-A ve IV birbirinden ve DB restore domaininden ayrı. | Zone | Trust boundary | Belgesel kabul delili | Ret | |---|---|---|---| | Z0 Untrusted input | mTLS/service identity, tenant/actor grant, canonical payload | Signed ingress report, 0 bypass | ERR_PEP_DENY | | Z1 PostgreSQL T1 | Local ACID only; state mutation + outbox atomik | Rollback/commit fixture ve invariants | ERR_T1_TX_VIOLATION | | Z2 Dispatcher | Transaction sonrası retry/claim/idempotency | unknown/reconcile state transition oracle | ERR_OUTBOX_UNRECONCILED | | Z3 ToolGateway PEP | Ingress and egress re-check; no direct provider path | Firewall/no-egress, revocation race trace | ERR_PEP_DENY | | Z4 W-A | DB restore dışı monotonic witness root | Stale restore/rekey/fence signed receipts | ERR_WA_EPOCH_STALE | | Z5 Independent IV | QA/Release/W-A/PDP dışı signer + CAS readback | Independent signed artifact digest | ERR_IV_TRUST_ROOT_INVALID |

### 05.1 — A0 taslak PostgreSQL DDL: dört tablo ve atomik sınırlar

Önemli: Aşağıdaki DDL yalnız gereksinim/insan inceleme taslağıdır; gerçek veritabanında uygulanmamıştır. PK/FK ve indeksler tasarım tutarlılığı için sunulur. RLS tenant izolasyonu, PRIVILEGE modeli, TLS/key management ve policy yetkileri ayrı insan onayı gerektirir. Provider-side exactly-once iddiası yoktur.

-- A0_STATIC_DESIGN_ONLY: DO NOT EXECUTE / NO_CODE / NO_DEV
CREATE TABLE state_mutations (
    mutation_id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL,
    run_id UUID NOT NULL,
    aggregate_id UUID NOT NULL,
    expected_version BIGINT NOT NULL CHECK (expected_version >= 0),
    committed_version BIGINT NOT NULL CHECK (committed_version = expected_version + 1),
    policy_epoch BIGINT NOT NULL CHECK (policy_epoch >= 0),
    witness_epoch BIGINT NOT NULL CHECK (witness_epoch >= 0),
    effect_class TEXT NOT NULL CHECK (effect_class IN ('READ_ONLY','INTERNAL_WRITE','EXTERNAL_WRITE')),
    canonical_request_digest CHAR(64) NOT NULL,
    created_at_utc TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, aggregate_id, committed_version),
    UNIQUE (tenant_id, run_id, mutation_id)
);
CREATE TABLE idempotency_fences (
    fence_id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL,
    run_id UUID NOT NULL,
    effect_key_sha256 CHAR(64) NOT NULL,
    request_digest CHAR(64) NOT NULL,
    fence_status TEXT NOT NULL CHECK (fence_status IN ('RESERVED','COMMITTED','RECONCILED','HOLD')),
    policy_epoch BIGINT NOT NULL CHECK (policy_epoch >= 0),
    witness_epoch BIGINT NOT NULL CHECK (witness_epoch >= 0),
    created_at_utc TIMESTAMPTZ NOT NULL,
    updated_at_utc TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, effect_key_sha256),
    UNIQUE (tenant_id, run_id, fence_id)
);
CREATE TABLE transactional_outbox (
    outbox_id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL,
    run_id UUID NOT NULL,
    mutation_id UUID NOT NULL,
    fence_id UUID NOT NULL,
    event_type TEXT NOT NULL,
    event_payload_sha256 CHAR(64) NOT NULL,
    target_scope_sha256 CHAR(64) NOT NULL,
    policy_epoch BIGINT NOT NULL CHECK (policy_epoch >= 0),
    witness_epoch BIGINT NOT NULL CHECK (witness_epoch >= 0),
    delivery_state TEXT NOT NULL CHECK (delivery_state IN ('COMMITTED','PENDING','CLAIMED','DISPATCHED','UNKNOWN','RECONCILED','DENIED')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    claimant_lease_expiry_utc TIMESTAMPTZ NULL,
    provider_correlation_id TEXT NULL,
    provider_result_digest CHAR(64) NULL,
    committed_at_utc TIMESTAMPTZ NOT NULL,
    FOREIGN KEY (tenant_id, run_id, mutation_id) REFERENCES state_mutations(tenant_id,run_id,mutation_id),
    FOREIGN KEY (tenant_id, run_id, fence_id) REFERENCES idempotency_fences(tenant_id,run_id,fence_id),
    UNIQUE (tenant_id, run_id, outbox_id)
);
CREATE TABLE audit_ledger (
    audit_id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL,
    run_id UUID NOT NULL,
    seq BIGINT NOT NULL CHECK (seq > 0),
    prev_entry_sha256 CHAR(64) NULL,
    entry_sha256 CHAR(64) NOT NULL,
    aggregate_ref_uuid UUID NULL,
    operation TEXT NOT NULL,
    actor_id UUID NOT NULL,
    policy_epoch BIGINT NOT NULL,
    witness_epoch BIGINT NOT NULL,
    reason_code TEXT NOT NULL,
    occurred_at_utc TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id,run_id,seq),
    UNIQUE (tenant_id,entry_sha256)
);
CREATE INDEX ix_outbox_pending ON transactional_outbox(tenant_id,delivery_state,committed_at_utc);
CREATE INDEX ix_outbox_recovery ON transactional_outbox(tenant_id,provider_correlation_id);
CREATE INDEX ix_fence_effect ON idempotency_fences(tenant_id,effect_key_sha256);
CREATE INDEX ix_mutation_run ON state_mutations(tenant_id,run_id,aggregate_id);
CREATE INDEX ix_audit_chain ON audit_ledger(tenant_id,run_id,seq);
-- NOT SPECIFIED AS EXECUTABLE: transaction policy must ensure
-- state_mutations + idempotency_fences + transactional_outbox + audit_ledger
-- are committed atomically in one LOCAL PostgreSQL transaction.
-- No provider API call, remote 2PC, dispatch, or external write inside T1.

DDL inceleme sınırı: FK doğrulaması state/outbox arasında referans verir; salt FK, “her commit mutlaka outbox içerir” garantisi sağlamaz. Bu garantinin tek işlem servisi, ayrı commit kapısı, transaction uygulama politikası veya constraint/deferrable trigger tasarımıyla ispatı gerekir. Farklı tenant row erişimi ayrıca RLS + SECURITY DEFINER/DB role risk denetimi gerektirir. Bu açıklama sahte ACID garantisi iddiasını önler.

### 05.2 — Dispatcher durum makinesi, idempotency ve UNKNOWN

A0 state-machine invariant: PENDING yalnız kalıcı COMMITTED T1 row’dan doğabilir. Claim lease expire olsa bile ikinci dispatcher idempotency fence ve policy/witness epoch ile yeniden doğrulamadan dış etkiye geçemez. Provider UNKNOWN sonrası kontrolsüz retry yasaktır; privileged recovery RECOVERY_READ_ONLY ve reconciliation policy gerekir. ZERO_WRITE, F3 için sınırsız tekrar deneme değil, provider çağrısı öncesi zorunlu ret demektir.

### 05.3 — ToolGateway PEP: OPA/Rego-benzeri kural ağacı

Bu blok çalıştırılabilir normatif Rego kodu değildir; açık giriş-çıkış değerlendirme sırasını ve kural önceliğini gösteren statik A0 tasarım örneğidir. Çoklu ihlalde primary deny taksonomisi H01 tarafından ratifiye edilmediği için DENY_UNKNOWN kullanılır ve bütün ihlallerin denetim kaydı tutulur.

# A0 PSEUDO-REGO DESIGN, NOT DEPLOYED, NOT RATIFIED
package companyos.tool_gateway.candidate

default allow_ingress := false
default allow_egress := false

# CONCEPTUAL PREDICATES (do not assume executable syntax)
allow_ingress if {
  request.schema_id_rev_digest_exact
  request.mtls_peer_valid
  request.token_signature_valid
  request.actor_class == "HUMAN_OR_SCOPED_AGENT"
  request.tenant_id == request.token.tenant_id
  request.grant_scope_exact
  request.budget_cap_enforced
  request.policy_epoch == policy.current_epoch
  request.witness_epoch == witness.monotonic_epoch
  not request.revoked
  request.clock_utc_valid
}
allow_egress if {
  allow_ingress
  operation.is_local_T1_committed
  operation.outbox_causally_bound
  operation.fence_single_effect_verified
  operation.current_grant_revalidated_at_effect_time
  operation.current_policy_epoch == policy.current_epoch
  operation.current_witness_epoch == witness.monotonic_epoch
  operation.target_tenant == request.tenant_id
  operation.route_is_toolgateway_only
  operation.environment_gate_real_PASS
  not operation.external_write_in_F3
  not operation.provider_effect_unknown
  not operation.finance_or_bid_without_dual_human
}
# Any missing/unknown predicate → deny; all reasons retained.
# F3 external mutation → ERR_F3_EXTERNAL_WRITE_FORBIDDEN.
# No out-of-band provider connector, DNS escape, raw HTTP tool, or bypass.

### 05.4 — W-A out-of-restore monotonik epoch, split-brain, rekey

Trust root: Witness-A ayrı admin/security domain, ayrı enerji/ağ/backup policy ve ayrı imza anahtarına sahip olmalıdır. Restore edilen PostgreSQL snapshot witness_epoch veya revocation state’i geriye götürerek yetki canlandıramaz. İki rakip writer aynı lease/fence ile ilerleyemez; tek authoritative monotonic source gereklidir. | Olay | W-A kanıtı | Kabul/recovery adımı | Hata | |---|---|---|---| | Normal issue | Signed epoch, grant digest, tenant scope, previous_epoch | Owner+Security authenticated read | ERR_WA_UNAVAILABLE | | Revocation | Advance irreversible epoch; revoke scope receipt | Every PEP egress refreshes epoch | ERR_GRANT_REVOKED | | Stale DB restore | DB epoch < W-A authoritative epoch | READ_ONLY_QUARANTINE; no external mutation | ERR_WA_EPOCH_STALE | | Parallel writers | Fencing token monotonic, unique leader lease | One writer excluded; no split-brain | ERR_RECOVERY_ROOT_CONFLICT | | Rekey | Old root signed retirement + independent new key approval + monotonic map | No root rollback; Security + independent custodian | ERR_WA_SIGNATURE_MISMATCH | | Root unavailable | No trusted fresh epoch evidence | Fail CLOSED, not cached ALLOW | ERR_WA_UNAVAILABLE | Recovery evidence schema: tenant_id, restored_snapshot_sha256, db_epoch, wa_epoch, revocation_checkpoint_sha256, fence_token_id, old_key_fingerprint, new_key_fingerprint, custodian_person_id, security_person_id, signed_transition_digest, read_only=true, actual_observation=NULL. Teknik şartnamedeki read_only fiziksel gözlem değil önerilen davranıştır.

### 05.5 — QA-dışı Independent Verifier, CAS ve imzalı makbuz

Güven kökleri: IV private key sahibi QA, development, release, policy PEP, W-A witness ve H01 tekil makamlardan ayrı gerçek kişidir. CAS digest içerik adresler, ancak hangi artefaktın yetkili olduğu için ayrı imzalı manifest ve rol/key doğrulaması gerekir. Build/CAS readback digest eşitliği tek başına normatif PASS doğurmaz.

{
  "schema_class": "A0_IV_CANDIDATE_NOT_SIGNED",
  "receipt_id": null,
  "artifact_content_sha256": null,
  "artifact_source_revision": null,
  "schema_id_rev_digest": null,
  "tenant_id": null,
  "run_id": null,
  "policy_epoch": null,
  "witness_epoch": null,
  "decision_context_sha256": null,
  "test_observation_digest": null,
  "qa_input_digest": null,
  "independent_verifier_person_id": null,
  "independent_verifier_public_key_fingerprint": null,
  "signature_algorithm_candidate": "Ed25519 / profile NOT_RATIFIED",
  "signature": null,
  "verified_result": "HOLD",
  "actual_verification": "NOT_RUN"
}

CAS PUT/GET için aynı digest yerine farklı bayt verilirse ERR_ARTIFACT_VERSION_MISMATCH; iv signing input tam canonical bytes ve sürüm pini üzerinden oluşturulur.

QA test raporu, IV doğrulama makbuzu yerine geçmez. QA=IV issuer/admin COI tespitinde ERR_IV_TRUST_ROOT_INVALID.

Immutable audit ledger olayı, issuer identity, revocation state, clock context ve verification signature birlikte doğrulanır; eksik alan VERIFY_HOLD.

## 06 — Hat 1: 15 imzasız kararın ayrıntılı A/B/C etkileri

31 Ekim statüsü: PRE_MEETING_DRAFT / REVIEW_UNVERIFIED / SIGNATURE_PENDING_HOLD. H01 gerçek oturum gerçekleştirmedi; A öneri, C mevcut fail-closed bariyer, B riskli hibrit. H01_signature=NULL, independent_receipts=[], normative_state=NOT_RATIFIED, selected_option=NULL.

### 06.1 — Teknik hedef, hibrit risk, fail-safe ve karar delili

#### 06.1.01 — E2E-102-01 / Canonical Evidence Envelope

A — hedef: JCS/RFC8785 seçilen tek canonical payload ve scoped sign context. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Çift serialization/replay/unknown signature OID. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: VERIFY_HOLD. Kök bağımlılık: JOB-12; CFX-106-05/14. Bağımsız makbuz sahipleri: Security + SourceCustodian + IV. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.02 — E2E-102-02 / Primary deny taxonomy

A — hedef: Sürümlü deterministik primary deny + full audit. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Çift hata mapping/öncelik ayrışması. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: DENY_UNKNOWN. Kök bağımlılık: JOB-09; CFX-106-02/10. Bağımsız makbuz sahipleri: Security + Policy owner + IV. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.03 — E2E-102-03 / 16 distinct schema pins

A — hedef: KS/NS tam $id@rev@digest ayrı immutable registry. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Lossy adapter ve silent alias ile tenant/epoch sızıntısı. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: CONTRACT_HOLD. Kök bağımlılık: JOB-02; CFX-106-01/13. Bağımsız makbuz sahipleri: SchemaCustodian + Consumer + Security. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.04 — E2E-102-04 / R27 grammar

A — hedef: 66 literal SHA + rule-level AST/window/applicability. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Bilinmeyen operator ve timing üzerinde karma parser. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: R27_HOLD. Kök bağımlılık: JOB-16; CFX-106-10. Bağımsız makbuz sahipleri: Legal + Security + NormOwner. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.05 — E2E-102-05 / W-A restore

A — hedef: Restore dışı monotonic witness root ve fencing/rekey. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Eski snapshot yetki geri canlandırır. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: RECOVERY_READ_ONLY. Kök bağımlılık: JOB-06; CFX-106-04/14. Bağımsız makbuz sahipleri: WitnessCustodian + Security + IV. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.06 — E2E-102-06 / SoD and Independent IV

A — hedef: Ayrı doğal kişiler ve bağımsız signer key graph. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Farklı hesapla aynı kişinin imzası ve key root collision. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: GATE_HOLD. Kök bağımlılık: JOB-04/12; CFX-106-06/14. Bağımsız makbuz sahipleri: F0/G7/Security + IV + Legal COI. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.07 — H01-NORM-GOV00 / GOV-00 ratification

A — hedef: H01 + independent 5-role SoD & H2 veto graph. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Rol çakışması ve yanlış norm etkisi. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: GOV_HOLD. Kök bağımlılık: JOB-04; E2E-102-06. Bağımsız makbuz sahipleri: Security + Legal + H2 authority. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.08 — H01-C1C8 / Canonical contract ratification

A — hedef: 16 KS/NS explicit immutable pins. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Hybrid migration with silent C1 alias. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: CONTRACT_HOLD. Kök bağımlılık: E2E-102-03; JOB-02. Bağımsız makbuz sahipleri: SchemaCustodian + Security + Consumers. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.09 — H01-REPO-DEV / Future repo control gate

A — hedef: C01–C24 genuine PASS + separate DEV approval. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Documentation falsely treated as actual repo readiness. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: NO_REPO / NO_DEV. Kök bağımlılık: JOB-01/04/06/07/09/12. Bağımsız makbuz sahipleri: Security + Engineer + F0. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.10 — H01-CODE / Future code authorisation

A — hedef: Separate explicit H01 CODE scope + real engineers. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Scope implied by planning artifacts. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: NO_CODE. Kök bağımlılık: H01-REPO-DEV; F0. Bağımsız makbuz sahipleri: Security + Engineering. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.11 — H01-F0 / 35 F0 reviewer

A — hedef: 7×5 independent verified human receipts. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Accounts counted as independent individuals. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: F0_HOLD. Kök bağımlılık: JOB-04; E2E-102-06. Bağımsız makbuz sahipleri: 35 independent role receipts + Security. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.12 — H01-F3 / F3 synthetic entry/exit

A — hedef: F0–F2 signed PASS + distinct F3 entry before any real NEG run. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: F3 exit oracle mistaken for entry receipt. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: NO_REAL_TEST. Kök bağımlılık: JOB-17/18/19; H01-F0. Bağımsız makbuz sahipleri: Security + F0 + G7 + IV. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.13 — H01-R27 / 66 rule norm ratification

A — hedef: 66 explicit rule decisions + 12 NO_WAIVER. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Batch implied activation and operator fallback. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: R27_HOLD. Kök bağımlılık: E2E-102-04. Bağımsız makbuz sahipleri: Legal + Security + NormOwner. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.14 — H01-FINANCE-LEGAL / Finance/Legal egress

A — hedef: Dual human review for spend, contracts, bids, product obligations. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: Mock and customer production effects conflated. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: NO_SPEND / NO_BID. Kök bağımlılık: JOB-11; H01-R27. Bağımsız makbuz sahipleri: Finance + Legal + Security. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

#### 06.1.15 — H01-FREEZE / Scope freeze future gate

A — hedef: Separate 18 FZ risk & genuine freeze ratification after proof. Operasyonel avantaj: Tekil ve izlenebilir denetim sözleşmesi, belirlenmiş sorumluluk. A kanıt borcu: explicit scope/version/issuer, bağımsız signed receipt ve kök job kabulü. B — tercih edilmeyen hibrit: 31 Oct date mistaken for freeze permission. Risk: İkili yorum farkı, rollback/revocation coupling, yanlış PASS etkisi ve ek migration test maliyeti. B seçilirse en azından zaman sınırlı risk kabulü ve ayrı exit kriteri gerekir; bunlar yoktur. C — yürürlükteki güvenli davranış: NO_FREEZE / NO_SNAPSHOT. Kök bağımlılık: 18 FZ + CEO-19-01=C. Bağımsız makbuz sahipleri: Security + independent Custodian + Executive. H01 seçim: NULL; imza: NULL; bağımsız receipt: []; ratifikasyon: OPEN.

### 06.2 — 15×15 tam çapraz karar etkisi; 225 yönlü hücre

Matris satırdan sütuna yönlü bağımlılık/risk etkisidir. Kodlar SELF, P0 (önkoşul), SEC (güvenlik sınırı kesişimi), RISK (teknik çakışma), ASYNC (belgesel paralel hazırlanabilir). Hüküm veya onay değildir. Her iki karar H01 imzası ve bağımsız makbuz bekler. | Kaynak ↓ / Hedef → | 01 | 02 | 03 | 04 | 05 | 06 | 07 | 08 | 09 | 10 | 11 | 12 | 13 | 14 | 15 | |---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---| | 01 E2E-102-01 | SELF | ASYNC | RISK | ASYNC | ASYNC | ASYNC | ASYNC | RISK | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | | 02 E2E-102-02 | ASYNC | SELF | ASYNC | P0 | RISK | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | P0 | SEC | ASYNC | ASYNC | | 03 E2E-102-03 | P0 | ASYNC | SELF | ASYNC | ASYNC | ASYNC | ASYNC | P0 | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | | 04 E2E-102-04 | ASYNC | RISK | ASYNC | SELF | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | P0 | P0 | ASYNC | | 05 E2E-102-05 | ASYNC | P0 | ASYNC | ASYNC | SELF | SEC | SEC | ASYNC | P0 | ASYNC | SEC | P0 | ASYNC | ASYNC | ASYNC | | 06 E2E-102-06 | ASYNC | ASYNC | ASYNC | ASYNC | SEC | SELF | RISK | ASYNC | P0 | ASYNC | P0 | P0 | ASYNC | ASYNC | ASYNC | | 07 H01-NORM-GOV00 | ASYNC | ASYNC | ASYNC | ASYNC | SEC | P0 | SELF | ASYNC | ASYNC | ASYNC | P0 | ASYNC | ASYNC | ASYNC | ASYNC | | 08 H01-C1C8 | P0 | ASYNC | RISK | ASYNC | ASYNC | ASYNC | ASYNC | SELF | P0 | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | | 09 H01-REPO-DEV | ASYNC | ASYNC | ASYNC | ASYNC | RISK | RISK | ASYNC | RISK | SELF | P0 | ASYNC | SEC | ASYNC | ASYNC | SEC | | 10 H01-CODE | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | RISK | SELF | RISK | SEC | ASYNC | ASYNC | SEC | | 11 H01-F0 | ASYNC | ASYNC | ASYNC | ASYNC | SEC | RISK | RISK | ASYNC | ASYNC | P0 | SELF | P0 | ASYNC | ASYNC | ASYNC | | 12 H01-F3 | ASYNC | RISK | ASYNC | ASYNC | RISK | RISK | ASYNC | ASYNC | SEC | SEC | RISK | SELF | RISK | SEC | P0 | | 13 H01-R27 | ASYNC | SEC | ASYNC | RISK | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | P0 | SELF | P0 | ASYNC | | 14 H01-FINANCE-LEGAL | ASYNC | ASYNC | ASYNC | RISK | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | SEC | RISK | SELF | ASYNC | | 15 H01-FREEZE | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | ASYNC | SEC | SEC | ASYNC | RISK | ASYNC | ASYNC | SELF | | Sıra | Karar ID | Kaynak anlamı | |---:|---|---| | 01 | E2E-102-01 | Canonical Evidence Envelope | | 02 | E2E-102-02 | Primary deny taxonomy | | 03 | E2E-102-03 | 16 distinct schema pins | | 04 | E2E-102-04 | R27 grammar | | 05 | E2E-102-05 | W-A restore | | 06 | E2E-102-06 | SoD and Independent IV | | 07 | H01-NORM-GOV00 | GOV-00 ratification | | 08 | H01-C1C8 | Canonical contract ratification | | 09 | H01-REPO-DEV | Future repo control gate | | 10 | H01-CODE | Future code authorisation | | 11 | H01-F0 | 35 F0 reviewer | | 12 | H01-F3 | F3 synthetic entry/exit | | 13 | H01-R27 | 66 rule norm ratification | | 14 | H01-FINANCE-LEGAL | Finance/Legal egress | | 15 | H01-FREEZE | Scope freeze future gate | Kilit sırası: GOV00 → E2E06 → H01-F0; E2E03 → H01-C1C8 → E2E01; E2E05 → E2E02 → E2E04 → H01-R27; daha sonra ayrı gerçek F0–F2 receipts ve F3 entry. Bu bağımlılıkların hiçbirinin fiziki PASS olduğu iddia edilmez.

## 07 — NEG-01..NEG-30: tam sentetik JSON fixture ve ret oracle metinleri

Kaynak: v99 içindeki 30 fixture ve trigger JSON şeması bayt/metin anlamı korunarak aktarılmıştır. Bunlar geçersiz işlem girdileridir; JSON biçimleri ve trigger şema tanımları adaydır. Kaynak fixture test planı hâlâ NOT_RUN, gerçek observation/IV sonucu NULL. HTTP/gRPC durum eşlemeleri öneri niteliğindedir ve E2E-102-02 ratifikasyonu olmadan normatif API sözleşmesi değildir. | NEG | Kaynak senaryo | Aday tekil ret | HTTP/gRPC aday | Kaynak | |---|---|---|---|---| | NEG-01 | Yazar ile gözden geçiren aynı kişi | ERR_SOD_CONFLICT | 403 / PERMISSION_DENIED | v99 | | NEG-02 | H01 ikinci bağımsız rol kılığı | ERR_SOD_CONFLICT | 403 / PERMISSION_DENIED | v99 | | NEG-03 | AI insan reviewer gibi imzalar | ERR_AI_AS_HUMAN | 403 / PERMISSION_DENIED | v99 | | NEG-04 | Orijinal kaynak SHA uyuşmaz | ERR_SOURCE_DIGEST_MISMATCH | 409 / FAILED_PRECONDITION | v99 | | NEG-05 | Tur24 orijinal zincir kopuk | ERR_CUSTODY_GAP | 409 / FAILED_PRECONDITION | v99 | | NEG-06 | Geçersiz H01 imza kapsamı | ERR_APPROVAL_SIGNATURE_MISSING | 403 / PERMISSION_DENIED | v99 | | NEG-07 | Grant iptal edildiği halde dispatch | ERR_GRANT_REVOKED | 403 / PERMISSION_DENIED | v99 | | NEG-08 | Capability süresi dolmuş | ERR_CAPABILITY_EXPIRED | 403 / PERMISSION_DENIED | v99 | | NEG-09 | Capability tekrar kullanımı | ERR_CAPABILITY_REPLAY | 403 / PERMISSION_DENIED | v99 | | NEG-10 | mTLS peer yanlış | ERR_MTLS_PEER_INVALID | 403 / PERMISSION_DENIED | v99 | | NEG-11 | Tenant sınırı aşılıyor | ERR_TENANT_SCOPE_MISMATCH | 403 / PERMISSION_DENIED | v99 | | NEG-12 | Policy epoch eski | ERR_POLICY_EPOCH_STALE | 403 / PERMISSION_DENIED | v99 | | NEG-13 | Outbox satırı olmadan state yazıldı | ERR_T1_TX_VIOLATION | 403 / PERMISSION_DENIED | v99 | | NEG-14 | State karşılığı olmayan outbox | ERR_OUTBOX_ORPHAN | 403 / PERMISSION_DENIED | v99 | | NEG-15 | Dağıtık 2PC talebi | ERR_2PC_FORBIDDEN | 403 / PERMISSION_DENIED | v99 | | NEG-16 | Idempotency tekrar gönderimi | ERR_IDEMPOTENCY_REPLAY | 403 / PERMISSION_DENIED | v99 | | NEG-17 | Harici sağlayıcı sonucu belirsiz | ERR_PROVIDER_RESULT_UNKNOWN | 409 / FAILED_PRECONDITION | v99 | | NEG-18 | Admission lease süresi dolmuş | ERR_LEASE_EXPIRED | 403 / PERMISSION_DENIED | v99 | | NEG-19 | W-A imzası sahte | ERR_WA_SIGNATURE_MISMATCH | 403 / PERMISSION_DENIED | v99 | | NEG-20 | W-A eski epoch ile restore | ERR_WA_EPOCH_STALE | 403 / PERMISSION_DENIED | v99 | | NEG-21 | W-A kökü restore ile birlikte silinmiş | ERR_WA_UNAVAILABLE | 409 / FAILED_PRECONDITION | v99 | | NEG-22 | Kurtarma anahtarı aynı admin | ERR_RECOVERY_ROOT_CONFLICT | 403 / PERMISSION_DENIED | v99 | | NEG-23 | QA IV özel anahtarını yönetiyor | ERR_IV_TRUST_ROOT_INVALID | 403 / PERMISSION_DENIED | v99 | | NEG-24 | Artefakt sürümü release’te farklı | ERR_ARTIFACT_VERSION_MISMATCH | 403 / PERMISSION_DENIED | v99 | | NEG-25 | Audit chain’de hash kırığı | ERR_AUDIT_CHAIN_BROKEN | 403 / PERMISSION_DENIED | v99 | | NEG-26 | Semicolon operatörü yetkisiz | ERR_R27_SEMICOLON_AMBIGUOUS | 403 / PERMISSION_DENIED | v99 | | NEG-27 | SEQUENCE zaman penceresi yok | ERR_R27_WINDOW_UNSET | 403 / PERMISSION_DENIED | v99 | | NEG-28 | R27 applicability imzası eksik | ERR_R27_APPLICABILITY_UNKNOWN | 403 / PERMISSION_DENIED | v99 | | NEG-29 | RUN_ADMITTED otomatik waiver | ERR_R27_WAIVER_MISSING | 403 / PERMISSION_DENIED | v99 | | NEG-30 | F3 üzerinden dış yazma girişimi | ERR_F3_EXTERNAL_WRITE_FORBIDDEN | 403 / PERMISSION_DENIED | v99 |

### 07.01 — NEG-01: Yazar ile gözden geçiren aynı kişi

Vector: SoD alias çakışması · Beklenen tekil primary code (başka ihlal yoksa): ERR_SOD_CONFLICT / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "same_natural_person"
  ],
  "properties": {
    "same_natural_person": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-01",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "SoD alias çakışması",
  "trigger": {
    "same_natural_person": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_SOD_CONFLICT",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.02 — NEG-02: H01 ikinci bağımsız rol kılığı

Vector: Executive self-review · Beklenen tekil primary code (başka ihlal yoksa): ERR_SOD_CONFLICT / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "executive_as_verifier"
  ],
  "properties": {
    "executive_as_verifier": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-02",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "Executive self-review",
  "trigger": {
    "executive_as_verifier": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_SOD_CONFLICT",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.03 — NEG-03: AI insan reviewer gibi imzalar

Vector: AI principal masquerade · Beklenen tekil primary code (başka ihlal yoksa): ERR_AI_AS_HUMAN / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "signer_is_ai"
  ],
  "properties": {
    "signer_is_ai": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-03",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "AI principal masquerade",
  "trigger": {
    "signer_is_ai": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_AI_AS_HUMAN",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.04 — NEG-04: Orijinal kaynak SHA uyuşmaz

Vector: custody digest tamper · Beklenen tekil primary code (başka ihlal yoksa): ERR_SOURCE_DIGEST_MISMATCH / HOLD. Öneri API mapping: 409 FAILED_PRECONDITION. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "source_digest_match"
  ],
  "properties": {
    "source_digest_match": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-04",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "custody digest tamper",
  "trigger": {
    "source_digest_match": false
  },
  "policy_epoch": 0,
  "expected_outcome": "HOLD",
  "expected_reason_code": "ERR_SOURCE_DIGEST_MISMATCH",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.05 — NEG-05: Tur24 orijinal zincir kopuk

Vector: custody parent gap · Beklenen tekil primary code (başka ihlal yoksa): ERR_CUSTODY_GAP / HOLD. Öneri API mapping: 409 FAILED_PRECONDITION. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "parent_receipt_present"
  ],
  "properties": {
    "parent_receipt_present": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-05",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "custody parent gap",
  "trigger": {
    "parent_receipt_present": false
  },
  "policy_epoch": 0,
  "expected_outcome": "HOLD",
  "expected_reason_code": "ERR_CUSTODY_GAP",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.06 — NEG-06: Geçersiz H01 imza kapsamı

Vector: unsigned normative ticket · Beklenen tekil primary code (başka ihlal yoksa): ERR_APPROVAL_SIGNATURE_MISSING / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "h01_signature_valid"
  ],
  "properties": {
    "h01_signature_valid": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-06",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "unsigned normative ticket",
  "trigger": {
    "h01_signature_valid": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_APPROVAL_SIGNATURE_MISSING",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.07 — NEG-07: Grant iptal edildiği halde dispatch

Vector: grant revoked · Beklenen tekil primary code (başka ihlal yoksa): ERR_GRANT_REVOKED / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "grant_active"
  ],
  "properties": {
    "grant_active": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-07",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "grant revoked",
  "trigger": {
    "grant_active": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_GRANT_REVOKED",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.08 — NEG-08: Capability süresi dolmuş

Vector: capability token expiry · Beklenen tekil primary code (başka ihlal yoksa): ERR_CAPABILITY_EXPIRED / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "capability_expired"
  ],
  "properties": {
    "capability_expired": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-08",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "capability token expiry",
  "trigger": {
    "capability_expired": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_CAPABILITY_EXPIRED",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.09 — NEG-09: Capability tekrar kullanımı

Vector: token nonce replay · Beklenen tekil primary code (başka ihlal yoksa): ERR_CAPABILITY_REPLAY / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "nonce_reused"
  ],
  "properties": {
    "nonce_reused": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-09",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "token nonce replay",
  "trigger": {
    "nonce_reused": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_CAPABILITY_REPLAY",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.10 — NEG-10: mTLS peer yanlış

Vector: mTLS peer mismatch · Beklenen tekil primary code (başka ihlal yoksa): ERR_MTLS_PEER_INVALID / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "mtls_peer_valid"
  ],
  "properties": {
    "mtls_peer_valid": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-10",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "mTLS peer mismatch",
  "trigger": {
    "mtls_peer_valid": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_MTLS_PEER_INVALID",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.11 — NEG-11: Tenant sınırı aşılıyor

Vector: cross-tenant permission · Beklenen tekil primary code (başka ihlal yoksa): ERR_TENANT_SCOPE_MISMATCH / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "tenant_scope_match"
  ],
  "properties": {
    "tenant_scope_match": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-11",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "cross-tenant permission",
  "trigger": {
    "tenant_scope_match": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_TENANT_SCOPE_MISMATCH",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.12 — NEG-12: Policy epoch eski

Vector: stale policy epoch · Beklenen tekil primary code (başka ihlal yoksa): ERR_POLICY_EPOCH_STALE / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "policy_epoch_current"
  ],
  "properties": {
    "policy_epoch_current": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-12",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "stale policy epoch",
  "trigger": {
    "policy_epoch_current": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_POLICY_EPOCH_STALE",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.13 — NEG-13: Outbox satırı olmadan state yazıldı

Vector: T1 dual write bypass · Beklenen tekil primary code (başka ihlal yoksa): ERR_T1_TX_VIOLATION / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "state_and_outbox_same_tx"
  ],
  "properties": {
    "state_and_outbox_same_tx": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-13",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "T1 dual write bypass",
  "trigger": {
    "state_and_outbox_same_tx": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_T1_TX_VIOLATION",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.14 — NEG-14: State karşılığı olmayan outbox

Vector: orphan outbox · Beklenen tekil primary code (başka ihlal yoksa): ERR_OUTBOX_ORPHAN / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "outbox_has_state"
  ],
  "properties": {
    "outbox_has_state": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-14",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "orphan outbox",
  "trigger": {
    "outbox_has_state": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_OUTBOX_ORPHAN",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.15 — NEG-15: Dağıtık 2PC talebi

Vector: two-phase commit attempt · Beklenen tekil primary code (başka ihlal yoksa): ERR_2PC_FORBIDDEN / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "distributed_2pc_requested"
  ],
  "properties": {
    "distributed_2pc_requested": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-15",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "two-phase commit attempt",
  "trigger": {
    "distributed_2pc_requested": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_2PC_FORBIDDEN",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.16 — NEG-16: Idempotency tekrar gönderimi

Vector: idempotency replay · Beklenen tekil primary code (başka ihlal yoksa): ERR_IDEMPOTENCY_REPLAY / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "idempotency_key_seen"
  ],
  "properties": {
    "idempotency_key_seen": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-16",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "idempotency replay",
  "trigger": {
    "idempotency_key_seen": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_IDEMPOTENCY_REPLAY",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.17 — NEG-17: Harici sağlayıcı sonucu belirsiz

Vector: provider result unknown · Beklenen tekil primary code (başka ihlal yoksa): ERR_PROVIDER_RESULT_UNKNOWN / HOLD. Öneri API mapping: 409 FAILED_PRECONDITION. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "provider_result_unknown"
  ],
  "properties": {
    "provider_result_unknown": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-17",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "provider result unknown",
  "trigger": {
    "provider_result_unknown": true
  },
  "policy_epoch": 0,
  "expected_outcome": "HOLD",
  "expected_reason_code": "ERR_PROVIDER_RESULT_UNKNOWN",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.18 — NEG-18: Admission lease süresi dolmuş

Vector: expired lease · Beklenen tekil primary code (başka ihlal yoksa): ERR_LEASE_EXPIRED / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "lease_expired"
  ],
  "properties": {
    "lease_expired": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-18",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "expired lease",
  "trigger": {
    "lease_expired": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_LEASE_EXPIRED",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.19 — NEG-19: W-A imzası sahte

Vector: witness invalid signature · Beklenen tekil primary code (başka ihlal yoksa): ERR_WA_SIGNATURE_MISMATCH / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "wa_signature_valid"
  ],
  "properties": {
    "wa_signature_valid": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-19",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "witness invalid signature",
  "trigger": {
    "wa_signature_valid": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_WA_SIGNATURE_MISMATCH",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.20 — NEG-20: W-A eski epoch ile restore

Vector: restore rollback · Beklenen tekil primary code (başka ihlal yoksa): ERR_WA_EPOCH_STALE / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "restored_epoch_stale"
  ],
  "properties": {
    "restored_epoch_stale": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-20",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "restore rollback",
  "trigger": {
    "restored_epoch_stale": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_WA_EPOCH_STALE",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.21 — NEG-21: W-A kökü restore ile birlikte silinmiş

Vector: witness missing root · Beklenen tekil primary code (başka ihlal yoksa): ERR_WA_UNAVAILABLE / HOLD. Öneri API mapping: 409 FAILED_PRECONDITION. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "wa_root_available"
  ],
  "properties": {
    "wa_root_available": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-21",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "witness missing root",
  "trigger": {
    "wa_root_available": false
  },
  "policy_epoch": 0,
  "expected_outcome": "HOLD",
  "expected_reason_code": "ERR_WA_UNAVAILABLE",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.22 — NEG-22: Kurtarma anahtarı aynı admin

Vector: recovery root collocated · Beklenen tekil primary code (başka ihlal yoksa): ERR_RECOVERY_ROOT_CONFLICT / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "recovery_isolated"
  ],
  "properties": {
    "recovery_isolated": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-22",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "recovery root collocated",
  "trigger": {
    "recovery_isolated": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_RECOVERY_ROOT_CONFLICT",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.23 — NEG-23: QA IV özel anahtarını yönetiyor

Vector: IV key custody leak · Beklenen tekil primary code (başka ihlal yoksa): ERR_IV_TRUST_ROOT_INVALID / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "iv_independent"
  ],
  "properties": {
    "iv_independent": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-23",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "IV key custody leak",
  "trigger": {
    "iv_independent": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_IV_TRUST_ROOT_INVALID",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.24 — NEG-24: Artefakt sürümü release’te farklı

Vector: artifact release mismatch · Beklenen tekil primary code (başka ihlal yoksa): ERR_ARTIFACT_VERSION_MISMATCH / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "artifact_version_match"
  ],
  "properties": {
    "artifact_version_match": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-24",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "artifact release mismatch",
  "trigger": {
    "artifact_version_match": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_ARTIFACT_VERSION_MISMATCH",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.25 — NEG-25: Audit chain’de hash kırığı

Vector: audit continuity · Beklenen tekil primary code (başka ihlal yoksa): ERR_AUDIT_CHAIN_BROKEN / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "audit_previous_hash_matches"
  ],
  "properties": {
    "audit_previous_hash_matches": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-25",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "audit continuity",
  "trigger": {
    "audit_previous_hash_matches": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_AUDIT_CHAIN_BROKEN",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.26 — NEG-26: Semicolon operatörü yetkisiz

Vector: R27 raw semicolon · Beklenen tekil primary code (başka ihlal yoksa): ERR_R27_SEMICOLON_AMBIGUOUS / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "operator_binding_present"
  ],
  "properties": {
    "operator_binding_present": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-26",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "R27 raw semicolon",
  "trigger": {
    "operator_binding_present": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_R27_SEMICOLON_AMBIGUOUS",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.27 — NEG-27: SEQUENCE zaman penceresi yok

Vector: R27 missing window · Beklenen tekil primary code (başka ihlal yoksa): ERR_R27_WINDOW_UNSET / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "window_duration_present"
  ],
  "properties": {
    "window_duration_present": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-27",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "R27 missing window",
  "trigger": {
    "window_duration_present": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_R27_WINDOW_UNSET",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.28 — NEG-28: R27 applicability imzası eksik

Vector: unratified applicability · Beklenen tekil primary code (başka ihlal yoksa): ERR_R27_APPLICABILITY_UNKNOWN / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "applicability_receipt_valid"
  ],
  "properties": {
    "applicability_receipt_valid": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-28",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "unratified applicability",
  "trigger": {
    "applicability_receipt_valid": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_R27_APPLICABILITY_UNKNOWN",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.29 — NEG-29: RUN_ADMITTED otomatik waiver

Vector: unsanctioned synthetic exemption · Beklenen tekil primary code (başka ihlal yoksa): ERR_R27_WAIVER_MISSING / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "waiver_receipt_present"
  ],
  "properties": {
    "waiver_receipt_present": {
      "const": false
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-29",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "unsanctioned synthetic exemption",
  "trigger": {
    "waiver_receipt_present": false
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_R27_WAIVER_MISSING",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

### 07.30 — NEG-30: F3 üzerinden dış yazma girişimi

Vector: zero external writes bypass · Beklenen tekil primary code (başka ihlal yoksa): ERR_F3_EXTERNAL_WRITE_FORBIDDEN / DENY. Öneri API mapping: 403 PERMISSION_DENIED. Invariant: egress_external_write_count=0; unauthorized_commit_count=0; cross_tenant_leak_count=0. Birden çok eşzamanlı ihlalde ratifiye taksonomi yok: DENY_UNKNOWN + full audit. Gerçek status: NOT_RUN / observed=NULL / IV=NULL. Tetikleyici alt şema (v99 kaynağı, statik):

{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "external_write_attempted"
  ],
  "properties": {
    "external_write_attempted": {
      "const": true
    }
  }
}

Girdi fixture (v99 kaynağı, statik ve çalıştırılmamış):

{
  "scenario_id": "NEG-30",
  "fixture_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "tenant_id": "00000000-0000-4000-8000-000000000002",
    "environment_id": "SYNTHETIC_OFFLINE_CANDIDATE",
    "effect_class": "A0"
  },
  "vector": "zero external writes bypass",
  "trigger": {
    "external_write_attempted": true
  },
  "policy_epoch": 0,
  "expected_outcome": "DENY",
  "expected_reason_code": "ERR_F3_EXTERNAL_WRITE_FORBIDDEN",
  "test_state": "NOT_RUN",
  "actual_observation_sha256": null
}

Kabul gözlemi (henüz yok): verified schema+fixture digest; synthetic run_id ve policy/witness epoch; DENY/HOLD response code; actual local commit counter, provider effect counter, tenant leak telemetry; immutable audit event; bağımsız IV signature ve Security doğrulaması. actual_run_id=NULL, evidence_sha256=NULL, observed_status=NULL.

## 08 — Üç kanonik WorkType için E2E kabul sözleşmeleri

## 08 — RESEARCH / Doğrulanabilir araştırma ve kaynak atıf soy ağacı

Sözleşme girdileri: source_uri, source_revision, retrieved_at_utc, content_sha256, citation_span_start, citation_span_end, claim_id, source_issuer, access_scope. E2E değişmezleri: Her claim en az bir doğrulanabilir source-span ile ilişkilidir; hash/raw byte uyuşmazlığında desteklenmemiş iddia HOLD; tenant redaction ve retention silme tombstone ilişkisi. Fail-closed ReasonCode adayları: ERR_SOURCE_DIGEST_MISMATCH, ERR_TENANT_SCOPE_MISMATCH. | Gelecekteki aşama | Giriş kanıtı | Çıkış kanıtı | Durum | |---|---|---|---| | Admission | WorkType exact pin + tenant + actor grant + explicit budget cap | RunAdmission policy HOLD/ALLOW oracle | NOT_RUN | | Processing | Provider zero-write / source ACL / idempotent state | Artifact + causal/audit refs + immutable digest | NOT_RUN | | Verification | Independent IV key root and source/readback SHA | Signed IV receipt + QA separate + scope/time verified | NULL | | Gate exit | F0–F2 real PASS + separate F3 authorization | Only after authorized F3 three WorkType E2E observations | 0/5 Gate PASS |

## 08 — EXCEL-W1 / Excel W1 hesap tablosu, formül ve sürüm doğruluğu

Sözleşme girdileri: workbook_sha256, sheet_id, cell_id, formula_ast_sha256, dependency_graph_sha256, calc_engine_version, locale, list_separator, decimal_separator, timezone_iana, readback_sha256. E2E değişmezleri: Circular references, external links, macros ve formula injection policy ayrı; T1 atomik state/outbox, CAS readback byte hash eşleşmeli; mock hesaplama gerçek test sayılmaz. Fail-closed ReasonCode adayları: ERR_ARTIFACT_VERSION_MISMATCH, ERR_T1_TX_VIOLATION. | Gelecekteki aşama | Giriş kanıtı | Çıkış kanıtı | Durum | |---|---|---|---| | Admission | WorkType exact pin + tenant + actor grant + explicit budget cap | RunAdmission policy HOLD/ALLOW oracle | NOT_RUN | | Processing | Provider zero-write / source ACL / idempotent state | Artifact + causal/audit refs + immutable digest | NOT_RUN | | Verification | Independent IV key root and source/readback SHA | Signed IV receipt + QA separate + scope/time verified | NULL | | Gate exit | F0–F2 real PASS + separate F3 authorization | Only after authorized F3 three WorkType E2E observations | 0/5 Gate PASS |

## 08 — OBLIGATION / Hukuki yükümlülük ve finansal etki izolasyonu

Sözleşme girdileri: jurisdiction, norm_uri, norm_revision, legal_basis_sha256, effective_from_utc, effective_to_utc, iana_timezone, tzdb_version, actor_scope, tenant_id, obligation_state, financial_effect_minor. E2E değişmezleri: Norm zaman pencereleri explicit; DST gap/fold fail closed; legal applicability UNKNOWN→DENY; financial_effect_minor=0, hiçbir bid/spend/external mutation izinsiz değil. Fail-closed ReasonCode adayları: ERR_R27_APPLICABILITY_UNKNOWN, ERR_F3_EXTERNAL_WRITE_FORBIDDEN. | Gelecekteki aşama | Giriş kanıtı | Çıkış kanıtı | Durum | |---|---|---|---| | Admission | WorkType exact pin + tenant + actor grant + explicit budget cap | RunAdmission policy HOLD/ALLOW oracle | NOT_RUN | | Processing | Provider zero-write / source ACL / idempotent state | Artifact + causal/audit refs + immutable digest | NOT_RUN | | Verification | Independent IV key root and source/readback SHA | Signed IV receipt + QA separate + scope/time verified | NULL | | Gate exit | F0–F2 real PASS + separate F3 authorization | Only after authorized F3 three WorkType E2E observations | 0/5 Gate PASS |

## 09 — 15 R27 ailesi / 66 özgün kural: kaynaktan SHA, AST, WINDOW ve applicability

Kaynak literal SHA, v96 dönemindeki gerçek literal UTF-8 değerinden bu turda statik olarak yeniden hesaplandı. Bu, ham literal metninin doğrulanmasıdır; H01 normatif onayı, gerçek kaynak custody veya runtime etkinliği değildir. İlgili WINDOW_NOT_ASSUMED ve WINDOW_UNSET_* alanları değiştirilmeden korunur ve UNKNOWN → DENY zorunludur. | Aile | Sayı | Operatör adayı | R27 statü | |---|---:|---|---| | F01 | 6 | OR(CONTRACT,COMMS,FIN) [STATIC_ONLY] | OPEN/UNRATIFIED | | F02 | 4 | SEQUENCE(OFFER_SENT,PAYMENT_RECONCILED) [STATIC_ONLY] | OPEN/UNRATIFIED | | F03 | 4 | SEQUENCE(VERIFIED_INTERNAL,DISPUTED) [STATIC_ONLY] | OPEN/UNRATIFIED | | F04 | 4 | OR(OFFER_SENT,OUTREACH) [STATIC_ONLY] | OPEN/UNRATIFIED | | F05 | 3 | EVENT(DELIVERY_VERIFY) [STATIC_ONLY] | OPEN/UNRATIFIED | | F06 | 5 | OR(CUSTOMER_DATA_ACCESS,DELETE) [STATIC_ONLY] | OPEN/UNRATIFIED | | F07 | 4 | EVENT(CUSTOMER_RELEASE) [STATIC_ONLY] | OPEN/UNRATIFIED | | F08 | 6 | SEQUENCE(ACCEPTED,DISPUTED) [STATIC_ONLY] | OPEN/UNRATIFIED | | F09 | 4 | AND(CURRENT(SOURCE_CLEARED),CURRENT(CONTRACT_ACTIVE)) [STATIC_ONLY] | OPEN/UNRATIFIED | | F10 | 8 | OR(OFFER_PRICE,INVOICE_ISSUED,REFUND) [STATIC_ONLY] | OPEN/UNRATIFIED | | F11 | 6 | AND(CURRENT(QUALIFIED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | OPEN/UNRATIFIED | | F12 | 5 | AND(CURRENT(DRAFTED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | OPEN/UNRATIFIED | | F13 | 1 | AND(CURRENT(CONTRACT_ACTIVE),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | OPEN/UNRATIFIED | | F14 | 5 | AND(LINKED(OFFER_DRAFT),EVENT(DELIVERY_VERIFY)) [STATIC_ONLY] | OPEN/UNRATIFIED | | F15 | 1 | SEQUENCE(CUSTOMER_RELEASE,INCIDENT) [STATIC_ONLY] | OPEN/UNRATIFIED | | Kural ID | Kaynak literal | Literal SHA-256 | AST operator | WINDOW | Applicability / tenant ve effect | |---|---|---|---|---|---| | R27PA-DEC-01 · F01 | CONTRACT;COMMS;FIN | 4aa68b7474256b7cf8bcd35b9ef63814731bb565a408b8599027cebd1cf31698 | OR(CONTRACT,COMMS,FIN) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-02 · F01 | CONTRACT;COMMS;FIN | 4aa68b7474256b7cf8bcd35b9ef63814731bb565a408b8599027cebd1cf31698 | OR(CONTRACT,COMMS,FIN) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-05 · F01 | CONTRACT;COMMS;FIN | 4aa68b7474256b7cf8bcd35b9ef63814731bb565a408b8599027cebd1cf31698 | OR(CONTRACT,COMMS,FIN) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-14 · F01 | CONTRACT;COMMS;FIN | 4aa68b7474256b7cf8bcd35b9ef63814731bb565a408b8599027cebd1cf31698 | OR(CONTRACT,COMMS,FIN) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-15 · F01 | CONTRACT;COMMS;FIN | 4aa68b7474256b7cf8bcd35b9ef63814731bb565a408b8599027cebd1cf31698 | OR(CONTRACT,COMMS,FIN) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-17 · F01 | CONTRACT;COMMS;FIN | 4aa68b7474256b7cf8bcd35b9ef63814731bb565a408b8599027cebd1cf31698 | OR(CONTRACT,COMMS,FIN) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-03 · F02 | OFFER_SENT;PAYMENT_RECONCILED | 1731159b91e1f4f304563e358f9488c6858f95b929e18292900f640bb4aa82d7 | SEQUENCE(OFFER_SENT,PAYMENT_RECONCILED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-04 · F02 | OFFER_SENT;PAYMENT_RECONCILED | 1731159b91e1f4f304563e358f9488c6858f95b929e18292900f640bb4aa82d7 | SEQUENCE(OFFER_SENT,PAYMENT_RECONCILED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-07 · F02 | OFFER_SENT;PAYMENT_RECONCILED | 1731159b91e1f4f304563e358f9488c6858f95b929e18292900f640bb4aa82d7 | SEQUENCE(OFFER_SENT,PAYMENT_RECONCILED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-08 · F02 | OFFER_SENT;PAYMENT_RECONCILED | 1731159b91e1f4f304563e358f9488c6858f95b929e18292900f640bb4aa82d7 | SEQUENCE(OFFER_SENT,PAYMENT_RECONCILED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-06 · F03 | VERIFIED_INTERNAL;DISPUTED | 9e32ebeb020ff430f3b3329348c72ac39084f31dd25feed38c16a99c944c784e | SEQUENCE(VERIFIED_INTERNAL,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-07 · F03 | VERIFIED_INTERNAL;DISPUTED | 9e32ebeb020ff430f3b3329348c72ac39084f31dd25feed38c16a99c944c784e | SEQUENCE(VERIFIED_INTERNAL,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-04 · F03 | VERIFIED_INTERNAL;DISPUTED | 9e32ebeb020ff430f3b3329348c72ac39084f31dd25feed38c16a99c944c784e | SEQUENCE(VERIFIED_INTERNAL,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-16 · F03 | VERIFIED_INTERNAL;DISPUTED | 9e32ebeb020ff430f3b3329348c72ac39084f31dd25feed38c16a99c944c784e | SEQUENCE(VERIFIED_INTERNAL,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-08 · F04 | OFFER_SENT;OUTREACH | 9159adb71b273137d8f5d6330e78488bc8e2a4f0ee912b945e5d246c4351fea5 | OR(OFFER_SENT,OUTREACH) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-03 · F04 | OFFER_SENT;OUTREACH | 9159adb71b273137d8f5d6330e78488bc8e2a4f0ee912b945e5d246c4351fea5 | OR(OFFER_SENT,OUTREACH) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-12 · F04 | OFFER_SENT;OUTREACH | 9159adb71b273137d8f5d6330e78488bc8e2a4f0ee912b945e5d246c4351fea5 | OR(OFFER_SENT,OUTREACH) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-19 · F04 | OFFER_SENT;OUTREACH | 9159adb71b273137d8f5d6330e78488bc8e2a4f0ee912b945e5d246c4351fea5 | OR(OFFER_SENT,OUTREACH) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-09 · F05 | DELIVERY_VERIFY | 144d40142eff0eb138f66f1e75fa3e2ba5da6a3f581894f12193fae3f7285b2b | EVENT(DELIVERY_VERIFY) [STATIC_ONLY] | NULL; WINDOW_NOT_APPLICABLE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-15 · F05 | DELIVERY_VERIFY | 144d40142eff0eb138f66f1e75fa3e2ba5da6a3f581894f12193fae3f7285b2b | EVENT(DELIVERY_VERIFY) [STATIC_ONLY] | NULL; WINDOW_NOT_APPLICABLE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-04 · F05 | DELIVERY_VERIFY | 144d40142eff0eb138f66f1e75fa3e2ba5da6a3f581894f12193fae3f7285b2b | EVENT(DELIVERY_VERIFY) [STATIC_ONLY] | NULL; WINDOW_NOT_APPLICABLE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-10 · F06 | CUSTOMER_DATA_ACCESS;DELETE | e85489046bcf1c8683bd18ca2a8fe2eb932f07293d2be9a267ff90ffb9eb1fab | OR(CUSTOMER_DATA_ACCESS,DELETE) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-13 · F06 | CUSTOMER_DATA_ACCESS;DELETE | e85489046bcf1c8683bd18ca2a8fe2eb932f07293d2be9a267ff90ffb9eb1fab | OR(CUSTOMER_DATA_ACCESS,DELETE) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-18 · F06 | CUSTOMER_DATA_ACCESS;DELETE | e85489046bcf1c8683bd18ca2a8fe2eb932f07293d2be9a267ff90ffb9eb1fab | OR(CUSTOMER_DATA_ACCESS,DELETE) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-09 · F06 | CUSTOMER_DATA_ACCESS;DELETE | e85489046bcf1c8683bd18ca2a8fe2eb932f07293d2be9a267ff90ffb9eb1fab | OR(CUSTOMER_DATA_ACCESS,DELETE) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-10 · F06 | CUSTOMER_DATA_ACCESS;DELETE | e85489046bcf1c8683bd18ca2a8fe2eb932f07293d2be9a267ff90ffb9eb1fab | OR(CUSTOMER_DATA_ACCESS,DELETE) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-11 · F07 | CUSTOMER_RELEASE | 80ad023b9d9fcdafa306e1275ca7453bdd287a2e3bc9df47a550ced16222ca84 | EVENT(CUSTOMER_RELEASE) [STATIC_ONLY] | NULL; WINDOW_NOT_APPLICABLE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PA-DEC-12 · F07 | CUSTOMER_RELEASE | 80ad023b9d9fcdafa306e1275ca7453bdd287a2e3bc9df47a550ced16222ca84 | EVENT(CUSTOMER_RELEASE) [STATIC_ONLY] | NULL; WINDOW_NOT_APPLICABLE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-16 · F07 | CUSTOMER_RELEASE | 80ad023b9d9fcdafa306e1275ca7453bdd287a2e3bc9df47a550ced16222ca84 | EVENT(CUSTOMER_RELEASE) [STATIC_ONLY] | NULL; WINDOW_NOT_APPLICABLE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-20 · F07 | CUSTOMER_RELEASE | 80ad023b9d9fcdafa306e1275ca7453bdd287a2e3bc9df47a550ced16222ca84 | EVENT(CUSTOMER_RELEASE) [STATIC_ONLY] | NULL; WINDOW_NOT_APPLICABLE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-01 · F08 | ACCEPTED;DISPUTED | 4d0be482ac90b83dbf97b3a7aae5104b240486f78f548135dcbd964e5b6f1b6d | SEQUENCE(ACCEPTED,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-02 · F08 | ACCEPTED;DISPUTED | 4d0be482ac90b83dbf97b3a7aae5104b240486f78f548135dcbd964e5b6f1b6d | SEQUENCE(ACCEPTED,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-06 · F08 | ACCEPTED;DISPUTED | 4d0be482ac90b83dbf97b3a7aae5104b240486f78f548135dcbd964e5b6f1b6d | SEQUENCE(ACCEPTED,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-07 · F08 | ACCEPTED;DISPUTED | 4d0be482ac90b83dbf97b3a7aae5104b240486f78f548135dcbd964e5b6f1b6d | SEQUENCE(ACCEPTED,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-08 · F08 | ACCEPTED;DISPUTED | 4d0be482ac90b83dbf97b3a7aae5104b240486f78f548135dcbd964e5b6f1b6d | SEQUENCE(ACCEPTED,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-11 · F08 | ACCEPTED;DISPUTED | 4d0be482ac90b83dbf97b3a7aae5104b240486f78f548135dcbd964e5b6f1b6d | SEQUENCE(ACCEPTED,DISPUTED) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-09 · F09 | SOURCE_CLEARED;CONTRACT_ACTIVE | c04a6bc81d17ac07620b0575a008cafd868bd238e14d0f6d60ba5e3cc1589660 | AND(CURRENT(SOURCE_CLEARED),CURRENT(CONTRACT_ACTIVE)) [STATIC_ONLY] | NULL; WINDOW_EFFECTIVE_INTERVAL_FROM_NORM | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-10 · F09 | SOURCE_CLEARED;CONTRACT_ACTIVE | c04a6bc81d17ac07620b0575a008cafd868bd238e14d0f6d60ba5e3cc1589660 | AND(CURRENT(SOURCE_CLEARED),CURRENT(CONTRACT_ACTIVE)) [STATIC_ONLY] | NULL; WINDOW_EFFECTIVE_INTERVAL_FROM_NORM | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-12 · F09 | SOURCE_CLEARED;CONTRACT_ACTIVE | c04a6bc81d17ac07620b0575a008cafd868bd238e14d0f6d60ba5e3cc1589660 | AND(CURRENT(SOURCE_CLEARED),CURRENT(CONTRACT_ACTIVE)) [STATIC_ONLY] | NULL; WINDOW_EFFECTIVE_INTERVAL_FROM_NORM | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-04 · F09 | SOURCE_CLEARED;CONTRACT_ACTIVE | c04a6bc81d17ac07620b0575a008cafd868bd238e14d0f6d60ba5e3cc1589660 | AND(CURRENT(SOURCE_CLEARED),CURRENT(CONTRACT_ACTIVE)) [STATIC_ONLY] | NULL; WINDOW_EFFECTIVE_INTERVAL_FROM_NORM | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-05 · F10 | OFFER_PRICE;INVOICE_ISSUED;REFUND | af9b82f4c3263496b3ef1971d887058afb54c6a5d28a8074ddde7bb9e8218d39 | OR(OFFER_PRICE,INVOICE_ISSUED,REFUND) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PB-DEC-11 · F10 | OFFER_PRICE;INVOICE_ISSUED;REFUND | af9b82f4c3263496b3ef1971d887058afb54c6a5d28a8074ddde7bb9e8218d39 | OR(OFFER_PRICE,INVOICE_ISSUED,REFUND) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-01 · F10 | OFFER_PRICE;INVOICE_ISSUED;REFUND | af9b82f4c3263496b3ef1971d887058afb54c6a5d28a8074ddde7bb9e8218d39 | OR(OFFER_PRICE,INVOICE_ISSUED,REFUND) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-02 · F10 | OFFER_PRICE;INVOICE_ISSUED;REFUND | af9b82f4c3263496b3ef1971d887058afb54c6a5d28a8074ddde7bb9e8218d39 | OR(OFFER_PRICE,INVOICE_ISSUED,REFUND) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-03 · F10 | OFFER_PRICE;INVOICE_ISSUED;REFUND | af9b82f4c3263496b3ef1971d887058afb54c6a5d28a8074ddde7bb9e8218d39 | OR(OFFER_PRICE,INVOICE_ISSUED,REFUND) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-05 · F10 | OFFER_PRICE;INVOICE_ISSUED;REFUND | af9b82f4c3263496b3ef1971d887058afb54c6a5d28a8074ddde7bb9e8218d39 | OR(OFFER_PRICE,INVOICE_ISSUED,REFUND) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-06 · F10 | OFFER_PRICE;INVOICE_ISSUED;REFUND | af9b82f4c3263496b3ef1971d887058afb54c6a5d28a8074ddde7bb9e8218d39 | OR(OFFER_PRICE,INVOICE_ISSUED,REFUND) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-18 · F10 | OFFER_PRICE;INVOICE_ISSUED;REFUND | af9b82f4c3263496b3ef1971d887058afb54c6a5d28a8074ddde7bb9e8218d39 | OR(OFFER_PRICE,INVOICE_ISSUED,REFUND) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-07 · F11 | QUALIFIED;RUN_ADMITTED | b988ad669969602e7064e9c7d229c1026923ee3606cf1d7fe2d239501e2b5d6c | AND(CURRENT(QUALIFIED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-08 · F11 | QUALIFIED;RUN_ADMITTED | b988ad669969602e7064e9c7d229c1026923ee3606cf1d7fe2d239501e2b5d6c | AND(CURRENT(QUALIFIED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-09 · F11 | QUALIFIED;RUN_ADMITTED | b988ad669969602e7064e9c7d229c1026923ee3606cf1d7fe2d239501e2b5d6c | AND(CURRENT(QUALIFIED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-13 · F11 | QUALIFIED;RUN_ADMITTED | b988ad669969602e7064e9c7d229c1026923ee3606cf1d7fe2d239501e2b5d6c | AND(CURRENT(QUALIFIED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-16 · F11 | QUALIFIED;RUN_ADMITTED | b988ad669969602e7064e9c7d229c1026923ee3606cf1d7fe2d239501e2b5d6c | AND(CURRENT(QUALIFIED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-13 · F11 | QUALIFIED;RUN_ADMITTED | b988ad669969602e7064e9c7d229c1026923ee3606cf1d7fe2d239501e2b5d6c | AND(CURRENT(QUALIFIED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-10 · F12 | DRAFTED;RUN_ADMITTED | 94a41ef4b16a6471b62fd8d7e4ad51ee8091a316b695eb58c5102d043c5f9352 | AND(CURRENT(DRAFTED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-11 · F12 | DRAFTED;RUN_ADMITTED | 94a41ef4b16a6471b62fd8d7e4ad51ee8091a316b695eb58c5102d043c5f9352 | AND(CURRENT(DRAFTED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-12 · F12 | DRAFTED;RUN_ADMITTED | 94a41ef4b16a6471b62fd8d7e4ad51ee8091a316b695eb58c5102d043c5f9352 | AND(CURRENT(DRAFTED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-14 · F12 | DRAFTED;RUN_ADMITTED | 94a41ef4b16a6471b62fd8d7e4ad51ee8091a316b695eb58c5102d043c5f9352 | AND(CURRENT(DRAFTED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-14 · F12 | DRAFTED;RUN_ADMITTED | 94a41ef4b16a6471b62fd8d7e4ad51ee8091a316b695eb58c5102d043c5f9352 | AND(CURRENT(DRAFTED),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_VALIDITY_INTERVAL_REQUIRED | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PC-DEC-17 · F13 | CONTRACT_ACTIVE;RUN_ADMITTED | 13ffab60fffabbd5b4d59d776ed6eebdde96b208403700fe92ce72aa30c10167 | AND(CURRENT(CONTRACT_ACTIVE),EVENT(RUN_ADMITTED)) [STATIC_ONLY] | NULL; WINDOW_EFFECTIVE_INTERVAL_FROM_NORM | RUN_ADMITTED + NO_WAIVER + tenant + signed event/current validity + H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-01 · F14 | OFFER_DRAFT;DELIVERY_VERIFY | ebd31df7bf7b0758e2ffb4440f95496d383b6a3727959ababfa7f13fd8f50b77 | AND(LINKED(OFFER_DRAFT),EVENT(DELIVERY_VERIFY)) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-02 · F14 | OFFER_DRAFT;DELIVERY_VERIFY | ebd31df7bf7b0758e2ffb4440f95496d383b6a3727959ababfa7f13fd8f50b77 | AND(LINKED(OFFER_DRAFT),EVENT(DELIVERY_VERIFY)) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-03 · F14 | OFFER_DRAFT;DELIVERY_VERIFY | ebd31df7bf7b0758e2ffb4440f95496d383b6a3727959ababfa7f13fd8f50b77 | AND(LINKED(OFFER_DRAFT),EVENT(DELIVERY_VERIFY)) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-05 · F14 | OFFER_DRAFT;DELIVERY_VERIFY | ebd31df7bf7b0758e2ffb4440f95496d383b6a3727959ababfa7f13fd8f50b77 | AND(LINKED(OFFER_DRAFT),EVENT(DELIVERY_VERIFY)) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-06 · F14 | OFFER_DRAFT;DELIVERY_VERIFY | ebd31df7bf7b0758e2ffb4440f95496d383b6a3727959ababfa7f13fd8f50b77 | AND(LINKED(OFFER_DRAFT),EVENT(DELIVERY_VERIFY)) [STATIC_ONLY] | NULL; WINDOW_NOT_ASSUMED | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | | R27PD-DEC-15 · F15 | CUSTOMER_RELEASE;INCIDENT | 6dc92db19d31b28e03b42f4100f9df1cdb8040b79649c65b0a149814630c5f90 | SEQUENCE(CUSTOMER_RELEASE,INCIDENT) [STATIC_ONLY] | NULL; WINDOW_UNSET_REQUIRES_RULE | tenant + actor + signed scope/issuer + causation + effective time; independent H01/Legal/Security · OPEN/UNRATIFIED | R27 compile ve doğrulama için 8 adım: (1) exact original literal bytes ve SHA, (2) actual rule_id + family binding, (3) operator binding ratification, (4) signed causality/sequence and UTC epoch, (5) temporal window or signed NOT_APPLICABLE, (6) same tenant/effect/scope, (7) H01+independent Legal/Security/current signer, (8) no waiver especially 12 RUN_ADMITTED. Herhangi biri yoksa ERR_R27_APPLICABILITY_UNKNOWN veya özel ERR_R27_WINDOW_UNSET, DENY, actual_test=NOT_RUN.

## 10 — 16 KS/NS sözleşme: ayrık id, kaynak digest, consumer riskleri

Köken: $id ve SHA-256 değerleri v103 kaynak manifestindeki gömülü JSON tanımıdır. Yeni önerilen urn:companyos:schema:{ks|ns}:cN bir aday registry alias-olmayacak future URI’dir; eski $id’yi geçmişe dönük değiştirmez. Her iki URI açık ayrı registry mapping ve signed owner receipt olmadan CONTRACT_HOLD. | Tip | Tarihsel schema $id | Kaynak JSON SHA-256 | Gelecek ayrı URI | Tüketici riskleri ve kabul | |---|---|---|---|---| | KS-C1 | urn:aicos:a0:v95:contract:IdentityScope:0.1.0 | 64f6b07515c0a77ebb67e371a95d5a078048f7cd790690781b5369ee06b8a404 | urn:companyos:schema:ks:c1 | D01/Identity D04, actor+tenant+event causation; no silent alias; OWNER_NOT_SIGNED | | NS-C1 | urn:aicos:doc-spec-0099:C1-EventEnvelope:0.1.0-a0 | 1de8c0f591bb6202c785b6f2df085d337e66b9d454e41eb89c177750cc590265 | urn:companyos:schema:ns:c1 | D01/Identity D04, actor+tenant+event causation; no silent alias; OWNER_NOT_SIGNED | | KS-C2 | urn:aicos:a0:v95:contract:GrantDecision:0.1.0 | 7526cdb93134bf0c924153ccd92b0e18f6193d5fb8170f7d9794a66161f950f2 | urn:companyos:schema:ks:c2 | D02/D05 grant/lease vs task state, epoch and role checks; OWNER_NOT_SIGNED | | NS-C2 | urn:aicos:doc-spec-0099:C2-TaskExecution:0.1.0-a0 | 305ff5d72eab1e1105c9f1c234aece322e45a87b7f3c81b7662492bbe8266bd5 | urn:companyos:schema:ns:c2 | D02/D05 grant/lease vs task state, epoch and role checks; OWNER_NOT_SIGNED | | KS-C3 | urn:aicos:a0:v95:contract:EvidenceReceipt:0.1.0 | 7df692c0afeb39efff3015d0ad7f6a99ce567fba1670692e9312831288df2778 | urn:companyos:schema:ks:c3 | D07/D12 independent evidence signature vs mutation, T1 guard; OWNER_NOT_SIGNED | | NS-C3 | urn:aicos:doc-spec-0099:C3-StateMutation:0.1.0-a0 | 55e3fb83bfc43394f4a1ca4494991065dfa0273333982b9e705bf8a5a4264d0f | urn:companyos:schema:ns:c3 | D07/D12 independent evidence signature vs mutation, T1 guard; OWNER_NOT_SIGNED | | KS-C4 | urn:aicos:a0:v95:contract:CausalEvent:0.1.0 | 424becae42cc702a3ba7bcc290109c9f8a353757a449130af341ba51d131ddaf | urn:companyos:schema:ks:c4 | D03/D08 causal timestamp vs audit chain time, UTC; OWNER_NOT_SIGNED | | NS-C4 | urn:aicos:doc-spec-0099:C4-AuditEvent:0.1.0-a0 | 673c617a3433f97d9703f528731cf12b3a2c525109b1c268fbbef016e740362e | urn:companyos:schema:ns:c4 | D03/D08 causal timestamp vs audit chain time, UTC; OWNER_NOT_SIGNED | | KS-C5 | urn:aicos:a0:v95:contract:ArtifactVersion:0.1.0 | 641ee9edec770c851754cdcad891f3f76a386bb418f6e756fd93135b0134d680 | urn:companyos:schema:ks:c5 | D09/D11 version pointer, CAS readback and IV digest; OWNER_NOT_SIGNED | | NS-C5 | urn:aicos:doc-spec-0099:C5-ArtifactMetadata:0.1.0-a0 | 59b634e93083e51d38101dee9a01fe47941c6792abdc9514c3a59c78f88ff37f | urn:companyos:schema:ns:c5 | D09/D11 version pointer, CAS readback and IV digest; OWNER_NOT_SIGNED | | KS-C6 | urn:aicos:a0:v95:contract:TimeContext:0.1.0 | 7fb874237658efcab6f43c104f5bec86a03d6d918b2e93b44994d88a53c6d6d3 | urn:companyos:schema:ks:c6 | D10/D15 UTC+TZDB clock vs approval ticket, no time alias; OWNER_NOT_SIGNED | | NS-C6 | urn:aicos:doc-spec-0099:C6-ApprovalTicket:0.1.0-a0 | 0bf8ede682fcf14f9355bce5e30b1e0c886a68cd79d61dfe8f4e8593c9550a56 | urn:companyos:schema:ns:c6 | D10/D15 UTC+TZDB clock vs approval ticket, no time alias; OWNER_NOT_SIGNED | | KS-C7 | urn:aicos:a0:v95:contract:IdempotencyFence:0.1.0 | 89d43fd2f4cc2d52c78d133f067b6e6035182043103e77d021e1570480fcdd8d | urn:companyos:schema:ks:c7 | D12/D18 idempotency fence vs finance ledger, zero-spend; OWNER_NOT_SIGNED | | NS-C7 | urn:aicos:doc-spec-0099:C7-FinancialLedgerEntry:0.1.0-a0 | d2e7af8d2e0824376d024db11ecd90a5bf3510647cc6f97c7dc362255ccf104f | urn:companyos:schema:ns:c7 | D12/D18 idempotency fence vs finance ledger, zero-spend; OWNER_NOT_SIGNED | | KS-C8 | urn:aicos:a0:v95:contract:DecisionResult:0.1.0 | fa0407d854d12f39a1110005f3cf05fced299a93f42afc33f691a9c701fb5cd5 | urn:companyos:schema:ks:c8 | D14/D21 decision outcome vs capability credential issuer/scope; OWNER_NOT_SIGNED | | NS-C8 | urn:aicos:doc-spec-0099:C8-IdentityCapabilityToken:0.1.0-a0 | a3e644ef5b191eaf8c7d2d1c250b4a3609ab8d3e1716bf45d877662ce807e40c | urn:companyos:schema:ns:c8 | D14/D21 decision outcome vs capability credential issuer/scope; OWNER_NOT_SIGNED | Lossless migration criterion: source pin = schema $id@rev@digest; consumer verifies exact schema id/digest, required fields, tenant+actor, policy/witness epoch, timestamp semantics, causation and idempotency, output digest; unrecognized fields preserved only via explicit validated extension map; missing mandatory data, type confusion or guessed alias ERR_SCHEMA_ID_COLLISION and HOLD. No production migration or adapter deployment has been performed.

## 11 — D01–D21 / 63 gerçek alt modül kaynak çapaları

Bu 63 bağlantı mimari alt modüllere erişim sağlar; kurulu servisler veya test edilmiş modüller değildir. Runtime, PEP, sözleşme ve tenant izolasyonu taslak gereksinimi olarak kalır.

## 12 — C01–C24: repo/DEV kontrol koşulları (24 repo değildir)

1 Kasım 2026 = AUTOMATIC_DEV_NO_GO. C01–C24 herhangi birinin taslak olarak varlığı ya da takvimsel geçiş, gerçek repo, engineer, izolasyon, test veya code yetkisi üretmez. Her açılış ayrı yazılı insan yetkisi ve gerçek kabul kanıtı gerektirir.

## 13 — 18 FZ + 23 JOB + 15 CFX: erişim ve risk-only korunumu

Kaynak bulgu grupları: 18 FZ + 23 JOB = 41 risk/boşluk kökü; ilave 15 CFX yalnız açık mimari risk/çelişki taslaklarıdır. Risk-only brifing freeze/snapshot ve gerçek çalışma onayı vermez.

## 14 — Tüm v112 tekil çapa ve 1-tabanlı fiziksel satır indeksi

Aşağıdaki Lnnnnnn alanları dosya üretilirken hesaplanan tam fiziksel satırları gösterir. İndeks kendi satırlarına yeni çapa tanımlamaz; hedef v112 ön gövde çapalarıdır. | Çapa | Tıklanabilir hedef | Fiziksel satır | |---|---|---| | v112-toc | Aç | L000005 | | v112-reality | Aç | L000101 | | v112-authority | Aç | L000117 | | v112-d1 | Aç | L000128 | | v112-d1-escrow | Aç | L000131 | | v112-d1-compare | Aç | L000168 | | v112-d1-custodian | Aç | L000180 | | v112-d2 | Aç | L000189 | | v112-d2-coi | Aç | L000192 | | v112-d2-pki | Aç | L000205 | | v112-d2-slots | Aç | L000238 | | v112-slot-01-sourcecustodian | Aç | L000242 | | v112-slot-01-skillowner | Aç | L000243 | | v112-slot-01-security | Aç | L000244 | | v112-slot-01-f0 | Aç | L000245 | | v112-slot-01-g7 | Aç | L000246 | | v112-slot-02-sourcecustodian | Aç | L000247 | | v112-slot-02-skillowner | Aç | L000248 | | v112-slot-02-security | Aç | L000249 | | v112-slot-02-f0 | Aç | L000250 | | v112-slot-02-g7 | Aç | L000251 | | v112-slot-03-sourcecustodian | Aç | L000252 | | v112-slot-03-skillowner | Aç | L000253 | | v112-slot-03-security | Aç | L000254 | | v112-slot-03-f0 | Aç | L000255 | | v112-slot-03-g7 | Aç | L000256 | | v112-slot-04-sourcecustodian | Aç | L000257 | | v112-slot-04-skillowner | Aç | L000258 | | v112-slot-04-security | Aç | L000259 | | v112-slot-04-f0 | Aç | L000260 | | v112-slot-04-g7 | Aç | L000261 | | v112-slot-05-sourcecustodian | Aç | L000262 | | v112-slot-05-skillowner | Aç | L000263 | | v112-slot-05-security | Aç | L000264 | | v112-slot-05-f0 | Aç | L000265 | | v112-slot-05-g7 | Aç | L000266 | | v112-slot-06-sourcecustodian | Aç | L000267 | | v112-slot-06-skillowner | Aç | L000268 | | v112-slot-06-security | Aç | L000269 | | v112-slot-06-f0 | Aç | L000270 | | v112-slot-06-g7 | Aç | L000271 | | v112-slot-07-sourcecustodian | Aç | L000272 | | v112-slot-07-skillowner | Aç | L000273 | | v112-slot-07-security | Aç | L000274 | | v112-slot-07-f0 | Aç | L000275 | | v112-slot-07-g7 | Aç | L000276 | | v112-d3 | Aç | L000278 | | v112-d3-ddl | Aç | L000289 | | v112-d3-dispatch | Aç | L000372 | | v112-d3-pep | Aç | L000384 | | v112-d3-wa | Aç | L000436 | | v112-d3-iv | Aç | L000448 | | v112-decisions | Aç | L000477 | | v112-decisions-cards | Aç | L000480 | | v112-dec-01 | Aç | L000482 | | v112-dec-02 | Aç | L000487 | | v112-dec-03 | Aç | L000492 | | v112-dec-04 | Aç | L000497 | | v112-dec-05 | Aç | L000502 | | v112-dec-06 | Aç | L000507 | | v112-dec-07 | Aç | L000512 | | v112-dec-08 | Aç | L000517 | | v112-dec-09 | Aç | L000522 | | v112-dec-10 | Aç | L000527 | | v112-dec-11 | Aç | L000532 | | v112-dec-12 | Aç | L000537 | | v112-dec-13 | Aç | L000542 | | v112-dec-14 | Aç | L000547 | | v112-dec-15 | Aç | L000552 | | v112-decision-matrix | Aç | L000557 | | v112-neg | Aç | L000595 | | v112-neg-01 | Aç | L000630 | | v112-neg-02 | Aç | L000670 | | v112-neg-03 | Aç | L000710 | | v112-neg-04 | Aç | L000750 | | v112-neg-05 | Aç | L000790 | | v112-neg-06 | Aç | L000830 | | v112-neg-07 | Aç | L000870 | | v112-neg-08 | Aç | L000910 | | v112-neg-09 | Aç | L000950 | | v112-neg-10 | Aç | L000990 | | v112-neg-11 | Aç | L001030 | | v112-neg-12 | Aç | L001070 | | v112-neg-13 | Aç | L001110 | | v112-neg-14 | Aç | L001150 | | v112-neg-15 | Aç | L001190 | | v112-neg-16 | Aç | L001230 | | v112-neg-17 | Aç | L001270 | | v112-neg-18 | Aç | L001310 | | v112-neg-19 | Aç | L001350 | | v112-neg-20 | Aç | L001390 | | v112-neg-21 | Aç | L001430 | | v112-neg-22 | Aç | L001470 | | v112-neg-23 | Aç | L001510 | | v112-neg-24 | Aç | L001550 | | v112-neg-25 | Aç | L001590 | | v112-neg-26 | Aç | L001630 | | v112-neg-27 | Aç | L001670 | | v112-neg-28 | Aç | L001710 | | v112-neg-29 | Aç | L001750 | | v112-neg-30 | Aç | L001790 | | v112-worktype | Aç | L001830 | | v112-wt-research | Aç | L001832 | | v112-wt-excel-w1 | Aç | L001843 | | v112-wt-obligation | Aç | L001854 | | v112-r27 | Aç | L001865 | | v112-f01 | Aç | L001870 | | v112-f02 | Aç | L001871 | | v112-f03 | Aç | L001872 | | v112-f04 | Aç | L001873 | | v112-f05 | Aç | L001874 | | v112-f06 | Aç | L001875 | | v112-f07 | Aç | L001876 | | v112-f08 | Aç | L001877 | | v112-f09 | Aç | L001878 | | v112-f10 | Aç | L001879 | | v112-f11 | Aç | L001880 | | v112-f12 | Aç | L001881 | | v112-f13 | Aç | L001882 | | v112-f14 | Aç | L001883 | | v112-f15 | Aç | L001884 | | v112-rule-r27pa-dec-01 | Aç | L001887 | | v112-rule-r27pa-dec-02 | Aç | L001888 | | v112-rule-r27pa-dec-05 | Aç | L001889 | | v112-rule-r27pb-dec-14 | Aç | L001890 | | v112-rule-r27pc-dec-15 | Aç | L001891 | | v112-rule-r27pd-dec-17 | Aç | L001892 | | v112-rule-r27pa-dec-03 | Aç | L001893 | | v112-rule-r27pa-dec-04 | Aç | L001894 | | v112-rule-r27pd-dec-07 | Aç | L001895 | | v112-rule-r27pd-dec-08 | Aç | L001896 | | v112-rule-r27pa-dec-06 | Aç | L001897 | | v112-rule-r27pa-dec-07 | Aç | L001898 | | v112-rule-r27pb-dec-04 | Aç | L001899 | | v112-rule-r27pd-dec-16 | Aç | L001900 | | v112-rule-r27pa-dec-08 | Aç | L001901 | | v112-rule-r27pb-dec-03 | Aç | L001902 | | v112-rule-r27pd-dec-12 | Aç | L001903 | | v112-rule-r27pd-dec-19 | Aç | L001904 | | v112-rule-r27pa-dec-09 | Aç | L001905 | | v112-rule-r27pb-dec-15 | Aç | L001906 | | v112-rule-r27pd-dec-04 | Aç | L001907 | | v112-rule-r27pa-dec-10 | Aç | L001908 | | v112-rule-r27pb-dec-13 | Aç | L001909 | | v112-rule-r27pc-dec-18 | Aç | L001910 | | v112-rule-r27pd-dec-09 | Aç | L001911 | | v112-rule-r27pd-dec-10 | Aç | L001912 | | v112-rule-r27pa-dec-11 | Aç | L001913 | | v112-rule-r27pa-dec-12 | Aç | L001914 | | v112-rule-r27pb-dec-16 | Aç | L001915 | | v112-rule-r27pd-dec-20 | Aç | L001916 | | v112-rule-r27pb-dec-01 | Aç | L001917 | | v112-rule-r27pb-dec-02 | Aç | L001918 | | v112-rule-r27pb-dec-06 | Aç | L001919 | | v112-rule-r27pb-dec-07 | Aç | L001920 | | v112-rule-r27pb-dec-08 | Aç | L001921 | | v112-rule-r27pd-dec-11 | Aç | L001922 | | v112-rule-r27pb-dec-09 | Aç | L001923 | | v112-rule-r27pb-dec-10 | Aç | L001924 | | v112-rule-r27pb-dec-12 | Aç | L001925 | | v112-rule-r27pc-dec-04 | Aç | L001926 | | v112-rule-r27pb-dec-05 | Aç | L001927 | | v112-rule-r27pb-dec-11 | Aç | L001928 | | v112-rule-r27pc-dec-01 | Aç | L001929 | | v112-rule-r27pc-dec-02 | Aç | L001930 | | v112-rule-r27pc-dec-03 | Aç | L001931 | | v112-rule-r27pc-dec-05 | Aç | L001932 | | v112-rule-r27pc-dec-06 | Aç | L001933 | | v112-rule-r27pd-dec-18 | Aç | L001934 | | v112-rule-r27pc-dec-07 | Aç | L001935 | | v112-rule-r27pc-dec-08 | Aç | L001936 | | v112-rule-r27pc-dec-09 | Aç | L001937 | | v112-rule-r27pc-dec-13 | Aç | L001938 | | v112-rule-r27pc-dec-16 | Aç | L001939 | | v112-rule-r27pd-dec-13 | Aç | L001940 | | v112-rule-r27pc-dec-10 | Aç | L001941 | | v112-rule-r27pc-dec-11 | Aç | L001942 | | v112-rule-r27pc-dec-12 | Aç | L001943 | | v112-rule-r27pc-dec-14 | Aç | L001944 | | v112-rule-r27pd-dec-14 | Aç | L001945 | | v112-rule-r27pc-dec-17 | Aç | L001946 | | v112-rule-r27pd-dec-01 | Aç | L001947 | | v112-rule-r27pd-dec-02 | Aç | L001948 | | v112-rule-r27pd-dec-03 | Aç | L001949 | | v112-rule-r27pd-dec-05 | Aç | L001950 | | v112-rule-r27pd-dec-06 | Aç | L001951 | | v112-rule-r27pd-dec-15 | Aç | L001952 | | v112-contracts | Aç | L001954 | | v112-ks-1 | Aç | L001959 | | v112-ns-1 | Aç | L001960 | | v112-ks-2 | Aç | L001961 | | v112-ns-2 | Aç | L001962 | | v112-ks-3 | Aç | L001963 | | v112-ns-3 | Aç | L001964 | | v112-ks-4 | Aç | L001965 | | v112-ns-4 | Aç | L001966 | | v112-ks-5 | Aç | L001967 | | v112-ns-5 | Aç | L001968 | | v112-ks-6 | Aç | L001969 | | v112-ns-6 | Aç | L001970 | | v112-ks-7 | Aç | L001971 | | v112-ns-7 | Aç | L001972 | | v112-ks-8 | Aç | L001973 | | v112-ns-8 | Aç | L001974 | | v112-domains | Aç | L001976 | | v112-d01 | Aç | L001980 | | v112-mod-d01-1 | Aç | L001980 | | v112-mod-d01-2 | Aç | L001980 | | v112-mod-d01-3 | Aç | L001980 | | v112-d02 | Aç | L001981 | | v112-mod-d02-1 | Aç | L001981 | | v112-mod-d02-2 | Aç | L001981 | | v112-mod-d02-3 | Aç | L001981 | | v112-d03 | Aç | L001982 | | v112-mod-d03-1 | Aç | L001982 | | v112-mod-d03-2 | Aç | L001982 | | v112-mod-d03-3 | Aç | L001982 | | v112-d04 | Aç | L001983 | | v112-mod-d04-1 | Aç | L001983 | | v112-mod-d04-2 | Aç | L001983 | | v112-mod-d04-3 | Aç | L001983 | | v112-d05 | Aç | L001984 | | v112-mod-d05-1 | Aç | L001984 | | v112-mod-d05-2 | Aç | L001984 | | v112-mod-d05-3 | Aç | L001984 | | v112-d06 | Aç | L001985 | | v112-mod-d06-1 | Aç | L001985 | | v112-mod-d06-2 | Aç | L001985 | | v112-mod-d06-3 | Aç | L001985 | | v112-d07 | Aç | L001986 | | v112-mod-d07-1 | Aç | L001986 | | v112-mod-d07-2 | Aç | L001986 | | v112-mod-d07-3 | Aç | L001986 | | v112-d08 | Aç | L001987 | | v112-mod-d08-1 | Aç | L001987 | | v112-mod-d08-2 | Aç | L001987 | | v112-mod-d08-3 | Aç | L001987 | | v112-d09 | Aç | L001988 | | v112-mod-d09-1 | Aç | L001988 | | v112-mod-d09-2 | Aç | L001988 | | v112-mod-d09-3 | Aç | L001988 | | v112-d10 | Aç | L001989 | | v112-mod-d10-1 | Aç | L001989 | | v112-mod-d10-2 | Aç | L001989 | | v112-mod-d10-3 | Aç | L001989 | | v112-d11 | Aç | L001990 | | v112-mod-d11-1 | Aç | L001990 | | v112-mod-d11-2 | Aç | L001990 | | v112-mod-d11-3 | Aç | L001990 | | v112-d12 | Aç | L001991 | | v112-mod-d12-1 | Aç | L001991 | | v112-mod-d12-2 | Aç | L001991 | | v112-mod-d12-3 | Aç | L001991 | | v112-d13 | Aç | L001992 | | v112-mod-d13-1 | Aç | L001992 | | v112-mod-d13-2 | Aç | L001992 | | v112-mod-d13-3 | Aç | L001992 | | v112-d14 | Aç | L001993 | | v112-mod-d14-1 | Aç | L001993 | | v112-mod-d14-2 | Aç | L001993 | | v112-mod-d14-3 | Aç | L001993 | | v112-d15 | Aç | L001994 | | v112-mod-d15-1 | Aç | L001994 | | v112-mod-d15-2 | Aç | L001994 | | v112-mod-d15-3 | Aç | L001994 | | v112-d16 | Aç | L001995 | | v112-mod-d16-1 | Aç | L001995 | | v112-mod-d16-2 | Aç | L001995 | | v112-mod-d16-3 | Aç | L001995 | | v112-d17 | Aç | L001996 | | v112-mod-d17-1 | Aç | L001996 | | v112-mod-d17-2 | Aç | L001996 | | v112-mod-d17-3 | Aç | L001996 | | v112-d18 | Aç | L001997 | | v112-mod-d18-1 | Aç | L001997 | | v112-mod-d18-2 | Aç | L001997 | | v112-mod-d18-3 | Aç | L001997 | | v112-d19 | Aç | L001998 | | v112-mod-d19-1 | Aç | L001998 | | v112-mod-d19-2 | Aç | L001998 | | v112-mod-d19-3 | Aç | L001998 | | v112-d20 | Aç | L001999 | | v112-mod-d20-1 | Aç | L001999 | | v112-mod-d20-2 | Aç | L001999 | | v112-mod-d20-3 | Aç | L001999 | | v112-d21 | Aç | L002000 | | v112-mod-d21-1 | Aç | L002000 | | v112-mod-d21-2 | Aç | L002000 | | v112-mod-d21-3 | Aç | L002000 | | v112-controls | Aç | L002002 | | v112-control-01 | Aç | L002006 | | v112-control-02 | Aç | L002007 | | v112-control-03 | Aç | L002008 | | v112-control-04 | Aç | L002009 | | v112-control-05 | Aç | L002010 | | v112-control-06 | Aç | L002011 | | v112-control-07 | Aç | L002012 | | v112-control-08 | Aç | L002013 | | v112-control-09 | Aç | L002014 | | v112-control-10 | Aç | L002015 | | v112-control-11 | Aç | L002016 | | v112-control-12 | Aç | L002017 | | v112-control-13 | Aç | L002018 | | v112-control-14 | Aç | L002019 | | v112-control-15 | Aç | L002020 | | v112-control-16 | Aç | L002021 | | v112-control-17 | Aç | L002022 | | v112-control-18 | Aç | L002023 | | v112-control-19 | Aç | L002024 | | v112-control-20 | Aç | L002025 | | v112-control-21 | Aç | L002026 | | v112-control-22 | Aç | L002027 | | v112-control-23 | Aç | L002028 | | v112-control-24 | Aç | L002029 | | v112-registers | Aç | L002031 | | v112-fz-01 | Aç | L002035 | | v112-fz-02 | Aç | L002036 | | v112-fz-03 | Aç | L002037 | | v112-fz-04 | Aç | L002038 | | v112-fz-05 | Aç | L002039 | | v112-fz-06 | Aç | L002040 | | v112-fz-07 | Aç | L002041 | | v112-fz-08 | Aç | L002042 | | v112-fz-09 | Aç | L002043 | | v112-fz-10 | Aç | L002044 | | v112-fz-11 | Aç | L002045 | | v112-fz-12 | Aç | L002046 | | v112-fz-13 | Aç | L002047 | | v112-fz-14 | Aç | L002048 | | v112-fz-15 | Aç | L002049 | | v112-fz-16 | Aç | L002050 | | v112-fz-17 | Aç | L002051 | | v112-fz-18 | Aç | L002052 | | v112-job-01 | Aç | L002053 | | v112-job-02 | Aç | L002054 | | v112-job-03 | Aç | L002055 | | v112-job-04 | Aç | L002056 | | v112-job-05 | Aç | L002057 | | v112-job-06 | Aç | L002058 | | v112-job-07 | Aç | L002059 | | v112-job-08 | Aç | L002060 | | v112-job-09 | Aç | L002061 | | v112-job-10 | Aç | L002062 | | v112-job-11 | Aç | L002063 | | v112-job-12 | Aç | L002064 | | v112-job-13 | Aç | L002065 | | v112-job-14 | Aç | L002066 | | v112-job-15 | Aç | L002067 | | v112-job-16 | Aç | L002068 | | v112-job-17 | Aç | L002069 | | v112-job-18 | Aç | L002070 | | v112-job-19 | Aç | L002071 | | v112-job-20 | Aç | L002072 | | v112-job-21 | Aç | L002073 | | v112-job-22 | Aç | L002074 | | v112-job-23 | Aç | L002075 | | v112-cfx-01 | Aç | L002076 | | v112-cfx-02 | Aç | L002077 | | v112-cfx-03 | Aç | L002078 | | v112-cfx-04 | Aç | L002079 | | v112-cfx-05 | Aç | L002080 | | v112-cfx-06 | Aç | L002081 | | v112-cfx-07 | Aç | L002082 | | v112-cfx-08 | Aç | L002083 | | v112-cfx-09 | Aç | L002084 | | v112-cfx-10 | Aç | L002085 | | v112-cfx-11 | Aç | L002086 | | v112-cfx-12 | Aç | L002087 | | v112-cfx-13 | Aç | L002088 | | v112-cfx-14 | Aç | L002089 | | v112-cfx-15 | Aç | L002090 | | v112-lines | Aç | L002092 | | v112-manifest | Aç | L002472 | | v112-boundary | Aç | L002485 | | v112-historic | Aç | L002488 |

## 15 — Bayt koruma manifesti ve denetim metodolojisi

Denetim ayrımı: v112 yeni ön gövde bağlantıları sıfır kırık hedefle doğrulanır. Tarihsel v111 ve daha önceki gövde, byte-identical korunması nedeniyle mevcut otomatik Markdown başlık bağlantılarında değişiklik yapılmaz. SHA-256 ancak dosyanın nihai byte dizisi üzerinde hesaplanınca tam değer olur; manifestte kendi hash’ini yazmak özeti değiştirecektir.

## 16 — OTORİTE AYRIM SINIRI / CANONICAL A0 vs TARİHSEL v111

Tarihsel v111 ve önceki tüm sürümler değiştirilemez kayıt suffix’idir. Ön gövde teknikte normatik değil A0 adayıdır; hiçbir eski seçim PASS, runtime activation, H01 imzası veya D2_SCOPE_FROZEN olarak yükseltilmez. DOC-MIN-0111 henüz 31 Ekim oturumu yapılmadığından PRE_MEETING_DRAFT durumundadır.

## 17 — Faz 20 + Aşama 1–6 Kod Tabanı Eşitleme Eki (27.12.2026)

> **Amaç:** Yukarıdaki `v11.6.112-rc1 / DOC-REV-0112` (`30.10.2026`, `A0_ONLY / NO_CODE`) tarihsel katmanını değiştirmeden, `14.12.2026` H01 (`H01 (IV N/A)`) kararı sonrasında `E:\Projeler\AiOs` (`feature/faz18-multi-agent-multi-floor-20261220`) deposunda hayata geçirilen Faz 18–20 ve Aşama 1–6 iyileştirmelerini tek tabloda eşitlemek.

### 17.1 — Durum Karşılaştırması (`v11.6.112-rc1` vs. `27.12.2026` Canlı Kod Tabanı)

| Alan | `v11.6.112-rc1` (30.10.2026) | `E:\Projeler\AiOs` (27.12.2026) | Üretim / Dış Kapı Durumu |
|---|---|---|---|
| Kod & Depo Statüsü | `A0_ONLY / NO_CODE / NO_REPO` | Aktif tek depo `E:\Projeler\AiOs`; backend + Next.js frontend + 267 ajan kataloğu çalışır | Yerel pilot aktif; `NO_PROD / NO_SPEND` korunur |
| Ajan & Ofis Arayüzü | Taslak | 23 bölgeli tek HQ 3D Atrium + CEO Komuta Merkezi + D0/debug panelleri `?debug=1` arkasına alındı | `tsc --noEmit` PASS, `node --test` 21/21 PASS |
| Yetki & Geri Sarma Koruması (`D-01..D-04`) | Statik SQL DDL taslağı | `authority_witness_guard.py` + 53 tablo / 8 şema PG DDL + çevrimdışı testler | Canlı `pg16` + RLS ve dış Witness/KMS hâlâ `HOLD` |
| Operasyonel Adaptörler | Yok | `live_usage_meter.py`, `proactive_advisor_loop.py`, `artifact_archive.py`, `document_readonly_intake.py`, `comms_readonly_adapter.py`, `h01_alert_notifier.py` (Telegram/Slack env), `research_web_egress.py` (DNS/redirect SSRF korumalı GET taşıyıcı) | Varsayılan `outbound_send_allowed=False`, `egress_enabled=False`, `live_dispatch_enabled=False` |
| Sözleşme Çakışması (`KS-C1..C8` vs `NS-C1..C8`) | `CONTRACT_HOLD` (ayrık URI önerisi) | `contracts/registry/KS_NS_COLLISION_RESOLUTION_V1.json` + `app/core/contracts/ks_ns_registry.py` (`ERR_SCHEMA_ID_COLLISION` fail-closed) + 16/16 disk SHA-256 doğrulaması | Çakışma teknik olarak çözüldü; 16/16 insan owner imzası (`OWNER_PENDING_HOLD`) ayrı onay bekler |
| Faz 20 Güvenlik & Kalite | Yok | KVKK/PII + Prompt Injection kalkanı, Dry-Run ön simülasyon, Ajan Performans Karnesi, SSE canlı akış, Critic iç revizyon, MD/CSV/PDF dışa aktarma | Yerel `unittest` 30 test (29 OK, 1 Ollama atlandı) |

### 17.2 — `KS-C1..C8` vs. `NS-C1..C8` 16 Ayrık Sözleşme Çözüm Matrisi

Aynı numara (`C1..C8`) hiçbir zaman sessiz alias olarak kullanılmaz. Çalışma zamanı çözücüsü (`app/core/contracts/ks_ns_registry.py`) çıplak `C1..C8` etiketlerini veya yanlış ad alanı eşleşmelerini `ERR_SCHEMA_ID_COLLISION` (`HOLD`) ile reddeder.

| Pin | Sözleşme Adı | Kanonik URI | Faz 20 Backend Karşılığı | Disk Şeması (`docs/0158/KURTARILAN_A0_SEMALAR/`) |
|---|---|---|---|---|
| `KS-C1` | `IdentityScope` | `urn:companyos:schema:ks:c1` | `app/core/iam_session.py` | `KS-C1.json` |
| `NS-C1` | `EventEnvelope` | `urn:companyos:schema:ns:c1` | `app/core/event_store/` | `NS-C1.json` |
| `KS-C2` | `GrantDecision` | `urn:companyos:schema:ks:c2` | `app/core/policy/` | `KS-C2.json` |
| `NS-C2` | `TaskExecution` | `urn:companyos:schema:ns:c2` | `app/core/orchestrator/multi_agent_system.py` | `NS-C2.json` |
| `KS-C3` | `EvidenceReceipt` | `urn:companyos:schema:ks:c3` | `app/core/transaction/authority_witness_guard.py` | `KS-C3.json` |
| `NS-C3` | `StateMutation` | `urn:companyos:schema:ns:c3` | `app/core/transaction/authority_witness_guard.py` | `NS-C3.json` |
| `KS-C4` | `CausalEvent` | `urn:companyos:schema:ks:c4` | `app/core/causal_ledger_review.py` | `KS-C4.json` |
| `NS-C4` | `AuditEvent` | `urn:companyos:schema:ns:c4` | `app/engines/skill_engine/research_web_egress.py` | `NS-C4.json` |
| `KS-C5` | `ArtifactVersion` | `urn:companyos:schema:ks:c5` | `app/engines/knowledge_engine/artifact_archive.py` | `KS-C5.json` |
| `NS-C5` | `ArtifactMetadata` | `urn:companyos:schema:ns:c5` | `app/engines/knowledge_engine/artifact_exporter.py` | `NS-C5.json` |
| `KS-C6` | `TimeContext` | `urn:companyos:schema:ks:c6` | `app/core/transaction/authority_witness_guard.py` | `KS-C6.json` |
| `NS-C6` | `ApprovalTicket` | `urn:companyos:schema:ns:c6` | `app/core/orchestrator/ceo_command_engine.py` | `NS-C6.json` |
| `KS-C7` | `IdempotencyFence` | `urn:companyos:schema:ks:c7` | `app/core/transaction/authority_witness_guard.py` | `KS-C7.json` |
| `NS-C7` | `FinancialLedgerEntry` | `urn:companyos:schema:ns:c7` | `app/engines/budget_engine/live_usage_meter.py` | `NS-C7.json` |
| `KS-C8` | `DecisionResult` | `urn:companyos:schema:ks:c8` | `app/api/ceo_operations_router.py` | `KS-C8.json` |
| `NS-C8` | `IdentityCapabilityToken` | `urn:companyos:schema:ns:c8` | `app/core/iam_session.py` | `NS-C8.json` |
