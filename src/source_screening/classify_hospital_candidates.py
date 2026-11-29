"""Conservative registry-based hospital candidate audit; no scoring or labels."""
from pathlib import Path
import json,collections,hashlib
import pandas as pd
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'private_data';O=ROOT/'extension_audit'
checks=json.loads((P/'historical_registry_checks_LOCAL.json').read_text());bycode=collections.defaultdict(list)
for x in checks:
 if x['status']=='matched':bycode[x['code']].extend(x['matched_rows'])
hosp=[]
for code,rows in bycode.items():
 types={str(r['tp_unidade']).split(' - ')[0].strip().zfill(2) for r in rows}
 comps={int(r['nu_comp']) for r in rows}
 if comps=={202012,202112,202212} and types <= {'05','07'}:hosp.append(code)
hosp=sorted(hosp)
registry=pd.read_csv(P/'eligible_cnes_registry_LOCAL.csv',dtype='string');registry['key']=pd.to_numeric(registry.CO_CNES).astype(int).astype(str)
reg=registry[registry.key.isin({str(int(k)) for k in hosp})]
addr=reg[['CO_IBGE','NO_LOGRADOURO','NU_ENDERECO']].fillna('').apply(lambda s:s.str.strip().str.upper())
shared=addr.duplicated(keep=False)&addr.NO_LOGRADOURO.ne('')
# Numeric counts only; positive field is never selected or used.
g=pd.read_csv(P/'rj2020_2022_combined_screen/site_stratum_aggregates.csv',dtype={'site':'string'},usecols=['site','stratum','n']);g=g[g.site.isin(hosp)]
ntotal=int(g.n.sum());nsite=g.groupby('site').n.sum()
a=pd.read_csv(P/'rj2020_2022_combined_adapter_input.csv',usecols=['CO_UN_INTE','HOSPITAL','CLASSI_FIN'],dtype='string')
nframe=a[a.HOSPITAL.eq('1') & a.CLASSI_FIN.eq('5')].groupby('CO_UN_INTE').size()
max_exclusion=float(1-(nsite/nframe.reindex(nsite.index)).min())
(P/'hospital_candidate_codes_61.json').write_text(json.dumps(hosp,indent=2))
result={'definition':'Numerically eligible CNES classified as general/specialized hospital (05/07) in every available year-end snapshot, with all three 202012/202112/202212 snapshots matched','numerically_eligible_cnes':74,'hospital_candidates_under_conservative_definition':len(hosp),'not_in_conservative_hospital_subset':74-len(hosp),'same_hospital_counted_once':True,'complete_notifications_in_hospital_subset':ntotal,'minimum_complete_notifications_per_hospital':int(nsite.min()),'minimum_subgroup_n':int(g.n.min()),'maximum_exclusion_fraction':max_exclusion,'records_sharing_exact_current_address_in_subset':int(shared.sum()),'source_codes_sha256':hashlib.sha256((P/'hospital_candidate_codes_61.json').read_bytes()).hexdigest(),'historic_status_counts':{str(comp):dict(collections.Counter(str(r['ds_status']) for k in hosp for r in bycode[k] if int(r['nu_comp'])==comp)) for comp in [202012,202112,202212]},'expected_split_counts_if_approved':{'fit':len(hosp)//2,'calibration':(len(hosp)-len(hosp)//2)//2,'test':len(hosp)-len(hosp)//2-(len(hosp)-len(hosp)//2)//2},'selection_status':'PROPOSED_VERIFIED_HOSPITAL_CANDIDATES; no final inclusion or scoring authorized','outcome_definition_approved':False,'independent_custodian_established':False,'clinical_positive_counts_read':False,'limitations':['Year-end snapshots are not exhaustive monthly history','Different CNES and distinct recorded addresses do not prove statistical independence or eliminate common health-system effects','No unique-patient identifier; no repeated-patient exclusion inferred','Exact-address non-overlap excludes obvious co-location only, not organization or cross-site patient linkage']}
(O/'hospital_candidate_verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,indent=2))
