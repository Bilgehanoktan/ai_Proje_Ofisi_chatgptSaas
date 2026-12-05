import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest
from pg_rls_diagnostic_0217 import check_profiles, result_summary, suite, git_blob, PINS

path=Path(os.environ['AICOS_CL06_TEST_ROOT'])/'scripts/run_pg_acceptance_0215.py'
assert git_blob(path.read_bytes())==PINS['scripts/run_pg_acceptance_0215.py']
spec=importlib.util.spec_from_file_location('original_runner',path)
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)

class Guards(unittest.TestCase):
    def profiles(self):return {k:dict(host='127.0.0.1',dbname='aicos_d0_rls_fresh',user='rls_'+k) for k in ('owner','a','b')}
    def test_valid(self):self.assertEqual(check_profiles(self.profiles(),runner.validate_info)[1],('127.0.0.1',5432,'aicos_d0_rls_fresh'))
    def test_role_alias(self):
        p=self.profiles();p['b']['user']=p['a']['user']
        with self.assertRaises(ValueError):check_profiles(p,runner.validate_info)
    def test_mixed_endpoints(self):
        p=self.profiles();p['b']['port']='5433'
        with self.assertRaises(ValueError):check_profiles(p,runner.validate_info)
    def test_previous_B_database_rejected(self):
        p=self.profiles();p['a']['dbname']='aicos_d0_0194_old'
        with self.assertRaises(ValueError):check_profiles(p,runner.validate_info)
    def test_remote_host_rejected(self):
        p=self.profiles();p['a']['host']='db.example.org'
        with self.assertRaises(ValueError):check_profiles(p,runner.validate_info)
    def test_override_rejected(self):
        p=self.profiles();p['a']['hostaddr']='192.0.2.1'
        with self.assertRaises(ValueError):check_profiles(p,runner.validate_info)
    def test_missing_role(self):
        p=self.profiles();del p['owner']
        with self.assertRaises(ValueError):check_profiles(p,runner.validate_info)
    def test_no_optin(self):
        p=subprocess.run([sys.executable,'-I','-B',str(Path(__file__).with_name('pg_rls_diagnostic_0217.py')),'--root','/tmp/no-source-needed'],capture_output=True,text=True)
        self.assertEqual(p.returncode,2);self.assertIn('HOLD',p.stdout)
    def test_empty_result_never_passes(self):
        r=result_summary(unittest.TestResult());self.assertEqual(r['status'],'HOLD');self.assertEqual(r['product_rls'],'NOT_RUN')

if __name__=='__main__':unittest.main()
