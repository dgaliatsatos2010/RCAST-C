#!/usr/bin/env python3
"""RCAST v0.7 two-stage external evaluation.

1. Custodian runs `split` on local aggregated count file, stores *outcomes* privately.
2. Analyst receives fit_cal_labels.csv + target_composition_only.csv + manifest;
   runs `seal` and returns predictions.json.
3. Custodian verifies sealed predictions, then releases outcomes for `score`.

IMPORTANT: procedural lockbox requires different access permissions/people;
writing all files in one accessible directory DOES NOT produce true independent blinding.
No new real patients are shipped in this package.
"""
from pathlib import Path
import argparse, csv, hashlib, json
import numpy as np
from evaluate_rcast_v07 import load_aggregates,split,estimate,quantile,ALPHA,DELTA,GUARD_L1,STRATA,binomial_one_sided_upper

REQUIRED=['site','stratum','n','positive']

def hashfile(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write_csv(path,records,cols):
    with Path(path).open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(records)
def read_csv(path):
    with open(path,newline='',encoding='utf8') as f:return list(csv.DictReader(f))

def stage_split(aggregates,out_dir):
    # Operated by data custodian only. Must be completed before analyst has access.
    sites=load_aggregates(aggregates)
    a,b,c=split(sites)
    if len(sites)<60 or len(b)<15 or len(c)<15:
        raise ValueError(f'Predeclared primary study gate failed: eligible sites={len(sites)}, calibration={len(b)}, holdout={len(c)}')
    d=Path(out_dir);d.mkdir(parents=True,exist_ok=True)
    fit=[];cov=[];hidden=[]
    for group,keys in [('fit',a),('calibration',b),('test',c)]:
        for k in keys:
            n,y=sites[k]
            for i,s in enumerate(STRATA):
                if group=='test':
                    cov.append(dict(site=k,stratum=s,n=int(n[i])))
                    hidden.append(dict(site=k,stratum=s,positive=int(y[i])))
                else:fit.append(dict(site=k,stratum=s,n=int(n[i]),positive=int(y[i])))
    f=d/'v07_fit_cal_labels.csv';t=d/'v07_target_composition_only.csv';priv=d/'v07_TEST_OUTCOMES_PRIVATE.csv'
    write_csv(f,fit,REQUIRED);write_csv(t,cov,['site','stratum','n']);write_csv(priv,hidden,['site','stratum','positive'])
    manifest=dict(version='RCAST v0.7',study='eICU mortality transport: NEW clinical domain',
      conditions='target labels unseen during model fit/selection and sealing',
      source_aggregate_sha256=hashfile(aggregates),fit_sites=a,calibration_sites=b,test_sites=c,
      fit_cal_sha256=hashfile(f),target_composition_sha256=hashfile(t),
      PRIVATE_holdout_sha256=hashfile(priv),alpha=ALPHA,tolerance=DELTA,l1_guard=GUARD_L1,
      warning='This is NOT external prospective registration. Holdout requires custodian access control.')
    (d/'v07_partition_manifest.json').write_text(json.dumps(manifest,indent=2))
    return manifest

def stage_seal(split_dir,out):
    d=Path(split_dir);out=Path(out)
    m=json.loads((d/'v07_partition_manifest.json').read_text())
    f=d/'v07_fit_cal_labels.csv';cov=d/'v07_target_composition_only.csv'
    if hashfile(f)!=m['fit_cal_sha256'] or hashfile(cov)!=m['target_composition_sha256']:
        raise ValueError('Source or covariate files modified after partitioning')
    labelled=load_aggregates(f)
    fitkeys=m['fit_sites'];calkeys=m['calibration_sites']
    if set(labelled)!=(set(fitkeys)|set(calkeys)):raise ValueError('Site mismatch in fit/cal')
    sources=[labelled[k] for k in fitkeys]
    site_pred_cal={k:estimate(sources,labelled[k][0]) for k in calkeys}
    scores={method:[abs(labelled[k][1].sum()/labelled[k][0].sum()-site_pred_cal[k][method][0])/site_pred_cal[k][method][1]
        for k in calkeys] for method in ('Pooled','Median','RCAST-C')}
    qhat={k:quantile(v,ALPHA) for k,v in scores.items()}
    by_site={}
    for r in read_csv(cov):
        k=r['site'];s=r['stratum']
        if s not in STRATA or s in by_site.setdefault(k,{}):raise ValueError('Duplicate or invalid site/stratum')
        by_site[k][s]=int(r['n'])
    if set(by_site)!=set(m['test_sites']):raise ValueError('Test site list mismatch')
    rows=[]
    for k in m['test_sites']:
        site=by_site[k]
        if set(site)!=set(STRATA):raise ValueError('Missing target demographic group')
        n=np.array([site[s] for s in STRATA],dtype=float)
        pred=estimate(sources,n)
        for method in ('Pooled','Median','RCAST-C'):
            p,scale=pred[method];radius=qhat[method]*scale
            lo=max(0,p-radius) if np.isfinite(radius) else 0.
            hi=min(1,p+radius) if np.isfinite(radius) else 1.
            approve=(max(p-lo,hi-p)<=DELTA+1e-12)
            if method=='RCAST-C':approve=approve and pred['nearest_l1']<=GUARD_L1
            rows.append(dict(site=k,method=method,prediction=p,interval_lo=lo,interval_hi=hi,
                        nearest_l1=pred['nearest_l1'],authorize=int(approve),N=int(n.sum())))
    sealed=dict(stage='Predictions sealed BEFORE test outcomes',partition_manifest_sha256=hashfile(d/'v07_partition_manifest.json'),
       fit_cal_sha256=hashfile(f),target_composition_sha256=hashfile(cov),
       holdout_commitment_sha256=m['PRIVATE_holdout_sha256'],qhat=qhat,rows=rows)
    out.write_text(json.dumps(sealed,indent=2));return sealed

def stage_score(split_dir,sealed_path,out_dir):
    d=Path(split_dir);out=Path(out_dir);out.mkdir(parents=True,exist_ok=True)
    m=json.loads((d/'v07_partition_manifest.json').read_text());sealed=json.loads(Path(sealed_path).read_text())
    if hashfile(d/'v07_partition_manifest.json')!=sealed['partition_manifest_sha256']:
        raise ValueError('Protocol manifest altered after predictions were sealed')
    labels=d/'v07_TEST_OUTCOMES_PRIVATE.csv'
    if hashfile(labels)!=sealed['holdout_commitment_sha256']:
        raise ValueError('Holdout outcomes differ from pre-seal cryptographic commitment')
    y={}
    for r in read_csv(labels):
        if (r['site'],r['stratum']) in y:raise ValueError('Duplicate test label stratum')
        y[(r['site'],r['stratum'])]=int(r['positive'])
    if len(y)!=4*len(m['test_sites']):raise ValueError('Incomplete holdout outcome table')
    n_by_group={(r['site'],r['stratum']):int(r['n']) for r in read_csv(d/'v07_target_composition_only.csv')}
    if set(n_by_group)!=set(y) or any(not (0<=y[k]<=n_by_group[k]) for k in y):
        raise ValueError('Holdout outcome counts invalid against frozen composition')
    summary=[];outrows=[]
    for record in sealed['rows']:
        k=record['site'];n=record['N'];pos=sum(y[(k,s)] for s in STRATA);obs=pos/n
        gap=abs(obs-record['prediction']);approve=bool(record['authorize'])
        outrows.append({**record, 'observed':obs,'error_pp':100*gap,
                        'covered':int(record['interval_lo']<=obs<=record['interval_hi']),
                        'false_approve':int(approve and gap>DELTA+1e-12),
                        'false_abstain':int((not approve) and gap<=DELTA+1e-12)})
    for method in ('Pooled','Median','RCAST-C'):
        rr=[x for x in outrows if x['method']==method];k=sum(x['false_approve'] for x in rr);n=len(rr)
        false_abstain=sum(x['false_abstain'] for x in rr)
        summary.append(dict(method=method,test_sites=n,coverage=sum(x['covered'] for x in rr)/n,
            authorized=sum(x['authorize'] for x in rr),false_authorized=k,
            false_abstain=false_abstain,site_error_MAE_pp=float(np.mean([x['error_pp'] for x in rr])),
            false_authorization_upper95=binomial_one_sided_upper(k,n),
            site_loss_c3=(3*k+false_abstain)/n))
    reference=[r for r in outrows if r['method']=='Median']
    num_safe=sum(x['error_pp']<=100*DELTA+1e-12 for x in reference)
    num_unsafe=len(reference)-num_safe
    summary.extend([dict(method='Always abstain',test_sites=len(reference),authorized=0,false_authorized=0,false_abstain=num_safe,site_loss_c3=num_safe/len(reference)),
        dict(method='Always accept with Median',test_sites=len(reference),authorized=len(reference),false_authorized=num_unsafe,false_abstain=0,site_loss_c3=3*num_unsafe/len(reference))])
    write_csv(out/'v07_scored_sites_LOCAL.csv',outrows,list(outrows[0]))
    cols=sorted(set().union(*(r.keys() for r in summary)))
    write_csv(out/'v07_scored_summary_LOCAL.csv',summary,cols)
    (out/'v07_evaluation_provenance.json').write_text(json.dumps(dict(
      seal_sha256=hashfile(sealed_path),partition_manifest_sha256=hashfile(d/'v07_partition_manifest.json'),
      interpretation='Site-level descriptive external results; exchangeability required for marginal coverage; no certified site-specific safety',
      synthetic_or_real='Depends on input; independently audit real data provenance before reporting.'),indent=2))
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser();sp=p.add_subparsers(dest='stage',required=True)
    a=sp.add_parser('split');a.add_argument('--aggregates',required=True);a.add_argument('--out',required=True)
    a=sp.add_parser('seal');a.add_argument('--split-dir',required=True);a.add_argument('--out',required=True)
    a=sp.add_parser('score');a.add_argument('--split-dir',required=True);a.add_argument('--sealed',required=True);a.add_argument('--out',required=True)
    x=p.parse_args()
    if x.stage=='split':r=stage_split(x.aggregates,x.out)
    elif x.stage=='seal':r=stage_seal(x.split_dir,x.out)
    else:r=stage_score(x.split_dir,x.sealed,x.out)
    print(json.dumps(r,indent=2))
