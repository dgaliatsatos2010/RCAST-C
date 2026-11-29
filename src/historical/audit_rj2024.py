"""Read-only feasibility audit of official RJ 2024 SIVEP release.
This does not authorize a regional cohort change or any primary scoring.
Public individual rows and facility aggregates stay local under private_data.
"""
from pathlib import Path
import sys,json,hashlib,datetime,urllib.request
import pandas as pd
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'private_data';O=ROOT/'followup_audit'
URL='https://sistemas.saude.rj.gov.br/tabnetbd/sivep_gripe/sivep_gripe_2024.csv'
MAP={'Número da notificação':'NU_NOTIFIC','Sexo':'CS_SEXO','Unidade da idade':'TP_IDADE','Idade':'NU_IDADE_N','Houve internação para SRAG':'HOSPITAL','CNES da unidade de saúde de internação':'CO_UN_INTE','Classificação final do caso':'CLASSI_FIN','Evolução do caso':'EVOLUCAO'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(download=False):
 path=P/'sivep_gripe_2024_RJ.csv';P.mkdir(exist_ok=True);O.mkdir(exist_ok=True)
 if download:
  with urllib.request.urlopen(URL,timeout=60) as resp,path.open('wb') as f:
   if resp.geturl()!=URL:raise RuntimeError('Unexpected source redirect')
   while b:=resp.read(1<<20):f.write(b)
 if sha(path) != '606b16477d926e5fad52f11ae5e8ad167458107a9fe443ea6c5acecc9ebac69a':
  raise RuntimeError('RJ source snapshot changed; verify new version before analysis')
 d=pd.read_csv(path,sep=';',encoding='latin1',dtype='string',usecols=list(MAP)+['Data da base de dados'])
 a=d[list(MAP)].rename(columns=MAP).copy()
 # The official source explicitly documents code-description fields.
 # Extract only exact code prefixes; no fallback for hospital identity.
 for col in ['CS_SEXO','TP_IDADE','HOSPITAL','CLASSI_FIN','EVOLUCAO']:
  invalid=a[col].notna() & ~a[col].str.match(r'^\d - ',na=False)
  if invalid.any():raise ValueError('Unexpected labelled field representation: '+col)
  a[col]=a[col].str.extract(r'^(\d) - ',expand=False)
 a.CS_SEXO=a.CS_SEXO.map({'1':'M','2':'F','9':'I'}).astype('string')
 # Keep exact CNES strings; do not infer, pad or resolve from names.
 a.CO_UN_INTE=a.CO_UN_INTE.str.strip()
 valid_cnes=a.CO_UN_INTE.str.fullmatch(r'\d{7}',na=False)
 if (a.CO_UN_INTE.notna() & ~valid_cnes).any():raise ValueError('Unexpected CNES representation')
 csv=P/'rj2024_adapter_input.csv';a.to_csv(csv,index=False,na_rep='',encoding='utf-8')
 sys.path.insert(0,str(ROOT/'rcast'));from screen_sivep_v07 import screen
 screen_result=screen(csv,P/'rj2024_screen')
 frame=a.HOSPITAL.eq('1') & a.CLASSI_FIN.eq('5');f=a[frame]
 age=pd.to_numeric(f.NU_IDADE_N,errors='coerce');complete=f.TP_IDADE.eq('3') & age.between(18,100) & f.CS_SEXO.isin(['M','F']) & f.EVOLUCAO.isin(['1','2']) & f.CO_UN_INTE.notna()
 result={'status':'NO_GO_REGIONAL_COHORT_TOO_SMALL','source_url':URL,'source_page':'https://www.saude.rj.gov.br/informacao-sus/dados-sus/2020/09/doencas-e-agravos-de-notificacao-e-sus-notifica-sivep-gripe-e-sinan','source_sha256':sha(path),'source_bytes':path.stat().st_size,'source_snapshot_dates':d['Data da base de dados'].unique().tolist(),'retrieved_utc':datetime.datetime.fromtimestamp(path.stat().st_mtime,datetime.timezone.utc).isoformat(),'all_notifications':len(d),'hospitalized_covid_frame':len(f),'complete_demographic_evolution_cnes':int(complete.sum()),'hospitals_with_codes_in_frame':int(f.CO_UN_INTE.nunique()),'missing_cnes_frame':int(f.CO_UN_INTE.isna().sum()),'duplicate_notification_ids_all':int(a.NU_NOTIFIC.duplicated().sum()),'max_sites_by_200_record_bound':len(f)//200,'minimum_records_for_60_sites':60*200,'field_mapping':MAP,'normalization':'ISO-8859-1 read; code-description prefixes removed for coded fields; sex 1->M,2->F,9->I; exact CNES unchanged; no proxy substitution','normalized_input_sha256':sha(csv),'frozen_screen':screen_result,'primary_scoring_executed':False,'regional_cohort_substitution_approved':False,'caveats':['Residents of Rio de Janeiro, not national cohort','Source partitions by symptom epidemiological year','Current source update differs from March 2026 national release','Source says evident duplicates removed; exact rules unavailable','Seven-digit CNES format is not registry verification or hospital-independence proof']}
 (O/'rj2024_feasibility.json').write_text(json.dumps(result,indent=2,ensure_ascii=False))
 print(json.dumps({k:result[k] for k in ['status','all_notifications','hospitalized_covid_frame','complete_demographic_evolution_cnes','max_sites_by_200_record_bound']},indent=2))
if __name__=='__main__':run('--download' in sys.argv)
