# NEXT TASKS — v1.4 | 07.12.2026

Source: GOAL_INTEGRATION.json (141 stable IDs + 11 technical subactions; no new acceptance denominator). READY only permits the action's stated scope. Gate closure is separate. No active lease has been verified. Re-read live HEAD, owner, path and proof before write/test. Read-only groups do not authorize parallel writers.

| Rank | ID | Priority | Scope | Next action |
|---:|---|---|---|---|
| 1 | CL02:REVIEW | P0 | Salt okunur inceleme; gerçek kapı kapanmaz | Signed runtime lock: mevcut CPython nupkg, loaded DLL, wheel/RECORD ve native advisory/notice eksiklerini exact kanıtla karşılaştır; lock onayı verme. |
| 2 | CL06:REVIEW | P0 | Salt okunur inceleme; gerçek kapı kapanmaz | Güncellenmiş PG image OCI digest, installed inventory, residual advisory/license ve Go/gosu/client trace kanıtlarını incele; eksik fiziksel kanıtı ayır. |
| 3 | CL05:REVIEW | P0 | Salt okunur inceleme; gerçek kapı kapanmaz | Mevcut Cargo-C/MXE frozen tree, Sharp/libvips hedef artefakt, dört yama ve SRI/notice kanıtı; native lock için kalan disposition. |
| 4 | E05-10 | P0 | Statik kaynak incelemesi; ürün HOLD korunur | Mevcut aynı veri kaynağı/scope/readback farkını incele; yalnız salt okunur kaynak/owner/bağımlılık incelemesi, canlı bağ veya yazma yok. |
| 5 | CL03/04:ROSTER | P0 | Salt okunur inceleme; gerçek kapı kapanmaz | 88/159 özgün kimlikten kalan 71 kimliği tarihsel kanıttan ara; 105 statik yöntemi özgün roster sayma. |
| 6 | CL01:REVIEW | P0 | Salt okunur inceleme; gerçek kapı kapanmaz | Önceki toolchain/MSVC/CFFI smoke kanıtından yalnız residual provenance ve lock uyumu incele. |
| 7 | E07-10 | P1 | Statik kaynak incelemesi; ürün HOLD korunur | Mevcut ekranın yetkili live bağını incele; yalnız salt okunur kaynak/owner/bağımlılık incelemesi, canlı bağ veya yazma yok. |
| 8 | E07-11 | P1 | Statik kaynak incelemesi; ürün HOLD korunur | Gerçek DAG/plan read model farkı; yalnız salt okunur kaynak/owner/bağımlılık incelemesi, canlı bağ veya yazma yok. |
| 9 | E07-12 | P1 | Statik kaynak incelemesi; ürün HOLD korunur | Yetkili hiyerarşi ve revision bağlantısı; yalnız salt okunur kaynak/owner/bağımlılık incelemesi, canlı bağ veya yazma yok. |
| 10 | E07-13 | P1 | Statik kaynak incelemesi; ürün HOLD korunur | Rol/atama/capability ortak veri kaynağı; yalnız salt okunur kaynak/owner/bağımlılık incelemesi, canlı bağ veya yazma yok. |
| 11 | E07-14 | P1 | Statik kaynak incelemesi; ürün HOLD korunur | Catalog/profile/cost gerçek bağları; yalnız salt okunur kaynak/owner/bağımlılık incelemesi, canlı bağ veya yazma yok. |
| 12 | E07-15 | P1 | Statik kaynak incelemesi; ürün HOLD korunur | Version/permission read model; yalnız salt okunur kaynak/owner/bağımlılık incelemesi, canlı bağ veya yazma yok. |
| 13 | E07-16 | P1 | Statik kaynak incelemesi; ürün HOLD korunur | Limit, reservation ve cost görünümü; yalnız salt okunur kaynak/owner/bağımlılık incelemesi, canlı bağ veya yazma yok. |
| 14 | E07-17 | P1 | Statik kaynak incelemesi; ürün HOLD korunur | Audit ve ayrı karar görünümü; yalnız salt okunur kaynak/owner/bağımlılık incelemesi, canlı bağ veya yazma yok. |

## Snapshot counts
- READY: 14
- IN_PROGRESS: 0
- PARTIAL: 0
- BLOCKED: 95
- HOLD: 12
- DONE: 5
- NOT_RUN: 0
- PLANNED: 26

## Critical path
0. Zorunlu teknik engeller — CL02 / CL05 / CL06: A10/B2/C1 ve PG/W8 kapıları
1. IAM / ORG / WorkType — T02 / T03: Gerçek yetki, issuer, Project/WorkType
2. T1 / PostgreSQL — T04: Korumalı COMMIT / readback
3. CEO görev gönderimi — T05: POST + same-ID GET
4. Orchestrator / DAG — T06: Plan ve task ordering
5. Agent Runtime — T07: Ayrı admission/grant/lease/budget
6. Model / Skill / Memory — T08: Yetkili yürütme
7. Sonuç / QA / IV — T09 / T10: Kalıcı sonuç; bağımsız QA/IV/H01
8. CEO / Office — T11: Gerçek projection; kaynak paralel
9. W8 / bütünleşik kabul — T12 / CL07: Preflight → C07 → C08 → C05

## Scope and regeneration
- `node scripts/governance/derive_next_tasks.cjs progress/GOAL_INTEGRATION.json` recalculates queue order from task/gate data. No background work; source/authority proof remains external to this helper.
- Excel/CSV views are snapshots generated from the same master JSON; source changes require refresh. Existing free-text dependencies remain authoritative until exact edges are reviewed. Partial dependency mappings never allow gated product execution.
- 11/11 queue checks passed; product tests 0; no product code/metrics changed. Normal governance revert restores previous catalog.

## Export ve yenileme

- `node scripts/governance/derive_next_tasks.cjs progress/GOAL_INTEGRATION.json --views` 12 görünümü yeniden hesaplar.
- `python scripts/governance/export_next_tasks.py progress/GOAL_INTEGRATION.json --csv-dir export` (Node + Python standard library).
- `python scripts/governance/export_next_tasks.py progress/GOAL_INTEGRATION.json --xlsx AIOS_NEXT_TASKS.xlsx` (Node + artifact_tool authoring environment; no product dependency).
- Gate-review ilişkileri yalnız bilgi; review DONE ilgili gate'i açmaz. Scoped D0 DONE gerçek ürün bağımlılığını karşılamaz. Gerçek ürün yazma READY yok.
- Tam XLSX gerçek master ile yerel koşum NOT_RUN; 12 view structures and derivation validated in connector context. No product acceptance credit.
