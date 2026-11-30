# Rev40 — kalan 13 kaynak kapanış programı | 01.12.2026

Kanonik cd081a27f95a4a8823fda83f03c72b767b58b893; mevcut tek inceleme adayı 02ebc3fba445e9405a9cfe027410668cdb47cc3c. Rev39 593 referans paydası korunur (580/593); canlı aday Rev39 testini içerdiği için 581/594. 13 fark 8 eksik + 5 farklı. İnceleme ağacında fiziksel birleşim, kanonik aktarım veya kabul değildir. 594/594 yerel payload SHA256/byte doğrulaması, 12/12 Python AST ve package.json/lock kök bağımlılıkları PASS; mevcut 8/8 D5-B testi tekrar başarılı, yeni unique test yok. İlk eksik argümanlı runner çağrısı 0 test; düzeltilen 8 test sayılır. Tam imzalı/native koşum NOT_RUN. 

## Sıra ve kapanış koşulları

### P0-CRYPTO — MI01 + independent Security
Durum: HOLD. reviewed immutable patched publisher wheel or reproducible source wheel, exact Python ABI/OS, OpenSSL supported patched version, full advisory + license + provenance + lock + RECORD; independent bounded D0 disposition if applicable; no install before required review. Bağımlılık kapısı; dosya sayısına dahil değil.

### A — MI03/04 central writer; independent Security for gate
Durum: STAGED_HOLD. full PR46 12 original methods + affected authority/T1/fullchain/signed witness/ORG current-store tests on exact approved environment; preserve existing D0 checks, known joint-restore risk HOLD and no real grant/COMMIT; atomic ten-file source group + manifest and readback; rollback normal revert. Dosya: 10; A→B→C plan sırası uygulanırsa hedef kalan: 3.

### B — MI07/08
Durum: STAGED_HOLD. original test_recovered_sample_consumer and affected signed checkpoint/recovery/MEM05E chain; invalid pins/expiry/revocation/no provider/no spend/no fallback; source and tests transferred together, actual independent acceptance remains HOLD. Dosya: 2; A→B→C plan sırası uygulanırsa hedef kalan: 1.

### C — MI01/05/10
Durum: STAGED_HOLD. native binaries + lock transitive provenance/SRI/license/notice/CVE/build flags, exact supported patched package successor or independent bounded disposition, package.json alignment, affected build/typecheck/regression; no full W8 claim; if changed pin align both branches without deleting original. Dosya: 1; A→B→C plan sırası uygulanırsa hedef kalan: 0.

## Kaynak pinleri

