const paths={
 settings:'M4 7h8m4 0h4M4 17h3m4 0h9 M16 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M11 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
 report:'M5 3h10l4 4v14H5z M14 3v5h5 M9 16v-3m3 3v-6m3 6v-4',
 time:'M3 11a9 9 0 1 1 2 7 M3 5v6h5 M12 7v5l4 2',
 play:'M6 4l13 8-13 8z',arrow:'M5 12h14m-6-6 6 6-6 6',chev:'m9 6 6 6-6 6',
 download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
 shield:'M12 2 3 6v6q1 7 9 10 8-3 9-10V6z M8 12l3 3 5-6',
 box:'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5m-9 5v10',
 pulse:'M2 12h5l3-9 4 18 3-9h5',bill:'M5 3h14v18l-4-2-3 2-3-2-4 2z M9 8h6m-6 4h4',
 chart:'M3 20h18M6 16V9m6 7V4m6 12v-5',lab:'M8 3h8m-6 0v7L4 19q0 2 2 2h12q2 0 2-2l-6-9V3 M8 14h8',
 eye:'M2 12Q12-4 22 12 12 28 2 12 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 11v5m0-9v.5'}
function icon(k,n=19){return `<svg class="ico" width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`}
function art(){
 let hills=''
 for(let b=0;b<3;b++){
  for(let i=0;i<35;i++){
   let line=''
   for(let x=0;x<=800;x+=5){
    const k=i/34
    const y=[133,151,168][b]+[33,28,29][b]*k-(b===0?81:64)*Math.exp(-(((x-[525,724,425][b]-k*65)/[119,143,122][b])**2)) + Math.sin(x/59+2*b+k*2)*15
    line+=(x?'L':'M')+x+' '+y.toFixed(1)
   }
   hills+='<path d="'+line+'" fill="none" stroke="'+['#8474e6','#5c4be1','#4932c5'][b]+'" stroke-opacity="'+(.4+i*.011)+'" stroke-width=".85"/>'
  }
 }
 return `<svg viewBox="0 0 800 178" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="fade"><stop stop-color="white" stop-opacity="0"/><stop offset=".47" stop-color="white"/></linearGradient><mask id="mount"><rect width="800" height="178" fill="url(#fade)"/></mask><linearGradient id="sun" x2="0" y2="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#fafaff" stop-opacity=".05"/></linearGradient></defs><g mask="url(#mount)"><circle cx="603" cy="78" r="55" fill="url(#sun)"/><circle cx="603" cy="78" r="69" fill="none" stroke="white" opacity=".54"/>${hills}<g fill="white"><circle cx="390" cy="66" r="3"/><circle cx="745" cy="38" r="2"/><path d="M468 24l2 8 8 2-8 2-2 8-2-8-8-2 8-2zM687 48l1 5 5 1-5 1-1 5-1-5-5-1 5-1z"/></g></g></svg>`
}
const simpleRows=()=>list.filter(x=>!x.pairStats)
function markNav(i){document.querySelectorAll('header nav button').forEach((b,j)=>b.classList.toggle('on',j===i))}
async function signOut(){await api('logout',{});location.reload()}
function latest(){return simpleRows().find(d=>d.state==='运行中')||simpleRows().find(d=>d.mode==='真实调用')||simpleRows().find(d=>d.mode==='历史导入')||simpleRows()[0]}
let chosen=[],retryModel=null
let catalogueTicket='',lookupVersion=0,lookupTimer,choices=[],submitting=false
function dashboard(d){
 view='simple';markNav(0);current=d||list.find(x=>x.check&&['运行中','排队中'].includes(x.state))||simpleRows().find(x=>x.mode==='真实调用')||null
 retryModel=null;chosen=[];clearTimeout(lookupTimer);lookupVersion++;catalogueTicket='';choices=[]
 page.innerHTML=`<div class="welcome"><div><h1>模型质量测评</h1><p>核验模型表现、混合路由与 Token 计费</p><div class="brands"><span>✳ Claude</span><span>◉ GPT</span><span>✦ Gemini</span><span>◈ DeepSeek</span><span>◇ Qwen</span></div></div>
 <section class="last"><div class="flex"><b>最近测评</b><button class="plain" onclick="rankingPage()">渠道榜 ›</button><button class="plain end" onclick="historyPage()">全部记录 ›</button></div><div id="recentList"></div></section></div>
 <div class="work"><section id="summary" class="report"></section><section class="setup"><div class="flex"><h2>测评配置</h2><button class="plain end" onclick="captureGoogle()">原厂采集</button><button class="plain" onclick="demo()">体验示例 ›</button></div>
 <form id="channelForm" autocomplete="off">
 <label>${icon('box',16)} 渠道地址<input id="url" type="url" placeholder="https://api.example.com" spellcheck="false" required></label>
 <label>${icon('shield',16)} API Key<div class="keyline"><input id="key" type="password" required autocomplete="off" placeholder="请输入渠道访问令牌"><button type="button" aria-label="显示或隐藏密钥" class="plain" onclick="$('key').type=$('key').type==='password'?'text':'password'">${icon('eye')}</button></div></label>
 <small class="note">仅向填写的地址读取目录。测评服务转发密钥，不保存。</small>
 <div id="httpWarning" hidden class="price"><b>HTTP 不加密</b><p>密钥、请求和结果可能被他人读取或修改。建议改用 HTTPS，或使用临时限额密钥。</p><label><input type="checkbox" id="httpOkay"> 我同意向 <strong id="httpOrigin"></strong> 明文发送本次密钥和请求</label></div>
 <div class="flex"><label for="modelToggle">${icon('chart',16)} 测评模型系列</label><button type="button" id="retry" class="plain end" onclick="scheduleLookup(0)">重新查询</button></div>
 <select id="modelsInput" style="display:none" disabled><option value="">填写地址和密钥后解锁</option></select>
 <div class="familyPicker"><button type="button" id="modelToggle" aria-controls="modelPanel" aria-expanded="false" class="sourceToggle"><span id="modelLabel"></span><span>⌄</span></button><div id="modelPanel" hidden></div></div>
 <div id="picks" class="flex" style="gap:5px;margin-top:7px;overflow-wrap:anywhere"></div>
 <label>${icon('shield',16)} 期望渠道</label><div id="sourceFields"></div>
 <small class="note">按所选来源核对上游线索，不会更改请求地址或增加费用。</small>
 <div id="errbox" role="alert"></div><div id="estimate" class="price">选择模型后显示请求上限。实际费用以渠道账单为准。</div>
 <details style="margin:12px 0"><summary>私有题库 · 可选</summary>
 <label>业务测试<select id="businessBank" onchange="updateCost()"><option value="">不追加业务题</option></select></label>
 <button type="button" class="plain" onclick="bankEditor()">管理题库</button></details>
 ${serviceOptions()}
 <details style="margin:12px 0"><summary>验收要求与预算 · 可选</summary>
 <label>验收要求<select id="contract"><option value="auto">自动适配目录</option><option value="text">纯文本 · 跳过媒体和工具</option><option value="tool">工具业务 · 必须闭环及嵌套 JSON</option><option value="vision">视觉业务 · 必须识别图片</option></select></label>
 <label>必测型号（可选）<input id="requiredModel" maxlength="96" placeholder="目录缺失时记录，绝不调用目录外型号"></label>
 <label>整组输入预留上限<input id="inputLimit" type="number" min="1" max="10000000" value="2000000" required></label>
 <label>整组时间上限（分钟）<input id="timeLimit" type="number" min="1" max="360" value="90" required></label>
 <label>整组估价上限<input inputmode="decimal" id="cashLimit" placeholder="留空不限制金额"></label>
 <div id="rates" hidden><label>币种<select id="capCurrency"><option>USD</option><option>CNY</option></select></label>
 <label>每百万输入最高价<input inputmode="decimal" id="capIn"></label>
 <label>每百万输出最高价<input inputmode="decimal" id="capOut"></label></div>
 <small>每次按请求体 UTF-8 字节数加 128 预留输入，含媒体编码；按最大输出预留费用。请填含倍率最高价。未计额外服务费，非供应商扣费硬上限。</small></details>
 <button class="primary" id="begin" disabled>←　开始测评</button></form></section></div>`
 setupPickers()
 refreshBanks()
 $('cashLimit').oninput=()=>{$('rates').hidden=!$('cashLimit').value.trim()}
 $('url').oninput=()=>{ $('httpOkay').checked=false;if(catalogueTicket||$('key').value)$('key').value='';scheduleLookup() }
 $('httpOkay').onchange=()=>scheduleLookup(0)
 $('key').oninput=()=>scheduleLookup(1000)

 $('modelsInput').onchange=()=>{
  const v=$('modelsInput').value
  if(v&&!chosen.includes(v)&&chosen.length<4)chosen.push(v)
  $('modelsInput').value=''
  updateCost()
 }
 $('channelForm').onsubmit=e=>{e.preventDefault();if(!$('begin').disabled)runForm('真实调用')}
 paint()
}
function buttonState(){
 if($('begin'))$('begin').disabled=submitting||!catalogueTicket||!chosen.length||list.some(x=>['运行中','排队中'].includes(x.state))
}
function scheduleLookup(delay=750){
 chosen=[];sourceSelections={};const id=++lookupVersion
 clearTimeout(lookupTimer);catalogueTicket='';choices=[]
 const url=$('url').value.trim(),key=$('key').value.trim(),select=$('modelsInput')
 select.disabled=true;select.innerHTML='<option value="">填写地址和密钥后解锁</option>'
 $('errbox').textContent='';buttonState();updateCost()
 const plain=url.startsWith('http://')
 $('httpWarning').hidden=!plain
 $('httpOrigin').textContent=plain?url.split('/').slice(0,3).join('/'):''
 if(!url||!key)return
 if(plain&&!$('httpOkay').checked){select.innerHTML='<option value="">确认 HTTP 风险后读取列表</option>';return}
 if(!/^https?:\/\//.test(url)){$('errbox').textContent='请输入 HTTP 或 HTTPS 渠道地址';return}
 select.innerHTML='<option value="">正在读取模型列表…</option>';modelPicker()
 lookupTimer=setTimeout(async()=>{
 try{
 const q=await api('catalogue',{url,key,httpConfirmed:plain?url.replace(/\/+$/,''):null})
 if(id!==lookupVersion||!select.isConnected)return
 choices=q.models;sourceOptions=q.sources;catalogueTicket=q.ticket
 select.innerHTML='<option value="">请选择模型（'+choices.length+'）</option>'
 for(const m of choices)select.add(new Option(m.id,m.id))
 if(retryModel){
   if(choices.some(x=>x.id===retryModel)){
     chosen=[retryModel]
     const m=choices.find(x=>x.id===retryModel)
     if(m.sources.includes(restoreSource))sourceSelections[m.family]=restoreSource
     restoreSource=null
   }
   else {$('requiredModel').value=retryModel;$('errbox').textContent='复测型号不在目录，将记录缺失；请另选可测型号。'}
   retryModel=null
 }
 select.disabled=!choices.length;updateCost()
 if(!choices.length)throw Error('未找到可用模型')
 }catch(e){if(id===lookupVersion&&select.isConnected){select.innerHTML='<option value="">读取失败，请刷新</option>';$('errbox').textContent=e.message}}
 },delay)
}
function updateCost(){
 const picked=choices.filter(m=>chosen.includes(m.id))
 const selector=$('modelsInput')
 if(catalogueTicket){
    selector.options[0].text=chosen.length?'继续添加模型（已选 '+chosen.length+'/4）':'选择模型 · 最多 4 个（共 '+choices.length+' 个）'
    for(const o of selector.options)o.disabled=chosen.includes(o.value)
    selector.disabled=chosen.length>=4||!choices.length
 }
 $('picks').innerHTML=chosen.map((v,i)=>`<button class="source" type="button" onclick="chosen.splice(${i},1);updateCost()" aria-label="移除 ${esc(v)}">${esc(v)} ×</button>`).join('')
 modelPicker()
 const amount=picked.reduce((s,x)=>s+x.limit+businessCount(),0)
 const msg=amount?'最多 '+amount+' 次请求，单次输出上限 '+Math.max(...picked.map(x=>Math.max(x.normal,x.tokens)))+' Tokens，按实际调用收费。每个模型含三档计量、缓存和深度题等专项，共约 10 万额外输入 Token，媒体另计，按模型分别出分。默认整组 90 分钟、200 万输入预留，可在下方调整。'+(picked.some(x=>x.kind==='numeric')?'含 24 次数字分布辅助采样。':'')+(picked.some(x=>x.kind==='enroll')?'含原厂指纹采集。':''):'选择模型后显示请求上限。实际费用以渠道账单为准。'
 $('estimate').textContent=msg+(amount&&$('ladder')?.checked?' 每型号并发另加最多 8 次。':'')+(amount&&Number($('hours')?.value)?' 另有持续观察，启动前确认总量。':'')+([1,2].some(i=>$('peerUrl'+i)?.value)?' 其他渠道另计。':'')
 $('begin').textContent=chosen.length>1?'开始测评 · '+chosen.length+' 个模型':'开始测评'
 buttonState()
}
async function runForm(mode){
 const live=mode==='真实调用'
 if(submitting)return
 submitting=true;buttonState()
 const data={mode,auto:true,confirm:true,models:live?chosen:'demo-model',key:live?$('key').value:'',ticket:live?catalogueTicket:''}
 try{
 if(live){
   data.expectedChannels=chosenSources()
   data.profile=$('contract').value
   data.requiredModel=$('requiredModel').value.trim()
   if(data.requiredModel&&choices.some(m=>m.id===data.requiredModel)&&!chosen.includes(data.requiredModel))throw Error('请先选中目录中的必测型号')
   data.limits={inputs:Number($('inputLimit').value),minutes:Number($('timeLimit').value),amount:$('cashLimit').value.trim(),input:$('capIn').value.trim(),output:$('capOut').value.trim(),currency:$('capCurrency').value}
 }
 if(live){data.bank=$('businessBank').value;if(!await servicePayload(data))return}
 const x=await api('start',data)
 if(live&&$('key')){for(const i of [1,2])$('peerKey'+i).value='';$('key').value='';$('httpOkay').checked=false;scheduleLookup()}
 modal.close();view='simple';await refresh(x.id)
 if(innerWidth<=810)$('summary')?.scrollIntoView({behavior:'smooth',block:'start'})
 }catch(e){const el=$('sendError')||$('errbox');if(el)el.textContent=e.message}
 finally{submitting=false;buttonState()}
}
function emptyReport(){
 return `<div class="emptyReport"><div class="papers"><div>${icon('shield',40)}<i></i><i></i><i></i><b></b></div></div><h2>暂无测评报告</h2><p>选择模型并开始测评，结果将在这里显示。</p><button class="plain" onclick="rules()">查看评分规则 ›</button></div>`
}
function recent(){
 return simpleRows().slice(0,3).map(d=>`<button class="recentrow" onclick="selectGrade(${list.indexOf(d)})"><span class="source">${esc(d.mode)}</span><span>${esc(d.name)}</span><b style="color:${tone(d.grade)}">${d.grade.points??'—'} · ${d.grade.label}</b> ›</button>`).join('')||'<p>尚无记录</p>'
}
async function communityBank(){
 const refs=await api('community');const bankInfo=await api('standards')
 pop('指纹与计量参考库',libraryTable(bankInfo)+'<p class="hint">原厂直采有效记录 '+bankInfo.direct+' 条 · 可配对 '+bankInfo.pairs+' 个型号 · 同源稳定参考 '+bankInfo.repeats+' 个型号</p><details><summary>数字分布辅助参考 · '+bankInfo.numeric.length+' 组</summary>'+grid(['型号','样本量','日期'],bankInfo.numeric.map(x=>'<tr>'+[x.model,x.samples,x.date].map(cell).join('')+'</tr>'))+'</details><details><summary>Token 三档参考 · '+bankInfo.tokens.length+' 组</summary>'+grid(['型号','协议','输入量'],bankInfo.tokens.map(x=>'<tr>'+[x.model,x.protocol,x.counts.join(' / ')].map(cell).join('')+'</tr>'))+'</details><h3>LogitPing 0.8.0</h3><p class="hint">共 '+refs.length+' 款。只按相同型号和协议匹配，未独立复核。Claude 样本经 OpenRouter 采集。单次统计不能排除混合路由。</p>'+grid(['型号','采集方','协议','采集日期'],refs.map(v=>'<tr>'+[v.id,v.provider,v.apiFormat,v.collectedAt.slice(0,10)].map(cell).join('')+'</tr>')))
}
function trustRules(){
 pop('综合评分 · 80 分合格',`<p class="hint">模型真实性 35 分 · 掺水检测 20 分 · Token 计量 10 分 · 扣费核对 10 分 · 服务质量 25 分。</p>
 <p>以本地有效原厂参考对照本轮行为。只在未检出明显偏离时给真实性分。掺水分还要求有效双参考，无基线时只按基础项判定。未核实项不进入分母，已测分值除以可评满分再乘 100。行为偏离、疑似混合仍记失败。低分可能源于证据不足，不证明换模。</p>
 <p class="hint">Token 按用量字段完整且一致的比例计分。扣费须按本批次逐笔匹配合同价卡与净扣款。没有流水不计扣费分，存在差额最高 79 分。</p>
 <p>服务项汇总交付、可靠性、速度、流式和工具。关键功能失败、交付率低于 80%、无可核用量、版本异常或测到偏离最高 79 分。社区参考只反映行为特征。历史报告保留旧版规则。</p>
 ${current?.grade?.caps?.length?'<p class="hint">本轮限分原因 · '+esc(current.grade.caps.join('，'))+'</p>':''}`)
}

function entries(rows){
 return rows.map(d=>`<button class="entry" onclick="selectGrade(${list.indexOf(d)})"><span class="tile">${icon(d.pairStats?'lab':'report')}</span><div><b>${esc(d.name)}</b><small>${d.date} · ${esc(names[d.protocol])} · ${esc(d.mode)}</small></div><strong class="end" style="color:${tone(d.grade)}">${d.grade.points==null?'':d.grade.points+' 分 · '}${esc(d.grade.label)}</strong>${icon('chev',16)}</button>`).join('')||'<p class="note">暂无测评记录</p>'
}
function selectGrade(i){
 const d=list[i]
 if(d.pairStats)return openReport(i)
 if(view==='simple'){current=d;paint()}else dashboard(d)
 $('summary').scrollIntoView({block:'nearest',behavior:'smooth'})
}
function historyPage(){
 view='history';markNav(1)
 page.innerHTML='<div class="flex"><h1>测评记录</h1><button class="end primary" onclick="dashboard()">新建测评</button></div><section class="recent">'+entries(list)+'</section>'
}
function tone(g){return g.points==null||g.label==='待复核'||g.legacy?'#6652db':g.points>=80?'#0a967e':'#d9564d'}
function paint(){
 const d=current
 $('recentList').innerHTML=recent()
 $('summary').classList.toggle('blank',!d)
 buttonState()
 const head='<div class="flex"><h2>'+icon('report',22)+'测评结果</h2><button class="plain end" onclick="rules()">'+icon('info',15)+'评分规则</button></div>'
 if(!d){$('summary').innerHTML=emptyReport();return}
 const g=d.grade,v=g.points,live=d.state==='运行中',value=v??(live?Math.floor(99*d.rows.length/(d.budget||d.limit)):0)
 const advice=v==null?'':d.mode.includes('模拟')?'模拟 · 覆盖 '+(g.coverage??100)+'%':g.coverage!=null?'覆盖权重 '+g.coverage+'%':v<80?'建议暂缓接入':'可进入业务复测'
 const why=live?(d.phase||'正在检查')+' · '+d.rows.length+' / '+(d.budget||d.limit):v==null?(g.reasons?.[0]||'当前批次不评分'):(g.reasons.length?g.reasons.slice(0,2).join('，'):'')||'本轮各项检查均通过。'
 const group=d.group?list.filter(r=>r.group===d.group).sort((a,b)=>a.position-b.position):[]
 const tabs=d.captureOnly&&group.length?'<p class="hint">原厂采集 · '+group.filter(x=>x.grade.label==='已入库').length+' / '+group.length+' 轮已入库 · <button class="plain" onclick="captureGoogle()">查看基线库</button></p>':group.length>1?'<p class="hint">本组 '+group.length+(d.perf?.paired?' 个渠道 · 合格 ':' 个模型 · 合格 ')+group.filter(x=>x.grade.label==='合格').length+' · 不合格 '+group.filter(x=>x.grade.label==='不合格').length+' · 未出分 '+group.filter(x=>x.grade.points==null).length+' · 待核或旧版 '+group.filter(x=>x.grade.points!=null&&!['合格','不合格'].includes(x.grade.label)).length+'</p><div class="flex" style="gap:6px;flex-wrap:wrap;margin:12px 0">'+group.map(x=>`<button style="font-size:12px;overflow-wrap:anywhere" class="${d.id===x.id?'sel':''}" onclick="selectGrade(${list.indexOf(x)})">${esc(x.perf?.paired?x.perf.label:x.models[0])} · ${x.grade.points==null?x.grade.label:x.grade.points+' · '+x.grade.label}</button>`).join('')+'</div>':''
 $('summary').innerHTML=head+tabs+channelVerdict(d)+businessPanel(d)+perfPanel(d)+`<div class="judgment" style="--tone:${tone(g)}"><div class="ring"><svg viewBox="0 0 160 160"><circle cx="80" cy="80" r="70" fill="none" stroke="#ebeaf6" stroke-width="11"/><circle cx="80" cy="80" r="70" fill="none" stroke="var(--tone)" stroke-width="11" stroke-linecap="round" pathLength="100" stroke-dasharray="${value} 100"/></svg><b>${live?value+'%':v??'—'}</b><small>${live?'当前进度':v==null?d.captureOnly?'原厂采集':'未评分':g.legacy?'旧版折算分':g.label.startsWith('基础')?'基础分 / 100':'综合分 / 100'}</small></div>
 <div><span class="source">${esc(d.mode)}${d.mode.includes('模拟')?' · 仅演示':''}</span><h3>${g.label}</h3><p>${esc(why)}</p></div></div>
 <div class="meta"><b>${esc(d.name)}</b>　·　${d.date}</div>
 <div class="note">${d.switched?'兼容复测成功 · ':''}${esc(names[d.protocol])} ${d.group?' · '+d.position+'/'+d.groupSize:''}</div>
 <div style="padding:4px 0 10px">${g.detail?'<p class="hint">'+esc(g.detail)+'</p>'+receiptSummary(d):g.evidence?assessmentSummary(d):(g.parts||[]).map(a=>`<div class="scoreline"><span style="height:auto;background:none">${a.name}</span><span><em style="width:${pct(a.value,a.max)}"></em></span><b>${a.included===false?'未核实':a.name==='扣费核对'&&!d.settlements?'未核实':a.name==='掺水检测'&&d.check!=='dual'?'未核实':a.name==='模型真实性'&&(!d.proof||d.proof.call==='abstain')?'未核实':a.value+' / '+a.max}</b></div>`).join('')||'<p class="hint">'+esc(d.state)+' · '+d.rows.length+' / '+(d.budget||d.limit)+' 次请求</p>'}</div>
 ${d.check&&d.state==='已完成'&&g.points!=null&&!d.captureOnly?'<button class="plain" onclick="sharePanel()">分享脱敏报告 ›</button>':''}
 <div class="flex bottomrow"><small>${v==null?d.captureOnly?'仅采集参考':'暂不计分':g.legacy?'旧版规则':['special-1','special-2','depth-1','service-7','validation-9'].includes(g.version)?'80 分且关键项通过':'80 分合格'}${advice?" · "+advice:""}</small>${live||group.some(x=>['运行中','排队中'].includes(x.state))?'<button class="end" onclick="api(\'stop\',{})">停止本组</button>':'<button class="plain end" onclick="saveHtml()">'+icon('download',15)+'导出报告</button>'}${!live&&!d.captureOnly&&d.mode==='真实调用'&&d.models?.length===1?'<button class="plain" onclick="retryOne()">复测此型号</button>':''}<button onclick="fullReport()">查看详情 ${icon('arrow',15)}</button></div>`
}
function retryOne(){
 const model=current.models[0]
 const url=$('url').value
 dashboard(current)
 retryModel=model
 restoreSource=current.expectedChannel
 $('contract').value=current.acceptance?.profile||'auto'
 const cfg=current.reservation?.config
 if(cfg){
   $('inputLimit').value=cfg.inputs
   $('timeLimit').value=cfg.minutes
   $('cashLimit').value=cfg.amount||''
   $('rates').hidden=!cfg.amount
   $('capCurrency').value=cfg.currency||'USD'
   $('capIn').value=cfg.input||''
   $('capOut').value=cfg.output||''
 }
 $('url').value=url
 scheduleLookup()
 $('errbox').textContent='重新填写地址和密钥后将自动选择 '+model+'。旧报告保留。'
 $(url?'key':'url').focus()
}
function fullReport(){openReport(list.findIndex(x=>x.id===current.id));window.scrollTo(0,0)}
function rules(){
 if(!current||current.policy==='trust-4'||current.grade.version==='delivery-5')return assessmentRules()
 if(current.check&&current.grade.version!=='trust-2')return trustRules()
 if(current.grade.version==='trust-2')return pop('历史评分 · trust-2','旧规则保留原分。模型行为 35 分，掺水 20 分，用量和扣费各 10 分，服务 25 分。缺失项原计零分，新测评已改为按可核实项折算。')
 pop('综合评分 · 80 分合格',`<p class="hint">满分 100 分。按本批生成步骤计分，达到 80 分为合格。模拟仅作演示，单次试连及专项研究不评分。</p>
 <p>任务交付 45 分，响应可靠性 15 分，30 秒内正确完成 10 分，用量完整性 10 分，流式输出和工具调用各 10 分。各项按通过比例折算，保留两位小数后求和取整。</p>
 <p class="hint">交付率低于 80%、某型号零交付、流式或工具未全部通过、异常暂停，综合分最高 79 分。主动中止不出分。</p>
 <p>用量项检查返回字段，来源、路由和实际账单需独立证据。综合分描述本批渠道服务，不能证明模型身份或费用正确。</p>
 ${current?.grade?.parts?'<p class="hint">本轮加权分 '+current.grade.raw+' 分。'+esc(current.grade.caps.join('，')||'未触发限分')+'</p>':''}`)
}
function demo(){
 pop('体验示例',`<p class="hint">离线模拟不使用你的密钥，不消耗渠道额度。</p><div class="toolbox"><button onclick="runForm('离线模拟')">正常交付 · 体验合格报告</button><button onclick="runForm('断流模拟')">流式中断 · 查看扣分原因</button><button onclick="runForm('掺水模拟')">混合路由 · 后段切换模型</button><button onclick="runForm('降智模拟')">能力下降 · 对照进阶题</button></div><p id="sendError"></p>`)
}
function toolbox(){
 const tools=[['shield','准确率与校准','原厂样本、盲测和玄石对照','validationPanel()'],['chart','渠道质量档案','近 30 天表现、异常及历史','profilesPage()'],['shield','分享与接入','管理链接、API 令牌与 MCP','accessPanel()'],['chart','渠道排行榜','近 30 天真实测评','rankingPage()'],['box','私有题库','导入和管理业务断言','bankEditor()'],['shield','Gemini 原厂采集','采集原厂指纹与计量参考','captureGoogle()'],['box','社区指纹库','查看内置型号、采样日期与协议','communityBank()'],['shield','原厂对照','比较同一批问题的回答','pairForm()'],['box','指纹基线','采集与复核参考模型','library()'],['lab','路由盲测','检查混合路由与行为偏离','routePage()'],['pulse','持续监控','查看可用性、延迟与告警','watches()'],['bill','计费审计','核对所选报告的用量和流水','current?bill():historyPage()'],['chart','批次对比','比较两次测评结果','compare()']]
 pop('专业工具','<div class="toolbox">'+tools.map(([i,a,b,c])=>`<button onclick="modal.close();markNav(2);${c}"><span class="tile">${icon(i)}</span><div>${a}<small>${b}</small></div><span class="end">›</span></button>`).join('')+'</div>')
}
async function refresh(id){
 clearTimeout(timer)
 list=await api('reports')
 current=(!id&&current?.captureOnly&&current?.group&&list.find(x=>x.group===current.group&&x.state==='运行中'))||list.find(x=>x.id===(id||current?.id))||list.find(x=>x.check&&['运行中','排队中'].includes(x.state))||simpleRows().find(x=>x.mode==='真实调用')||null
 if(view==='simple'){if($('summary'))paint();else dashboard(current)}
 else if(view==='history')historyPage()
 else if(view==='report')render()
 if(list.some(d=>['运行中','排队中'].includes(d.state)))timer=setTimeout(()=>refresh(),800)
 else if(current?.series?.state==='运行中')timer=setTimeout(()=>refresh(),60000)
}
refresh()


function libraryTable(info){
 const rows=info.library||[]
 if(!rows.length)return '<p class="price">暂无近 72 小时的有效原厂指纹。社区参考单独展示，不计入直采。</p>'
 return '<div class="scroll">'+grid(['型号 / 协议','本版轮数','参考状态','Token','独立校准','最早到期'],rows.map(r=>'<tr>'+[r.model+' · '+names[r.protocol],r.rounds,r.status+(r.peer?' · '+r.peer:'')+(r.items?' · '+r.items+' 题':''),r.token?'两轮一致':'待复采',r.threshold==null?'—':(r.valid?'有效 '+r.valid:'候选 '+r.n+' / 至少 19')+' · '+(100*r.threshold).toFixed(1)+'%',new Date(r.expiry*1000).toLocaleString()].map(cell).join('')+'</tr>'))+'</div>'
}
async function captureGoogle(){
 const root='https://generativelanguage.googleapis.com'
 pop('Gemini 原厂采集',`<p class="hint">只连接 Google 官方 API，密钥不入库。选择两个不同型号，各采两轮，可自动建立双参考。型号或版本不同时分开存放。</p>
 <div id="gLibrary">正在读取基线…</div>
 <label>Google AI Studio API Key<input id="gKey" autocomplete="off" type="password" placeholder="请输入原厂密钥"></label>
 <button id="gLoad">读取官方型号</button>
 <div id="gList" style="max-height:190px;overflow:auto"></div>
 <label>采集轮数<select id="gRounds"><option value="2">两轮 · 建立稳定参考</option><option value="-1">一轮 · 仅追加盲测留出样本</option><option value="3">双型号各三轮 · 最后一轮留作盲测</option><option value="1">一轮 · 补采或校准</option><option value="19">19 轮 · 独立校准（已有双参考的单型号）</option></select></label>
 <p id="gBudget" class="price">每型号每轮 63 次调用，按原厂实际用量收费。</p>
 <p class="hint">每轮 60 道指纹题、3 次计量。双参考建立后，后续独立批次用于校准，至少需 19 轮有效样本。不会自动追加付费调用。</p>
 <p id="gError" role="alert"></p><button class="primary" disabled id="gStart">开始采集</button>`)
 const box=$('gLibrary'),key=$('gKey'),load=$('gLoad'),go=$('gStart'),area=$('gList'),err=$('gError'),rounds=$('gRounds'),budget=$('gBudget')
 let ticket='',stamp=0
 api('standards').then(x=>box.innerHTML=libraryTable(x)).catch(e=>box.textContent=e.message)
 const selected=()=>Array.from(area.querySelectorAll('input:checked'),n=>n.value)
 function update(){
   const count=selected().length,n=count*Math.abs(Number(rounds.value))
   go.disabled=(rounds.value==="3"&&count!==2)||!ticket||!count||count>4||(n>=19&&count!==1)||submitting||list.some(d=>['运行中','排队中'].includes(d.state))
   budget.textContent=rounds.value==="3"&&count!==2?"留出盲测请选择两个不同型号":n>=19&&count>1?'批量校准仅可选择一个型号':count>4?'每次最多选择 4 个型号':n?'最多 '+n*63+' 次原厂请求，单次输出上限 1024 Token，串行约需至少 '+Math.ceil(3*(n*63-1)/60)+' 分钟，按原厂实际用量收费。':'每型号每轮 63 次调用，按原厂实际用量收费。'
 }
 key.oninput=()=>{stamp++;ticket='';area.replaceChildren();load.disabled=false;err.textContent='';update()}
 area.onchange=rounds.onchange=update
 load.onclick=async()=>{
   if(!key.value.trim()){err.textContent='请输入 Google 原厂密钥';return}
   const id=++stamp
   ticket='';update();load.disabled=true;err.textContent='正在连接 Google…'
   try{
     const q=await api('catalogue',{url:root,key:key.value.trim()})
     if(id!==stamp||!key.isConnected)return
     if(!q.google)throw Error('目录来源异常')
     const models=q.models.filter(x=>x.kind==='enroll'&&/^gemini-[\w.-]+$/.test(x.id))
     area.replaceChildren()
     for(const m of models){
       const label=document.createElement('label'),input=document.createElement('input')
       input.type='checkbox';input.value=m.id;input.style.width='auto'
       label.append(input,' '+m.id);area.append(label)
     }
     ticket=q.ticket
     err.textContent=models.length?'':'该密钥未列出可采集的 Gemini 型号'
   }catch(e){if(id===stamp)err.textContent=e.message}
   finally{if(id===stamp){load.disabled=false;update()}}
 }
 go.onclick=async()=>{
   if(go.disabled)return
   if(rounds.value==='3'&&!confirm('确认两个型号各采三轮，最多 378 次原厂请求？第三轮不参与训练。'))return
   if(rounds.value==='19'&&!confirm('确认执行最多 1197 次原厂请求？费用按 Google 实际调用收取。'))return
   go.disabled=true;submitting=true
   const payload={mode:'真实调用',auto:true,confirm:true,key:key.value.trim(),ticket,models:selected(),captureRounds:Number(rounds.value)}
   key.value='';ticket=''
   try{
     const result=await api('start',payload)
     modal.close();view='simple';dashboard();await refresh(result.id)
   }catch(e){err.textContent=e.message+'，请重新读取目录'}
   finally{submitting=false;update();buttonState()}
 }
 modal.addEventListener('close',()=>{key.value='';stamp++;ticket=''},{once:true})
}
