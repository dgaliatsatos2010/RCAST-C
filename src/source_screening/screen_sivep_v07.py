#!/usr/bin/env python3
"""Pre-specified external-data eligibility screen for public Brazil SIVEP-Gripe 2024.

Input: PUBLIC de-identified individual notification CSV/CSV.GZ (processed LOCALLY).
Output: site-level counts ONLY, eligibility JSON; never exports patient rows.

The new outcome is recorded death among hospitalized, confirmed COVID-19 SARI
notifications, NOT in-hospital mortality or angiographically confirmed CAD.

This script does not change the RCAST v0.7 predictor, stratum cutoff, random
split or selected risk thresholds. A new outcome changes the estimand and must
be disclosed, approved and preregistered before the independent test.
"""
import argparse,csv,gzip,json,hashlib,collections,sys,io
from pathlib import Path

YEAR='2024'
REQUIRED={'CO_UN_INTE','NU_IDADE_N','TP_IDADE','CS_SEXO','EVOLUCAO','HOSPITAL','CLASSI_FIN','NU_NOTIFIC'}
STRATA=['Female <55','Female >=55','Male <55','Male >=55']

def key(x):return str(x or '').strip().upper()
def sex(x):
    x=key(x)
    return {'F':'Female','M':'Male'}.get(x)
def as_int(x):
    try:
        f=float(str(x).replace(',','.'))
        return int(f) if f.is_integer() else None
    except(ValueError,TypeError):return None

def open_csv(path):
    if str(path).endswith('.gz'):
        return gzip.open(path,'rt',encoding='utf-8-sig',errors='replace',newline='')
    return open(path,'rt',encoding='utf-8-sig',errors='replace',newline='')

def screen(path,outdir):
    path=Path(path);out=Path(outdir);out.mkdir(parents=True,exist_ok=True)
    if not path.is_file():raise FileNotFoundError(path)
    sha=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1<<20),b''):sha.update(chunk)
    reasons=collections.Counter();all_hospital_sites=collections.Counter()
    groups=collections.defaultdict(lambda:collections.Counter())
    # For duplicate notification IDs, bail out rather than silently duplicating encounters.
    seen=set(); duplicate_count=0
    with open_csv(path) as f:
        header=f.readline();delimiter=';' if header.count(';')>header.count(',') else ','
        f.seek(0)
        reader=csv.DictReader(f,delimiter=delimiter)
        fields={str(c or '').strip().upper():c for c in (reader.fieldnames or [])}
        missing=REQUIRED-set(fields)
        if missing:
            raise ValueError('BLOCK: missing required columns: '+', '.join(sorted(missing))+'. NO proxy substitution for hospital CNES, especially CO_UNI_NOT.')
        for r in reader:
            reasons['all_notifications']+=1
            get=lambda k:r.get(fields[k],'')
            if key(get('HOSPITAL'))!='1':reasons['not_confirmed_hospitalized']+=1;continue
            if key(get('CLASSI_FIN'))!='5':reasons['not_final_covid_category_5']+=1;continue
            reasons['eligible_disease_hospitalization_frame']+=1
            hospital=key(get('CO_UN_INTE'))
            if not hospital:reasons['missing_inpatient_facility_code']+=1;continue
            all_hospital_sites[hospital]+=1
            caseid=key(get('NU_NOTIFIC'))
            if not caseid:reasons['missing_notification_key']+=1;continue
            if caseid in seen:
                duplicate_count+=1
                continue
            seen.add(caseid)
            if key(get('TP_IDADE'))!='3':reasons['age_not_in_years']+=1;continue
            age=as_int(get('NU_IDADE_N'))
            if age is None or not (18<=age<=100):reasons['age_outside_18_100_or_missing']+=1;continue
            gender=sex(get('CS_SEXO'))
            if not gender:reasons['unknown_or_missing_sex']+=1;continue
            outcome=key(get('EVOLUCAO'))
            if outcome not in ('1','2'):reasons['outcome_missing_or_other_cause']+=1;continue
            stratum=gender+(' <55' if age<55 else ' >=55')
            groups[hospital][stratum]+=(0 if outcome=='1' else 1) # positives only; increment n separately
            groups[hospital]['n|'+stratum]+=1
            reasons['complete_recorded_outcome']+=1
    if duplicate_count:
        report={'status':'BLOCKED_DUPLICATE_NOTIFICATION_IDS','duplicates':duplicate_count,'source_sha256':sha.hexdigest(), 'counts':dict(reasons)}
        (out/'screening.json').write_text(json.dumps(report,indent=2),encoding='utf8')
        raise ValueError('BLOCK: duplicate notification keys; data provenance/deduplication protocol required before analyses')
    total_hospitals=len(all_hospital_sites)
    eligible=[];exclusion=collections.Counter()
    for site,c in groups.items():
        total=sum(c.get('n|'+s,0) for s in STRATA)
        frame=all_hospital_sites[site]
        fraction=total/frame if frame else 0
        if total<200:exclusion['fewer_than_200_complete_records']+=1;continue
        if any(c.get('n|'+s,0)<20 for s in STRATA):exclusion['sparse_demographic_stratum']+=1;continue
        if fraction<.95:exclusion['missingness_more_than_five_percent']+=1;continue
        eligible.append(site)
    # Create validated input only if no ID duplicates, and only aggregated counts.
    filename=out/'site_stratum_aggregates.csv'
    with open(filename,'w',newline='',encoding='utf8') as f:
        w=csv.writer(f);w.writerow(['site','stratum','n','positive'])
        for site in sorted(eligible):
            for s in STRATA:
                w.writerow([site,s,groups[site].get('n|'+s,0),groups[site].get(s,0)])
    report={
      'source':'Brazil Ministry of Health, public SIVEP-Gripe, 2024 only',
      'analysis_status':'GATE_PASS_SCREEN_ONLY' if len(eligible)>=60 else 'INSUFFICIENT_ELIGIBLE_HOSPITALS',
      'source_sha256':sha.hexdigest(),'patient_level_export':False,
      'analysis_unit':'hospitalized SARS notification (not necessarily unique patient)',
      'site_identifier':'CO_UN_INTE inpatient facility CNES (NOT CO_UNI_NOT notification site)',
      'outcome':'EVOLUCAO=2 vs 1 in hospitalization=1 and CLASSI_FIN=5; recorded case evolution, not necessarily in-hospital mortality',
      'strata':'sex M/F by age in years <55 versus >=55',
      'frames':dict(reasons),'hospitals_with_site_codes':total_hospitals,
      'candidate_hospitals_complete':len(groups),'eligible_hospitals':len(eligible),
      'exclusion_reasons':dict(exclusion),
      'primary_gate_required_hospitals':60,
      'flags':['Confirm published de-identification and dataset usage rights','Confirm field meaning in same-year codebook',
               'Potential repeated patient across notifications is not identified by notification key',
               'This is an outcome and clinical-domain shift from eICU hospital mortality and CONFIRM CAD',
               'No superiority claim without independent true holdout and human author sign-off']}
    (out/'screening.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'status':report['analysis_status'],'eligible_hospitals':len(eligible),
                      'hospital_codes_present':total_hospitals,'aggregate_path':str(filename)},indent=2))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',required=True,help='2024 SIVEP-Gripe CSV or CSV.GZ downloaded from official portal')
    p.add_argument('--out',required=True);a=p.parse_args()
    screen(a.input,a.out)
