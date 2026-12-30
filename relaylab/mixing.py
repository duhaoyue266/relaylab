"""Matched stable-item audit. All scores describe the chosen probes, not market traffic."""
from collections import Counter
import random,math,hashlib,json
from .bank import SIZE,GROUPS
from scipy.stats import beta

RATES=(0,5,10,20,30,50,100)
LABELS=('same','different','mixed','unknown','config')
ALGORITHM='stable-1'
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def fit(rows):
    """Four preregistered reference passes. Only retain replicated contrasts."""
    a,aa,b,bb=rows
    if any(len(v)!=SIZE for v in rows):raise ValueError('参考必须完成四轮')
    items=[]
    for i,choices in enumerate(zip(*rows)):
        x,x2,y,y2=choices
        if x and y and x==x2 and y==y2 and x!=y:items.append(dict(i=i,a=x,b=y))
    groups=Counter(GROUPS[q['i']%len(GROUPS)][0] for q in items)
    return dict(items=items,groups=dict(groups),eligible=len(items)>=20 and len(groups)>=6,
                agreement=[sum(x==y and bool(x) for x,y in zip(r,s))/SIZE for r,s in ((a,aa),(b,bb))])

def features(profile,answers):
    marks=['-']*SIZE
    for item in profile['items']:
        i=item['i']
        x=answers[i]
        marks[i]='?' if not x else 'A' if x==item['a'] else 'B' if x==item['b'] else 'X'
    a,b=marks.count('A'),marks.count('B')
    n=len(profile['items'])
    reason=''
    if not profile['eligible']:reason='参考可分题不足'
    elif sum(bool(v) for v in answers)<SIZE*.9:reason='全批有效率不足 90%'
    elif (a+b)<n*.8:reason='匹配覆盖不足 80%'
    elif marks.count('X')>n*.15:reason='库外行为过多'
    return dict(a=a,b=b,other=marks.count('X'),missing=marks.count('?'),sequence=''.join(marks),
                frac=b/(a+b) if a+b else None,reason=reason)

def calibrate(profile,batches):
    """One score per clean A calibration run, upper order statistic with finite-sample correction."""
    scores=[features(profile,b) for b in batches]
    valid=sorted(s['frac'] for s in scores if not s['reason'])
    k=math.ceil((len(valid)+1)*.95)
    if k>len(valid) or len(valid)<19 or len(valid)<.9*len(scores):
        return None
    limit=max(.10,valid[k-1])
    if limit>=.5:return None
    return dict(threshold=limit,n=len(valid),total=len(scores),rank=k)

def classify(profile,answers,limit):
    out=features(profile,answers)
    f=out['frac']
    marks=out['sequence']
    # Runs and scan over chronological, matched observations. Descriptive only.
    chain=''.join(v for v in marks if v in 'AB')
    best=0
    cut=None
    for j in range(6,len(chain)-5):
        l=chain[:j].count('B')/j
        r=chain[j:].count('B')/(len(chain)-j)
        effect=abs(l-r)*2*math.sqrt(j*(len(chain)-j))/len(chain)
        if effect>best:
            best=effect
            cut=[i+1 for i,c in enumerate(marks) if c in 'AB'][j-1]
    if out['reason']:call='abstain'
    elif f<=limit or out['b']<3:call='consistent'
    elif f>=1-limit or out['a']<3:call='different'
    else:call='mixed'
    out.update(call=call,scan=round(best,4),cut=cut if best>=.45 and call=='mixed' else None,
               longest=max(map(len,chain.split('A')),default=0))
    return out

def bounds(k,n):
    """Separate one-sided 95% Clopper-Pearson limits."""
    if not n:return [None,None]
    return [float(beta.ppf(.05,k,n-k+1)) if k else 0,float(beta.ppf(.95,k+1,n-k)) if k<n else 1]

def summary(rows):
    labels=['same','different','mixed','config','unknown']
    calls=['consistent','mixed','different','abstain']
    matrix={k:{c:0 for c in calls} for k in labels}
    for row in rows:matrix[row['label']][row['call']]+=1
    def ratio(k,n):return dict(k=k,n=n,limits=bounds(k,n))
    def total(label):return sum(matrix[label].values())
    def alarm(label):return matrix[label]['mixed']+matrix[label]['different']
    n=sum(total(k) for k in labels[:3])
    cover=ratio(n-sum(matrix[k]['abstain'] for k in labels[:3]),n)
    fp=ratio(alarm('same'),total('same')-matrix['same']['abstain'])
    tp=ratio(matrix['different']['different'],total('different'))
    mix=ratio(matrix['mixed']['mixed'],total('mixed'))
    gates=[bool(fp['n'] and fp['limits'][1]<=.05),bool(tp['n'] and tp['limits'][0]>=.9),bool(n and cover['k']/n>=.9)]
    return dict(matrix=matrix,fp=fp,tp=tp,mix=mix,cover=cover,gates=gates)

