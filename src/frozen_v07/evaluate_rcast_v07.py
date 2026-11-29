#!/usr/bin/env python3
"""RCAST v0.7 frozen site-level evaluation, input aggregates ONLY.

One predefined hospital split: ~50% fit, 25% calibration, 25% test.
Coverage is MARGINAL across exchangeable sites under assumptions; not conditional or causal.
Outputs are descriptive, NOT independent proof of superiority if data previously inspected.
Do not choose/tune thresholds after examining test outcomes.
"""
import argparse, csv, json, hashlib, math
from collections import defaultdict
from pathlib import Path
import numpy as np
from scipy.stats import beta

STRATA=['Female <55','Female >=55','Male <55','Male >=55']
SEED='rcast-v0.7-frozen-site-partition-2026-10-12'
ALPHA=.10;DELTA=.10;GUARD_L1=.10

def load_aggregates(path):
    sites=defaultdict(dict)
    with open(path,encoding='utf8',newline='') as f:
        for r in csv.DictReader(f):
            k=str(r['site']).strip();s=r['stratum'].strip();n=int(r['n']);y=int(r['positive'])
            if not (n>=20 and 0<=y<=n) or s not in STRATA or s in sites[k]:
                raise ValueError('Invalid stratum/count/duplicate '+str((k,s,n,y)))
            sites[k][s]=(n,y)
    out={}
    for k,d in sites.items():
        if set(d)!=set(STRATA):raise ValueError(f'Site {k} missing age-sex groups')
        n=np.array([d[s][0] for s in STRATA],dtype=float)
        y=np.array([d[s][1] for s in STRATA],dtype=float)
        if n.sum()<200:raise ValueError('Site too small '+k)
        out[k]=(n,y)
    return out

def split(sites):
    # Site keys only, never patient or outcome values
    order=sorted(sites,key=lambda s:hashlib.sha256((SEED+'|'+str(s)).encode()).hexdigest())
    m=len(order)
    nfit=m//2;ncal=(m-nfit)//2
    return order[:nfit],order[nfit:nfit+ncal],order[nfit+ncal:]

def estimate(sources,target_n):
    q=target_n/target_n.sum()
    ns=np.stack([n for n,y in sources]);ys=np.stack([y for n,y in sources])
    risks=ys/ns
    site_preds=risks@q
    p_pool=float(q@(ys.sum(0)/ns.sum(0)))
    p_median=float(q@np.median(risks,axis=0))
    scale=.05+float(np.ptp(site_preds))
    nearest=min(float(np.abs(q-n/n.sum()).sum()) for n,y in sources)
    return {'Pooled':(p_pool,1.),'Median':(p_median,1.),
            'RCAST-C':(p_median,scale),'nearest_l1':nearest}

def quantile(scores,alpha=ALPHA):
    m=len(scores);rank=math.ceil((m+1)*(1-alpha)-1e-12)
    return float(np.sort(scores)[rank-1]) if rank<=m else float('inf')

def metrics(fit_sites,cal_sites,test_sites,alpha=ALPHA,tol=DELTA):
    fit=list(fit_sites.values())
    preds_cal={k:estimate(fit,n) for k,(n,y) in cal_sites.items()}
    qs={}
    for method in ('Pooled','Median','RCAST-C'):
        qs[method]=quantile([abs(y.sum()/n.sum()-preds_cal[k][method][0])/preds_cal[k][method][1]
                             for k,(n,y) in cal_sites.items()],alpha)
    rows=[]
    for k,(n,y) in test_sites.items():
        pred=estimate(fit,n);obs=float(y.sum()/n.sum())
        for method in ('Pooled','Median','RCAST-C'):
            point,scale=pred[method];rad=qs[method]*scale
            lo=max(0.,point-rad) if np.isfinite(rad) else 0.
            hi=min(1.,point+rad) if np.isfinite(rad) else 1.
            auth=(max(point-lo,hi-point)<=tol+1e-12)
            if method=='RCAST-C':auth=auth and pred['nearest_l1']<=GUARD_L1
            rows.append(dict(site=k,method=method,observed=obs,prediction=point,
                 abs_error_pp=100*abs(obs-point),interval_lower=lo,interval_upper=hi,
                 interval_width_pp=100*(hi-lo),covered=int(lo<=obs<=hi),
                 approve=int(auth),false_approve=int(auth and abs(obs-point)>tol+1e-12),
                 false_abstain=int((not auth) and abs(obs-point)<=tol+1e-12),
                 nearest_l1=pred['nearest_l1'],calibration_quantile=qs[method]))
    return rows,qs

