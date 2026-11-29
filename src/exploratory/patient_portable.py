#!/usr/bin/env python3
"""Exploratory, post-hoc patient-notification-level feasibility experiment.
This is an extension outside the original frozen RCAST-C analysis, with predeclared
30/15/15 hospital splits obtained from its archived frozen screening manifest.
Not prospective or pre-registered clinical validation; no individual output is saved.
"""
from pathlib import Path
from zipfile import ZipFile
import hashlib, json, math
import numpy as np, pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss, log_loss
from scipy.optimize import brentq
from scipy.special import expit, logit

import argparse
parser=argparse.ArgumentParser(description='Post hoc patient-notification analysis (portable paths)')
parser.add_argument('--raw-dir',type=Path,required=True,help='Directory containing the three original SES-RJ CSV files')
parser.add_argument('--out',type=Path,required=True,help='Output directory for aggregate metrics only')
args=parser.parse_args()
repo=Path(__file__).resolve().parents[2]
root=args.raw_dir
O=args.out
O.mkdir(parents=True,exist_ok=True)
split=json.loads((repo/'reference/primary/v07_screening.json').read_text())
groups={g:set(int(s) for s in split[g+'_sites']) for g in ['fit','calibration','test']}
assert len(groups['fit'])==30 and len(groups['calibration'])==15 and len(groups['test'])==15
assert not(groups['fit']&groups['test'] or groups['fit']&groups['calibration'] or groups['calibration']&groups['test'])

REF=pd.read_csv(repo/'data/60_three_snapshots_site_stratum_aggregates.csv')
site_ref=set(REF.site)
assert site_ref==set.union(*groups.values())
cols=['CNES da unidade de saúde de internação','Houve internação para SRAG','Classificação final do caso','Unidade da idade','Idade','Sexo','Evolução do caso','Sintomas - saturação O2<95%','Sintomas - dispneia','Sintomas - desconforto respiratório','Sintomas - febre','Sintomas - tosse','Fatores de risco - diabetes mellitus','Fatores de risco - obesidade','Fatores de risco - doença cardiovascular crônica','Fatores de risco - doença renal crônica','Fatores de risco - asma','Número da notificação']
all_years=[]
for year in (2020,2021,2022):
 d=pd.read_csv(root/f'sivep_gripe_{year}.csv',sep=';',encoding='latin1',usecols=cols,low_memory=False)
 d['source_epiyear']=year
 all_years.append(d)
D=pd.concat(all_years,ignore_index=True)
site=pd.to_numeric(D['CNES da unidade de saúde de internação'],errors='coerce')
age=pd.to_numeric(D['Idade'],errors='coerce')
mask=(site.isin(site_ref) & D['Houve internação para SRAG'].eq('1 - Sim') & D['Classificação final do caso'].eq('5 - COVID-19') & D['Unidade da idade'].eq('3 - Anos') & age.between(18,100) & D['Sexo'].isin(['1 - Masculino','2 - Feminino']) & D['Evolução do caso'].isin(['1 - Cura','2 - Óbito']))
P=D.loc[mask].copy();P['site']=site[mask].astype('int64');P['age']=age[mask].astype('float64');P['outcome']=P['Evolução do caso'].eq('2 - Óbito').astype('int8');P['male']=(P['Sexo']=='1 - Masculino').astype('int8')
P['stratum']=np.select([(P.male==0)&(P.age<55),(P.male==0)&(P.age>=55),(P.male==1)&(P.age<55),(P.male==1)&(P.age>=55)],['Female <55','Female >=55','Male <55','Male >=55'],default='other')
R=P.groupby(['site','stratum'])['outcome'].agg(n='size',positive='sum').reset_index()
merged=REF.merge(R,on=['site','stratum'],how='outer',suffixes=('_ref','_rerun'))
assert len(P)==46513 and int(P.outcome.sum())==16961 and P.site.nunique()==60
assert (merged.n_ref==merged.n_rerun).all() and (merged.positive_ref==merged.positive_rerun).all()
assert P['Número da notificação'].nunique()==len(P)
P['subset']=np.select([P.site.isin(groups['fit']),P.site.isin(groups['calibration']),P.site.isin(groups['test'])],['fit','calibration','test'],default='invalid')
assert (P.subset!='invalid').all()