def mask(rng,rate,pattern):
    count=round(rate*SIZE/100)
    if pattern=='block':
        first=rng.randrange(SIZE-count+1)
        return set(range(first,first+count))
    if pattern=='switch':return set(range(SIZE-count,SIZE))
    if pattern=='session':
        # Contiguous 3-request sessions, shuffled at the session level.
        return {i*3+j for i in rng.sample(range(SIZE//3),count//3) for j in range(3)}
    return set(rng.sample(range(SIZE),count))

def simulation(seed,noise,reps=100):
    """Known toy sources. The scorer receives choices only, never the synthetic truth."""
    train=random.Random(seed)
    hold=random.Random(seed+1)
    keys=[train.randrange(4) for _ in range(SIZE)]
    alt=[(v+1)%4 if train.random()>.18 else v for v in keys]
    def sample(rng,selection,err,unknown=False):
        return [str(rng.randrange(4) if unknown or rng.random()<err else (alt if i in selection else keys)[i]) for i in range(SIZE)]
    profile=fit([sample(train,mask(train,r,'random'),noise) for r in [0,0,100,100]])
    cal=calibrate(profile,[sample(train,set(),noise) for _ in range(60)])
    if not cal:return dict(error='模拟噪声过大或有效题不足，校准未通过',profile=profile)
    limit=cal['threshold']
    truth={}
    queue=[]
    def insert(label,answers,pattern='',rate=None):
        idx=len(queue)
        truth[idx]=(label,pattern,rate)
        queue.append((idx,answers))
    for pattern in ['random','session','block','switch']:
        for r in RATES:
            if pattern!='random' and r in (0,100):continue
            for _ in range(reps):
                insert('same' if r==0 else 'different' if r==100 else 'mixed',sample(hold,mask(hold,r,pattern),noise),pattern,r)
    for _ in range(reps):
        insert('unknown',sample(hold,set(),noise,True))
        insert('config',sample(hold,set(),min(.5,noise+.15)))
        x=sample(hold,set(),noise)
        for j in hold.sample(range(SIZE),12):x[j]=None
        insert('missing',x)
    hold.shuffle(queue)
    predictions=[(i,classify(profile,x,limit)['call']) for i,x in queue]
    commitment=digest(predictions)
    rows=[]
    missing=0
    counts={}
    for i,call in predictions:
        label,pat,rate=truth[i]
        if label=='missing':
            missing+=call=='abstain'
            continue
        rows.append(dict(label=label,call=call))
        if pat:
            c=counts.setdefault((pat,rate),Counter())
            c[call]+=1
    curves=[]
    for (pat,rate),scores in sorted(counts.items()):
        curves.append(dict(pattern=pat,rate=rate,n=reps,mixed=scores['mixed'],alarm=scores['mixed']+scores['different'],abstain=scores['abstain']))
    return dict(seed=seed,noise=noise,reps=reps,algorithm=ALGORITHM,source='合成模拟',n=len(queue),
                useful=len(profile['items']),families=len(profile['groups']),calibration=cal,
                power=power_study(seed,noise,profile,keys,alt,reps),curves=curves,summary=summary(rows),commitment=commitment,missing=missing)

def power_study(seed,noise,profile,keys,alt,reps):
    """Independent follow-up budget study. Pair all methods on identical streams."""
    rng=random.Random(seed ^ 826035)
    ids=[t['i'] for t in profile['items']]
    def draws(rate,drift=False):
        # Independent routing per request. Only matched stable positions contribute.
        out=[]
        a=b=x=0
        for j in range(5):
            for i in ids:
                value=alt[i] if rng.random()<rate else keys[i]
                if rng.random()<(min(.5,noise+.15) if drift else noise):value=rng.randrange(4)
                if value==keys[i]:a+=1
                elif value==alt[i]:b+=1
                else:x+=1
            if j in (0,2,4):
                n=a+b+x
                # Under uniform answer noise, chance B hits have expectation X/2.
                out.append(None if x/n>.15 else (b-x/2)/n)
        return out
    controls=[draws(0) for _ in range(60)]
    limits=[]
    for scores in zip(*controls):
        clean=sorted(s for s in scores if s is not None)
        k=math.ceil(.95*(len(clean)+1))
        limits.append(max(.02,clean[k-1]) if len(clean)>=54 else None)
    table=[]
    for rate in [0,5,10,20,30,50,100,-1]:
        scores=[draws(max(rate,0)/100,rate==-1) for _ in range(reps)]
        for i,group in enumerate(zip(*scores)):
            limit=limits[i]
            alarm=sum(v is not None and v>limit for v in group) if limit!=None else 0
            abstain=sum(v is None for v in group) if limit!=None else reps
            table.append(dict(rate=rate,rounds=(1,3,5)[i],threshold=limit,alarm=alarm,abstain=abstain,n=reps))
    return dict(seed=seed ^ 826035,rows=table,rule='excess-1',calibration=60)
