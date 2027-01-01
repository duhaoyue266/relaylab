let sourceSelections={},sourceOptions={},restoreSource=null
function chosenSources(){
 return Object.fromEntries(choices.filter(m=>chosen.includes(m.id)).map(m=>[m.id,sourceSelections[m.family]||'auto']))
}
function modelPicker(){
 const grouped=new Map()
 for(const m of choices){
   if(!grouped.has(m.family))grouped.set(m.family,[])
   grouped.get(m.family).push(m)
 }
 const selected=choices.filter(m=>chosen.includes(m.id))
 const families=[...new Set(selected.map(m=>m.family))]
 const summary=$('modelLabel')
 summary.textContent=selected.length?families.join('、')+' · 已选 '+selected.length+' 个型号':$('modelsInput').options[0]?.text||'请选择模型'
 $('modelToggle').disabled=!choices.length
 const panel=$('modelPanel')
 const scroll=panel.scrollTop
 panel.replaceChildren()
 if(!choices.length){panel.hidden=true;$('modelToggle').setAttribute('aria-expanded','false')}
 for(const [family,models] of grouped){
   const section=document.createElement('section')
   const count=models.filter(m=>chosen.includes(m.id)).length
   const main=models.find(m=>m.id.toLowerCase().endsWith('gemini-4-argon'))||models[0]
   section.innerHTML='<div class="familyHead"><strong>'+esc(family)+'</strong><small>'+count+' / '+models.length+'</small><button type="button" class="plain end">只选主型号</button></div>'
   section.querySelector('button').onclick=()=>{chosen=[main.id];panel.hidden=true;$('modelToggle').setAttribute('aria-expanded','false');updateCost()}
   for(const m of models){
     const label=document.createElement('label'),input=document.createElement('input')
     input.type='checkbox';input.checked=chosen.includes(m.id);input.disabled=!input.checked&&chosen.length>=4
     input.onchange=()=>{chosen=input.checked?[...chosen,m.id]:chosen.filter(id=>id!==m.id);updateCost()}
     label.append(input,document.createTextNode(m.id))
     if(m===main){const tag=document.createElement('small');tag.textContent='主型号';label.append(tag)}
     section.append(label)
   }
   panel.append(section)
 }
 panel.scrollTop=scroll
 const box=$('sourceFields')
 box.replaceChildren()
 if(!selected.length){
   box.innerHTML='<button class="sourceToggle" type="button" disabled>选择模型后解锁</button>'
   return
 }
 for(const family of families){
   const m=selected.find(v=>v.family===family)
   const code=sourceSelections[family]||'auto'
   const picker=document.createElement('details')
   picker.className='sourcePicker'
   picker.innerHTML='<summary class="sourceToggle">'+(families.length>1?esc(family)+' · ':'')+esc(sourceOptions[code][0])+'<span>⌄</span></summary><div class="originChoices"></div>'
   for(const k of m.sources){
     const [name,desc]=sourceOptions[k],btn=document.createElement('button')
     btn.type='button';btn.className='originChoice';btn.setAttribute('aria-pressed',String(k===code))
     btn.innerHTML='<span><b>'+esc(name)+'</b><small>'+esc(desc)+'</small></span><strong>'+(k===code?'✓':'')+'</strong>'
     btn.onclick=()=>{sourceSelections[family]=k;picker.open=false;picker.querySelector('summary').innerHTML=(families.length>1?esc(family)+' · ':'')+esc(name)+'<span>⌄</span>';picker.querySelectorAll('button').forEach(b=>{b.setAttribute('aria-pressed',String(b===btn));b.querySelector('strong').textContent=b===btn?'✓':''});picker.querySelector('summary').focus()}
     picker.lastElementChild.append(btn)
   }
   picker.ontoggle=()=>{if(picker.open){panel.hidden=true;$('modelToggle').setAttribute('aria-expanded','false');for(const other of box.querySelectorAll('details'))if(other!==picker)other.open=false}}
   box.append(picker)
 }
}
function setupPickers(){
 sourceSelections={};restoreSource=null
 $('modelToggle').onclick=()=>{
   $('modelPanel').hidden=!$('modelPanel').hidden
   $('modelToggle').setAttribute('aria-expanded',String(!$('modelPanel').hidden))
   for(const other of $('sourceFields').querySelectorAll('details'))other.open=false
 }
 modelPicker()
}
function closePickers(e){
 if(!$('modelPanel'))return
 if(e.type==='keydown'&&e.key!=='Escape')return
 if(e.type==='keydown'||!e.target.closest('.familyPicker')){
   $('modelPanel').hidden=true
   $('modelToggle').setAttribute('aria-expanded','false')
 }
 if(e.type==='keydown'||!e.target.closest('.sourcePicker'))for(const other of $('sourceFields').querySelectorAll('details'))other.open=false
}
document.addEventListener('click',closePickers,true)
document.addEventListener('keydown',closePickers)
function channelVerdict(d){
 const v=d.channelVerdict
 if(!v||v.code==='auto'||d.state==='运行中'||d.state==='排队中')return ''
 return '<div class="channelVerdict"><b>期望渠道 · '+esc(v.name)+'</b><strong>'+esc(v.label)+'</strong><small>'+esc(v.detail)+'</small></div>'
}
