# Rev43 native build input evidence

Governance baseline: `628645dc1beca22a7ff011322d7e9bf08f4b467e`. Evidence only. The Rev42-H review lock still has install and build authorization set to false.

| Existing input | Bytes | SHA-256 |
|---|---:|---|
| Strawberry Perl 5.42.3.1 portable Windows x64 | 304765269 | `6a081a811781c30aca51dbc036afd93092af91e3297901f02c17043795a10690` |
| NASM 3.02 Windows x64 | 641314 | `161d0bfaff53c2f9e9f3e69fd0672323ebabafd1268976a5cec11be92a19aee7` |
| CFFI 2.1.0 CPython 3.13 Windows x64 | 185717 | `8e74a6135550c4748af665b1b1118b6aab33b1fc6a16f9aff630af107c3b4512` |

All three existing files matched the supplied pins. No package was reacquired.

- **Strawberry Perl.** The portable archive matches the [publisher's digest](https://strawberryperl.com/). The archive contains 37 license or notice candidates identified by basename. The executable imports `perl542.dll`, whose PE imports include `libgcc_s_seh-1.dll` and Windows/UCRT libraries. The archive also carries a separate NASM binary with a different digest. The [Perl 5.42.3 release notes](https://perldoc.perl.org/5.45.4/perl5423delta) document the core security fixes. Bundled component security and distribution review remains open.
- **Text::Template.** No `Text/Template.pm` member was found in the Strawberry archive. [Pinned OpenSSL source](https://github.com/openssl/openssl/blob/a2ae3a4af087d911488f0cca19352cab861f1720/external/perl/Text-Template-1.56/lib/Text/Template.pm) supplies version 1.56, with a Perl license notice. Runtime module load and compatibility have not been tested.
- **NASM.** The standalone executable has SHA-256 `04ec2385879f7e1c45dbe76c4020970555de48eeb97c23f59620ede061328f51` and imports Windows/UCRT DLLs. The archive has a license candidate and [NASM identifies its license as BSD-2-Clause](https://www.nasm.us/). Independent publisher authentication of the exact Windows archive and NASM-to-MSVC smoke testing remain open.
- **CFFI.** The wheel matches the [publisher's digest](https://pypi.org/project/cffi/2.1.0/#files). The backend PYD SHA-256 is `91a8b18110a0ca95026e77b27bcaa3bcab6ecafbd22580c4fc29eac2e6e744e6`. It imports `python313.dll`, `VCRUNTIME140.dll` and Windows/UCRT DLLs. It does not import a separate libffi DLL. The [version-pinned build script](https://github.com/python-cffi/cffi/blob/v2.1.0/setup.py) selects the vendored `src/c/libffi_x86_x64` tree for MSVC x64, consistent with static linkage. The [vendored README](https://github.com/python-cffi/cffi/blob/v2.1.0/src/c/libffi_x86_x64/README) traces this tree to CPython 2.7 commit `e04e1f253ed8`; its historical release notes do not establish a modern libffi version for this wheel. The exact compiled libffi identity and its security/license disposition remain open.
- **Maturin.** Rev42-H evidence for the pinned Windows EXE is reused. The PE import list covers 20 direct DLLs and does not close the static component inventory.

No package was installed and no OpenSSL or Cryptography build was run. Independent security and applicable license decisions remain open. This record makes no product or frontend changes.
