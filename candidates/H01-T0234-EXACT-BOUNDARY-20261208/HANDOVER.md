# AIOS — T02/T03/T04 D0 boundary repair

Local source candidate only. Apply product.patch only on the exact recorded canonical preimages with owner review. Do not apply the IAM patch directly to the divergent A10 candidate. No live grant, WorkType publication, migration, protected COMMIT, main merge, CI or independent acceptance.

Run from backend directory: `python -B -m unittest discover -s tests -p test_t0234_exact_boundary_20261208.py -v`. Also run original command and IAM tests. See EVIDENCE.json for hashes and limitations. Full current archive unavailable; this is a scoped source patch, not a full product archive.
