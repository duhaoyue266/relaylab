// Local scoring only: no network adapter, endpoint or credential.
const engine=require('./dist/index.cjs')
const {claim,text}=JSON.parse(require('node:fs').readFileSync(0,'utf8'))
const local={name:'api',granularity:'response',async *stream(){yield text}}
engine.fingerprint(local,{claim,earlyStopping:false}).then(r=>{
 const answer={status:r.status,count:r.samples.length,verdict:r.claim?.verdict,match:r.model}
 process.stdout.write(JSON.stringify(answer))
}).catch(()=>{process.exitCode=1})
