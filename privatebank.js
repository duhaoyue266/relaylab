const businessCount=()=>Number($('businessBank')?.selectedOptions[0]?.dataset.count||0)
async function refreshBanks(selected){
 const select=$('businessBank')
 if(!select)return
 const previous=selected||select.value
 try{
  const banks=await api('banks')
  if(!select.isConnected)return
  select.replaceChildren(new Option('不追加业务题',''))
  for(const b of banks){
   const option=new Option(b.name+' · '+b.count+' 题 · '+b.id.slice(0,8),b.id)
   option.dataset.count=b.count
   select.add(option)
  }
  select.value=banks.some(x=>x.id===previous)?previous:''
  updateCost()
 }catch(e){select.disabled=true;select.options[0].text='题库不可用'}
}
async function bankEditor(){
 const sample=JSON.stringify({name:'客服验收',cases:[
  {prompt:'将 15 元换算成分，只回复数字。',rule:'exact',expected:'1500'},
  {prompt:'用一句话提醒客户保留发票。',rule:'contains',expected:'发票'},
  {prompt:'仅以 JSON 返回 qty 为数字 3 的对象。',rule:'json',expected:'{"qty":3}'}]},null,2)
 pop('私有题库',`<p class="hint">题库保存在管理员数据库。仅选用时将题面发给选定渠道。请先脱敏，禁止填写密钥。修改后重新导入会保留新版本。</p>
 <div id="bankRows"></div><h3>导入 JSON</h3>
 <p class="hint">每版 1–20 题，最多 64 KiB。exact 精确匹配，contains 包含文字，json 严格核对字段、类型和数组顺序。expected 使用字符串。</p>
 <input type="file" accept=".json" id="caseFile"><textarea style="box-sizing:border-box;width:100%;height:175px;margin:10px 0;border:1px solid #d9def0;border-radius:12px;padding:14px" id="caseText" placeholder="粘贴 JSON"></textarea>
 <p id="caseError" role="alert"></p><div class="flex"><button id="loadExample">填入示例</button><button class="primary end" id="saveCases">保存题库</button></div>`)
 const area=$('caseText'),error=$('caseError'),box=$('bankRows')
 $('loadExample').onclick=()=>area.value=sample
 $('caseFile').onchange=async e=>{
  area.value=''
  const file=e.target.files[0]
  if(!file)return
  if(file.size>100000){error.textContent='文件过大';return}
  area.value=await file.text()
 }
 async function draw(){
  const banks=await api('banks')
  box.innerHTML=banks.length?grid(['题库','版本','题数',''],banks.map((b,i)=>'<tr>'+[b.name,b.id.slice(0,8),b.count].map(cell).join('')+'<td><button data-remove="'+i+'">删除</button></td></tr>')):'<p>尚无题库，可先填入示例。</p>'
  for(const el of box.querySelectorAll('[data-remove]'))el.onclick=async()=>{
   if(!confirm('删除此版本的题面和预期答案？历史成绩保留。'))return
   try{await api('banks',{action:'delete',id:banks[Number(el.dataset.remove)].id});await draw();await refreshBanks()}catch(e){error.textContent=e.message}
  }
 }
 $('saveCases').onclick=async()=>{
  try{
   const payload=JSON.parse(area.value)
   if(!payload||'action' in payload||!Array.isArray(payload.cases))throw Error('请按示例填写题库')
   const saved=await api('banks',payload)
   await refreshBanks(saved.id)
   if($('businessBank')){$('businessBank').closest('details').open=true;modal.close()}
   else {area.value='';await draw()}
  }catch(e){error.textContent=e instanceof SyntaxError?'JSON 格式有误':e.message}
 }
 try{await draw()}catch(e){error.textContent=e.message}
}
function businessFacts(d){
 const b=d.businessResult
 return b?{'业务题库':d.business.name+' · '+d.business.id.slice(0,8),'独立业务分':b.score??'未完成','业务明细':b.items.map(x=>'#'+x.seq+' '+x.result).join('、')}:{}
}
function businessPanel(d){
 const b=d.businessResult
 if(!b)return ''
 return '<details style="margin:12px 0"><summary>业务题 · '+esc(d.business.name)+' · '+(b.score==null?'未完成':b.score+' 分')+'</summary><p class="hint">独立统计，答对 '+b.passed+' 题，可判 '+b.valid+' / '+d.business.count+' 题。版本 '+esc(d.business.id.slice(0,8))+'</p>'+grid(['请求','题号','结果'],b.items.map(x=>'<tr>'+[x.seq,x.case,x.result].map(cell).join('')+'</tr>'))+'</details>'
}
async function rankingPage(){
 const boards=await api('board')
 pop('渠道排行榜',`<p class="hint">近 30 天真实测评，按型号、协议、验收要求、性能设置和题库版本分组。每个渠道至少 3 次完整评分才列名次。先按合格次数占全部尝试比例，再按综合分中位数排序。中断和待复核不算合格。</p><select id="boardFilter" style="width:100%"></select><div id="boardTable"></div>`)
 const select=$('boardFilter'),target=$('boardTable')
 if(!boards.length){select.hidden=true;target.textContent='暂无新版真实渠道记录，模拟和原厂采集不参与排名。';return}
 boards.forEach((b,i)=>select.add(new Option([b.model,names[b.protocol],({text:'纯文本',auto:'自动',tool:'工具',vision:'视觉'})[b.profile],b.ladder?'阶梯':'串行',b.hours+'h',b.policy,b.bank?.slice(0,8)].filter(Boolean).join(' · '),i)))
 select.onchange=()=>{
  const rows=boards[select.selectedIndex].items
  target.innerHTML=grid(['名次','渠道','完整/尝试','合格率','综合分','覆盖','业务分','首答 ms','Token/s',''],rows.map((r,i)=>'<tr>'+[r.rank??'样本少',r.label,r.complete+'/'+r.attempts,r.rate+'%',r.score,r.coverage==null?'—':r.coverage+'%',r.business,r.ttft,r.tps].map(cell).join('')+'<td><button data-view="'+i+'">最新报告</button></td></tr>'))+'<p class="hint">各分值和速度显示中位数。覆盖与测试时段可能不同，仅供内部筛查。</p>'
  for(const el of target.querySelectorAll('[data-view]'))el.onclick=()=>{const idx=list.findIndex(x=>x.id===rows[Number(el.dataset.view)].latest);if(idx>=0){modal.close();selectGrade(idx)}}
 }
 select.onchange()
}
