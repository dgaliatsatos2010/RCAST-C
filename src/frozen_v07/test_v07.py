"""Software tests on SYNTHETIC fixtures only; no external clinical validation."""
from pathlib import Path
import csv,tempfile,subprocess,sys
import numpy as np
from evaluate_rcast_v07 import load_aggregates,split,metrics,quantile,run
from prepare_eicu_v07 import aggregate,stratum_of

STRATA=['Female <55','Female >=55','Male <55','Male >=55']

def test_preparation():
    with tempfile.TemporaryDirectory() as t:
        pt=Path(t)/'patient.csv'
        fields=['patientunitstayid','uniquepid','hospitalid','age','gender','hospitaldischargestatus']
        rows=[
            ['1','a','10','42','Female','Alive'],
            ['2','a','10','42','Female','Expired'],  # same person, canonical surrogate 1 used
            ['3','b','10','>89','Male','Expired'],
            ['4','c','11','63','Female','Alive'],
            ['5','c','10','63','Female','Alive'], # cross-centre patient excluded
            ['6','d','11','not recorded','Male','Alive']]
        with pt.open('w',newline='') as f:
            w=csv.writer(f);w.writerow(fields);w.writerows(rows)
        s=aggregate(pt,Path(t)/'out',min_site=2,min_stratum=0,max_exclusion=1.)
        assert s['total_unique_person_ids']==4
        assert s['cross_hospital_patients_excluded']==1
        assert stratum_of(dict(age='>89',gender='Male'))=='Male >=55'

def test_no_holdout_leakage():
    rng=np.random.default_rng(117)
    sites={}
    for i in range(64):
        n=np.array([55,85,65,100],dtype=float)
        y=rng.binomial(n.astype(int),[.12,.28,.19,.36]).astype(float)
        sites[f'S{i:03d}']=(n,y)
    fit,cal,test=split(sites)
    assert len(fit)==32 and len(cal)==16 and len(test)==16
    r1,q1=metrics({k:sites[k] for k in fit},{k:sites[k] for k in cal},{k:sites[k] for k in test})
    changed={k:(n.copy(),np.zeros_like(y)) for k,(n,y) in ((k,sites[k]) for k in test)}
    r2,q2=metrics({k:sites[k] for k in fit},{k:sites[k] for k in cal},changed)
    assert q1==q2
    assert len(r1)==48
    for a,b in zip(r1,r2):
        for field in ('site','method','prediction','interval_lower','interval_upper','approve','nearest_l1','calibration_quantile'):
            assert a[field]==b[field],(field,a[field],b[field])
    assert quantile([.1,.2,.3,.4,.5],.1)==float('inf')
    with tempfile.TemporaryDirectory() as t:
        inp=Path(t)/'aggregates.csv';fields=['site','stratum','n','positive']
        with inp.open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
            for k,(n,y) in sites.items():
                for j,s in enumerate(STRATA):
                    w.writerow(dict(site=k,stratum=s,n=int(n[j]),positive=int(y[j])))
        manifest=run(inp,Path(t)/'out')
        assert manifest['gate'].startswith('ELIGIBLE')
        assert (Path(t)/'out'/'v07_summary_LOCAL.csv').is_file()
        sparse={k:sites[k] for k in list(sites)[:20]}
        sparseinp=Path(t)/'sparse.csv'
        with sparseinp.open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
            for k,(n,y) in sparse.items():
                for j,s in enumerate(STRATA):
                    w.writerow(dict(site=k,stratum=s,n=int(n[j]),positive=int(y[j])))
        fail=run(sparseinp,Path(t)/'screen_only')
        assert fail['gate'].startswith('INSUFFICIENT')
        assert not (Path(t)/'screen_only'/'v07_test_results_LOCAL.csv').exists()
    return len(sites),len(fit),len(cal),len(test)

if __name__=='__main__':
    test_preparation()
    print('PASS: dedup, cross-hospital exclusion and age >89 stratification')
    sites,nfit,ncal,ntest=test_no_holdout_leakage()
    print(f'PASS: {sites} SYNTHETIC sites; fit {nfit}, calibration {ncal}, test {ntest}')
    print('PASS: perturbing all holdout outcomes does not alter predictions, intervals, or approvals')
    print('PASS: 90% conformal finite-rank gate and insufficient-hospital protection')
