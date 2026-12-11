from __future__ import annotations
import bisect, datetime as dt, gzip, json, math, statistics
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).parent
DATA=gzip.open(ROOT/'yahoo-59d-5m.json.gz','rt',encoding='utf-8')
raw=json.load(DATA);DATA.close()
BRT=ZoneInfo('America/Sao_Paulo');UTC=dt.timezone.utc
SIGNALS=[
 ('C?mbio global','DXY','DX-Y.NYB',16,1,.35,'pct'),('C?mbio global','USD/JPY','JPY=X',4,1,.45,'pct'),('C?mbio global','EUR/USD','EURUSD=X',3,-1,.40,'pct'),
 ('Emergentes','USD/MXN','MXN=X',12,1,.55,'pct'),('Emergentes relativos','EUR/MXN','EURMXN=X',8,1,.70,'pct'),('Emergentes relativos','EUR/BRL','EURBRL=X',8,1,.65,'pct'),
 ('Emergentes','USD/ZAR','ZAR=X',5,1,.70,'pct'),('Emergentes','USD/CLP','CLP=X',4,1,.65,'pct'),('Emergentes','USD/COP','COP=X',4,1,.65,'pct'),
 ('Juros EUA','Juros EUA 5 anos (ZF)','ZF=F',9,1,6.0,'futbp'),('Juros EUA','Juros EUA 10 anos (ZN)','ZN=F',6,1,6.0,'futbp'),
 ('Risco','S&P Futuro','ES=F',4,-1,.85,'pct'),('Risco','Nasdaq Futuro','NQ=F',3,-1,1.05,'pct'),('Risco','VIX','^VIX',5,1,6.0,'pct'),
 ('Risco','Euro Stoxx','^STOXX50E',1.5,-1,.95,'pct'),('Risco','DAX','^GDAXI',1.5,-1,.95,'pct'),('Risco','Hang Seng','^HSI',1,-1,1.10,'pct'),('Risco','EWZ (Brasil)','EWZ',1,-1,1.60,'pct'),
 ('Commodities','Brent','BZ=F',4,-1,1.80,'pct'),('Commodities','Soja','ZS=F',2,-1,1.00,'pct'),('Commodities','Vale (proxy min?rio)','VALE',2,-1,1.90,'pct')]
EUROPE={'^STOXX50E','^GDAXI'};ASIA={'^HSI'}
series={};times={};daily_prev={};hour_prev={}
for _,_,ticker,*_ in SIGNALS:
 rows=raw['symbols'].get(ticker,[]); pairs=[]
 for epoch,price in rows:
  local=dt.datetime.fromtimestamp(epoch,UTC).astimezone(BRT)
  pairs.append((epoch,float(price),local.date()))
 series[ticker]=pairs;times[ticker]=[x[0] for x in pairs]
 byday=defaultdict(list)
 for epoch,price,day in pairs:byday[day].append((epoch,price))
 prev={};last=None
 for day in sorted(byday):
  if last is not None:prev[day]=last
  last=byday[day][-1][1]
 daily_prev[ticker]=prev
 # hour lookup is done by bisect on demand

price_rows=raw['symbols'].get('BRL=X',[]);price_times=[x[0] for x in price_rows]
def price_at(epoch):
 i=bisect.bisect_right(price_times,epoch-300)-1
 if i<0:return None
 ts,p=price_rows[i]
 if epoch-ts>900:return None
 return float(p),ts

def multiplier(ticker,local):
 t=local.time()
 if ticker in EUROPE:
  if t>=dt.time(13,30):return 0.0
  if t>=dt.time(12,30):return .4
 if ticker in ASIA:
  if t>=dt.time(11):return 0.0
  if t>=dt.time(9):return .5
 return 1.0

