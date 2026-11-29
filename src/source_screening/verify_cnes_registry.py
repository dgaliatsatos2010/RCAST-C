"""Verify eligible CNES against official registry; no clinical outcomes read."""
from pathlib import Path
import json,zipfile,hashlib,collections,sys,urllib.request
import pandas as pd
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'private_data';O=ROOT/'extension_audit'
codes=json.loads((P/'eligible_cnes_2020_2022.json').read_text());codeints={int(c) for c in codes}
cols=['CO_CNES','CO_UF','CO_IBGE','TP_UNIDADE','ST_ATEND_HOSPITALAR','CO_MOTIVO_DESAB','NO_LOGRADOURO','NU_ENDERECO','NO_FANTASIA']
matched=[]
zip_path=P/'cnes_estabelecimentos_csv.zip'
if '--download' in sys.argv:
 expected_path=O/'registry_verification_counts.json';expected=json.loads(expected_path.read_text()) if expected_path.exists() else None
 url='https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/CNES/cnes_estabelecimentos_csv.zip'
 with urllib.request.urlopen(url,timeout=90) as response,zip_path.open('wb') as f:
  while b:=response.read(1<<20):f.write(b)
 if expected and hashlib.sha256(zip_path.read_bytes()).hexdigest()!=expected['source_sha256']:raise RuntimeError('Current CNES registry snapshot changed; verify before proceeding')
with zipfile.ZipFile(zip_path) as z:
 with z.open('cnes_estabelecimentos.csv') as f:
  for d in pd.read_csv(f,sep=';',dtype='string',encoding='latin1',usecols=cols,chunksize=30000):
   numeric=pd.to_numeric(d.CO_CNES,errors='coerce');keep=numeric.isin(codeints)
   if keep.any():matched.append(d[keep])
d=pd.concat(matched,ignore_index=True) if matched else pd.DataFrame(columns=cols)
d.to_csv(P/'eligible_cnes_registry_LOCAL.csv',index=False)
valid=set(pd.to_numeric(d.CO_CNES,errors='coerce').dropna().astype(int))
def counts(col):return {str(k):int(v) for k,v in d[col].value_counts(dropna=False).items()}
addr=d[['CO_IBGE','NO_LOGRADOURO','NU_ENDERECO']].fillna('').astype('string').apply(lambda x:x.str.strip().str.upper())
shared=addr.duplicated(keep=False)&addr.NO_LOGRADOURO.ne('')
result={'source_url':'https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/CNES/cnes_estabelecimentos_csv.zip','source_catalog':'https://dadosabertos.saude.gov.br/dataset/cnes-cadastro-nacional-de-estabelecimentos-de-saude','registry_as_of':'2026-10-10 as official catalog reports','source_sha256':hashlib.sha256(zip_path.read_bytes()).hexdigest(),'eligible_codes':len(codes),'codes_found_in_current_registry':len(codeints&valid),'codes_not_found':len(codeints-valid),'matched_registry_rows':len(d),'duplicated_matching_registry_codes':int(pd.to_numeric(d.CO_CNES).duplicated().sum()),'unit_type_counts':counts('TP_UNIDADE'),'hospital_care_flag_counts':counts('ST_ATEND_HOSPITALAR'),'disabling_reason_counts':counts('CO_MOTIVO_DESAB'),'state_counts':counts('CO_UF'),'records_sharing_exact_address':int(shared.sum()),'canonicalization':'Numeric equality for authoritative registry CO_CNES and exact 7-digit source CNES; no name-based matching','historical_2020_2022_registry_verification_complete':False,'hospital_independence_proven':False,'no_patient_values_read':True}
(O/'registry_verification_counts.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,indent=2))
