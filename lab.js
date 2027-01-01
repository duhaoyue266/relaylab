let labTimer,refRows=[],watchRows=[],labVersion=0
const opLabels={capture:'原厂采集',calibrate:'同源复采',compare:'中转复核'}
const hosts={chat:'api.openai.com',responses:'api.openai.com',messages:'api.anthropic.com',gemini:'generativelanguage.googleapis.com'}
function protocolPicker(){
 return '<label>协议<select id="lp" onchange="labCost()">'+Object.keys(names).map(p=>'<option value="'+p+'">'+names[p]+'</option>').join('')+'</select></label>'
}
function labMode(){return '<label>运行环境<select id="lm" onchange="labCost()"><option value="demo">本地模拟 · 不联网</option><option value="live">真实调用 · 按量付费</option></select></label>'}
const stamp=ts=>ts?new Date(ts*1000).toLocaleString():'—'
const badge=(txt,warn=false)=>'<span class="tag '+(warn?'bad':'')+'">'+esc(txt)+'</span>'
let editing={}
function showLabForm(action,id){
 const ref=refRows.find(v=>v.id===id),watch=watchRows.find(v=>v.id===id)
 const item=ref||watch,monitor=['new','resume'].includes(action)
 editing={action,ref,watch,item,monitor}
 pop(monitor?(watch?'恢复监控':'新建监控'):opLabels[action],`
 ${item?'<p class="hint">'+esc(item.model)+' · '+names[item.protocol]+' · '+(item.live?'真实调用':'隔离模拟')+'</p>':labMode()+protocolPicker()+'<label>精确模型 ID<input id="lid" value="demo-model" autocomplete="off"></label>'}
 ${action==='capture'?'<label>采集环境代号（区域或网络）<input id="lr" value="local"></label>':''}
 ${action==='compare'&&!item.live?'<label>对照场景<select id="same"><option value="no">模拟明显偏离</option><option value="yes">模拟同分布</option></select></label>':''}
 ${action==='capture'?'<label id="variantLabel">模拟偏好<select id="variant"><option value="0">参考组 A</option><option value="1">参考组 B</option></select></label>':''}
 ${monitor&&!watch?`<div class="flex"><label>检查方式<select id="lstream"><option value="text">普通回复</option><option value="stream">流式回复</option></select></label><label>采样上限<select id="ll">${[3,6,12,24,48].map(n=>'<option>'+n+'</option>').join('')}</select></label><label>真实间隔<select id="li"><option value="1800">30 分钟</option><option value="300">5 分钟</option><option value="900">15 分钟</option><option value="3600">60 分钟</option><option value="60">1 分钟</option></select></label><label>慢响应阈值（秒）<select id="lt"><option>15</option><option>5</option><option>30</option><option>60</option></select></label></div>`:''}
 <div id="lremote" hidden>${monitor||action==='compare'?'<label>中转 HTTPS 根地址<input id="ltarget" value="'+esc(watch?.host||'')+'" placeholder="https://api.example.com"></label>':''}
 <label id="keylabel">临时密钥</label><input type="password" id="lk" autocomplete="off" style="width:100%">
 <label><input type="checkbox" id="lc"> 已授权所选目标，已在上游设置额度，接受费用</label></div>
 <p class="hint" id="lcost"></p><button class="primary" id="ls" onclick="launchLab()">确认开始</button> <small id="lerror"></small>`)
 labCost()
}
function labCost(){
 const {action,item,monitor}=editing
 const live=item?item.live:$('lm').value==='live'
 const p=item?.protocol||$('lp').value
 $('lremote').hidden=!live
 if($('variantLabel'))$('variantLabel').hidden=live
 $('keylabel').textContent=(monitor||action==='compare'?'中转专用':'原厂专用 · '+hosts[p])+'临时密钥'
 $('lcost').textContent=monitor?
 (live?'首次立即执行，间隔从上次结束起算。24 小时内按次数上限停止。仅服务在线时运行。':'每 2 秒离线演练，第 2 次模拟异常，第 3 次恢复。'):
 (action==='capture'?'采集 20 个唯一题面，保留 14 天有效期。':action==='calibrate'?'用原题复采 20 次，有效期 72 小时。':'只向中转发送原先的 20 题，不再调用原厂。')
 if(live)$('lcost').textContent+=' 单次输出上限 1024 Tokens，价格未知。'
}
async function launchLab(){
 const {item,action,monitor}=editing
 const live=item?item.live:$('lm').value==='live'
 const data={live,action,variant:live?0:Number($('variant')?.value||0),id:item?.id,parent:item?.id,protocol:item?.protocol||$('lp').value,model:item?.model||$('lid').value,
 stream:$('lstream')?.value==='stream',region:$('lr')?.value,limit:Number($('ll')?.value),threshold:Number($('lt')?.value),interval:Number($('li')?.value),
 key:live?$('lk').value:'',target:live?$('ltarget')?.value:'',confirm:$('lc').checked,same:$('same')?.value==='yes'}
 $('ls').disabled=true
 try{await api(monitor?'watches':'references',data);modal.close();if(monitor)await watches();else await library()}
 catch(e){if($('ls')){$('ls').disabled=false;$('lerror').textContent=e.message}}
}
function labDetail(id,monitor=false){
 const d=(monitor?watchRows:refRows).find(r=>r.id===id)
 pop('本地证据 · '+esc(d.model),'<p class="hint">'+esc(d.id)+' · '+names[d.protocol]+'</p><button onclick="fileOut(\'evidence-'+id+'.json\',document.getElementById(\'payload\').textContent)">导出 JSON</button><pre id="payload">'+esc(JSON.stringify(d,null,2))+'</pre>')
}
function distances(a,b){
 const values=[]
 for(const title of new Set(a.rows.map(r=>r.case))){
  const frequencies=d=>{
   const rows=d.rows.filter(x=>x.valid&&x.case===title)
   const f=new Map()
   for(const r of rows)f.set(r.choice,(f.get(r.choice)||0)+1/rows.length)
   return f
  }
  const l=frequencies(a),r=frequencies(b)
  if(!l.size||!r.size)return null
  const distance=[...new Set([...l.keys(),...r.keys()])].reduce((s,k)=>s+Math.abs((l.get(k)||0)-(r.get(k)||0)),0)/2
  values.push({title,distance})
 }
 if(values.length!==4)return null
 return {values,avg:values.reduce((s,r)=>s+r.distance,0)/values.length}
}
function distinguish(b,checks,children){
 if(b.eligibility!=='可筛查'||!checks.length)return ''
 const repeat=distances(b,checks[0])
 if(!repeat)return ''
 const peers=refRows.filter(p=>p.action==='capture'&&p.eligibility==='可筛查'&&p.model!==b.model&&p.protocol===b.protocol&&p.live===b.live&&p.region===b.region&&p.version===b.version)
 const candidates=peers.map(p=>({model:p.model,d:distances(b,p)})).filter(x=>x.d).sort((a,b)=>a.d.avg-b.d.avg)
 const nearest=candidates[0]
 const test=children.find(x=>x.action==='compare'&&x.stats?.valid===20)
 const result=test&&distances(b,test)
 const evidence=nearest?('最接近的其他参考 '+esc(nearest.model)+' · 距离 '+nearest.d.avg.toFixed(3)+' · '+(nearest.d.avg<=repeat.avg?'不同型号的差异没有超过同源波动，不能区分':'观察到参考差异，尚需独立盲测')):'缺少同协议、同区域、其他型号的有效参考，无法评估区分力'
 return `<p class="hint">同源复采距离 ${repeat.avg.toFixed(3)}　·　${evidence}。各次选项顺序可能不同，跨型号距离仅用于选题，不能用来认定替代型号。</p>
 <details><summary>逐题组区分力和版本信号</summary><p class="muted">复采于 ${esc(checks[0].date)} · 复采有效至 ${stamp(Math.min(checks[0].ts+259200,b.ts+1209600))} · 其他参考 ${candidates.length} 批</p>
 ${grid(['题组','同源距离','最近异型号距离','最近复核距离'],repeat.values.map((v,i)=>'<tr>'+[v.title,v.distance.toFixed(3),nearest?.d.values[i].distance.toFixed(3),result?.values[i].distance.toFixed(3)].map(cell).join('')+'</tr>'))}
 ${test?'<p>最近复核返回型号与原厂'+(test.rows.some(x=>!x.returned_hash)?'存在缺失':test.stats.versionChange?'有差异':'一致')+'。返回字段只作线索。授权来源、账号调度未验证。</p>':''}</details>`
}
function refCard(b){
 const children=refRows.filter(v=>v.parent===b.id)
 const checks=children.filter(v=>v.action==='calibrate')
 const ready=b.eligibility==='可筛查',busy=b.state==='运行中'||children.some(x=>x.state==='运行中')
 const enabled=['可筛查','待复采','复采异常','需更新复采'].includes(b.eligibility)
 return `<section><div class="flex"><h2>${esc(b.model)}</h2>${badge(names[b.protocol])}${badge(b.live?'原厂直采':'隔离模拟')}${badge(b.state=='已完成'?b.eligibility:b.state,!ready)}
 <button class="end" onclick="labDetail('${b.id}')">基线证据</button>
 ${busy?'<button onclick="api(\'stop\',{})">停止采样</button>':enabled?`<button onclick="showLabForm('calibrate','${b.id}')">同源复采</button>${ready?`<button class="primary" onclick="showLabForm('compare','${b.id}')">复核中转</button>`:''}`:''}</div>
 <p class="muted">${esc(b.target)} · ${esc(b.region)} · ${b.version} · ${b.date} · 到期 ${stamp(b.ts+14*86400)} · 有效 ${b.rows.filter(r=>r.valid).length}/20</p>
 <div class="tiles">${[...new Set(b.rows.map(r=>r.case))].map(title=>{
 let a=b.rows.filter(r=>r.case===title&&r.valid)
 return '<div><b>'+esc(title)+'</b><div style="display:flex" class="track">'+[...new Set(a.map(x=>x.choice))].sort().map((v,i)=>'<div style="background:'+['#007d71','#54ac9f','#dca24a','#8194ad'][i]+';width:'+pct(a.filter(x=>x.choice===v).length,5)+'"></div>').join('')+'</div><small>'+[...new Set(a.map(x=>x.choice))].sort().map(v=>esc(v)+' × '+a.filter(x=>x.choice===v).length).join('　')+'</small></div>'
 }).join('')}</div>
 ${distinguish(b,checks,children)}
 ${!checks.length?'<p class="hint">先复采同一参考端，核对题面、返回版本与偏好分布，再开放中转筛查。</p>':''}
 ${children.length?grid(['时间','任务','有效','分布距离','置换 p','判断','记录'],children.map(x=>`<tr onclick="labDetail('${x.id}')">${[x.date,opLabels[x.action],x.rows.filter(r=>r.valid).length+'/20',x.stats?.distance?.toFixed(3),x.stats?.p?.toFixed(5),x.stats?.verdict||x.state,'展开 ›'].map(cell).join('')}</tr>`)):''}</section>`
}
async function library(){
 view='refs';clearTimeout(labTimer)
 const id=++labVersion
 const data=await api('references')
 if(view!=='refs'||id!==labVersion)return
 refRows=data
 const bases=data.filter(d=>d.action==='capture'),official=bases.filter(b=>b.live)
 page.innerHTML=`<div class="lab"><div class="flex"><h1>原厂指纹基线库</h1><button class="end primary" onclick="showLabForm('capture')">＋ 采集基线</button></div>
 <p class="muted">每批 20 题 · 4 个偏好维度 · 模型、协议、区域、题面一一对应</p>
 <div class="grid">${box('原厂采集',official.length,'仅计固定原厂地址')+box('可筛查',official.filter(b=>b.eligibility==='可筛查').length,'同源复采有效')+box('真实中转复核',data.filter(b=>b.live&&b.action==='compare').length,'以批次为单位')+box('模拟基线',bases.length-official.length,'不进入原厂统计')}</div>
 <p class="hint">实验性筛查 · 先采集，再复采，最后复核。按题交换端点标签 4,095 次，比较总变差距离。p 小于 0.05 仅提示偏好变化。重复题型、缓存与路由可能影响结果，未经盲测校准。不能据此确认换模或 OAuth 来源。</p>
 <h2>一键测评 · 60 题参考</h2>${autoShelf()}<h2>专项采集 · 20 题参考</h2>${official.map(refCard).join('')||'<section>尚无原厂实测记录。选择「采集基线」并使用原厂限额凭据。</section>'}
 <h2>离线演练</h2>${bases.filter(b=>!b.live).map(refCard).join('')||'<section>选择本地模拟可演练复采、同分布和偏离场景，无需密钥。</section>'}</div>`
 if(data.some(x=>x.state==='运行中'))labTimer=setTimeout(()=>{if(view==='refs')library()},800)
}
async function pauseWatch(id){await api('watches',{action:'pause',id});await watches()}
async function watches(){
 view='watch';clearTimeout(labTimer)
 const id=++labVersion
 const data=await api('watches')
 if(view!=='watch'||id!==labVersion)return
 watchRows=data
 page.innerHTML=`<div class="lab"><div class="flex"><h1>持续监控</h1><button class="end primary" onclick="showLabForm('new')">＋ 新建监控</button></div>
 <p class="hint">监测短文本交付与延迟，每轮一个全新标识。告警仅保留在本地。连续 3 次失败或遇到鉴权、限流、重定向即暂停。关闭浏览器后服务继续执行，服务重启后需重新授权。</p>
 ${data.map(w=>{
 const a=w.rows,n=a.length,active=w.state==='运行中'
 return `<section><div class="flex"><h2>${esc(w.model)}</h2>${badge(names[w.protocol])}${badge(w.live?'真实监控':'本地模拟')}${badge(w.state)}${badge(w.alarm?'异常中':n?'最近正常':'待采样',w.alarm)}
 <button class="end" onclick="labDetail('${w.id}',true)">查看证据</button>${active?`<button onclick="pauseWatch('${w.id}')">暂停</button>`:!w.series&&n<w.limit&&Date.now()/1000<w.expiry?`<button onclick="showLabForm('resume','${w.id}')">恢复</button>`:''}</div>
 <p class="muted">${esc(w.host)} · 间隔 ${w.interval} 秒 · 阈值 ${w.threshold} 秒 · 截止 ${stamp(w.expiry)} · 下次 ${stamp(w.next)}</p>
 <div class="grid">${box('已采样',n+' / '+w.limit,'不自动重试')+box('正确率',pct(a.filter(ok).length,n),'短文本精确核对')+box('限时交付率',pct(a.filter(x=>ok(x)&&x.ms<=w.threshold*1000).length,n),'含失败与超时')+box('最近耗时',sec(a.at(-1)?.ms),'端到端')}</div>
 ${w.summary?'<p class="hint">'+esc(seriesText(w.summary))+'</p>'+streamSummary(w.summary.latencyStats):''}${w.stream?streamSummary(w.streamStats):''}<div class="bars" style="height:72px">${a.map(x=>`<button title="#${x.seq} ${x.result} ${sec(x.ms)}" style="height:${100*x.ms/Math.max(1,...a.map(x=>x.ms))}%;background:${!ok(x)?'#de735f':x.ms>w.threshold*1000?'#daa941':'#008574'}"></button>`).join('')}</div>
 <p class="muted">${w.alerts.map(x=>esc(x.time.slice(11,19))+' #'+x.seq+' '+esc(x.message)).join('　 →　 ')||'暂无告警'}</p></section>`
 }).join('')||'<section>暂无监控计划。可先演练 3 次模拟请求，观察异常与恢复。</section>'}</div>`
 if(data.some(x=>x.state==='运行中'))labTimer=setTimeout(()=>{if(view==='watch')watches()},1500)
}
