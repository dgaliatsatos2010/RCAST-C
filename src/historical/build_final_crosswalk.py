import csv, json, hashlib, os
from pathlib import Path
from collections import defaultdict, Counter
from artifact_tool import Workbook, SpreadsheetFile
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_ORIENT

ROOT=Path(__file__).resolve().parent
FILES={2020:Path('/mnt/data/EXTRATO - ESTABELECIMENTOS + LEITOS(1).csv'),2021:Path('/mnt/data/EXTRATO - ESTABELECIMENTOS + LEITOS(2).csv'),2022:Path('/mnt/data/EXTRATO - ESTABELECIMENTOS + LEITOS.csv')}
AGG=Path('/mnt/data/ElastiCNES_202212_crosscheck_inputs/74_CNES_aggregates_n_positive.csv')
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for ch in iter(lambda:f.read(1048576),b''): h.update(ch)
 return h.hexdigest()
def read(p):
 with open(p,'r',encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
R={y:{r['CNES'].zfill(7):r for r in read(p)} for y,p in FILES.items()}
aggrows=read(AGG); A=defaultdict(lambda:[0,0]);
for r in aggrows:
 key=r['site'].zfill(7)
 A[key][0]+=int(r['n']);A[key][1]+=int(r['positive'])
S={y:set(d)&set(A) for y,d in R.items()}; inter=set.intersection(*S.values());union=set.union(*S.values()); assert len(A)==74 and len(inter)==60 and len(union)==62
metrics={}
for cohort in ['60_three_snapshots','62_at_least_one_snapshot']:
 stem=ROOT/('score_'+cohort)
 score=read(stem/'v07_test_results_LOCAL.csv'); summary={r['method']:r for r in read(stem/'v07_summary_LOCAL.csv')}
 met={}
 for method in ['RCAST-C','Median','Pooled']:
  rows=[r for r in score if r['method']==method]
  met[method]={'MAE_pp':round(sum(float(r['abs_error_pp']) for r in rows)/len(rows),6),
   'mean_interval_width_pp':round(sum(float(r['interval_width_pp']) for r in rows)/len(rows),6),
   'n_test':len(rows),'coverage_n':sum(int(r['covered']) for r in rows),'approvals':sum(int(r['approve']) for r in rows),
   'false_approvals':sum(int(r['false_approve']) for r in rows),'false_abstentions':sum(int(r['false_abstain']) for r in rows)}
 metrics[cohort]=met

W=Workbook.create(); s=W.worksheets.add('Summary'); s.merge_cells('A1:E1');s.get_range('A1').values=[['RCAST-C | Historical CNES 2020–2022 verification']]
s.get_range('A1:E1').format={'fill':'#14375B','font':{'bold':True,'color':'#FFFFFF','size':16},'row_height':35}
head=[('Study geography','RJ (Rio de Janeiro)'),('Source time points','2020/12, 2021/12, 2022/12'),('SIVEP numeric candidate CNES',len(A)),('2020 matched hospital CNES',len(S[2020])),('2021 matched hospital CNES',len(S[2021])),('2022 matched hospital CNES',len(S[2022])),('Matched all three (strict cohort)',len(inter)),('Matched >=1 (exploratory cohort)',len(union)),('Strict cohort complete notifications',sum(A[x][0] for x in inter)),('Alternative cohort complete notifications',sum(A[x][0] for x in union)),('Manuscript historical N','61 CNES / 46,727 notifications (NOT reproduced)'),('Strict split','30 fit / 15 calibration / 15 test'),('Alternative split','31 fit / 15 calibration / 16 test'),('Source limitation','Year-end historical snapshots; no verified patient linkage')]
s.get_range('A3:B16').values=[[k,v] for k,v in head]
s.get_range('A3:A16').format={'font':{'bold':True,'color':'#14375B'}}
s.get_range('A3:A16').format.column_width=45;s.get_range('B3:B16').format.column_width=68
s.get_range('B13').format={'fill':'#FFF4D6','font':{'color':'#92400E','bold':True}}
s.merge_cells('A18:E18');s.get_range('A18').values=[['Held-out results: exploratory reruns of frozen algorithm']]
s.get_range('A18:E18').format={'fill':'#E5EEF6','font':{'bold':True,'color':'#14375B'},'row_height':26}
hr=['Cohort','Method','Test sites','MAE (pp)','Mean interval width (pp)']; s.get_range('A19:E19').values=[hr]
s.get_range('A19:E19').format={'fill':'#14375B','font':{'color':'#FFFFFF','bold':True},'row_height':30}
vals=[]
for group in metrics:
 for method,v in metrics[group].items():vals.append([group,method,v['n_test'],v['MAE_pp'],v['mean_interval_width_pp']])
s.get_range('A20:E25').values=vals
s.get_range('A19:A25').format.column_width=35;s.get_range('B19:B25').format.column_width=20;s.get_range('C19:C25').format.column_width=16;s.get_range('D19:E25').format.column_width=26
s.get_range('D20:E25').set_number_format('0.0000')
s.merge_cells('A28:E28');s.get_range('A28').values=[['Critical caveat: no arbitrary site may be added or excluded to reproduce the manuscript’s published counts.']]
s.get_range('A28:E28').format={'fill':'#FFF4D6','font':{'color':'#92400E','bold':True},'wrap_text':True,'row_height':38}

c=W.worksheets.add('74 CNES crosswalk')
hdr=['CNES','Complete n','Positive n','2020 05-07','2020 type','2020 status','2021 05-07','2021 type','2021 status','2022 05-07','2022 type','2022 status','In all 3','In any','Hospital facility name']
c.get_range('A1:O1').values=[hdr];c.get_range('A1:O1').format={'fill':'#14375B','font':{'color':'#FFFFFF','bold':True},'row_height':38,'wrap_text':True}
vals=[]
for code in sorted(A):
 details=[]
 for y in [2020,2021,2022]:
  d=R[y].get(code,{});details.extend([int(code in R[y]),d.get('TIPO DO ESTABELECIMENTO',''),d.get('STATUS DO ESTABELECIMENTO','')])
 d=R[2022].get(code) or R[2021].get(code) or R[2020].get(code) or {}
 vals.append([code,A[code][0],A[code][1]]+details+[int(code in inter),int(code in union),d.get('NOME FANTASIA','Not listed as 05/07')])
c.get_range('A2:O75').values=vals
for column in 'ABCDEFGHIJKLMNO':c.get_range(f'{column}1:{column}75').format.column_width=19 if column not in 'EFHIKL' else 27
c.get_range('A1:A75').format.column_width=15;c.get_range('O1:O75').format.column_width=40
c.get_range('A2:A75').set_number_format('@')
c.get_range('B2:C75').set_number_format('#,##0')
c.freeze_panes.freeze_rows(1)
c.tables.add('A1:O75',True,'HistoricalCnesAudit')
for label,tab in [('60_three_snapshots','60 strict test results'),('62_at_least_one_snapshot','62 sensitivity test')]:
 ws=W.worksheets.add(tab)
 ws.get_range('A1:N1').values=[['CNES','Method','Observed fraction','Prediction fraction','Absolute error pp','CI low','CI high','Interval width pp','Covered','Authorised','False authorised','False abstain','Nearest source L1','Calibration quantile']]
 ws.get_range('A1:N1').format={'fill':'#14375B','font':{'color':'#FFFFFF','bold':True},'row_height':35,'wrap_text':True}
 rs=read(ROOT/('score_'+label)/'v07_test_results_LOCAL.csv')
 values=[[r['site'],r['method'],float(r['observed']),float(r['prediction']),float(r['abs_error_pp']),float(r['interval_lower']),float(r['interval_upper']),float(r['interval_width_pp']),int(r['covered']),int(r['approve']),int(r['false_approve']),int(r['false_abstain']),float(r['nearest_l1']),float(r['calibration_quantile'])] for r in rs]
 ws.get_range('A2:N'+str(len(values)+1)).values=values
 ws.get_range('A2:A'+str(len(values)+1)).set_number_format('@')
 for col in 'C D F G'.split():ws.get_range(f'{col}2:{col}{len(values)+1}').set_number_format('0.0000')
 for col in 'EHN':ws.get_range(f'{col}2:{col}{len(values)+1}').set_number_format('0.0000')
 for col in 'ABCDEFGHIJKLMN':ws.get_range(f'{col}1:{col}{len(values)+1}').format.column_width=19
 ws.get_range('A1:A'+str(len(values)+1)).format.column_width=16
 ws.freeze_panes.freeze_rows(1)

pr=W.worksheets.add('Provenance')
pr.get_range('A1:D1').values=[['Source','Scope','Rows','SHA-256']]
pr.get_range('A1:D1').format={'fill':'#14375B','font':{'color':'#FFFFFF','bold':True},'row_height':30}
prov=[]
for y in [2020,2021,2022]:prov.append([FILES[y].name,str(y)+'/12',len(R[y]),sha(FILES[y])])
prov.append([AGG.name,'74 site-stratum aggregates',len(aggrows),sha(AGG)])
pr.get_range('A2:D5').values=prov
pr.get_range('A1:A5').format.column_width=60;pr.get_range('B1:B5').format.column_width=26;pr.get_range('C1:C5').format.column_width=18;pr.get_range('D1:D5').format.column_width=72
pr.merge_cells('A8:D8');pr.get_range('A8').values=[['Original hospital_candidate_codes_61.json and original test scores were NOT recovered; this is independently rerun alternative cohorts, not the missing original 61-site study.']]
pr.get_range('A8:D8').format={'fill':'#FFF4D6','font':{'color':'#92400E','bold':True},'wrap_text':True,'row_height':43}
excel=ROOT/'RCAST_ThreeYear_CNES_Reconciliation_and_Scoring_2026-10-15.xlsx';SpreadsheetFile.export_xlsx(W).save(str(excel))
print('EXCEL',excel.stat().st_size)
print('INSPECT',W.inspect({'kind':'table','range':'Summary!A3:B16','include':'values','table_max_rows':15,'table_max_cols':2}).ndjson[:2000])

# report to accompany rather than silently overwrite the source manuscript
report=Document();sec=report.sections[0];sec.top_margin=Inches(.8);sec.bottom_margin=Inches(.8)
style=report.styles['Normal'];style.font.name='Aptos';style.font.size=Pt(10)
report.add_heading('RCAST-C | Three-year historical hospital verification and held-out scoring',0)
p=report.add_paragraph('Evidence update • 15 October 2026 • Rio de Janeiro, Brazil • Research audit, not submission approval')
p.style='Subtitle'
report.add_heading('Executive verification outcome',1)
report.add_paragraph('The third ElastiCNES export has been confirmed as the December 2021 RJ hospital snapshot and contains 675 unique CNES facilities: 454 general hospitals (05) and 221 specialised hospitals (07). The other matching historical snapshots comprise 659 facilities in December 2020 and 688 in December 2022. All files are already filtered to types 05 and 07, including active and deactivated facilities.')
report.add_paragraph('Among the 74 numerically eligible sites in the uploaded 2020–2022 SIVEP-Gripe aggregates, 60 appear with hospital type 05/07 in all three historical ElastiCNES snapshots (46,513 complete notifications). Sixty-two appear as hospital type 05/07 in at least one snapshot (47,223 notifications). The historical 61-site cohort of 46,727 notifications is not reproducible using either documented rule.')
report.add_heading('Historical registry reconciliation',1)
t=report.add_table(rows=1,cols=4);t.style='Light Shading Accent 1'
for c,v in zip(t.rows[0].cells,['Snapshot','All hospital facilities','Matching 74 CNES','Matched SIVEP complete n']):c.text=v
for year in (2020,2021,2022):
 ss=S[year];v=[str(year)+'/12',str(len(R[year])),str(len(ss)),f'{sum(A[x][0] for x in ss):,}']
 for cell,text in zip(t.add_row().cells,v):cell.text=text
for label,s in [('All three snapshots',inter),('At least one snapshot',union)]:
 for cell,val in zip(t.add_row().cells,[label,'—',str(len(s)),f'{sum(A[x][0] for x in s):,}']):cell.text=val
report.add_heading('Actual frozen RCAST-C scoring of two transparent cohorts',1)
t=report.add_table(rows=1,cols=6);t.style='Light Shading Accent 1'
for c,v in zip(t.rows[0].cells,['Cohort','Test sites','RCAST-C MAE pp','Pooled MAE pp','RCAST mean CI width pp','RCAST approvals']):c.text=v
for key,label in [('60_three_snapshots','Strict all-3'),('62_at_least_one_snapshot','Any snapshot')]:
 m=metrics[key]
 for c,v in zip(t.add_row().cells,[label,str(m['RCAST-C']['n_test']),f"{m['RCAST-C']['MAE_pp']:.3f}",f"{m['Pooled']['MAE_pp']:.3f}",f"{m['RCAST-C']['mean_interval_width_pp']:.3f}",f"{m['RCAST-C']['approvals']}/{m['RCAST-C']['n_test']}"]):c.text=v
report.add_paragraph('The frozen algorithm, its deterministic hospital split, α = 0.10, 10-percentage-point authorisation tolerance and source-support guard were not refitted or retuned. The strict 60-site sample partitions 30 fit / 15 calibration / 15 test; the 62-site analysis partitions 31 / 15 / 16. These are exploratory secondary analyses after prior inspection of the source material, and are not a fresh prospective validation.')
report.add_heading('Why the prior manuscript cannot yet be submitted unchanged',1)
for txt in [
 'The original manuscript states 61 historically classified CNES and 46,727 notifications. This exact membership list and its historic registry evidence are absent. Using verified 2020/12, 2021/12 and 2022/12 hospital snapshots yields 60, not 61.',
 'The 214-record arithmetic difference between 46,727 and 46,513 happens to equal the complete-record count of CNES 2122677, which was not found as type 05/07 in any of the three extracts. Arithmetic matching is not evidence for admitting that site, and it must not be added to force 61.',
 'For the original 61-site estimates (MAE 11.80, pooled 12.39; 16 test hospitals) the original selection and held-out scoring inputs have not been recovered. Newly computed 60- and 62-site statistics are legitimately reproducible, but must be identified as newly defined retrospective analysis cohorts.',
 'ElastiCNES facility codes, historical status and type labels cannot independently establish independence of management, non-overlap of people, longitudinal identity continuity, or clinically valid mortality outcomes.',
 'The comparative point error MAE is identical between RCAST-C and the median-standardised baseline by construction. All test centres were rejected by the authorisation rules; these results do not demonstrate calibration utility, clinical safety, or predictive superiority.'
]:
 report.add_paragraph(txt,style='List Bullet')
report.add_heading('Author decision / submission gate',1)
report.add_paragraph('Evidence supports rewriting the main analysis around 60 all-three-snapshot hospitals, with the 62-hospital union as a clearly post hoc sensitivity analysis, or recovering an independently documented 61-code historical whitelist and reproducing that exact analysis. Either route requires explicit author review and consistent changes to the Abstract, Methods, Results, tables, Supplementary, conclusions, title page and cover letter. Until then the old 61-site result must not be submitted as independently verified.')
report.add_heading('Provenance SHA-256',1)
for y in [2020,2021,2022]:report.add_paragraph(f"ElastiCNES {y}/12: {sha(FILES[y])}")
report.add_paragraph(f"SIVEP 74-site aggregates: {sha(AGG)}")
report.add_paragraph('No individual-level patient data are redistributed in the evidence package. The associated workbook and machine-readable scoring files contain institutional aggregates only.')
doc=ROOT/'RCAST_2020_2022_Registry_and_Scoring_Audit_2026-10-15.docx';report.save(doc);print('DOCX',doc.stat().st_size)
summary={'date':'2026-10-15','file_sha256':{str(y):sha(p) for y,p in FILES.items()},'raw_source_aggregate_sha256':sha(AGG),'ElastiCNES_snapshot_size':{str(y):len(R[y]) for y in R},'hospital_matched_by_year':{str(y):len(S[y]) for y in S},'strict_three_snapshot_codes':len(inter),'union_codes':len(union),'strict_records':sum(A[x][0] for x in inter),'union_records':sum(A[x][0] for x in union),'scores':metrics,'old_61_reproduced':False,'status':'VERIFIED_2020_2022_OFFICIAL_TYPE; ORIGINAL_61_UNREPRODUCED; TWO_RETROSPECTIVE_RE-RUNS'}
(ROOT/'REPRODUCIBILITY_AUDIT.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
