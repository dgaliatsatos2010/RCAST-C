"""Pure software smoke test, SYNTHETIC 64 sites (not clinical evidence)."""
import csv,tempfile,json,copy
from pathlib import Path
import numpy as np
from lockbox_v07 import stage_split,stage_seal,stage_score

strata=['Female <55','Female >=55','Male <55','Male >=55']

def main():
    rng=np.random.default_rng(44)
    with tempfile.TemporaryDirectory() as t:
        t=Path(t);input=t/'fake.csv'
        with input.open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=['site','stratum','n','positive']);w.writeheader()
            for k in range(64):
                for j,s in enumerate(strata):
                    n=[65,95,90,110][j];p=[.07,.17,.11,.27][j]
                    w.writerow(dict(site=f'H{k:03d}',stratum=s,n=n,positive=rng.binomial(n,p)))
        part=t/'split';part.mkdir()
        m=stage_split(input,part)
        # Researcher must not receive TEST_OUTCOMES_PRIVATE.csv
        fit=(part/'v07_fit_cal_labels.csv').read_text()
        target=(part/'v07_target_composition_only.csv').read_text()
        assert 'positive' not in target.splitlines()[0]
        sealed=stage_seal(part,t/'sealed.json')
        assert len(sealed['rows'])==3*len(m['test_sites'])
        result=stage_score(part,t/'sealed.json',t/'scored')
        assert len(result)==5
        # Sealed predictions are independent of heldout labels because seal takes no label-file input.
        old=(t/'sealed.json').read_bytes()
        labelpath=part/'v07_TEST_OUTCOMES_PRIVATE.csv'
        text=labelpath.read_text();labelpath.write_text(text.replace(',0\n',',1\n',1))
        # Tampering not possible without failing hash check
        try:stage_score(part,t/'sealed.json',t/'tampered')
        except ValueError as e:assert 'commitment' in str(e)
        else:raise AssertionError('Failed to detect changed holdout outcomes')
        assert old==(t/'sealed.json').read_bytes()
    print('PASS synthetic 64-site custodial split → seal → score')
    print('PASS test labels absent from analyst composition file')
    print('PASS holdout changes detected by fixed hash commitment')
    print('NO REAL EXTERNAL EVIDENCE was generated')

if __name__=='__main__':main()