# Fixed inputs, with UNRECORDED not coerced to a documented negative.
symptom_cols=['Sintomas - saturação O2<95%','Sintomas - dispneia','Sintomas - desconforto respiratório','Sintomas - febre','Sintomas - tosse']
condition_cols=['Fatores de risco - diabetes mellitus','Fatores de risco - obesidade','Fatores de risco - doença cardiovascular crônica','Fatores de risco - doença renal crônica','Fatores de risco - asma']
for j,c in enumerate(symptom_cols+condition_cols):
 P[f'flag_{j:02d}']=np.select([P[c]=='1 - Sim',P[c]=='2 - Não'],['yes','no'],default='unrecorded')
flagcols=[f'flag_{j:02d}' for j in range(10)]
# Define two models up front and report both; no model selection or tuning on test outcomes.
train=P.subset=='fit'; cal=P.subset=='calibration'; test=P.subset=='test'
models={}
for model in ('age_sex','age_sex_clinical'):
 numeric=['age','male'];cat=(flagcols if model=='age_sex_clinical' else [])
 trans=[('num',StandardScaler(),numeric)]
 if cat:trans.append(('cat',OneHotEncoder(handle_unknown='ignore'),cat))
 estimator=Pipeline([('preprocess',ColumnTransformer(trans)),('logistic',LogisticRegression(C=1,max_iter=800,solver='lbfgs'))])
 estimator.fit(P.loc[train,numeric+cat],P.loc[train,'outcome'])
 for group,which in [('fit',train),('calibration',cal),('test',test)]:
  p=np.clip(estimator.predict_proba(P.loc[which,numeric+cat])[:,1],1e-6,1-1e-6)
  P.loc[which,f'{model}_raw']=p
 # calibration-site records allow a single intercept update fitted before test; transparent outcome-label use.
 cal_raw=P.loc[cal,f'{model}_raw'].to_numpy()
 cal_obs=P.loc[cal,'outcome'].to_numpy()
 eta=logit(cal_raw)
 intercept=brentq(lambda x:expit(eta+x).mean()-cal_obs.mean(),-20,20)
 P[f'{model}_cal']=expit(logit(P[f'{model}_raw'].to_numpy())+intercept)
 models[model]={'calibration_intercept_shift':float(intercept),'n_coefficients':len(estimator.named_steps['logistic'].coef_[0]),'feature_list':numeric+cat}

# A group-constant, out-of-hospital median source risk on each recorded age-sex group.
source=R[R.site.isin(groups['fit'])].copy();source['observed_rate']=source.positive/source.n
median=source.groupby('stratum')['observed_rate'].median().to_dict()
pooled=source.groupby('stratum')[['positive','n']].sum();pooled=(pooled.positive/pooled.n).to_dict()
P['median_stratum_rate']=P.stratum.map(median)
P['pooled_stratum_rate']=P.stratum.map(pooled)
assert P[['median_stratum_rate','pooled_stratum_rate']].notna().all().all()

predcols=['median_stratum_rate','pooled_stratum_rate','age_sex_raw','age_sex_cal','age_sex_clinical_raw','age_sex_clinical_cal']
# summary metrics: aggregate within a test site, then 15-site unweighted average, and notification-weighted pooled metrics separately.
metrics=[]
def calc(y,p):
 return {'auc':float(roc_auc_score(y,p)) if len(np.unique(y))==2 else np.nan,'pr_auc':float(average_precision_score(y,p)) if len(np.unique(y))==2 else np.nan,'brier':float(brier_score_loss(y,p)),'log_loss':float(log_loss(y,p,labels=[0,1])),'mean_prediction':float(np.mean(p)),'observed_rate':float(np.mean(y)),'calibration_in_the_large_pp':100*(float(np.mean(p))-float(np.mean(y)))}
for name,subset in [('all_test',P[test]),('Female <55',P[test&(P.stratum=='Female <55')]),('Female >=55',P[test&(P.stratum=='Female >=55')]),('Male <55',P[test&(P.stratum=='Male <55')]),('Male >=55',P[test&(P.stratum=='Male >=55')])]:
 for c in predcols:
  r=calc(subset.outcome.to_numpy(),subset[c].to_numpy());metrics.append({'scope':name,'method':c,'n_notifications':len(subset),'n_sites':subset.site.nunique(),**r})
met=pd.DataFrame(metrics)
met.to_csv(O/'exploratory_patient_level_metrics.csv',index=False)

site_results=[]
for sid,s in P.loc[test].groupby('site'):
 for c in predcols:
  r=calc(s.outcome.to_numpy(),s[c].to_numpy());site_results.append({'site':sid,'n':len(s),'method':c,**r})
