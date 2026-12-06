# Windows local verification, 2026-12-07

Pinned product 3ee809241c8649c57c3e54939e35bb715cd4e092. Product manifest 588/588 bytes and SHA-256 matched. INT-E06 catalog paths 3/3 matched blob and SHA-256. The original seven synthetic draft checks passed after staging the pinned JSON fixtures and using the catalog compile flags. The initial staging attempts failed on compiler flags and an unstaged fixture. No product source changes.

CPython 3.13.17 x64 raw runtime output is attached, alongside the prior physical file hashes and signatures. Original NuGet archive SHA-256 was not remeasured.

Signed regression 0/159 NOT_RUN. Native build and Chromium NOT_RUN. No package-lock.json in the pinned commit. The previous local lock selects Sharp 0.35.5 and libvips 8.18.7, distinct from the CL-05 reviewed Windows baseline. PostgreSQL bootstrap and RLS NOT_RUN due to unresolved A3-A7 and missing immutable approved DEV lock. Full product build NOT_RUN.