def evaluate(epoch):
 local=dt.datetime.fromtimestamp(epoch,UTC).astimezone(BRT); rows=[];total=weighted=fresh_weight=0.0
 for group,name,ticker,weight,direction,vol,kind in SIGNALS:
  arr=series[ticker]; ix=bisect.bisect_right(times[ticker],epoch-300)-1
  if ix<0:continue
  ts,price,day=arr[ix]; prev=daily_prev[ticker].get(day)
  if prev is None: continue
  hi=bisect.bisect_right(times[ticker],epoch-3600)-1
  hour=arr[hi][1] if hi>=0 else None
  age=(epoch-ts)/60
  if kind=='futbp':
   change=-(price/prev-1)*10000/(4.5 if ticker=='ZF=F' else 8.0) if prev else 0.0
   change60=-(price/hour-1)*10000/(4.5 if ticker=='ZF=F' else 8.0) if hour else 0.0
  else:
   change=(price/prev-1)*100 if prev else 0.0
   change60=(price/hour-1)*100 if hour else 0.0
  mult=multiplier(ticker,local)
  if age>180:mult=0.0
  eff=weight*mult; combined=.6*change+.4*change60; z=combined/vol if vol else 0
  contrib=eff*direction*math.tanh(z/1.2)
  row={'group':group,'name':name,'ticker':ticker,'weight':weight,'direction':direction,'kind':kind,'price':price,'change':change,'change60':change60,'contribution':contrib,'ageMin':age,'active':eff>0,'stale':age>180,'effWeight':eff}
  rows.append(row)
  if eff>0:
   total+=eff;weighted+=contrib
   if age<=180:fresh_weight+=eff
 base=round(weighted/total*100) if total else 0;base=max(-100,min(100,base))
 aligned=sum(r['effWeight'] for r in rows if r['active'] and base!=0 and (r['contribution']>0)==(base>0) and abs(r['contribution'])>.05)
 concord=round(aligned/total*100) if total else 0;fresh=round(fresh_weight/total*100) if total else 0
 by={r['name']:r for r in rows};global_c=[];emerging=[]
 dxy=by.get('DXY');eur=by.get('EUR/USD');mxn=by.get('USD/MXN');eurmxn=by.get('EUR/MXN');eurbrl=by.get('EUR/BRL')
 if dxy and dxy['active']:global_c.append(dxy['change']/.35)
 if eur and eur['active']:global_c.append(-eur['change']/.40)
 for r,vol in [(mxn,.55),(eurmxn,.70),(eurbrl,.65)]:
  if r and r['active']:emerging.append(r['change']/vol)
 pair=None
 if global_c and emerging:
  rel=sum(emerging)/len(emerging)-sum(global_c)/len(global_c);pair=round(math.tanh(rel/1.2)*100)
 if pair is not None:
  score=round(base*.60+pair*.40);score=max(-100,min(100,score))
  if score and pair and (score>0)==(pair>0):concord=max(concord,60)
 else:score=base
 global_fresh=any(r and r['active'] and not r['stale'] and 0<=(epoch-(times[r['ticker']][bisect.bisect_right(times[r['ticker']],epoch-300)-1]))/60<=15 for r in [dxy,eur] if r)
 def fresh_row(r):return bool(r and r['active'] and not r['stale'] and 0<=r['ageMin']<=15 and r['contribution'] is not None)
 active=False;direction=0
 if dt.time(8,55)<=local.time()<=dt.time(17,30):
  for sign in (1,-1):
   aligned_em=[r for r in [mxn,eurmxn,eurbrl] if fresh_row(r) and r['contribution']*sign>.15]
   brazil=fresh_row(eurbrl) and eurbrl['contribution']*sign>.15
   if (score*sign>=70 and pair is not None and pair*sign>=65 and concord>=75 and fresh>=90 and global_fresh and len(aligned_em)>=2 and brazil):
    active=True;direction=sign;break
 return {'active':active,'direction':direction,'score':score,'pair':pair,'concordance':concord,'freshPct':fresh,'local':local,'rows':rows}