site_df=pd.DataFrame(site_results)
site_df.to_csv(O/'exploratory_patient_level_site_scores.csv',index=False)

# Pairwise Brier improvement relative to age/sex baseline; cluster bootstrap by hospital ID (not patients).
# Joint within-hospital means suffice because Brier is additive over records.
test_patient=P.loc[test]
by_site=pd.DataFrame({'site':test_patient.site,'n':1,'brier_age':(test_patient.outcome-test_patient.age_sex_cal)**2,'brier_clinical':(test_patient.outcome-test_patient.age_sex_clinical_cal)**2,'brier_median':(test_patient.outcome-test_patient.median_stratum_rate)**2}).groupby('site').agg({'n':'sum','brier_age':'sum','brier_clinical':'sum','brier_median':'sum'})
values=by_site.to_numpy();rng=np.random.default_rng(20261118)
B=5000;bootstrap=[]
for b in range(B):
 idx=rng.integers(0,len(values),len(values)); row=values[idx].sum(axis=0);denom=row[0];bootstrap.append([(row[2]-row[1])/denom,(row[3]-row[1])/denom])
boots=np.array(bootstrap)
full=by_site.sum();delta=(full.brier_clinical-full.brier_age)/full.n
risk={'clinical_minus_age_sex_cal_Brier':{'observed':float(delta),'site_cluster_bootstrap_95_ci':np.percentile(boots[:,0],[2.5,97.5]).round(6).tolist()},'median_minus_age_sex_cal_Brier':{'observed':float((full.brier_median-full.brier_age)/full.n),'site_cluster_bootstrap_95_ci':np.percentile(boots[:,1],[2.5,97.5]).round(6).tolist()}}
# Missingness/asymmetry and subgroup sample-size.
data_quality=[]
for i,c in enumerate(symptom_cols+condition_cols):
 vc=P[f'flag_{i:02d}'].value_counts(normalize=True)
 data_quality.append({'predictor':c,'missing_or_not_recorded_pct':round(100*vc.get('unrecorded',0),2),'yes_pct':round(100*vc.get('yes',0),2),'no_pct':round(100*vc.get('no',0),2)})
missing=pd.DataFrame(data_quality);missing.to_csv(O/'clinical_feature_recording_quality.csv',index=False)
# No patient-level row-level exports. Prevent statement that inputs had complete pre-decision availability.
subset_summary=P.groupby('subset')['outcome'].agg(n='size',positive='sum',hospitals=lambda _:0)
subset_summary['hospitals']=[P[P.subset==s].site.nunique() for s in subset_summary.index]
R_summary={'protocol':'POST HOC exploratory patient-notification risk feasibility extension, not frozen RCAST-C, not prospective or treatment-decision validation','data_frame':'Outcome-complete 60-hospital SIVEP-Gripe COVID-19 hospitalised reports; source epidemiological-year extracts 2020-2022','outcome':'Recorded EVOLUCAO=2 vs EVOLUCAO=1 among records with known outcome; not adjudicated in-hospital mortality','sites':{k:len(v) for k,v in groups.items()},'records':subset_summary.to_dict('index'),'reference_match':{'total_records':len(P),'positive':int(P.outcome.sum()),'site_strata':len(R),'all_aggregates_match':True,'duplicate_notification_ids':int(P['Número da notificação'].duplicated().sum())},'features':{'age_sex':['age (years)','male'],'age_sex_clinical':['age (years)','male']+symptom_cols+condition_cols,'missing':'Unknown/not recorded is its own category, not treated as No','excluded':'ICU, ventilation, discharge information and all post-outcome values explicitly excluded'},'models':models,'nominal_unbiased_claim':'NONE; selected post-hoc, no temporal holdout, same region, missingness high, retrospective outcome-defined sample','bootstrap':{'site_replicates':B,'random_seed':20261118,'site_resample_unit':'hospital'},'Brier_paired':risk,'primary_evaluation':met[met.scope=='all_test'].to_dict('records'),'missingness_summary':{'max_percent':float(missing.missing_or_not_recorded_pct.max()),'median_percent':float(missing.missing_or_not_recorded_pct.median())}}
(O/'EXPLORATORY_AUDIT.json').write_text(json.dumps(R_summary,indent=2),encoding='utf-8')
print(json.dumps({'records':R_summary['records'],'primary_evaluation':R_summary['primary_evaluation'],'paired_Brier':risk,'missingness':missing.to_dict('records')},indent=2))