| Paket | Path (product/ altında) | Önceki blob | Hedef blob | SHA256 |
|---|---|---|---|---|
| A | ai-company-os-backend/app/core/iam_session.py | 864fe30c72ebcc6783575c62f98748fb2d9cfff6 | f3c37428acd475e09c228bce47d534d6584cd944 | f2850117721cad5d8b5f0d981a8562da8f81359fae9aa9b28c46b63b8b3193e3 |
| A | ai-company-os-backend/app/core/transaction/core_org_session_review.py | MISSING | 83f8b81925025fe1dc8fdf5128455862be7bd2c2 | 3be4022d3c5530b860282e12108f9a424ed2e7504bd6b99b259e6321806c47ae |
| A | ai-company-os-backend/app/core/transaction/identity_fence_review.py | 0de8015bc124b4cb2c6bee921bc57ef9a2b77bb3 | 7dcf5ce03df531f369b1705b8aacfe9c1d61385d | 9ea2425e28d3bb98ac7a9a50bf581cc47c17f080f5217cc41ec07619a80f5347 |
| A | ai-company-os-backend/app/core/transaction/intent_authority.py | fa47acd32adb309896f762ec50e47bf26641adbb | d492c6d3ea99214e28c0fa4e772139169bd39a17 | c1d0cef446a374885054d6cda8852c273297c05f92eed3debcde42e4c5127125 |
| A | ai-company-os-backend/app/core/transaction/org_membership_review.py | MISSING | 14787a8c7e73e68f25d3ccc91b414e2c1b0d12ee | 99def2fc353d2b704bc6dca49548133695317b3c2c583d3d01383dba2cac28bd |
| B | ai-company-os-backend/app/engines/model_gateway/sample_adapter.py | 86ddb2771c881dd3da6bc2b5845bf98f3577c713 | 39b7b65eb55cb29530120d477a334543e0ba3dfe | cb34d32c1bdd3c129f90767f422395630b5239ab6b653f7a95994f5e5dcb830b |
| A | ai-company-os-backend/tests/test_authority_wrapper_0213.py | f921dbe2abc114cb2b7ff2eb384468a5779eee5b | f2176332ebdef0c0b0597977582bab5c5b34c59d | d8363de0bab41ed8ee6625d996f8ba63d21ff24d33e831c87ad7a3dc8a993c1f |
| A | ai-company-os-backend/tests/test_core_org_session_sqlite_d5g7.py | MISSING | ed8963a87d69d62ae8a827a2d5c681c6cd1eb463 | 7d4e811a54aec1dd81ad3a27a86ec0af394896244d907040f28b946935d65e9e |
| A | ai-company-os-backend/tests/test_iam_authority_d5g2.py | MISSING | 16bfc7013ae77cdcf437227b9fb6ac8a9a69d08c | d3ee505241afee5255080ce046bd078d76e9e12dce8c1c438f1cf228b2f1f043 |
| A | ai-company-os-backend/tests/test_iam_identity_d5g4.py | MISSING | 8c6f69cf0a489b7bef9a26f7f67b73307c738f6f | c324e7ef91f4b106f76113b03cec40e4fc3d493b5405a1b249458b4756c3f331 |
| A | ai-company-os-backend/tests/test_iam_org_d5g5.py | MISSING | 23dda21091b82f0da61753b266e765d5c0d3c96f | 2ee0f3d580038c2b60464324385bbb5c135807588671fc10929535e89ea8e8df |
| B | ai-company-os-backend/tests/test_recovered_sample_consumer.py | MISSING | e5ab929cf0c4281bd51ef6f131b04831d80ef205 | 28fe78023ad0fa8c20a25732766ee90d58c279f02f611b92fb653d29e556f9f2 |
| C | ai-company-os-frontend/package-lock.json | MISSING | 4cd33f437df85d7e74c7946a0999f76adf2e31fe | 036fd649daf67874646018c12de91b6e27bb38acc3a0aef2989f7b67aad06c88 |

## Güncel bağımlılık incelemesi
- PR52 C50/R9 HOLD, DO NOT INSTALL. C50 50.0.2 wheel OpenSSL 4.0.3: [üretici changelog](https://cryptography.io/en/50.0.2/changelog/), [OpenSSL advisories](https://www.openssl-library.org/news/vulnerabilities/index.html). 10.11.2026 CVE-2026-95692 için 4.0.4/3.5.10 düzeltme sınırı; diğer güncel CVE'ler ayrıca taranır. [PyPI](https://pypi.org/project/cryptography/) son stable 50.0.2 gözlendi. Eski 46.0.4 yerel metadata uygun onaylı runtime değildir. 10 statik crypto importu 5 app dosyasında Ed25519/InvalidSignature; ulaşılabilirlik veya bağımsız VEX kararı değildir.
- R9 FastAPI 0.163.2 patch candidate ve CPython runtime güvenlik durumu ayrı kapılar. Dar onaylı crypto-only D0 ortamı mümkünse API20 kurulumu gereksiz yere engellemez; kapsam sahibi belirler, onaysız import yok.
- Native lock Sharp 0.35.5/libvips 1.3.4; önceki 0.35.6/1.3.5/Expat 2.11.0 adayı [CVE-2026-137992](https://security-tracker.debian.org/tracker/CVE-2026-137992) nedeniyle otomatik güvenli sayılmaz. CVE-2026-137951 build koşulu ve lisans/notice ayrıca. Yeni lock gerektiğinde hem aday hem kanonik referans sürümlü uzlaştırılır; orijinal hash korunur.

## Teslimat
AIOS_REV40_REVIEW_ONLY_594.zip SHA256 a8ea8634e0084c198afe346c4c31ea2adfd55862cfeba67cde2f3aa24944bab3; local review only, exact remote repo tree değildir. Kanonik tam ZIP Rev39 değişmedi. Kaynak/manifest gerçek güncellemesi yalnız mevcut aday dalında, canonical test + manifest; normal revert. Kabul/ordinal/genel ağırlıklı ilerleme değişmedi. Main/PROD/CI/gerçek IAM, PostgreSQL COMMIT, sağlayıcı/harcama/IV açılmadı. H01'den yeni CEO kararı gerekmiyor; gerekli teknik/bağımsız kararlar kendi sahiplerinde. 
