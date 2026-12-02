# Run only in an isolated exact-source checkout with candidate files overlaid.
import sys, pathlib, unittest, importlib.abc
root = pathlib.Path(sys.argv[1]).resolve()
sys.path[:0] = [str(root),str(root/'tests')]
class Deny(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'cryptography','psycopg','psycopg2','fastapi','httpx','requests','uvicorn'}:
            raise ImportError('external dependency blocked: '+fullname)
sys.meta_path.insert(0,Deny())
suites=['test_retained_history_0201','test_retained_snapshot_0201','test_plan_history_review_0199','test_history_readback_0198','test_postgres_snapshot_0200']
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(suites))
sys.exit(not result.wasSuccessful())