def binomial_one_sided_upper(k,n,level=.95):
    if n==0:return None
    if k==n:return 1.
    return float(beta.ppf(level,k+1,n-k))

def run(input_path,out_dir):
    sites=load_aggregates(input_path);keys=sorted(sites)
    fit,cal,test=split(keys)
    out_dir=Path(out_dir);out_dir.mkdir(parents=True,exist_ok=True)
    manifest={'protocol':'RCAST v0.7 frozen prior to NEW outcomes; author sign-off pending',
      'new_dataset_caveat':'May be used once on properly authorized previously uninspected eICU cohort; NOT yet run on real external data',
      'outcome':'hospital mortality, not angiographic coronary stenosis',
      'input_sha256':hashlib.sha256(Path(input_path).read_bytes()).hexdigest(),
      'eligible_sites':len(keys),'fit_sites':fit,'calibration_sites':cal,'test_sites':test,
      'alpha':ALPHA,'tolerance_abs':DELTA,'support_l1_guard':GUARD_L1,'seed':SEED}
    # Strict primary gate requires enough independent hospitals.
    if len(keys)<60 or len(cal)<15 or len(test)<15:
        manifest['gate']='INSUFFICIENT — primary external study NOT executed'
        (out_dir/'v07_screening.json').write_text(json.dumps(manifest,indent=2))
        return manifest
    rows,qs=metrics({x:sites[x] for x in fit},{x:sites[x] for x in cal},{x:sites[x] for x in test})
    fn=out_dir/'v07_test_results_LOCAL.csv'
    with fn.open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    summaries=[]
    for method in ('Pooled','Median','RCAST-C'):
        r=[x for x in rows if x['method']==method];size=len(r);k=sum(x['false_approve'] for x in r)
        summaries.append(dict(method=method,test_sites=size,
          avg_absolute_error_pp=float(np.mean([x['abs_error_pp'] for x in r])),
          coverage=sum(x['covered'] for x in r)/size,
          authorization=sum(x['approve'] for x in r),false_authorizations=k,
          false_authorization_per_test_site=k/size,
          false_authorization_upper_95=binomial_one_sided_upper(k,size),
          false_abstentions=sum(x['false_abstain'] for x in r),
          loss_c3=(3*k+sum(x['false_abstain'] for x in r))/size))
    # Include trivial and unsafe reference policies; use same point for error comparator Median.
    med=[x for x in rows if x['method']=='Median'];bad=sum(x['abs_error_pp']>100*DELTA for x in med)
    summaries+=[dict(method='Always abstain',test_sites=len(test),authorization=0,false_authorizations=0,
                     false_abstentions=len(test)-bad,loss_c3=(len(test)-bad)/len(test)),
               dict(method='Always accept (Median point)',test_sites=len(test),authorization=len(test),
                     false_authorizations=bad,false_abstentions=0,loss_c3=3*bad/len(test))]
    with (out_dir/'v07_summary_LOCAL.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=sorted(set().union(*(x.keys() for x in summaries))));w.writeheader();w.writerows(summaries)
    manifest['gate']='ELIGIBLE FOR EXPLORATORY HELD-OUT SITE-LEVEL EVALUATION'
    manifest['calibration_quantiles']=qs
    manifest['study_limitation']='Marginal site-exchangeability required; no general transportability guarantee.'
    (out_dir/'v07_screening.json').write_text(json.dumps(manifest,indent=2))
    return manifest

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--aggregates',required=True);p.add_argument('--out',required=True)
    a=p.parse_args();print(json.dumps(run(a.aggregates,a.out),indent=2))
