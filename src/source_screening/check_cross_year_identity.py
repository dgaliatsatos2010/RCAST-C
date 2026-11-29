"""Identity overlap diagnostics only; no outcomes or pooled evaluation."""
from pathlib import Path
import pandas as pd,json,itertools
ROOT=Path(__file__).resolve().parents[1];out=ROOT/'extension_audit';ids={};centers={};quality=[]
for y in [2020,2021,2022]:
 p=ROOT/f'private_data/sivep_gripe_{y}_RJ.csv'
 cols=['Número da notificação','Data da base de dados','Houve internação para SRAG','Classificação final do caso','Evolução do caso','CNES da unidade de saúde de internação']
 d=pd.read_csv(p,sep=';',encoding='latin1',dtype='string',usecols=cols)
 ids[y]=set(d['Número da notificação'].dropna())
 frame=d['Houve internação para SRAG'].str.startswith('1 - ',na=False) & d['Classificação final do caso'].str.startswith('5 - ',na=False)
 bad_evo=d['Evolução do caso'].notna() & ~d['Evolução do caso'].str.strip().str.match(r'^\d - ',na=False)
 cn=d['CNES da unidade de saúde de internação'].str.strip();bad_cnes=cn.notna() & ~cn.str.fullmatch(r'\d{7}',na=False)
 centers[y]=set(pd.read_csv(ROOT/f'private_data/rj{y}_screen/site_stratum_aggregates.csv',usecols=['site'],dtype='string').site)
 quality.append({'year':y,'nonstandard_evolution_in_frame':int((frame & bad_evo).sum()),'nonstandard_cnes_in_frame':int((frame & bad_cnes).sum()),'source_snapshot_date_counts':{str(k):int(v) for k,v in d['Data da base de dados'].value_counts(dropna=False).items()}})
pairs=[{'year_a':a,'year_b':b,'shared_notification_ids_all_records':len(ids[a]&ids[b]),'shared_eligible_cnes':len(centers[a]&centers[b])} for a,b in itertools.combinations([2020,2021,2022],2)]
result={'pairs':pairs,'unique_eligible_cnes_union':len(set().union(*centers.values())),'year_pooling_performed':False,'patient_identity_verified':False,'source_quality':quality,'interpretation':'Overlap of hospital codes prevents treating hospital-year pairs as independent hospitals. Notification overlap counts do not prove unique patients.'}
(out/'cross_year_identity_counts.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,indent=2))
