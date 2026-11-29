"""Authorized 2020-2022 period eligibility only; each CNES is one unit.
All three years included; no year selection using final performance, no scoring.
"""
from pathlib import Path
import pandas as pd,json,hashlib,sys
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'private_data';O=ROOT/'extension_audit'
sys.path.insert(0,str(ROOT/'rcast'))
from screen_sivep_v07 import screen
frames=[]
for y in [2020,2021,2022]:
 r=json.loads((O/f'rj{y}_feasibility.json').read_text());path=P/f'rj{y}_adapter_input.csv'
 if hashlib.sha256(path.read_bytes()).hexdigest()!=r['normalized_input_sha256']:raise RuntimeError('Normalized yearly input changed')
 frames.append(pd.read_csv(path,dtype='string',keep_default_na=False))
a=pd.concat(frames,ignore_index=True)
if a.NU_NOTIFIC.duplicated().any():raise ValueError('Cross-year duplicate notifications; no automatic deduplication')
path=P/'rj2020_2022_combined_adapter_input.csv';a.to_csv(path,index=False,encoding='utf-8')
scr=screen(path,P/'rj2020_2022_combined_screen')
result={'cohort_period':'2020-2022, all three official symptom-epidemiological-year files','authorization':'Eligibility extension to official 2020-2022 data approved 2026-10-13; no scoring','hospital_unit':'Each exact inpatient CNES counted once across the full period; no hospital-year pseudo-replication','source_years':[2020,2021,2022],'source_sha256_by_year':{str(y):json.loads((O/f'rj{y}_feasibility.json').read_text())['source_sha256'] for y in [2020,2021,2022]},'all_notifications':len(a),'cross_year_notification_duplicates':0,'normalized_input_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'frozen_screen':scr,'primary_scoring_executed':False,'outcome_change_approved':False,'independent_hospital_identity_registry_verified':False,'year_selection_performed':False,'caveats':['New period approved for suitability only, not for definitive validation','Frozen source metadata says 2024; actual source period is this sidecar','Hospital independence and unique patients unverified','Combining years changes case mix and calendar-time distribution; no exchangeability guarantee','No outcome-based predictor tuning or threshold changes']}
g=pd.read_csv(P/'rj2020_2022_combined_screen/site_stratum_aggregates.csv',usecols=['site','stratum','n'],dtype={'site':'string','stratum':'string','n':int})
(P/'eligible_cnes_2020_2022.json').write_text(json.dumps(sorted(g.site.unique().tolist()),indent=2))
n=g.groupby('site').n.sum();f=a[a.HOSPITAL.eq('1') & a.CLASSI_FIN.eq('5')].groupby('CO_UN_INTE').size();ret=n/f.reindex(n.index)
result['eligible_count_checks']={'aggregate_rows':len(g),'distinct_eligible_codes':int(g.site.nunique()),'eligible_total_complete_records':int(g.n.sum()),'minimum_complete_records_per_eligible_cnes':int(n.min()),'minimum_stratum_n_per_eligible_cnes':int(g.n.min()),'maximum_exclusion_fraction_per_eligible_cnes':float(1-ret.min()),'all_centers_ge200':bool(n.ge(200).all()),'all_strata_ge20':bool(g.n.ge(20).all()),'all_center_retention_ge95percent':bool(ret.ge(.95).all()),'positive_counts_read':False}
(O/'combined_2020_2022_feasibility.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps({'period':result['cohort_period'],'eligible_centers':scr['eligible_hospitals'],'gate':scr['analysis_status']},indent=2))
