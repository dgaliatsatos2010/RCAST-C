"""Read-only official CNES year-end snapshot verification; no clinical outcomes."""
from pathlib import Path
import json,urllib.request,urllib.parse,concurrent.futures,collections,datetime
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'private_data';O=ROOT/'extension_audit'
codes=json.loads((P/'eligible_cnes_2020_2022.json').read_text())
BASE='https://apidadosabertos.saude.gov.br/assistencia-a-saude/cnes-estabelecimentos'
COMPS=[202012,202112,202212]
def query(task):
 code,comp=task;url=BASE+'?'+urllib.parse.urlencode({'nu_comp':comp,'co_cnes':code,'limit':5,'offset':0})
 try:
  with urllib.request.urlopen(url,timeout=18) as resp:obj=json.load(resp)
  rows=obj.get('cnes_estabelecimentos',[])
  matched=[r for r in rows if str(r.get('nu_comp'))==str(comp) and int(r.get('co_cnes',-1))==int(code)]
  keep=[{k:r.get(k) for k in ['co_cnes','nu_comp','tp_unidade','ds_class_estab','ds_status','co_ibge']} for r in matched]
  return {'code':code,'competence':comp,'status':'matched' if len(matched)==1 else ('not_found' if not matched else 'duplicate_registry_rows'),'response_rows':len(rows),'matched_rows':keep,'url':url}
 except Exception as e:return {'code':code,'competence':comp,'status':'request_failed','error_type':type(e).__name__,'url':url}
tasks=[(code,comp) for code in codes for comp in COMPS];results=[]
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
 for i,r in enumerate(pool.map(query,tasks),1):
  results.append(r)
  if i%30==0:print(f'Historical registry requests completed {i}/{len(tasks)}',flush=True)
# Preserve only institutional metadata, not contact or company identifiers.
(P/'historical_registry_checks_LOCAL.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
bycomp=[]
for comp in COMPS:
 rr=[r for r in results if r['competence']==comp]
 types=collections.Counter(row['tp_unidade'] for r in rr for row in r.get('matched_rows',[]))
 statuses=collections.Counter(r['status'] for r in rr)
 bycomp.append({'competence':comp,'requests':len(rr),'request_status_counts':dict(statuses),'unit_type_counts':dict(types)})
verified={r['code'] for r in results if r['status']=='matched'}
result={'source_endpoint':BASE,'competences':COMPS,'eligible_codes':len(codes),'codes_verified_in_at_least_one_year_end_snapshot':len(verified),'codes_unverified_in_all_three_snapshots':len(set(codes)-verified),'snapshot_summaries':bycomp,'all_requests_successful':all(r['status']!='request_failed' for r in results),'hospital_independence_proven':False,'clinical_outcomes_accessed':False,'scope':'Year-end registry identity and facility types; not exhaustive monthly history or proof of organization independence','audit_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
(O/'historical_registry_verification_counts.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,indent=2),flush=True)
