import runpy, datetime as dt
from collections import defaultdict
ns=runpy.run_path(str(__import__('pathlib').Path(__file__).with_name('run_macro_alert_backtest.py')))
samples=ns['samples'];split=ns['split']
def qualifies(st,score_min,pair_min,concord_min):
 rows={r['name']:r for r in st['rows']}
 def fresh(r):return bool(r and r['active'] and not r['stale'] and 0<=r['ageMin']<=15 and r['contribution'] is not None)
 global_fresh=any(fresh(rows.get(n)) for n in ('DXY','EUR/USD'))
 if not global_fresh or st['pair'] is None:return False
 for direction in (1,-1):
  aligned=[rows.get(n) for n in ('USD/MXN','EUR/MXN','EUR/BRL')]
  aligned=[r for r in aligned if fresh(r) and r['contribution']*direction>.15]
  brazil=rows.get('EUR/BRL')
  if (st['score']*direction>=score_min and st['pair']*direction>=pair_min and st['concordance']>=concord_min and st['freshPct']>=90 and len(aligned)>=2 and fresh(brazil) and brazil['contribution']*direction>.15):return True
 return False
variants=[('extreme_current',70,65,75),('strong_candidate',60,55,65),('moderate_candidate',55,50,60)]
for name,sm,pm,cm in variants:
 prev=False;pending=None;events=[]
 for s in samples:
  active=qualifies(s['state'],sm,pm,cm)
  if active and not prev:pending=s
  elif active and prev and pending:
   events.append(pending);pending=None
  if not active:pending=None
  prev=active
 train=[e for e in events if split(e['date'])=='treino']
 print(name,'thresholds',sm,pm,cm,'TRAIN_EPISODES',len(train),'ACTIVE_BARS',sum(1 for s in samples if split(s['date'])=='treino' and qualifies(s['state'],sm,pm,cm)))
