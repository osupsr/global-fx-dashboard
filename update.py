import csv, io, json, math, statistics as st, urllib.request, datetime as dt
from pathlib import Path
ROOT=Path(__file__).parent; DOC=ROOT/'docs'; DOC.mkdir(exist_ok=True)
SOURCE='https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip'
def collect():
 import zipfile
 with urllib.request.urlopen(SOURCE,timeout=60) as r: raw=r.read()
 with zipfile.ZipFile(io.BytesIO(raw)) as z: rows=list(csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')))
 out=[]
 for r in rows:
  try:
   k=float(r['KRW']); out.append({'date':r['Date'],'USD':k/float(r['USD']),'JPY':100*k/float(r['JPY']),'GBP':k/float(r['GBP'])})
  except (ValueError,KeyError,TypeError): continue
 return sorted(out,key=lambda x:x['date'])
def rsi(v):
 d=[b-a for a,b in zip(v,v[1:])]; g=st.mean(max(x,0) for x in d[:14]); l=st.mean(max(-x,0) for x in d[:14])
 for x in d[14:]: g=(13*g+max(x,0))/14; l=(13*l+max(-x,0))/14
 return 50 if g==l==0 else 100 if l==0 else 100-100/(1+g/l)
def analyze(rows,c):
 v=[r[c] for r in rows]; p=v[-1]; end=dt.date.fromisoformat(rows[-1]['date']); ma={str(n):st.mean(v[-n:]) for n in (20,60,120,200)}
 hist={}
 for y in (1,3,5):
  a=[r[c] for r in rows if dt.date.fromisoformat(r['date'])>=end-dt.timedelta(days=365*y)]; hist[str(y)]={'min':min(a),'max':max(a),'percentile':100*sum(x<=p for x in a)/len(a)}
 vol=st.stdev(math.log(b/a) for a,b in zip(v[-253:-1],v[-252:]))*math.sqrt(252)
 forecasts={}
 for label,t in [('3개월',.25),('6개월',.5),('1년',1),('3년',3)]:
  w=vol*math.sqrt(t); forecasts[label]={'low':p*math.exp(-w),'high':p*math.exp(w),'direction':'중립','note':'무추세 변동성 시나리오; 기관 전망 또는 신뢰구간 아님'}
 q=hist['1']['percentile']; signal='분할매수 검토' if q<=20 and p>=ma['20'] else '분할매도 검토' if q>=80 and p<ma['20'] else '관망'
 bands=[]
 for side,weights,offsets in [('매수',[20,30,50],[(-.03,-.01),(-.07,-.04),(-.12,-.08)]),('매도',[20,30,50],[(.04,.06),(.09,.12),(.15,.20)])]:
  for i,(w,(a,b)) in enumerate(zip(weights,offsets),1): bands.append({'side':side,'step':i,'weight':w,'low':p*(1+a),'high':p*(1+b)})
 return {'rate':p,'week':100*(p/v[-6]-1),'month':100*(p/v[-22]-1),'ma':ma,'rsi':rsi(v),'history':hist,'support':min(v[-20:]),'resistance':max(v[-20:]),'forecast':forecasts,'signal':signal,'bands':bands}
def main():
 rows=collect(); today=dt.datetime.now(dt.timezone.utc).date(); end=dt.date.fromisoformat(rows[-1]['date']); assert len(rows)>1250 and 0<=(today-end).days<=7,'데이터 부족 또는 지연'; assert all(all(math.isfinite(r[c]) and r[c]>0 for c in ('USD','JPY','GBP')) for r in rows)
 result={'date':str(end),'updated':dt.datetime.now(dt.timezone.utc).isoformat(),'source':SOURCE,'currencies':{c:analyze(rows,c) for c in ('USD','JPY','GBP')}}
 path=DOC/'history.json'; history=json.loads(path.read_text()) if path.exists() else []; history=[x for x in history if x['date']!=result['date']]; history.append(result); history.sort(key=lambda x:x['date']); result['previous']=history[-2]['date'] if len(history)>1 else None
 for name,obj in [('history.json',history),('latest.json',result),('prices.json',rows[-1400:])]:
  tmp=DOC/(name+'.tmp'); tmp.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8'); tmp.replace(DOC/name)
if __name__=='__main__': main()
