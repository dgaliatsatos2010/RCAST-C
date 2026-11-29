"""Re-execute both archived hospital cohorts and compare all six output hashes."""
from pathlib import Path
import hashlib, subprocess, sys, tempfile
root=Path(__file__).resolve().parent
scorer=root/'src/frozen_v07/evaluate_rcast_v07.py'
with tempfile.TemporaryDirectory() as work:
    for cohort, file in [('primary','60_three_snapshots_site_stratum_aggregates.csv'),('sensitivity','62_at_least_one_snapshot_site_stratum_aggregates.csv')]:
        target=Path(work)/cohort
        subprocess.run([sys.executable,str(scorer),'--aggregates',str(root/'data'/file),'--out',str(target)],check=True,stdout=subprocess.DEVNULL)
        for name in ['v07_summary_LOCAL.csv','v07_test_results_LOCAL.csv','v07_screening.json']:
            digest=lambda f: hashlib.sha256(f.read_bytes()).hexdigest()
            assert digest(target/name)==digest(root/'reference'/cohort/name),(cohort,name,'byte mismatch')
            print('PASS',cohort,name,digest(target/name))
print('PASS: all six archived outputs exactly reproduced; not independent clinical validation.')
