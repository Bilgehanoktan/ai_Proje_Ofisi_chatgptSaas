# CL-02 Windows Sandbox resume — 2026-12-04

## Verified locally

- Rev58 inputs were staged separately on E:. Original files and prior outputs were preserved. The reviewed R3 script hash matched. The first launch attempt stopped before starting Sandbox because the new directory name did not match the runner format. A fresh directory matching the required format passed validation.
- Original input/tool and technical evidence pins passed. The 1,954 Perl ZIP members matched the pinned publisher archive. Sandbox configuration readback passed with seven mappings, network disabled and only the new E: output writable. Host disk guard remained active.
- Checkpoint copy, Python extraction, checkpoint verification, Perl recovery, tool copy and OpenSSL configure each returned 0.
- OpenSSL build returned 2 and the runner returned 2. NMAKE reported U1073 for target apps/openssl.exe and propagated U1077 from _build_inst_sw. The displayed target is normalized here. The log also contains PDB/linker warnings. The unresolved target is the observed fatal error. Root cause has not been verified.
- OpenSSL upstream tests and Cryptography wheel production/runtime/ABI/RECORD checks were not run. CL-02 remains HOLD on the OpenSSL build. CL-03/04 signed regression gate remains open.

## Local evidence SHA-256

| Item | SHA-256 |
| --- | --- |
| Recovery candidate lock | b6f619915f51b45ffd3b8bacbd1d53acd35d9587613f7aa4400cdccaa65ae6c5 |
| status.log | 1f17414ad98924a9073015606c16a10b155403d3ce1c0fca50a55a5e41d254ff |
| openssl-build.log | 82439dce944a4c0c16adaab8234defdd17427bd4feb3a3ff453924812b0d083 |
| resume-verify.log | 01f40dc63357e3a8dd7387cf9dc7ff33803d3d669662a7469521af3f0b041021 |

Raw files are retained locally. Product source and release acceptance did not change.
