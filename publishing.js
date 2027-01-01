function revealGrant(value){
 const out=$('grantOut')
 out.innerHTML='<p class="hint">仅本次显示，请妥善保存。</p><input readonly style="width:100%"><button>复制</button>'
 const text=out.querySelector('input')
 text.value=value
 modal.addEventListener('close',()=>{text.value='';out.replaceChildren()},{once:true})
 out.querySelector('button').onclick=async e=>{const btn=e.target;text.select();try{await navigator.clipboard.writeText(value);btn.textContent='已复制'}catch{btn.textContent='已选中，请手动复制'}}
}
async function sharePanel(){
 const report=current.id
 const d=await api('grants',{kind:'share',action:'preview',hours:24,report})
 pop('分享脱敏报告',`<p class="hint">持有链接的人可查看下方内容。隐藏型号、渠道、题目、密钥、流水和原始回答。撤销可阻止后续访问，已保存的副本无法收回。</p>
 <h3>${esc(d.mode)} · ${esc(d.score)} 分 · ${esc(d.verdict)}</h3>
 <p>${esc(d.date)} · ${esc(d.protocol)} · ${esc(d.method)} · 覆盖 ${esc(d.coverage)}%</p>
 <details><summary>预览分项</summary>${grid(['项目','得分','权重'],d.parts.map(p=>'<tr>'+[p.name,p.earned,p.weight].map(cell).join('')+'</tr>'))}</details>
 <label>有效期<select id="grantTTL"><option value="1">1 小时</option><option value="24" selected>24 小时</option><option value="168">7 天</option></select></label>
 <div class="flex"><button onclick="accessPanel()">管理与撤销</button><button class="primary end" id="grantMake">生成链接</button></div><div id="grantOut"></div>`)
 grantAction({kind:'share',report})
}
function grantAction(fields){
 const btn=$('grantMake'),out=$('grantOut')
 btn.onclick=async()=>{
  btn.disabled=true
  try{
   const q=await api('grants',{...fields,scope:$('grantScope')?.value,action:'create',hours:Number($('grantTTL').value)})
   if(!out.isConnected)return
   revealGrant(fields.kind==='share'?new URL('share#'+q.secret,location.href).href:q.secret)
   if(fields.kind==='api')await drawGrants()
  }catch(e){out.textContent=e.message;btn.disabled=false}
 }
}
async function drawGrants(){
 const area=$('grantList'),items=await api('grants')
 if(!area?.isConnected)return
 area.innerHTML=items.length?grid(['类型','范围','到期时间','操作'],items.map((v,i)=>'<tr>'+[v.kind==='api'?'API '+v.id.slice(0,6):'分享 '+v.id.slice(0,6),v.kind==='api'?(v.scope==='read'?'只读':'可测评'):v.scope,new Date(v.expires*1000).toLocaleString()].map(cell).join('')+'<td>'+(v.revoked?'已撤销':v.expires*1000<=Date.now()?'已过期':'<button data-revoke="'+i+'">撤销</button>')+'</td></tr>')):'<p>暂无链接或令牌</p>'
 for(const btn of area.querySelectorAll('[data-revoke]'))btn.onclick=async()=>{
   if(!confirm('立即撤销？已发出的请求仍可能产生费用。'))return
   await api('grants',{action:'revoke',id:items[Number(btn.dataset.revoke)].id})
   $('grantOut').replaceChildren()
   await drawGrants()
 }
}
async function accessPanel(){
 pop('分享与接入',`<div id="grantList"></div><h3>创建 API 令牌</h3>
 <p class="hint">只读令牌可查看所有报告摘要及渠道档案。测评令牌还可使用另行提供的渠道密钥发起付费测评。令牌不能管理分享或读取原始题库。</p>
 <div class="flex"><select id="grantScope"><option value="read">只读</option><option value="run">可发起测评</option></select>
 <select id="grantTTL"><option value="24">24 小时</option><option value="168">7 天</option><option value="720">30 天</option></select>
 <button id="grantMake" class="primary end">创建令牌</button></div><div id="grantOut"></div>
 <details><summary>REST 与 MCP 接入</summary><p>基础地址 <code>${esc(new URL('v1/',location.href).href)}</code></p><p>使用 Authorization: Bearer 令牌访问 GET reports 和 GET channels。MCP 客户端运行仓库中的 relaylab_mcp.py，使用环境变量配置。</p><a target="_blank" rel="noreferrer" href="https://github.com/duhaoyue266/relaylab/blob/main/docs/api.md">查看接入文档</a></details>`)
 grantAction({kind:'api'})
 await drawGrants()
}
async function profilesPage(){
 const data=await api('profiles')
 pop('渠道质量档案',`<p class="hint">近 30 天，按地址标识、型号、协议、验收和版本分组。分数变化只比较最近两次有分报告。</p><select id="profilePick" style="width:100%"></select><div id="profileBody"></div>`)
 const select=$('profilePick'),body=$('profileBody')
 if(!data.length){select.hidden=true;body.textContent='暂无可用真实测评';return}
 data.forEach((d,i)=>select.add(new Option([d.channel.slice(0,8),d.model,d.protocol,d.profile,d.version,d.ladder?'阶梯':'串行',d.hours+'h',d.bank?.slice(0,8)].filter(Boolean).join(' · '),i)))
 select.onchange=()=>{
  const d=data[select.selectedIndex]
  body.innerHTML='<div class="grid">'+box('合格 / 已结束',d.passed+' / '+d.attempts,'含未完成')+box('综合分中位',d.median,d.scored+' 次有分')+box('最近变化',d.change,'分')+box('首答中位',d.ttft,'毫秒')+'</div><p>返回名变化 '+d.aliases+' 轮 · 账单一致 '+d.billed+' 轮</p><p class="hint">'+esc(Object.entries(d.errors).map(([k,v])=>k+' × '+v).join('，')||'暂无已分类异常')+'</p>'+grid(['日期','结论','分数','覆盖',''],d.recent.map((r,i)=>'<tr>'+[r.date,r.verdict,r.score,r.coverage==null?'—':r.coverage+'%'].map(cell).join('')+'<td><button data-doc="'+i+'">报告</button></td></tr>'))
  for(const btn of body.querySelectorAll('[data-doc]'))btn.onclick=()=>{const i=list.findIndex(x=>x.id===d.recent[Number(btn.dataset.doc)].id);if(i>=0){modal.close();selectGrade(i)}}
 }
 select.onchange()
}
