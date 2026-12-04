# CL-02 Windows native build completion — 2026-12-04

Status: verified local Windows x64 development build. Central record: `637b1df8221ed99c7e69ab3bd049766386e88a0e`. This evidence supersedes the build HOLD in [the prior resume report](windows-native-build-resume-20261204.md) within CL-02 development scope.

## OpenSSL 4.0.4

- The prior report transcribed a 63-character log digest. The raw failed `openssl-build.log` SHA-256 is `82439dce944a4c0c16adaab8234dedfdd17427bd4feb3a3ff453924812b0d083`.
- The Windows Makefile template passed `INSTALL_PROGRAMS` through `quotify1`, doubling the target path separator. NMAKE saw `"apps\\openssl.exe"` as a prerequisite while the explicit rule used `apps\openssl.exe`. A dependency-only query with the locked NMAKE reproduced `U1073` with the doubled separator and resolved the rule with one separator. `U1077` propagated the child failure. PDB warnings did not stop the linker.
- The isolated copy kept quotes and a single separator for `INSTALL_PROGRAMS`. The actual `apps\openssl.exe` target, `nmake all`, `install_sw`, and the installed OpenSSL version check passed.
- The first upstream test run could not start 27 recipes because the slim Perl bundle lacked the Socket native extension. The pinned publisher vendor files restored Socket, and a loopback test passed. The original `nmake test` then passed using the retained OpenSSL build. TAP reported 371 files and 4,143 tests, with 330 passing recipes and 41 skipped recipes.

## Cryptography 50.0.2 wheel

- The first offline wheel build stopped because CFFI include discovery required setuptools. The pinned setuptools 84.2.1 wheel enabled the isolated retry against the verified OpenSSL installation.
- Artifact: `cryptography-50.0.2-cp313-abi3-win_amd64.whl` (3,738,738 bytes).
- SHA-256: `4c2136373de10dfa707535fa694b107f12fa6f477bc37cc8df2fe15894ab5d97`.
- Sandbox and independent host readback matched the digest and verified 118 `RECORD` payload hashes and sizes. The wheel metadata and filename agree on `cp313-abi3-win_amd64`. PE inspection confirmed AMD64 and the `python3.dll` import, with no direct `libssl` or `libcrypto` DLL import.
- CPython 3.13.17 loaded the wheel, reported OpenSSL 4.0.4, and passed an Ed25519 sign/verify check. The legacy provider emitted a load warning. Legacy algorithm availability remains unverified.

## Evidence scope

The 20-entry local evidence manifest, `CL02-SHA256SUMS.txt`, passed readback. Its SHA-256 is `2e83562b33e83d46f97085d23b12eced257d11adae14f60435c9e75b130e9186`. The disk guard remained enabled. Historical checkpoint and lock evidence were preserved. This is a local development evidence record. Release authorization and independent product acceptance remain separate.
