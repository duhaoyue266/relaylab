function metrics(d){
 const a=gen(d),pass=a.filter(ok),byTask=new Map()
 for(const x of a) {
    const id=x.seed??x.seq
    if(!byTask.has(id))byTask.set(id,[])
    byTask.get(id).push(x)
 }
 const done=[...byTask.values()].filter(rs=>rs.every(ok)&&(!rs[0].case.includes('工具往返')||rs.length==2)).length
 const group=[...new Set(a.map(x=>x.model))].map(m=>[m,a.filter(x=>x.model===m)])
 const ratio=(n,total=a.length)=>n+' / '+total
 return {'数据来源':d.mode,'协议':names[d.protocol],'规则版本':d.version,'运行状态':d.state,'已记录生成步骤 / 上限':ratio(a.length,d.limit),'收到 2xx':ratio(a.filter(http).length),'样例通过':ratio(pass.length),'任务通过':d.mode=='历史导入'?'历史未提供任务关联':ratio(done,byTask.size),'超时':a.filter(timeout).length,'成功耗时中位数':sec(d.latency.median),'有用量记录':ratio(a.filter(x=>Object.keys(x.usage).length).length),'按型号通过':group.map(([m,rs])=>m+' '+ratio(rs.filter(ok).length,rs.length)).join(' · ')}
}
function compare(){
 view='compare'
 const opts=list.map((d,i)=>'<option value="'+i+'">'+esc(d.date+' · '+d.name+' · '+d.mode+' · '+d.id.slice(0,6))+'</option>').join('')
 page.innerHTML='<h1>批次对比</h1><section><div class="flex"><select style="max-width:100%" id="left" onchange="compareRows()">'+opts+'</select> 与 <select style="max-width:100%" id="right" onchange="compareRows()">'+opts+'</select></div><div id="comparison"></div></section>'
 $('right').selectedIndex=list.length>1?1:0
 compareRows()
}
function compareRows(){
 const a=list[$('left').value],b=list[$('right').value]
 if(!a||!b||a===b){$('comparison').innerHTML='<p class="hint">请选择两个不同批次。可通过「新建测评」分别运行离线模拟与断流模拟。</p>';return}
 const A=metrics(a),B=metrics(b)
 $('comparison').innerHTML='<p class="hint">独立批次仅并列观察。模拟、历史和真实调用分开统计，不计算渠道排名。</p><div class="scroll"><table><thead><tr><th>指标</th><th>批次 A</th><th>批次 B</th></tr></thead><tbody>'+Object.keys(A).map(k=>'<tr><td>'+k+'</td><td>'+esc(A[k])+'</td><td style="color:'+(A[k]===B[k]?'inherit':'#a15224')+'">'+esc(B[k])+'</td></tr>').join('')+'</tbody></table></div>'
}
function standalone(d){
 const m=metrics(d)
 const summary=Object.keys(m).map(k=>'<tr><td>'+k+'</td><td>'+esc(m[k])+'</td></tr>').join('')
 const rows=d.rows.map(r=>'<tr>'+[r.seq,r.kind,r.model,r.case,r.status,r.result,sec(r.ms),sec(r.ttft),JSON.stringify(r.usage)].map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('')
 return '<!doctype html><html lang="zh"><meta charset="utf-8"><title>衡鉴 · '+esc(d.name)+'</title><style>body{font:14px/1.7 system-ui;max-width:1120px;margin:5% auto;color:#163444;padding:20px}h2{color:#007d71}table{border-collapse:collapse;width:100%}td,th{padding:9px;border:1px solid #dbe5e7;text-align:left;overflow-wrap:anywhere;max-width:280px}th,tr:nth-child(even){background:#f2f8f8}tr{break-inside:avoid}</style><h1>'+esc(d.name)+'</h1><p>衡鉴 RelayLab　'+esc(d.date)+'　批次 '+esc(d.id)+'</p><h2>'+esc(d.mode)+' · '+esc(d.state)+'</h2><p>生成按步骤统计。成功状态仍可能出现超时。空值表示未获得。上游来源、OAuth 授权及实际扣费均未独立验证。模拟报告仅供本地流程自检。</p><table>'+summary+'</table><h2>全量明细</h2><table><thead><tr>'+['编号','类别','模型','用例','HTTP','结果','耗时','首内容','用量字段'].map(k=>'<th>'+k+'</th>').join('')+'</tr></thead><tbody>'+rows+'</tbody></table></html>'
}
function saveHtml(){
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([standalone(current)],{type:'text/html;charset=utf-8'}))
 a.download='RelayLab-'+current.id.slice(0,10)+'.html'
 a.click()
 setTimeout(()=>URL.revokeObjectURL(a.href),1500)
}
