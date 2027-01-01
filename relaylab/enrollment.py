"""Use explicitly selected vendor origins to build a local, replayable bank."""
import time,hashlib,json,asyncio
from . import bank,mixing,pair,routing,native,standards

def vendor(url,p):
    return url==native.ROOT[p]

def seeds(protocol):
    return [int(hashlib.sha256(f'{protocol}:{bank.DIGEST}:{i}'.encode()).hexdigest()[:12],16) for i in range(bank.SIZE)]

def snapshot(d):
    rows=[r for r in d['rows'] if r['kind']=='验真' and not r.get('task')]
    if len(rows)!=bank.SIZE or [r.get('pair') for r in rows]!=list(range(1,bank.SIZE+1)):return
    if any(not r.get('returned_hash') for r in rows):return
    if sum(r.get('valid') is True for r in rows)<54:return
    if any(r.get('valid') and r.get('choice') not in bank.item(i)[2] for i,r in enumerate(rows)):return
    ids={r['returned_hash'] for r in rows}
    if len(ids)!=1 or [r['seed'] for r in rows]!=seeds(d['protocol']):return
    version=ids.pop()
    counts=standards.readings(d)
    meter=counts if None not in counts and standards.version(d)==version and counts[0]<counts[1]<counts[2] else None
    return dict(id=d['id'],model=d['models'][0],p=d['protocol'],ts=d['epoch'],version=version,meter=meter,answers=routing.answers(dict(rows=rows)))

def collect(db,include_reserved=False):
    groups={}
    for data, in db.execute("select data from reports where json_extract(data,'$.check')='enroll' order by rowid desc"):
        d=json.loads(data)
        if (d['state']!='已完成' or d['mode']!='真实调用' or d.get('bankDigest')!=bank.DIGEST
            or not 0<=time.time()-d['epoch']<72*3600):continue
        if d.get('reservedBlind') and not include_reserved:continue
        a=snapshot(d)
        if a:a.update(reserved=bool(d.get('reservedBlind')),imported=bool(d.get('transferred')))
        if a:groups.setdefault((a['p'],a['model']),[]).append(a)
    for rows in groups.values():rows.sort(key=lambda row:row['ts'],reverse=True)
    return groups

def contiguous(rows):
    for i,row in enumerate(rows):
        if row['version']!=rows[0]['version']:return rows[:i]
    return rows

def build(db,groups=None):
    if groups is None:groups=collect(db)
    groups={k:contiguous(v) for k,v in groups.items()}
    out={}
    for key,aa in groups.items():
        if len(aa)<2 or aa[0]['version']!=aa[1]['version']:continue
        for (proto,other),bb in groups.items():
            if proto!=key[0] or len(bb)<2 or bb[0]['version']!=bb[1]['version'] or bb[0]['version']==aa[0]['version']:continue
            # Freeze contrasts on the first two runs of each current version.
            runs=aa[-2:]+bb[-2:]
            prof=mixing.fit([r['answers'] for r in runs])
            if not prof['eligible']:continue
            # Only subsequent independent target batches may set the threshold.
            cutoff=max(r['ts'] for r in runs)
            hold=[r for r in aa[:-2] if r['ts']>cutoff]
            cal=mixing.calibrate(prof,[r['answers'] for r in hold])
            if key in out and (bool(out[key]['calibration']),len(out[key]['profile']['items']))>=(bool(cal),len(prof['items'])):continue
            ids=[r['id'] for r in runs]
            out[key]=dict(id='auto-'+mixing.digest(ids+[r['id'] for r in hold])[:16],b=other,seeds=seeds(proto),
                          targetVersion=aa[0]['version'],threshold=cal['threshold'] if cal else .15,calibration=cal,held=len(hold),holdIds=[r['id'] for r in hold],
                          profile=prof,parents=ids,expiry=min(r['ts'] for r in runs)+72*3600)
        if key not in out:
            stable=[i for i,(x,y) in enumerate(zip(aa[0]['answers'],aa[1]['answers'])) if x and x==y]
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

