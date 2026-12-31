"""Use explicitly selected vendor origins to build a local, replayable bank."""
import time,hashlib,json,asyncio
from . import bank,mixing,pair,routing,native

def vendor(url,p):
    return url==native.ROOT[p]

def seeds(protocol):
    return [int(hashlib.sha256(f'{protocol}:{bank.DIGEST}:{i}'.encode()).hexdigest()[:12],16) for i in range(bank.SIZE)]

def snapshot(d):
    rows=[r for r in d['rows'] if r['kind']=='验真' and not r.get('task')]
    if len(rows)!=bank.SIZE or any(not r.get('valid') or not r.get('returned_hash') for r in rows):return
    ids={r['returned_hash'] for r in rows}
    if len(ids)!=1 or [r['seed'] for r in rows]!=seeds(d['protocol']):return
    return dict(id=d['id'],model=d['models'][0],p=d['protocol'],ts=d['epoch'],version=ids.pop(),answers=routing.answers(dict(rows=rows)))

def build(db):
    groups={}
    for data, in db.execute("select data from reports where json_extract(data,'$.check')='enroll' order by rowid desc"):
        d=json.loads(data)
        if (d['state']!='已完成' or d['mode']!='真实调用' or d.get('bankDigest')!=bank.DIGEST
            or time.time()-d['epoch']>=72*3600):continue
        a=snapshot(d)
        if a:groups.setdefault((a['p'],a['model']),[]).append(a)
    out={}
    for key,aa in groups.items():
        if len(aa)<2 or aa[0]['version']!=aa[1]['version']:continue
        for (proto,other),bb in groups.items():
            if proto!=key[0] or len(bb)<2 or bb[0]['version']!=bb[1]['version'] or bb[0]['version']==aa[0]['version']:continue
            runs=aa[:2]+bb[:2]
            prof=mixing.fit([r['answers'] for r in runs])
            if not prof['eligible']:continue
            if key in out and len(out[key]['profile']['items'])>=len(prof['items']):continue
            ids=[r['id'] for r in runs]
            out[key]=dict(id='auto-'+mixing.digest(ids)[:16],b=other,seeds=seeds(proto),threshold=.15,
                          profile=prof,parents=ids,expiry=min(r['ts'] for r in runs)+72*3600)
        if key not in out:
            stable=[i for i,(x,y) in enumerate(zip(aa[0]['answers'],aa[1]['answers'])) if x==y]
            if len(stable)>=30 and len({i%12 for i in stable})>=8:
                ids=[x['id'] for x in aa[:2]]
                out[key]=dict(id='repeat-'+mixing.digest(ids)[:16],parents=ids,stable=stable,
                              answers=aa[0]['answers'],seeds=seeds(key[0]),expiry=aa[1]['ts']+72*3600)
    return out

async def enroll(d,url,key,event,save,consume):
    if not vendor(url,d['protocol']) or d['mode']!='真实调用':raise ValueError()
    d.update(phase='原厂指纹采集',bankDigest=bank.DIGEST)
    offset=len(d['rows'])
    q=dict(id=d['id'],mode=d['mode'],profile='fingerprint',single='official',models=d['models'],protocol=d['protocol'],
           limit=bank.SIZE,rows=[],seeds=seeds(d['protocol']),bank=True)
    def sync(_):
        d['rows'][offset:]=[dict(r,seq=offset+i+1,kind='验真') for i,r in enumerate(q['rows'])]
        save(d)
    await pair.execute(q,dict(target=url,refkey=key),event,sync,consume)
    d['enrolled']=bool(snapshot(d))
    d['probePaused']=q['state']=='安全暂停'

