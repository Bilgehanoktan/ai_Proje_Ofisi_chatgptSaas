# Rev47 public source integrity preflight

The public `integration/product-dev` reference was checked at `ab3b4abe193fcf122ec7f23866dbaecd54c8cc1c`. A clean detached checkout matched this exact commit. All 586 product files matched the manifest set, byte lengths and SHA-256 digests. The manifest Git blob is `b738233c2ba780bb7fc46731e64e84bc82380fea` and its SHA-256 is `f2eaf6d3df6363c41a70f82e68972d224e741a8a18ae362cc16b68742126a77b`.

The unmodified 0215 runner accepted the product manifest and all five pinned DDL inputs in preflight mode. Its recorded source count is 586 and actual PostgreSQL status is NOT_RUN in this invocation. The U3 runner still pins `27b4eb5816265d4e6e6d2458acb6220db7dd0c76`. Official C07/C08 remain gated pending source reconciliation and the corresponding reviewed dependency lock. This evidence covers public source integrity and preflight.
