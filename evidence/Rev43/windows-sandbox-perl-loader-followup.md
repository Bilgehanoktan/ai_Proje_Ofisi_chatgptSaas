# Windows Sandbox Perl loader follow-up

Date: 2026-12-02. Scope: isolated CL-01 Perl preflight.

- The network-disabled, Protected Client Windows Sandbox launcher exited 0. The Perl process exited `0xC0000135` before the script emitted module or native-library rows.
- Static PE import inspection confirmed that the staged `libgcc_s_seh-1.dll` requires `libwinpthread-1.dll`. The latter was absent from the staged guest input. This establishes a missing dependency in the input set. A successful restart has yet to establish whether it is the only loader issue.
- The official Strawberry Perl 5.42.3.1 AMD64 portable archive was acquired and verified locally. Size: 304765269 bytes. SHA-256: `6a081a811781c30aca51dbc036afd93092af91e3297901f02c17043795a10690`. The unique-member selection check did not pass. DLL selection, extraction, staging and the guest rerun are pending. [Publisher release inventory](https://github.com/StrawberryPerl/strawberryperl.com/blob/gh-pages/releases.json)
- Perl 5.42.3, pinned Text::Template 1.56, loaded-module checks, value 42 and exit 0 remain unverified together. CL-01 remains open. Native OpenSSL/Cryptography build and C07/C08 were not run.
