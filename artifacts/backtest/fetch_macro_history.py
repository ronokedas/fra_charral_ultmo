from __future__ import annotations
import concurrent.futures, datetime as dt, gzip, json, time
from pathlib import Path
from urllib.parse import quote
import requests

SYMBOLS = [
 'DX-Y.NYB','JPY=X','EURUSD=X','MXN=X','EURMXN=X','EURBRL=X','ZAR=X','CLP=X','COP=X',
 'ZF=F','ZN=F','ES=F','NQ=F','^VIX','^STOXX50E','^GDAXI','^HSI','EWZ','BZ=F','ZS=F','VALE','BRL=X'
]
OUT=Path(__file__).with_name('yahoo-59d-5m.json.gz')
END=int(time.time())-300
START=END-59*86400
HEADERS={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}

def fetch(symbol):
 url=(f'https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol,safe="")}'
      f'?period1={START}&period2={END}&interval=5m&includePrePost=false')
 err=None
 for attempt in range(3):
  try:
   r=requests.get(url,headers=HEADERS,timeout=30)
   if r.status_code==429: time.sleep(2*(attempt+1)); continue
   r.raise_for_status(); payload=r.json(); result=(payload.get('chart') or {}).get('result') or []
   if not result: raise RuntimeError(str((payload.get('chart') or {}).get('error')))
   d=result[0]; q=((d.get('indicators') or {}).get('quote') or [{}])[0]
   rows=[]
   for ts,close in zip(d.get('timestamp') or [],q.get('close') or []):
    if close is not None: rows.append([int(ts),float(close)])
   return symbol,rows,None
  except Exception as e: err=f'{type(e).__name__}: {e}'; time.sleep(.5*(attempt+1))
 return symbol,[],err

results={}; errors={}
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
 for symbol,rows,error in pool.map(fetch,SYMBOLS):
  results[symbol]=rows
  if error: errors[symbol]=error
  print(symbol,'bars',len(rows),'error',error,flush=True)
OUT.parent.mkdir(parents=True,exist_ok=True)
with gzip.open(OUT,'wt',encoding='utf-8') as f: json.dump({'provider':'Yahoo Finance chart API','interval':'5m','period1':START,'period2':END,'fetchedAt':int(time.time()),'symbols':results,'errors':errors},f,separators=(',',':'))
print('OUTPUT',OUT,'BYTES',OUT.stat().st_size,'SYMBOLS',len(results),'ERRORS',len(errors))
