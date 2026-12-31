"""Model test: do simulated cars rank streets the same way as the city's counts,
when Downtown and Midtown are judged separately?

Usage: python scripts/test_car_ranks_by_area.py data/site/streets.json traffic_counts.json
(traffic_counts.json is on the inputs-cache branch). Counts from 2010 on only.
A street is split at 16th Street: cross streets 2nd to 16th are Downtown, 17th to 29th Midtown.
Street names are matched by text, so this is a rough check, not the model's own fit.
"""
import json, re, sys
from collections import defaultdict
import numpy as np


def spearmanr(a, b):
    """Rank correlation (ties are rare here and broken by order)."""
    ra = np.argsort(np.argsort(a)); rb = np.argsort(np.argsort(b))
    return np.corrcoef(ra, rb)[0, 1], None
_J=json.load(open(sys.argv[1])); S=_J['streets']; T=json.load(open(sys.argv[2]))
def norm(s):
    s=(s or '').upper().strip()
    s=re.sub(r'\b(STREET|ST|AVENUE|AVE|AV|BOULEVARD|BLVD|WAY|WY|MALL)\b','',s)
    s=re.sub(r'(\d+)(ST|ND|RD|TH)\b',r'\1',s); s=s.replace('TH','') if re.fullmatch(r'\d+TH',s.strip()) else s
    return re.sub(r'\s+',' ',s).strip()
# simulated: per name, pieces with lon and daily cars
pieces=defaultdict(list); lon16=[]
for st in S:
    name,shape,cars=_J['names'][st[0]],st[2],st[7]  # compact format: st[7] is cars on a weekday
    if not name: continue
    lon=shape[0]/1e5; lat=shape[1]/1e5
    n=norm(name); pieces[n].append((lon,lat,cars if st[1]<=8 else 0))
    if n=='16': lon16.append(lon)
L16=float(np.median(lon16)); print('16th St lon',round(L16,4))
def num(x):
    m=re.fullmatch(r'(\d+)',x); return int(m.group(1)) if m else None
obs=defaultdict(list)
for r in T:
    a,b=norm(r.get('STREETA')),norm(r.get('STREETB'))
    adt=r.get('ADT'); d=r.get('DATE_OF_CT') or ''
    m=re.search(r'(\d{4})$',d)
    if not adt or not m or int(m.group(1))<2010 or a not in pieces: continue
    nb=num(b); na=num(a)
    if na is not None:  # numbered street: side is its own number
        side='Downtown' if na<=16 else 'Midtown'
        if not re.fullmatch(r'[A-X]|CAPITOL|BROADWAY',b): continue
    elif nb is not None and 2<=nb<=29:
        side='Downtown' if nb<=16 else 'Midtown'
    else: continue
    obs[(a,side)].append(adt)
rows=[]
for (a,side),v in obs.items():
    ps=[p for p in pieces[a] if (p[0]<=L16)==(side=='Downtown') and 38.555<p[1]<38.59]
    if not ps: continue
    rows.append((a,side,float(np.median(v)),float(np.median([p[2] for p in ps])),len(v)))
for side in ['Downtown','Midtown','both']:
    r=[x for x in rows if side=='both' or x[1]==side]
    if len(r)>=5:
        rho,p=spearmanr([x[2] for x in r],[x[3] for x in r])
        ratio=np.median([x[3]/x[2] for x in r])
        print(f'{side}: {len(r)} street stretches, rank correlation {rho:.2f}, median simulated/counted {ratio:.2f}')
    else: print(side,len(r))
for x in sorted(rows,key=lambda x:(x[1],-x[2])): print(x)
