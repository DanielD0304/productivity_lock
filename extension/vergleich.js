// /vergleich#<paper id>: the reader's notes beside Claude's claims; the reader writes the common version.
(async()=>{
const api=PLOCK.api,id=location.hash.slice(1),$=i=>document.getElementById(i),esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const MIN=20,MAX=600,plain=s=>s.toLowerCase().replace(/[^\p{L}\p{N}]/gu,''),key='vergleich:'+id;
let d=null,out=[],open=null,shown=new Set,timer=0,since=0,sure=false,dirty=false;
$('back').href='/papers#'+id;
addEventListener('hashchange',()=>location.reload());

async function call(what,body){
  const q=await fetch(`${api}/papers/${id}/merge${what}`,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{cache:'no-store'}),p=await q.json();
  if(!q.ok)throw new Error(p.error||'Der Lock antwortet nicht richtig.');
  return p}
const keep=()=>{dirty=true;try{localStorage[key]=JSON.stringify({created:d.result.created,out})}catch{}};
const forget=()=>{dirty=false;try{localStorage.removeItem(key)}catch{}};

// The common version so far: an unsaved draft of this comparison, else what is already in the brain.
function restore(){
  const r=d.result;out=[];dirty=false;
  try{const s=JSON.parse(localStorage[key]||'null');if(s&&s.created===r.created){out=s.out;dirty=true;return}}catch{}
  out=(r.merged?.items||[]).map((m,i)=>{
    const p=r.points.findIndex(x=>x.text===m.text);
    return{key:p>=0?'p'+p:m.claim!=null?'c'+m.claim:'x'+i,text:m.text,claim:m.claim,kept:i,page:m.page}})}

function ready(next){
  const before=d?.result?.created;d=next;
  $('title').textContent=d.title;document.title='Vergleich: '+d.short;
  if(d.result&&d.result.created!==before){
    restore();shown.clear();
    // A sentence being typed moves to the common version, because its claim may be gone.
    const w=$('w');open=w?.value.trim()?'x':null;if(open)w.dataset.k=open}
  clearTimeout(timer);
  if(d.step){since||=Date.now();timer=setTimeout(poll,2000)}else since=0;
  draw()}
async function poll(){try{ready(await call(''))}catch(e){$('sub').innerHTML=`<span class="err">${esc(e.message)}</span>`;timer=setTimeout(poll,5000)}}

const taken=k=>out.some(o=>o.key===k);
const evidence=(k,e,label)=>`<button class="ev" data-show="${k}" aria-expanded="${shown.has(k)}">${label||'Zitat'} auf S. ${e.page} gefunden</button>`;
const passage=(k,e)=>shown.has(k)?`<p class="q">… ${esc(e.before)} <mark>${esc(e.quote)}</mark> ${esc(e.after)} …<br><a href="${api}/papers/${id}/pdf#page=${e.page}" target="_blank" rel="noopener">PDF auf Seite ${e.page} öffnen</a></p>`:'';
const editor=(k,text,label)=>`<div class="write"><label for="w">${label}</label><textarea id="w" data-k="${k}" rows="3" maxlength="${MAX}">${esc(text)}</textarea><div class="bar"><button class="go" data-ok="${k}">Übernehmen</button><button data-no="1">Abbrechen</button><small class="err" id="hint" role="status"></small></div></div>`;
function claim(n){
  const c=d.result.claims[n],k='c'+n;
  return`<div class="cl"><span class="who">KI, Aussage ${n+1}</span>${esc(c.claim)}${c.caveat?`<p class="warn"><b>Fehlende Bedingung:</b> ${esc(c.caveat.text)}</p>`:''}<div class="bar">${taken(k)?`<button data-drop="${k}">Entfernen</button>`:`<button data-write="${k}">In meinen Worten aufnehmen</button>`}${evidence(k,c)}${c.caveat?evidence('v'+n,c.caveat,'Bedingung'):''}</div>${passage(k,c)}${c.caveat?passage('v'+n,c.caveat):''}${open===k?editor(k,'','Schreib es in deinen Worten'):''}</div>`}
function row(p,i,done){
  const k='p'+i,all=[...p.conflict,...p.claims.filter(n=>!p.conflict.includes(n))].map(n=>n-1);
  const right=all.map(n=>done.has(n)?`<p class="mut">Auch KI-Aussage ${n+1}, steht weiter oben.</p>`:(done.add(n),claim(n))).join('');
  return`<div class="row${right?'':' one'}"><div class="own"><span class="who">Du</span>${esc(p.text)}<div class="bar">${taken(k)?`<button data-drop="${k}">Entfernen</button>`:`<button data-take="${k}">Meins nehmen</button><button data-write="${k}">Ändern und nehmen</button>`}</div>${open===k?editor(k,p.text,'Ändere deinen Satz'):''}</div>${right?`<div>${right}</div>`:''}</div>`}

// Redraws while Claude works must not cost what is being typed.
function draw(){
  const w=$('w'),typed=w&&w.dataset.k===open?[w.value,w.selectionStart,w.selectionEnd,document.activeElement===w]:null;
  render();
  if(typed&&$('w')){const n=$('w');n.value=typed[0];if(typed[3]){n.focus();n.setSelectionRange(typed[1],typed[2])}}}
function render(){
  const r=d.result,n=r?.claims.length,busy=!!d.step;
  $('sub').innerHTML=busy?`${esc(d.step)} … (${Math.round((Date.now()-since)/1000)} s)`:d.error?`<span class="err">${esc(d.error)}</span>`:r?`${n} KI-Aussagen, jedes Zitat steht wörtlich im PDF.${r.dropped?` ${r.dropped} ohne auffindbares Zitat ${r.dropped===1?'wurde':'wurden'} verworfen.`:''} Ob das Zitat die Aussage stützt, prüfst du.`:'Deine Fassung steht. Jetzt schreibt Claude unabhängig davon eine zweite.';
  $('begin').innerHTML=r?'':`<h2>Deine Notiz</h2><p class="notes">${esc([d.notes.summary,d.notes.takeaway].filter(Boolean).join('\n\n'))}</p><p class="mut">Claude liest das PDF, ohne deine Notiz zu sehen. Erst danach werden beide verglichen. Das PDF kommt von arXiv oder OpenReview, der Text und deine Notiz gehen an Claude.</p><button class="go" id="start"${busy?' disabled':''}>${busy?'Läuft …':d.error?'Noch einmal versuchen':'Vergleich starten'}</button>`;
  $('grid').hidden=!r;if(!r)return;
  const done=new Set,P=r.points.map((p,i)=>[p,i]),groups=[
    ['Widerspruch',P.filter(([p])=>p.conflict.length)],
    ['Nur bei dir',P.filter(([p])=>!p.conflict.length&&!p.claims.length)],
    ['Bei beiden',P.filter(([p])=>!p.conflict.length&&p.claims.length)]];
  let h=groups.map(([t,l])=>l.length?`<h2 class="group">${t}</h2>${l.map(([p,i])=>row(p,i,done)).join('')}`:'').join('');
  const rest=r.claims.map((_,i)=>i).filter(i=>!done.has(i));
  if(rest.length)h+=`<h2 class="group">Nur bei der KI</h2><div class="many">${rest.map(claim).join('')}</div>`;
  $('rows').innerHTML=h;
  $('foot').innerHTML=r.warnings.map(w=>`<p class="warn">${esc(w)}</p>`).join('')+`<div class="bar"><button id="start"${busy?' disabled':''}>${sure?'Entwurf verwerfen und neu vergleichen':'Neu vergleichen'}</button><small class="mut">Stand ${esc(r.created.slice(0,16).replace('T',' '))}, Modell ${esc(r.model)}</small></div>`;
  $('out').innerHTML=out.map(o=>`<li>${open==='e'+o.key?editor('e'+o.key,o.text,'Ändere den Satz'):`${esc(o.text)}${o.page?`<small>Beleg auf S. ${o.page}</small>`:'<small class="mine">Deine eigene Aussage</small>'}<div class="bar"><button data-write="e${o.key}">Ändern</button><button data-drop="${o.key}">Entfernen</button></div>`}</li>`).join('')+(open==='x'?`<li>${editor('x','','Dein eigener Satz')}</li>`:out.length?'':'<li class="mut">Noch leer. Nimm links Aussagen auf.</li>');
  $('save').disabled=!out.length||open!==null;$('add').hidden=open==='x'}

function put(k,text){
  const t=text.trim().replace(/\s+/g,' ');
  if(t.length<MIN)return`Mindestens ${MIN} Zeichen, bitte.`;
  if(t.length>MAX)return`Höchstens ${MAX} Zeichen, bitte teilen.`;
  if(d.result.claims.some(c=>[c.claim,c.caveat?.text||''].some(x=>plain(x)===plain(t))))return'Das ist der Satz der KI. Formuliere ihn um.';
  if(k[0]==='e'){out.find(o=>o.key===k.slice(1)).text=t}
  else{
    const n=k[0]==='c'?+k.slice(1):k[0]==='p'&&d.result.points[+k.slice(1)].claims.length?d.result.points[+k.slice(1)].claims[0]-1:null;
    out.push({key:k==='x'?'x'+Date.now():k,text:t,claim:n,page:n==null?null:d.result.claims[n].page})}
  open=null;keep();$('done').textContent='';return''}
const write=k=>{open=k;draw();const w=$('w');w.focus();w.setSelectionRange(w.value.length,w.value.length)};

document.addEventListener('click',async e=>{
  const b=e.target.closest('main button');if(!b)return;const a=b.dataset;
  if(a.show){shown.has(a.show)?shown.delete(a.show):shown.add(a.show);draw();document.querySelector(`[data-show="${a.show}"]`)?.focus()}
  else if(a.take){const t=d.result.points[+a.take.slice(1)].text,m=put(a.take,t);if(m){write(a.take);$('hint').textContent=m}else draw()}
  else if(a.write)write(a.write);
  else if(a.drop){out=out.filter(o=>o.key!==a.drop);keep();open=null;$('done').textContent='';draw()}
  else if(a.no){open=null;draw()}
  else if(a.ok){const m=put(a.ok,$('w').value);if(m)$('hint').textContent=m;else draw()}
  else if(b.id==='add')write('x');
  else if(b.id==='start'){
    if(dirty&&!sure){sure=true;draw();return}
    sure=false;b.disabled=true;
    try{const p=await call('/start',{});forget();ready(p)}catch(x){b.disabled=false;$('sub').innerHTML=`<span class="err">${esc(x.message)}</span>`}}
  else if(b.id==='save'){
    b.disabled=true;
    try{const p=await call('/save',{items:out.map(o=>({text:o.text,claim:o.claim,kept:o.claim==null&&o.page?o.kept:null}))});forget();d=p;restore();draw();$('done').innerHTML=`Gespeichert. <a href="/papers#${id}">Im Gehirn ansehen</a>`}
    catch(x){$('done').innerHTML=`<span class="err">${esc(x.message)}</span>`;b.disabled=false}}});

try{ready(await call(''))}catch(e){$('sub').innerHTML=`<span class="err">${esc(e.message)}</span>`}
})();
