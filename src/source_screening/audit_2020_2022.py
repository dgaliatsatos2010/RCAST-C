"""Authorized eligibility extension, 2020-2022; no scoring or year pooling.
Frozen screen byte-for-byte unchanged. All patient rows and outcome aggregates
stay under private_data; only schema and global counts are delivered.
"""
from pathlib import Path
import json,hashlib,sys,datetime,urllib.request
import pandas as pd
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'private_data';O=ROOT/'extension_audit'
sys.path.insert(0,str(ROOT/'followup_audit'))
from audit_rj2024 import MAP
sys.path.insert(0,str(ROOT/'rcast'))
from screen_sivep_v07 import screen,STRATA
YEARS=[2020,2021,2022]
URLS={y:f'https://sistemas.saude.rj.gov.br/tabnetbd/sivep_gripe/sivep_gripe_{y}.csv' for y in YEARS}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def audit(y):
 path=P/f'sivep_gripe_{y}_RJ.csv';a=None
 d=pd.read_csv(path,sep=';',encoding='latin1',dtype='string',usecols=list(MAP)+['Data da base de dados'])
 a=d[list(MAP)].rename(columns=MAP).copy()
 malformed_counts={}
 for col in ['CS_SEXO','TP_IDADE','HOSPITAL','CLASSI_FIN','EVOLUCAO']:
  a[col]=a[col].str.strip().replace('',pd.NA)
  bad=a[col].notna() & ~a[col].str.match(r'^\d - ',na=False)
  malformed_counts[col]=int(bad.sum())
  if bad.any() and col!='EVOLUCAO':raise ValueError(f'{y}: unexpected code-description representation: {col}')
  # Nonstandard evolution values remain unchanged and are rejected by the
  # frozen 1/2-only rule. No outcome inference, imputation or correction.
  extracted=a[col].str.extract(r'^(\d) - ',expand=False)
  a[col]=extracted.where(~bad,a[col])
 a.CS_SEXO=a.CS_SEXO.map({'1':'M','2':'F','9':'I'}).astype('string')
 a.CO_UN_INTE=a.CO_UN_INTE.str.strip()
 bad=a.CO_UN_INTE.notna() & ~a.CO_UN_INTE.str.fullmatch(r'\d{7}',na=False)
 bad_cnes_count=int(bad.sum())
 target_frame=a.HOSPITAL.eq('1') & a.CLASSI_FIN.eq('5')
 if (bad & target_frame).any():raise ValueError(f'{y}: non-seven-digit CNES in target frame; no inference or padding')
 # Invalid CNES outside the hospitalization/COVID frame are documented,
 # preserved as source values, and never used as centre identifiers.
 converted=P/f'rj{y}_adapter_input.csv';a.to_csv(converted,index=False,na_rep='',encoding='utf-8')
 try:scr=screen(converted,P/f'rj{y}_screen')
 except ValueError as e:
  scr={'analysis_status':'BLOCKED','error':str(e)}
 frame=a.HOSPITAL.eq('1') & a.CLASSI_FIN.eq('5');f=a[frame].copy()
 age=pd.to_numeric(f.NU_IDADE_N,errors='coerce')
 adult=f.TP_IDADE.eq('3') & age.between(18,100)
 known=f.CS_SEXO.isin(['M','F']);valid_out=f.EVOLUCAO.isin(['1','2']);cnes=f.CO_UN_INTE.notna()
 complete=adult & known & valid_out & cnes
 f['stratum']=f.CS_SEXO.map({'M':'Male','F':'Female'})+pd.Series([' <55' if v<55 else ' >=55' for v in age],index=f.index)
 nframe=f[cnes].groupby('CO_UN_INTE').size()
 ns=f[complete].groupby(['CO_UN_INTE','stratum']).size().unstack(fill_value=0).reindex(columns=STRATA,fill_value=0)
 ns['n']=ns.sum(axis=1);ns['frame']=nframe.reindex(ns.index);ns['retention']=ns.n/ns.frame
 # Diagnostics omit all positive counts and individual identifier values.
 ge200=ns.n.ge(200);dense=ns[STRATA].ge(20).all(axis=1);ret=ns.retention.ge(.95)
 perfree={'candidate_centers_with_complete_rows':len(ns),'centers_ge200_complete':int(ge200.sum()),'centers_ge200_and_all_strata_ge20':int((ge200 & dense).sum()),'centers_passing_all_three':int((ge200 & dense & ret).sum()),'largest_center_complete_rows':int(ns.n.max()) if len(ns) else 0,'max_centers_by_global_complete_record_bound':int(complete.sum())//200}
 if scr.get('analysis_status')!='BLOCKED':assert perfree['centers_passing_all_three']==scr['eligible_hospitals']
 keycomplete=adult & known
 groups=[]
 for s in STRATA:
  m=keycomplete & f.stratum.eq(s)
  groups.append({'stratum':s,'frame_with_valid_age_sex':int(m.sum()),'evolution_outside_1_2':int((m & ~valid_out).sum())})
 result={'year':y,'source_url':URLS[y],'source_sha256':sha(path),'source_bytes':path.stat().st_size,'retrieved_utc':datetime.datetime.fromtimestamp(path.stat().st_mtime,datetime.timezone.utc).isoformat(),'source_snapshot_dates':d['Data da base de dados'].dropna().unique().tolist(),'all_notifications':len(d),'hospitalized_covid_frame':len(f),'complete_demographic_evolution_cnes':int(complete.sum()),'missing_cnes_in_frame':int((~cnes).sum()),'nonstandard_cnes_all':bad_cnes_count,'nonstandard_cnes_in_target_frame':int((bad & target_frame).sum()),'missing_or_unknown_sex_in_frame':int((~known).sum()),'evolution_outside_1_2_in_frame':int((~valid_out).sum()),'duplicate_notification_ids_all':int(a.NU_NOTIFIC.duplicated().sum()),'source_field_mapping':MAP,'nonstandard_coded_values':malformed_counts,'normalization':'Trim coded-field whitespace; blank->missing; extract exact code prefixes; sex1/2/9->M/F/I; unexpected evolution text retained, never inferred; exact CNES unchanged','normalized_input_sha256':sha(converted),'frozen_screen':scr,'count_only_diagnostics':perfree,'outcome_availability_by_stratum':groups,'eligible_center_identity_registry_verified':False,'primary_evaluation_executed':False,'years_pooled':False,'authorization':'User approved eligibility extension 2020–2022 on 2026-10-13; thresholds unchanged; no final scoring','frozen_metadata_caveat':'Frozen source label states 2024 and Ministry of Health; actual year/custodian defined by this sidecar, not by literal frozen output. YEAR constant is unused in filtering.','independence_caveat':'Distinct CNES do not prove independent hospitals or unique patients; no registry verification or cross-year independence assumption.'}
 (O/f'rj{y}_feasibility.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
 print(json.dumps({k:result[k] for k in ['year','all_notifications','hospitalized_covid_frame','complete_demographic_evolution_cnes','count_only_diagnostics']},indent=2))
 return result
if __name__=='__main__':
 if '--download' in sys.argv:
  expected_path=O/'extension_manifest.json';expected=json.loads(expected_path.read_text()) if expected_path.exists() else None
  for y,url in URLS.items():
   p=P/f'sivep_gripe_{y}_RJ.csv';P.mkdir(exist_ok=True)
   with urllib.request.urlopen(url,timeout=90) as r,p.open('wb') as f:
    if r.geturl()!=url:raise ValueError('Unexpected redirect')
    while b:=r.read(1<<20):f.write(b)
   if expected and sha(p)!=expected['source_hashes'][str(y)]:raise RuntimeError('Source version changed; verify before analysis')
 selected=[int(sys.argv[sys.argv.index('--year')+1])] if '--year' in sys.argv else YEARS
 for y in selected:audit(y)
 results=[json.loads((O/f'rj{y}_feasibility.json').read_text()) for y in YEARS]
 for r in results:
  if sha(P/f'sivep_gripe_{r["year"]}_RJ.csv')!=r['source_sha256']:raise RuntimeError('Input changed since annual audit')
 (O/'extension_manifest.json').write_text(json.dumps({'authorization':'Eligibility 2020–2022 approved; no scoring','source_hashes':{str(r['year']):r['source_sha256'] for r in results},'thresholds':{'centers':60,'complete_per_center':200,'per_stratum':20,'max_exclusion_fraction':.05},'primary_scoring_executed':False,'years_pooled':False},indent=2))
 pd.DataFrame([{'year':r['year'],'notifications':r['all_notifications'],'hospitalized_covid':r['hospitalized_covid_frame'],'complete_records':r['complete_demographic_evolution_cnes'],**r['count_only_diagnostics']} for r in results]).to_csv(O/'eligibility_2020_2022_summary.csv',index=False)
