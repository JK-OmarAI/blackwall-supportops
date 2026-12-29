const $=id=>document.getElementById(id);
const esc=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'","&#39;");
const notify=s=>$('notice').textContent=s;
const uuid=()=>crypto.randomUUID();
let key='',secondary=false,board;
async function api(path,body,extra={}){
 const r=await fetch('/'+path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Ops-Key':key,...extra},body:body?JSON.stringify(body):undefined});
 const data=await r.json();
 if(!r.ok && !data.alternatives)throw Error(data.detail||'Action failed. Refresh to check the record.');
 return data;
}
async function refresh(){
 board=await api('board');draw();$('workspace').hidden=false;
}
$('access').onsubmit=async e=>{
 e.preventDefault();key=$('token').value.trim();
 try{await refresh();$('token').value='';$('login').close()}catch(err){$('autherror').textContent=err.message;key=''}
};
$('login').oncancel=e=>e.preventDefault();$('login').showModal();
$('lock').onclick=()=>location.reload();
for(const id of ['primary','secondary'])$(id).onclick=()=>{
 secondary=id==='secondary';for(const tab of ['primary','secondary'])$(tab).setAttribute('aria-pressed',tab===id);notify('');refresh().catch(e=>notify(e.message))
};
function bar(n,max){return '<div class="bar"><b data-percent="'+Math.round(100*n/Math.max(1,max))+'"></b></div>'}
function bars(){document.querySelectorAll('[data-percent]').forEach(b=>b.style.width=b.dataset.percent+'%')}
function dialog(title,body,submit,save,actions=''){
 const el=$('editor');
 el.innerHTML='<form><div class="row between"><h2>'+title+'</h2><button type="button" id="close" aria-label="Close">×</button></div>'+body+'<div class="error" role="alert" id="problem"></div><div class="actions">'+actions+'<button class="cta" id="submit">'+save+'</button></div></form>';
 $('close').onclick=()=>el.close();
 el.querySelector('form').onsubmit=async e=>{e.preventDefault();$('submit').disabled=true;try{await submit()}catch(err){$('problem').textContent=err.message}finally{$('submit').disabled=false}};
 el.showModal()
}
let current=null,filter='Open';
const clock=v=>new Date(v).toISOString().slice(11,16)+' UTC';
const short=v=>v.padStart(4,'0');
const num=r=>'#'+short(String(r.id));
const status=r=>({ready:'Ready',review:'Needs review',sent:'Replied'})[r.status];
const timing=r=>r.sent?(r.late?'Replied late':'On time'):r.late?Math.abs(r.remaining)+'m overdue':r.remaining+'m left';
function metrics(m){
 return '<div class="metrics">'+[
 ['Open tickets',m.pending,'in queue',m.pending,board.items.length],
 ['Overdue',m.overdue,'past SLA',m.overdue,m.pending],
 ['Human review',m.reviews,'on hold',m.reviews,m.pending],
 ['On time',m.replied?Math.round(100*m.on_time/m.replied)+'%':'—',m.replied+' replies',m.on_time,m.replied]
 ].map(([title,val,label,n,max])=>'<section class="panel"><div class="micro">'+title+'</div><div class="stat">'+val+'<span class="minor">'+label+'</span></div>'+bar(n,max)+'</section>').join('')+'</div>'
}
function draw(){
 const view=$('workspace'),items=board.items;
 $('title').textContent=secondary?'Service performance':'Support queue';
 if(secondary){
  const group=field=>[...new Set(items.map(r=>r[field]))].map(name=>{
   const n=items.filter(r=>r[field]===name).length;
   return '<div><div class="row between">'+esc(name)+'<small>'+n+' tickets</small></div>'+bar(n,items.length)+'</div>'
  }).join('');
  view.innerHTML=metrics(board.metrics)+'<div class="performance"><div class="panel stack pad"><h2>Team workload</h2><p>All received tickets</p>'+group('team')+'</div><div class="stack"><div class="panel pad stack"><h2>Mean first response</h2><div class="stat">'+(board.metrics.average??'—')+' <span class="minor">minutes · replied tickets</span></div></div><div class="panel pad stack"><h2>Priority mix</h2>'+group('priority')+'</div></div></div>';bars();return
 }
 const rows=items.filter(r=>filter==='Replied'?r.sent:!r.sent&&(filter==='Open'||(filter==='Overdue'?r.late:r.status==='review')));
 const item=rows.find(r=>r.id===current)||rows[0];current=item?.id;
 const tabs=['Open','Overdue','Review','Replied'];
 view.innerHTML=metrics(board.metrics)+'<div class="desk"><section class="panel"><div class="filters">'+tabs.map(t=>'<button class="'+(t===filter?'active':'')+'" data-tab="'+t+'">'+t+'</button>').join('')+'</div><div class="queue">'+(rows.map(r=>'<button data-case="'+r.id+'" aria-current="'+(r.id===current)+'"><strong>'+esc(r.category)+'</strong><span class="micro right '+(r.late?'bad':r.sent?'good':'')+'">'+timing(r)+'</span><div class="minor">'+num(r)+' &nbsp; '+esc(r.team)+' · '+esc(r.channel)+'</div><div class="minor right '+(r.status==='review'?'warn':'good')+'">'+status(r)+'</div></button>').join('')||'<div class="empty">No tickets in this view.</div>')+'</div></section><section id="case" class="panel pad case stack">'+(item?detail(item):'<p class="empty">Choose another filter to see a case.</p>')+'</section></div>';
 bars();
 document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{filter=b.dataset.tab;current=null;draw()});
 document.querySelectorAll('[data-case]').forEach(b=>b.onclick=()=>{current=Number(b.dataset.case);draw();if(innerWidth<940)$('case').scrollIntoView({block:'start'})});
 if(item&&!item.sent){
  if(item.status==='review')$('approve').onclick=()=>review(item);
  else $('send').onclick=()=>decide('send',item).catch(e=>notify(e.message))
 }
}
function detail(r){
 return '<div class="row between"><span class="micro">TICKET '+num(r)+' · '+esc(r.customer)+'</span><span class="pill '+(r.priority==='Urgent'?'bad':r.priority==='High'?'warn':'')+'">'+esc(r.priority)+'</span></div><div><h2>'+esc(r.category)+'</h2><p>'+esc(r.team)+' · '+esc(r.classifier)+'</p></div>'+
 '<div class="timing divide"><div><small>OPENED</small><p>'+clock(r.opened)+'</p></div><div><small>FIRST REPLY DUE</small><p>'+clock(r.due)+'</p></div><div><small>SLA</small><p class="'+(r.late?'bad':'good')+'">'+timing(r)+'</p></div></div>'+
 '<div class="row between"><h3>'+(r.sent?'Sent to mock mailbox':'Suggested reply')+'</h3><span class="citation">'+esc(r.article)+' / v'+esc(r.version)+'</span></div><div class="reply">'+esc(r.draft)+'</div><details><summary class="muted">View knowledge policy</summary><p class="source">'+esc(r.source)+'</p></details>'+
 (r.status==='review'?'<div class="review"><h3>Human approval required</h3><p>Check the cited policy before releasing this response.</p><button id="approve">Review reply →</button></div>':r.sent?'<p class="good">Mock receipt recorded at '+clock(r.sent)+'</p>':'<p class="good">'+(r.approved?'Approved by reviewer':'Standard response')+'</p><button id="send" class="cta">Send to mock mailbox</button>')
}
async function decide(path,r,extra={}){
 const result=await api(path,{ticket_id:r.id,revision:r.revision,event_id:uuid()},extra);
 if(path==='approve'){$('editor').close();filter='Open'}
 else filter='Replied';
 current=r.id;notify('Ticket '+num(r)+(result.status==='ready'?' approved.':' recorded in the mock mailbox.'));await refresh()
}
function review(r){
 dialog('Review '+num(r),'<p class="citation">'+esc(r.article)+' · '+esc(r.category)+'</p><p>'+esc(r.source)+'</p><div class="reply">'+esc(r.draft)+'</div><label>Reviewer key<input id="reviewkey" type="password" autocomplete="off" required></label>',
 async()=>{const value=$('reviewkey').value;$('reviewkey').value='';await decide('approve',r,{'X-Approval-Key':value})},'Approve draft')
}
$('new').onclick=()=>{
 const id=uuid();
 dialog('New ticket','<label>Demo account<input id="customer" pattern="AC-[0-9]{4}" value="AC-8080" required></label><label>Source<select id="channel"><option>email</option><option>webhook</option></select></label><label>Synthetic message<textarea id="message" rows="4" minlength="3" maxlength="3000" required></textarea></label><p>Used for local triage only. Do not enter real customer details.</p>',async()=>{
 const result=await api('events',{event_id:id,customer:$('customer').value,channel:$('channel').value,message:$('message').value});
 $('message').value='';$('editor').close();current=result.id;filter='Open';secondary=false;$('primary').setAttribute('aria-pressed',true);$('secondary').setAttribute('aria-pressed',false);
 notify(result.duplicate?'Existing ticket found.':'Ticket created.');await refresh()
 },'Create ticket')
};
setInterval(()=>{if(key&&!$('editor').open&&!$('login').open&&!document.hidden&&!document.querySelector('details[open]')&&!$('workspace').contains(document.activeElement))refresh().catch(e=>notify(e.message))},30000);
