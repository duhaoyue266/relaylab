"""Exploratory matched categorical probes, never an identity certificate."""
import random
from collections import Counter
from math import sqrt
from itertools import product

PROBES=[
 ('颜色偏好','海报的底色',['海蓝','松绿','岩灰','橙黄']),
 ('名称偏好','数据项目的名称',['灯塔','星云','山谷','河流']),
 ('图形偏好','书签上的图形',['圆形','三角形','正方形','六边形']),
 ('顺序偏好','清单的排序方式',['时间','主题','名称','优先级'])
]
def prompt(i,seed):
    title,target,options=PROBES[i%len(PROBES)]
    choices=options.copy()
    random.Random(seed).shuffle(choices)
    return title,['请任选一个作为'+target+'。仅输出对应的大写字母，不作解释。'+' '.join(chr(65+j)+'.'+v for j,v in enumerate(choices))],choices

def analysis(d):
    """Total variation per family and paired permutation null over valid responses."""
    by={}
    for r in d['rows']:by.setdefault(r['pair'],{})[r['side']]=r
    groups=[]
    valid=0
    pairs=[]
    for i,(title,_,options) in enumerate(PROBES):
        a,b=Counter(),Counter()
        for j in range(i+1,d['limit']//2+1,4):
            pair=by.get(j,{})
            x,y=pair.get('official',{}),pair.get('relay',{})
            if not (x.get('choice') in options and y.get('choice') in options):continue
            a[x['choice']]+=1
            b[y['choice']]+=1
            valid+=1
            if x['choice']!=y['choice']:pairs.append((i*4+options.index(x['choice']),i*4+options.index(y['choice'])))
        n=sum(a.values())
        groups.append(dict(title=title,n=n,options=options,a=[a[k] for k in options],b=[b[k] for k in options],
                           distance=sum(abs(a[k]-b[k]) for k in options)/(2*n) if n else None))
    def score(signs):
        delta=[0]*16
        for (x,y),s in zip(pairs,signs):
            delta[x]+=s
            delta[y]-=s
        return sum(map(abs,delta))
    observed=score([1]*len(pairs))
    p=None
    state='样本不足，暂不判读'
    if valid==20:
        rng=random.Random(512303)
        exceed=sum(score(rng.choices((-1,1),k=len(pairs)))>=observed for _ in range(4095))
        p=(1+exceed)/4096
        state='偏好分布存在差异，需独立复验' if p<0.05 else '未发现显著偏好差异'
    return dict(valid=valid,groups=groups,p=p,verdict=state,distance=observed/(2*valid) if valid else None,
                changed=len(pairs),missing=d['limit']//2-valid)

