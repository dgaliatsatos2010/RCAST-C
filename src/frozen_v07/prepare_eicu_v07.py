#!/usr/bin/env python3
"""RCAST v0.7 local-only eICU-CRD preprocessing.

Input: credentialed or demo eICU patient.csv or patient.csv.gz, never upload raw data.
Output: site-stratum AGGREGATE counts and diagnostics, kept local pending DUA.
This script neither downloads data nor publishes aggregates. Author must assess DUA.

Prespecified outcome: hospitaldischargestatus == 'Expired' (not CAD).
Strata: female/male x under 55 / 55+; ages >89 treated as 55+.
Unit: one canonical patient record per uniquePid, excluding cross-hospital IDs.
"""
import argparse, csv, gzip, hashlib, json
from collections import defaultdict
from pathlib import Path

STRATA=['Female <55','Female >=55','Male <55','Male >=55']
NEEDED=['patientunitstayid','uniquepid','hospitalid','age','gender','hospitaldischargestatus']

def read_rows(path):
    op=gzip.open if str(path).endswith('.gz') else open
    with op(path,'rt',encoding='utf8',newline='') as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or any(c not in reader.fieldnames for c in NEEDED):
            raise ValueError(f'Missing required columns; required: {NEEDED}')
        yield from reader

def stratum_of(r):
    gender=r.get('gender','').strip().lower()
    if gender not in ('male','female'):return None
    raw=r.get('age','').strip()
    if raw in ('>89','> 89'):
        age=90
    else:
        try:age=float(raw)
        except (ValueError,TypeError):return None
    if not (18<=age<=120):return None
    return ('Female' if gender=='female' else 'Male')+(' <55' if age<55 else ' >=55')

def _sort_key(r):
    # deterministic surrogate-ID choice, NOT a chronological first admission
    v=r.get('patientunitstayid','').strip()
    try:return (0,int(v))
    except ValueError:return (1,v)

def aggregate(patient_file, out_dir, min_site=200, min_stratum=20,max_exclusion=.05):
    out_dir=Path(out_dir);out_dir.mkdir(parents=True,exist_ok=True)
    # Gather person-level data in memory only, no person-level output written.
    by_person=defaultdict(list)
    for r in read_rows(patient_file):
        person=r['uniquepid'].strip();hospital=r['hospitalid'].strip()
        if not person or not hospital:continue
        by_person[person].append(r)
    if not by_person:raise ValueError('No patients with identifiers and hospital ID')
    persons_at_multiple_sites=0
    per_site=defaultdict(list)
    for person,records in by_person.items():
        hosps={r['hospitalid'].strip() for r in records}
        if len(hosps)>1:
            persons_at_multiple_sites+=1
            continue
        record=min(records,key=_sort_key)
        per_site[next(iter(hosps))].append(record)
    audit=[];data=[]
    for site,recs in sorted(per_site.items(),key=lambda kv:kv[0]):
        counts={s:[0,0] for s in STRATA}
        for r in recs:
            group=stratum_of(r)
            status=r.get('hospitaldischargestatus','').strip().lower()
            if group is None or status not in ('alive','expired'):continue
            counts[group][0]+=1
            counts[group][1]+=(status=='expired')
        raw_n=len(recs);valid_n=sum(x[0] for x in counts.values())
        miss=raw_n-valid_n
        missrate=miss/raw_n if raw_n else 1
        eligible=valid_n>=min_site and min(x[0] for x in counts.values())>=min_stratum and missrate<max_exclusion
        audit.append(dict(site=site,unique_patients=raw_n,valid=valid_n,excluded=miss,
                          excluded_fraction=round(missrate,6),smallest_stratum=min(x[0] for x in counts.values()),
                          eligible=int(eligible),reason=('eligible' if eligible else 'n/stratum/missingness threshold')))
        if eligible:
            for s,(n,pos) in counts.items():data.append(dict(site=site,stratum=s,n=n,positive=pos))
    with (out_dir/'eicu_site_eligibility_LOCAL.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(audit[0].keys()));w.writeheader();w.writerows(audit)
    if data:
        with (out_dir/'eicu_eligible_site_strata_LOCAL.csv').open('w',newline='',encoding='utf8') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0].keys()));w.writeheader();w.writerows(data)
    summary=dict(dataset='eICU-CRD patient table',total_unique_person_ids=len(by_person),
        cross_hospital_patients_excluded=persons_at_multiple_sites,
        sites_seen=len(per_site),eligible_sites=sum(x['eligible'] for x in audit),
        eligible_patients=sum(x['n'] for x in data),
        outcome='hospital mortality (Expired)',unit='unique person (surrogate-ID canonical record)',
        classification='LOCAL RESTRICTED analysis — do not distribute until data-use terms verified',
        full_data_sha256=hashlib.sha256(Path(patient_file).read_bytes()).hexdigest(),
        protocol_thresholds=dict(min_site=min_site,min_stratum=min_stratum,max_exclusion=max_exclusion))
    (out_dir/'eicu_local_audit.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--patient',required=True);p.add_argument('--out',required=True)
    a=p.parse_args();print(json.dumps(aggregate(a.patient,a.out),indent=2))