# Evaluate only closed 5-minute bars; decisions use quotes available at or before the close.
all_epochs=sorted(set(e for arr in times.values() for e in arr))
start=min(all_epochs);end=max(all_epochs)
first=dt.datetime.fromtimestamp(start,UTC).astimezone(BRT).date();last=dt.datetime.fromtimestamp(end,UTC).astimezone(BRT).date()
bydate=defaultdict(list);samples=[]
cur=first
while cur<=last:
 if cur.weekday()<5:
  for minute in range(9*60,17*60+31,5):
   local=dt.datetime.combine(cur,dt.time(minute//60,minute%60),BRT);epoch=int(local.astimezone(UTC).timestamp())
   if epoch<start+86400:continue
   p=price_at(epoch)
   if p is None:continue
   result=evaluate(epoch)
   samples.append({'epoch':epoch,'date':cur.isoformat(),'price':p[0],'priceTs':p[1],'state':result})
 cur+=dt.timedelta(days=1)

# A signal episode is counted only after two consecutive five-minute closed observations.
episodes=[];prev_raw=False;pending=None
for s in samples:
 active=s['state']['active']
 if active and not prev_raw:pending=s
 elif active and prev_raw and pending:
  episodes.append({'epoch':s['epoch'],'direction':s['state']['direction'],'score':s['state']['score'],'pair':s['state']['pair'],'concordance':s['state']['concordance'],'date':s['date']})
  pending=None
 if not active:pending=None
 prev_raw=active

# Split chronologically by unique session dates, without random shuffling.
dates=sorted({s['date'] for s in samples});n=len(dates);train_end=dates[max(0,int(n*.50)-1)];valid_end=dates[max(0,int(n*.75)-1)]
def split(day):return 'treino' if day<=train_end else ('validacao' if day<=valid_end else 'fora_da_amostra')
for ev in episodes:
 ev['split']=split(ev['date']);ev['outcomes']={}
 for horizon in (15,30,60):
  target=ev['epoch']+horizon*60
  # same session only; select last completed 5m close at/just before target
  v=price_at(target)
  if v and dt.datetime.fromtimestamp(v[1],UTC).astimezone(BRT).date().isoformat()==ev['date']:
   ret=(v[0]/next(s['price'] for s in samples if s['epoch']==ev['epoch'])-1)*100
   ev['outcomes'][str(horizon)]={'returnPct':ret,'signedPct':ret*ev['direction'],'hit':ret*ev['direction']>0}
  else:ev['outcomes'][str(horizon)]=None

# Baseline: unconditional direction at all eligible decision timestamps, same dates and horizons.
base=defaultdict(lambda:defaultdict(list))
price_map={s['epoch']:s['price'] for s in samples}
for s in samples:
 for horizon in (15,30,60):
  v=price_at(s['epoch']+horizon*60)
  if v and dt.datetime.fromtimestamp(v[1],UTC).astimezone(BRT).date().isoformat()==s['date']:
   ret=(v[0]/s['price']-1)*100
   base[split(s['date'])][horizon].append(ret)

def stats(items):
 vals=[x for x in items if x is not None]
 if not vals:return {'n':0}
 signed=[x['signedPct'] for x in vals]
 return {'n':len(vals),'hitRatePct':round(sum(x>0 for x in signed)/len(signed)*100,1),'meanSignedPct':round(statistics.mean(signed),5),'medianSignedPct':round(statistics.median(signed),5),'meanAbsMovePct':round(statistics.mean(abs(x['returnPct']) for x in vals),5)}
summary={'provider':'Yahoo Finance chart API (unofficial public feed)','interval':'5m','periodStart':dt.datetime.fromtimestamp(start,UTC).isoformat(),'periodEnd':dt.datetime.fromtimestamp(end,UTC).isoformat(),'fetchedAt':dt.datetime.fromtimestamp(raw['fetchedAt'],UTC).isoformat(),'symbolBars':{k:len(v) for k,v in raw['symbols'].items()},'errors':raw['errors'],'sampleDates':n,'dateSplits':{'trainEnd':train_end,'validationEnd':valid_end,'testStart':(dates[dates.index(valid_end)+1] if dates.index(valid_end)+1<len(dates) else valid_end),'testEnd':last.isoformat()},'evaluationBars':len(samples),'eligibleEpisodes':len(episodes),'episodes':[],'results':{},'baseline':{},'limitations':['Yahoo Finance intraday history is unofficial and may be revised or missing.','BRL=X is an indicative spot proxy, not the B3 DOL/WDO futures contract.','Historical BCB intervention flags and exact data publication timestamps are unavailable; the BCB suspension gate is not reconstructed.','The historical price-quality gate (B3 Mesa fresh + spot age <=60s + estimated WDO) cannot be replayed from Yahoo FX candles; results evaluate the macro gate only.','The implementation waits for two 5-minute observations here; the UI currently receives collector refreshes every 25 seconds, which are not necessarily independent market candles.','No spread, slippage or transaction costs are included; this measures directional association, not a tradable strategy.']}
for ev in episodes:
 summary['episodes'].append(ev)
for sp in ('treino','validacao','fora_da_amostra'):
 subset=[e for e in episodes if e['split']==sp]
 summary['results'][sp]={str(h):stats([e['outcomes'][str(h)] for e in subset]) for h in (15,30,60)}
 summary['baseline'][sp]={str(h):{'n':len(base[sp][h]),'upRatePct':round(sum(x>0 for x in base[sp][h])/len(base[sp][h])*100,1) if base[sp][h] else None,'meanReturnPct':round(statistics.mean(base[sp][h]),5) if base[sp][h] else None} for h in (15,30,60)}
summary['rawActiveBars']=sum(1 for s in samples if s['state']['active'])
summary['rawActiveDates']=len({s['date'] for s in samples if s['state']['active']})
summary['gates']={'score':70,'pairScore':65,'concordance':75,'freshPct':90,'emergingConfirmations':2,'eurBrlMandatory':True,'globalFresh':True,'twoConsecutiveFiveMinuteObservations':True}
(ROOT/'macro-alert-backtest.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
lines=['# CHARRAL ? backtest hist?rico do alerta macro extremo','',f"Per?odo: {summary['periodStart']} at? {summary['periodEnd']} UTC",f"Datas de preg?o: {n}; candles eleg?veis: {len(samples)}; barras em condi??o macro: {summary['rawActiveBars']}; epis?dios ap?s 2 confirma??es M5: {len(episodes)}",'', '## Resultados por recorte','']
for sp in ('treino','validacao','fora_da_amostra'):
 lines += [f'### {sp}', '| Horizonte | N sinais | Acerto direcional | Retorno assinado m?dio | Mediana assinada | Baseline alta USD/BRL |', '|---:|---:|---:|---:|---:|---:|']
 for h in (15,30,60):
  x=summary['results'][sp][str(h)];b=summary['baseline'][sp][str(h)]
  lines.append(f"| {h} min | {x.get('n',0)} | {x.get('hitRatePct','?')}% | {x.get('meanSignedPct','?')}% | {x.get('medianSignedPct','?')}% | {b.get('upRatePct','?')}% |")
 lines.append('')
lines += ['## Premissas e limita??es','', '- Regras e thresholds congelados antes da avalia??o; sem otimiza??o sobre o holdout.','- Sinais reconstru?dos com a l?gica de `compute_bias` do CHARRAL, usando somente candles M5 fechados dispon?veis at? o instante da decis?o.','- Epis?dio conta ap?s duas observa??es consecutivas de 5 minutos.','- Alvo ? USD/BRL spot Yahoo `BRL=X`, n?o futuro B3; sem custos, logo n?o ? backtest de execu??o.','- N?o foi poss?vel reconstruir interven??o BCB, timestamps reais de publica??o nem o gate hist?rico de pre?o B3.','- Yahoo Finance ? feed indicativo n?o oficial. Dados podem ter revis?es e lacunas.','', '## Veredito','']
oos=summary['results']['fora_da_amostra']
if len(episodes)<30 or any(oos[str(h)].get('n',0)<10 for h in (15,30,60)):
 verdict='INCONCLUSIVO: amostra de epis?dios insuficiente para aprovar thresholds.'
else:
 verdict='ANALISAR: comparar todos os horizontes com baseline; este script n?o aprova por hit-rate isolado.'
lines.append(verdict)
(ROOT/'macro-alert-backtest.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print('DATES',n,'SAMPLES',len(samples),'ACTIVE_BARS',summary['rawActiveBars'],'EPISODES',len(episodes),'SPLITS',summary['dateSplits'])
for sp in ('treino','validacao','fora_da_amostra'):print(sp,json.dumps(summary['results'][sp],ensure_ascii=False))
print('REPORT',ROOT/'macro-alert-backtest.md')
