// The reading path as a brain: every neuron is a paper and grows once it is ticked off. Roadmap and net plan sit below.
// Progress, rules and reviews belong to the service (app/study.py); this page only draws them and sends the notes.
const start=data=>{
const api=PLOCK.api,B=data.brain||{nodes:{},edges:[],legs:[],hooks:[],home:{},plan:{}},BP={names:{},info:{},stage_labels:{},milestones:[],...B.plan};
const plain=s=>String(s??'').replace(/</g,'‹').replace(/>/g,'›'),label=s=>plain(s).replace(/"/g,'”');
// The plan of papers.json is the area "lean": its default path in order (L1, L2, …), the other paths as further reading.
const N={...B.nodes},paths=data.plan.paths,main=paths.find(p=>p.id===data.plan.default)||paths[0];
for(const path of[main,...paths.filter(p=>p!==main)])path.papers.forEach((p,i)=>{if(N[p.id]?.t==='lean')return;const x=BP.info[p.id],st=(path.stages?.[p.stage]||'').replace(/^Stufe \d+: */,'');
 N[p.id]={t:'lean',o:path===main?'L'+(i+1):'E',n:label(BP.names[p.id]||p.short),w:plain(p.why),f:'',T:plain(p.title||p.short),au:plain(x?x.au:p.source||''),y:x?.y,c:x?.c,u:/^https?:/.test(p.url)?p.url.replace(/"/g,'%22'):'',s:path===main?label(BP.stage_labels[st]||st.split(' – ')[0]):''}});
const E=B.edges.filter(([a,b])=>N[a]&&N[b]);
{const up=(k,x,seen=new Set())=>k===x||E.some(e=>e[1]===k&&!seen.has(e[0])&&(seen.add(e[0]),up(e[0],x,seen)));
 for(const path of paths)for(const p of path.papers)for(const q of p.related||[])if(N[q.id]&&q.id!==p.id&&!E.some(e=>e.includes(q.id)&&e.includes(p.id))&&!up(q.id,p.id))E.push([q.id,p.id,0])}
const past=x=>()=>!!x.day&&data.today>=x.day;
// Areale: Name, Mittelpunkt im Gehirn (x nach hinten, y nach oben, z zur Seite), Eselsbrücke
const A={lean:['Projekt',[-.14,-.5,.42],'Liegt beim Hippocampus im Schläfenlappen. Er hilft, Neues zu lernen, ohne Altes zu verlieren.'],
rl:['RL',[.1,-.04,.05],'Liegt bei den Basalganglien. Dort wird im Gehirn Belohnungslernen verortet.'],
sim:['Sim-to-Real',[.88,-.6,.12],'Liegt im Kleinhirn, das Bewegungen koordiniert.'],
pol:['Imitation',[.5,.44,.42],'Liegt im Scheitellappen, wo auch Spiegelneuronen vermutet werden.'],
vlm:['Vision + Text',[1.0,.06,.28],'Liegt im Hinterhauptslappen, dem Sehzentrum.'],
vla:['VLA',[-.05,.62,.22],'Liegt im motorischen Kortex: Aus Verstehen wird Bewegung.'],
llm:['LLMs',[-.5,-.2,.6],'Liegt beim Broca-Areal, das an Sprache beteiligt ist.'],
welt:['Weltmodelle',[-1.0,.26,.2],'Liegt im präfrontalen Kortex, wo geplant wird.'],
eval:['Auswertung',[-.56,.5,.05],'Liegt beim Gyrus cinguli, der auf Fehler reagiert.'],
agent:['Agenten',[-.98,-.14,.1],'Liegt ganz vorn im Stirnhirn: Entscheiden und Steuern.']};
const TR=Object.keys(A),K=Object.keys(N),$=i=>document.getElementById(i),col=k=>`var(--${N[k].t})`,css=getComputedStyle(document.getElementById('hero')),RGB={};
const available=TR.filter(t=>K.some(k=>N[k].t===t));
for(const t of TR)RGB[t]=css.getPropertyValue('--'+t).trim();
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';'),par=k=>E.filter(e=>e[1]===k).map(e=>e[0]),memo={},anc=k=>memo[k]??=new Set(par(k).flatMap(p=>[p,...anc(p)]));
const isM=k=>+N[k].o>0,isL=k=>N[k].o[0]==='L',isC=k=>isM(k)||isL(k),isV=k=>N[k].o==='V',same=(a,b)=>(N[a].t==='lean')===(N[b].t==='lean'),ord=k=>isV(k)?0:isL(k)?+N[k].o.slice(1):+N[k].o||99,nm=k=>(isC(k)?N[k].o+'. ':'')+N[k].n,core=K.filter(isM).sort((a,b)=>ord(a)-ord(b)),lean=K.filter(isL).sort((a,b)=>ord(a)-ord(b)),CC=[...lean,...core],pc=t=>t?CC.filter(k=>N[k].t===t):CC;
const mobile=matchMedia('(max-width:900px)');
const scrollToPart=id=>$(id).scrollIntoView({behavior:still?'auto':'smooth',block:'nearest'});
$('show-brain').onclick=()=>scrollToPart('brain');
const still=matchMedia('(prefers-reduced-motion:reduce)').matches,FONT='"Host Grotesk",system-ui,sans-serif';

// ---- Stand: kommt vom Lock und wird nur dort gespeichert
const S={};
const absorb=p=>{data=p;for(const k in S)delete S[k];for(const[k,e]of Object.entries(p.progress))if(N[k])S[k]={r:Date.parse(e.read_on+'T12:00'),n:e.takeaway||'',m:e.summary||'',v:(e.reviews||[]).filter(x=>x.rating==='sitzt'),g:p.merged?.[k]?.items,d:p.review?.next?.[k]||null}};
absorb(data);
const send=async(k,what,body)=>{const q=await fetch(`${api}/papers/${k}/${what}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),p=await q.json();if(!q.ok)throw new Error(p.error);absorb(p);PLOCK.loadStatus()};
const clean=s=>s.trim().replace(/\s+/g,' ');

// ---- Zustand
let all=false,sel=null,area=null,prev=false,quiz=0,edit=false,recall='',hover=null;
const archived=k=>data.unmarked?.includes(k);
const draftType=k=>due(k)?"recall":S[k]?"edit":"new";
const born={},read=k=>isV(k)||!!S[k]?.r,due=k=>!!data.review?.due.includes(k),next=()=>pc(area).find(k=>!read(k));
for(const k of K)if(read(k))born[k]=-1e9;
sel=Object.hasOwn(N,location.hash.slice(1))?location.hash.slice(1):next()||CC[0];
const shown=k=>all||N[k].o!=='E'||read(k)||k===sel||(area&&N[k].t===area);let view='road';
function reduced(V){const s=new Set(V),r=[];for(const k of V){const a=[...anc(k)].filter(x=>s.has(x));for(const p of a){if(a.some(q=>q!==p&&anc(q).has(p)))continue;const d=E.find(e=>e[0]===p&&e[1]===k);r.push([p,k,d?d[2]:1])}}return r}

// ---- Gehirn: Geometrie
let seed=7;const R=()=>(seed=(seed*16807)%2147483647)/2147483647,G=()=>(R()+R()+R()-1.5)*1.2;
const pos={},shape={};
for(const k of K){const c=A[N[k].t][1];pos[k]=[c[0]+G()*.3,c[1]+G()*.22,c[2]+G()*.35]}
for(let it=0;it<260;it++)for(const a of K){const p=pos[a],c=A[N[a].t][1];for(let i=0;i<3;i++)p[i]+=(c[i]-p[i])*.018;
 for(const b of K)if(a!==b){const q=pos[b],d=[p[0]-q[0],p[1]-q[1],(p[2]-q[2])*.4],l=Math.hypot(...d)+1e-4,m=N[a].t==='lean'?(isC(a)&&isC(b)?.17:.12):isC(a)&&isC(b)?.27:.17;if(l<m){const f=(m-l)/l*.25;p[0]+=d[0]*f;p[1]+=d[1]*f;p[2]+=d[2]*f}}
 const cb=N[a].t==='sim',o=cb?[.85,-.58,0]:[0,.05,0],r=cb?[.42,.27,.5]:[1.2,.78,.8],e=Math.hypot(...p.map((v,i)=>(v-o[i])/r[i]));if(e>1)for(let i=0;i<3;i++)p[i]=o[i]+(p[i]-o[i])/e}
for(const k of K){const n=isC(k)?8:6;shape[k]=[...Array(n)].map((_,i)=>{const a=i/n*6.283+R()*.6,e=(R()-.5)*1.6,l=(isC(k)?.12:.08)*(.7+R()*.7),d=[Math.cos(a)*l,Math.sin(a)*l,e*l],tw=()=>[d[0]*1.7+G()*.05,d[1]*1.7+G()*.05,d[2]*1.7+G()*.05];return[d,tw(),tw()]})}
const pts=[];
const add=(x,y,z,s)=>{let best=CC[0],bd=9;const near=[];for(const k of K){if(isV(k))continue;const p=pos[k],d=Math.hypot(p[0]-x,p[1]-y,p[2]-z);if(isC(k)&&d<bd){bd=d;best=k}if(d<.36)near.push([k,d,Math.exp(-d*d/.045)])}pts.push([x,y,z,best,bd,near,s])};
let guard=0;while(pts.length<4600&&guard++<60000){const u=R()*2-1,f=R()*6.283,s=Math.sqrt(1-u*u);let x=s*Math.cos(f),y=s*Math.sin(f),z=u;
 const g=Math.sin(7*x+3*Math.sin(4*y+z*2))*Math.cos(6*y+2.6*Math.sin(5*x-z*3));if(Math.abs(g)<.2||R()>.35+Math.abs(g))continue;
 const h=1-.05*(1-Math.abs(g))-.2*Math.exp(-(z*z)/.006)*(y>0?1:0);x*=1.32*h;y*=.9*h;z*=.94*h;if(y<-.3)y=-.3+(y+.3)*.45;if(x<0)y-=.06*x*x;add(x,y+.06,z,.8+R()*.8)}
for(let i=0;i<520;i++){const u=R()*2-1,f=R()*6.283,s=Math.sqrt(1-u*u),y=s*Math.sin(f);if(Math.sin(y*22)<-.1)continue;add(.85+.46*s*Math.cos(f),-.58+.3*y,.56*u,.7+R()*.6)}
for(let i=0;i<460;i++){const u=R()*2-1,f=R()*6.283,s=Math.sqrt(1-u*u);add(-.12+.72*s*Math.cos(f),-.42+.25*s*Math.sin(f),(i%2?1:-1)*.52+.3*u,.8+R()*.6)}
for(let i=0;i<170;i++){const t=R(),f=R()*6.283;add(.36+.16*t+.13*Math.cos(f),-.55-.6*t,.13*Math.sin(f),.8)}
const ctl={},ctlOf=(a,b)=>ctl[a+'>'+b]??=[0,1,2].map(i=>(pos[a][i]+pos[b][i])/2*1.12+G()*.12);

// ---- Gehirn: Zeichnen
const cv=$('brain'),cx=cv.getContext('2d');let W=0,H=0,yaw=.12,pitch=.1,vy=0,drag=null,vis=true,edges=[],fx=[],dirty=true,lastT=0,P={},step=1,cost=8,cnt=0;
const glow={};for(const t of[...TR,'w']){const c=document.createElement('canvas');c.width=c.height=64;const g=c.getContext('2d'),r=g.createRadialGradient(32,32,0,32,32,32),h=t==='w'?'#b5a8ae':RGB[t];r.addColorStop(0,h+'ff');r.addColorStop(.2,h+'88');r.addColorStop(.5,h+'22');r.addColorStop(1,h+'00');g.fillStyle=r;g.fillRect(0,0,64,64);glow[t]=c}
let headingHeight=160;
new ResizeObserver(([entry])=>{
  headingHeight=entry.contentRect.height;
  dirty=true;
}).observe($("top"));
const ro=new ResizeObserver(()=>{const d=Math.min(devicePixelRatio||1,2);W=cv.clientWidth;H=cv.clientHeight;cv.width=W*d;cv.height=H*d;cx.setTransform(d,0,0,d,0,0);dirty=true});ro.observe(cv);
const io=new IntersectionObserver(e=>vis=e[e.length-1].isIntersecting);io.observe(cv);
const ease=x=>x<=0?0:x>=1?1:1-Math.pow(1-x,3);
function frame(t){requestAnimationFrame(frame);if(!vis||!W||document.hidden)return;if(still&&!dirty&&!fx.length)return;dirty=false;const a=performance.now();draw(t);cost=cost*.95+(performance.now()-a)*.05;if(++cnt%90===0&&cost>10&&step<4)step++}
function draw(t){
 const dt=Math.min(50,t-lastT);lastT=t;if(!drag){const q=Math.pow(.94,dt/16);vy*=q;yaw+=vy}const yw=yaw+(still?0:.22*Math.sin(t/6000));
 const wide=innerWidth>900, space=W-Math.min(464,Math.max(350,W*.37))-40;
 const head=headingHeight+34;
 const X0=wide?space/2:W/2,sc=wide?Math.min((space-20)/2.95,(H-head-128)/2.2):Math.min(W/2.75,H/2.25),Y0=wide?head+sc*1.06:H*.46;
 const cy=Math.cos(yw),sy=Math.sin(yw),cp=Math.cos(pitch),sp=Math.sin(pitch);
 const pr=p=>{const x=p[0]*cy-p[2]*sy,z=p[0]*sy+p[2]*cy,y=p[1]*cp-z*sp,w=p[1]*sp+z*cp,f=3.6/(3.6-w);return[X0+x*f*sc,Y0-y*f*sc,w,f]};
 const nx=next(),on=k=>prev||read(k),since=k=>t-(born[k]??1e12),gl=k=>on(k)?ease(since(k)/1500):0;
 cx.globalCompositeOperation='source-over';cx.clearRect(0,0,W,H);cx.globalCompositeOperation='lighter';
 // Gewebe: leuchtet wellenförmig um gelesene Paper auf
 for(let i=0;i<pts.length;i+=step){const q=pts[i],[x,y,w,f]=pr(q),b=q[3],dep=.35+.65*(w+1)/2,s0=on(b)?since(b)-q[4]*1500:-1;let l=s0>0?ease(s0/700):0,c=b,wave=s0>0&&s0<900?1-s0/900:0;
  for(const[k,d,e]of q[5])if(k!==b&&on(k)){const v=e*ease((since(k)-d*1500)/700);if(v>l){l=v;c=k}}
  const s=q[6]*f*(1+.5*l+wave*1.6)*(wide?1.35:1)*(1+(step-1)*.18);cx.globalAlpha=Math.max(0,Math.min(1,(.46+.44*l+wave)*dep*(area&&N[b].t!==area?.35:1)));cx.fillStyle=l>.08?RGB[N[c].t]:'#a58d99';cx.fillRect(x-s/2,y-s/2,s,s)}
 P={};for(const k of K)if(shown(k)||prev)P[k]=pr(pos[k]);
 const path=sel?new Set([sel,...anc(sel)]):new Set();
 // Axone
 for(const[a,b]of edges){const p=P[a],q=P[b];if(!p||!q)continue;const m=pr(ctlOf(a,b)),lit=on(a)&&on(b)?Math.min(gl(a),gl(b)):0,hi=!prev&&path.has(a)&&path.has(b),my=Math.min(3,S[b]?.v?.length||0);
  cx.globalAlpha=lit?(prev?.2:.25+.35*lit):hi?.75:.13;cx.lineWidth=lit?1.3+my*.9:hi?1.6:.8;cx.strokeStyle=lit||hi||on(a)?RGB[N[a].t]:'#b5a8ae';cx.beginPath();cx.moveTo(p[0],p[1]);cx.quadraticCurveTo(m[0],m[1],q[0],q[1]);cx.stroke();
  if(on(a)&&(lit||b===nx)&&!still){const u=(t/(2600+(a.charCodeAt(0)*37+b.charCodeAt(0)*91)%1900)+b.length*.31)%1,v=1-u,x=v*v*p[0]+2*u*v*m[0]+u*u*q[0],y=v*v*p[1]+2*u*v*m[1]+u*u*q[1];cx.globalAlpha=.9*Math.sin(u*3.14);cx.drawImage(glow[N[a].t],x-7,y-7,14,14)}}
 // Neuronen: Dendriten wachsen beim Lesen
 const beat=still?.5:.5+.5*Math.sin(t/420);
 for(const k in P){const[x,y,w,f]=P[k],g=gl(k),c=isV(k)?'#b5a8ae':RGB[N[k].t],me=k===sel,dim=area&&N[k].t!==area&&!me?.3:1,len=.28+.72*g;
  cx.strokeStyle=c;cx.globalAlpha=Math.min(1,(prev?.16:.25)+(prev?.24:.45)*g+(me?.3:0))*dim*(isV(k)?.5:1);cx.lineWidth=(g?1.2:.9)*f;cx.beginPath();const o=pos[k],at=(v,l)=>pr([o[0]+v[0]*l,o[1]+v[1]*l,o[2]+v[2]*l]);
  for(const[d,e1,e2]of shape[k]){const m=at(d,len);cx.moveTo(x,y);cx.lineTo(m[0],m[1]);if(g>.3)for(const e of[e1,e2]){const q=at(e,g);cx.moveTo(m[0],m[1]);cx.lineTo(q[0],q[1])}}cx.stroke();
  const s=since(k),pop=s>0&&s<1400?Math.sin(s/1400*3.14)*2.2:0,fade=due(k)&&!prev?.35+.4*beat:1,r=(isC(k)?23:13)*f*(.6+.5*g+pop)*(me||k===hover?1.25:1);
  cx.globalAlpha=Math.min(1,(.3+.7*g)*fade)*dim;cx.drawImage(glow[isV(k)?'w':N[k].t],x-r,y-r,r*2,r*2);
  cx.globalAlpha=dim*fade;cx.fillStyle=g>.2?'#fff':c;cx.beginPath();cx.arc(x,y,(isC(k)?3.6:2.4)*f*(1+.35*g),0,7);cx.fill();
  if(me||(k===nx&&!prev)){cx.globalAlpha=me?.95:.4+.5*beat;cx.lineWidth=2;cx.strokeStyle=c;cx.beginPath();cx.arc(x,y,(me?15:12+5*beat)*f,0,7);cx.stroke()}}
 // Feuern: Ringe und Impulse
 fx=fx.filter(e=>t<e.t+e.d);for(const e of fx){const u=(t-e.t)/e.d,p=P[e.a];if(u<0||!p)continue;cx.strokeStyle=RGB[N[e.a].t];
  if(e.b){const q=P[e.b];if(!q)continue;const m=pr(ctlOf(e.a,e.b));for(let i=0;i<7;i++){const w=Math.max(0,u-i*.035),v=1-w,x=v*v*p[0]+2*w*v*m[0]+w*w*q[0],y=v*v*p[1]+2*w*v*m[1]+w*w*q[1],z=30-i*3;cx.globalAlpha=1-i/8;cx.drawImage(glow[N[e.a].t],x-z/2,y-z/2,z,z)}}
  else{cx.globalAlpha=(1-u)*.9;cx.lineWidth=5*(1-u)+.5;cx.beginPath();cx.arc(p[0],p[1],ease(u)*(e.r||150),0,7);cx.stroke()}}
 // Beschriftung ohne Überlappung
 cx.globalCompositeOperation='source-over';const used=[],rank=k=>k===sel?0:k===hover?1:k===nx?2:path.has(k)&&isC(k)?3:isC(k)?10+ord(k):60;cx.textAlign='center';cx.lineJoin='round';
 for(const k of Object.keys(P).sort((a,b)=>rank(a)-rank(b))){const r=rank(k);if(isV(k)&&r>1||r>=60&&prev||area&&N[k].t!==area&&r>2)continue;const big=r<3,y=P[k][1]+(big?32:23),txt=nm(k);let x=P[k][0];cx.font=`${big?800:600} ${big?16:13}px ${FONT}`;const w=cx.measureText(txt).width/2+4;x=Math.max(w,Math.min(W-w,x));
  if(!big&&used.some(u=>Math.abs(u[0]-x)<u[2]+w&&Math.abs(u[1]-y)<17))continue;used.push([x,y,w]);cx.globalAlpha=1;cx.lineWidth=4;cx.strokeStyle='#111126cc';cx.strokeText(txt,x,y);cx.fillStyle=big||on(k)?'#f7f0ea':'#b5a8ae';cx.fillText(txt,x,y)}
}
const hit=e=>{const b=cv.getBoundingClientRect(),x=e.clientX-b.left,y=e.clientY-b.top;let m=null,d=26;for(const k in P){const l=Math.hypot(P[k][0]-x,P[k][1]-y);if(l<d){d=l;m=k}}return m};
cv.addEventListener('pointerdown',e=>{drag={x:e.clientX,y:e.clientY,m:0};try{cv.setPointerCapture(e.pointerId)}catch{}});
cv.addEventListener('pointermove',e=>{if(drag){const dx=e.clientX-drag.x,dy=e.clientY-drag.y;drag.m+=Math.abs(dx)+Math.abs(dy);vy=-dx*.006;yaw+=vy;pitch=Math.max(-.6,Math.min(.9,pitch+dy*.004));drag.x=e.clientX;drag.y=e.clientY;dirty=true}else{const h=hit(e);if(h!==hover){hover=h;cv.style.cursor=h?'pointer':'grab';dirty=true}}});
cv.addEventListener('pointerup',e=>{if(drag&&drag.m<8){const k=hit(e);if(k){pick(k);if(mobile.matches)scrollToPart("panel")}}drag=null});cv.addEventListener('pointercancel',()=>drag=null);

// ---- Belohnung
let tt;const toast=(s,ms=5200)=>{$('toast').textContent=s;$('toast').classList.add('on');clearTimeout(tt);tt=setTimeout(()=>$('toast').classList.remove('on'),ms)};
function fire(k,again){const t=performance.now(),d=still||again?0:800;if(!again)born[k]=t+d;for(const[a,b]of edges){if(b===k&&read(a))fx.push({a,b,t,d:800});if(a===k)fx.push({a,b,t:t+d+700,d:900})}fx.push({a:k,t:t+d,d:1500},{a:k,t:t+d+250,d:1700,r:260});
 if(again)return toast('Saß. Die Verbindungen dieses Neurons werden dicker.'+again);
 const ar=pc(N[k].t),full=isC(k)&&ar.every(read),fin=isC(k)&&CC.every(read),con=E.filter(([a,b])=>(a===k&&read(b))||(b===k&&read(a))).length;
 if(full)ar.forEach((x,i)=>fx.push({a:x,t:t+2000+i*160,d:1600,r:200}));if(fin)CC.forEach((x,i)=>fx.push({a:x,t:t+2600+i*110,d:1800,r:240}));
 toast(fin?'Alle '+CC.length+' Kernpaper gelesen. Dein ganzes Gehirn feuert.':full?`Areal ${A[N[k].t][0]} vollständig. Alle Kernpaper hier sind gelesen.`:`${N[k].n} feuert. ${con?(con===1?'Eine Verbindung ist':con+' Verbindungen sind')+' jetzt aktiv.':'Die nächsten Paper schließen daran an.'} Dein Paper für heute ist erledigt.`,7000)}
function choose(k) {
  sel=k;
  quiz=0;
  edit=false;
  recall="";
  if (k && due(k)) recall=Reading.draft(data,k,"recall")?.text || "";
}
choose(sel);
function pick(k) {
  if (!k || !Object.hasOwn(N,k)) return;
  if (area && N[k].t!==area) area=N[k].t;
  choose(k);
  refresh();
  $("panel").scrollTop=0;
}
function tab(a) {
  area=a;
  open=anch=null;
  choose(a ? null : next() || CC[0]);
  refresh();
  $("panel").scrollTop=0;
}
// Swipe the paper cover only. Drags on the canvas continue to rotate the brain.
let swipe;
$("panel").addEventListener("touchstart",e=>{
  swipe=!Reading.writer.open && e.touches.length===1 && e.target.closest(".cover") &&
    !e.target.closest("a,button") ? e.touches[0] : null;
},{passive:true});
$("panel").addEventListener("touchend",e=>{
  if (!swipe || !sel || Reading.writer.open) return;
  const dx=e.changedTouches[0].clientX-swipe.clientX, dy=e.changedTouches[0].clientY-swipe.clientY;
  swipe=null;
  if (Math.abs(dx)>55 && Math.abs(dx)>Math.abs(dy)*1.6) pick(sequence(sel)[dx<0?1:0]);
},{passive:true});
function sequence(k) {
  const keys=area ? pathOf(area).own : [...CC,...K.filter(x=>!isC(x)&&!isV(x))];
  const i=keys.indexOf(k);
  return i<0 ? [] : [keys[i-1],keys[i+1]];
}
function cover(k) {
  const n=N[k], [back,forward]=sequence(k);
  const state=archived(k)?"Zurückgelegt":due(k)?"Heute wiederholen":read(k)?"Gelesen":k===next()?"Dein nächstes Paper":"Ungelesen";
  const arrow=(id,name,symbol)=>`<button aria-label="${name}" ${id?`data-k="${id}"`:"disabled"}>${symbol}</button>`;
  const canWrite=!isV(k)&&!archived(k)&&(!S[k]||due(k)||edit);
  return `<header class="cover">
    ${Reading.wave(TR.indexOf(n.t))}
    <div class="paper-nav"><span>${A[n.t][0]} · ${state}</span>
    ${arrow(back,"Vorheriges Paper","‹")}${arrow(forward,"Nächstes Paper","›")}</div>
    <h3>${nm(k)}</h3><p class="full-title">${link(k)}</p><p class="source">${src(k)}</p>
    <div class="bar"><a class="open-paper" href="${url(k)}" target="_blank" rel="noreferrer">Paper öffnen ↗</a>
    ${canWrite?'<button id="write-mode"><span>Schreibmodus</span><span>Zurück zur Übersicht</span></button>':""}</div>
  </header>`;
}
const url=k=>N[k].u||'https://arxiv.org/abs/'+N[k].a,src=k=>`${N[k].au}${N[k].y?', '+N[k].y:''}${N[k].c!=null?`, ${N[k].c.toLocaleString('de-DE')} Zitation${N[k].c===1?'':'en'}`:''}`,link=k=>`<a href="${url(k)}" target="_blank" rel="noreferrer">${N[k].T}</a>`,fd=t=>new Date(t).toLocaleDateString('de-DE',{day:'numeric',month:'long'});
function panel(){const p=$('panel');
 if(!sel){const L=K.filter(k=>N[k].t===area&&!isV(k)).sort((a,b)=>ord(a)-ord(b));p.style.setProperty('--c',`var(--${area})`);p.innerHTML=`<h3>${A[area][0]}</h3><p>${A[area][2]}</p><div class="bar" style="margin:0">${L.map(k=>`<button data-k="${k}"${read(k)?' class="go"':''}>${nm(k)}</button>`).join('')}</div>${next()?`<button class="go" data-k="${next()}" style="width:100%;margin-top:12px">Weiter mit ${N[next()].n}</button>`:''}`;return}
 const k=sel,n=N[k],s=S[k],pre=[...anc(k)].filter(x=>isC(x)&&same(x,k)&&!read(x)).sort((a,b)=>ord(a)-ord(b));p.style.setProperty('--c',isV(k)?'var(--mut)':col(k));
 let h=cover(k)+`<div class="paper-body"><div class="context"><p>${n.w}</p></div>`;
 const at=n.f?`<p><b>Achte auf:</b> ${n.f}</p>`:'',proj=esc(n.t==='lean'?data.project||'dein Projekt':B.takeaway_for||'dich'),D=Reading.draft(data,k,draftType(k))||{},
  form=(a,b,btn)=>`<label for="note">Kernaussage in eigenen Worten</label><textarea id="note" rows="3" maxlength="3000">${esc(a)}</textarea><p class="cnt" id="c1"></p><label for="take">Was nimmst du für ${proj} mit?</label><textarea id="take" rows="2" maxlength="3000">${esc(b)}</textarea><p class="cnt" id="c2"></p><p class="err" id="err" role="alert" hidden></p><button class="go" id="ok" style="width:100%">${btn}</button>`;
 if(isV(k))h+=`<p>${n.f}</p>`;
 else if(archived(k))h+=`<p>Der Haken ist entfernt. Deine Notizen und Wiederholungen bleiben mit dem ursprünglichen Lesedatum erhalten.</p><button class="go" id="restore">Lesestand wiederherstellen</button>`;
 else if(!s?.r)h+=`<div class="context">${at}${pre.length?`<p class="mut">Vorher sinnvoll: ${pre.map(nm).join(', ')}</p>`:''}<p class="mut">Schreib aus dem Kopf, ohne ins Paper zu schauen.</p></div>${form(D.m||'',D.n||'','Gelesen, Neuron aktivieren')}`;
 else if(due(k))h+=`<p><b>Heute wiederholen.</b> Deine Notizen bleiben verdeckt. Was war die Kernaussage, und was heißt sie für ${proj}?</p><label for="rec">Aus dem Kopf</label><textarea id="rec" rows="5" maxlength="3000"${quiz?' readonly':''}>${esc(recall)}</textarea><p class="cnt" id="c3"></p><p class="err" id="err" role="alert" hidden></p>${quiz?`<p style="margin:10px 0 4px"><b>Deine Notiz damals</b></p><p class="note">${esc(s.m)}</p><p class="note">${esc(s.n)}</p>${both(s)}<p><b>Wie gut saß es?</b></p><div class="bar" style="margin:0"><button class="go" data-rate="sitzt">Sitzt</button><button data-rate="teilweise">Teilweise</button><button data-rate="vergessen">Vergessen</button></div>`:'<button class="go" id="show" style="width:100%">Mit meiner Notiz vergleichen</button>'}`;
 else if(edit)h+=form(D.m??s.m,D.n??s.n,'Notizen speichern')+'<button id="stop" style="width:100%;margin-top:8px">Abbrechen</button>';
 else h+=`<p class="mut">Gelesen am ${fd(s.r)}${s.v.length?`, ${s.v.length}-mal gewusst`:''}. ${!data.review?'':s.d?`Nächste Wiederholung am ${fd(s.d)}.`:'Alle Wiederholungen geschafft.'}</p>${both(s)}<p><b>${s.g?'Deine erste Fassung':'Kernaussage'}</b></p><p class="note">${esc(s.m)}</p><p><b>Für ${proj}</b></p><p class="note">${esc(s.n)}</p><div class="bar"><button id="edit">Notizen bearbeiten</button><button id="cmp">${s.g?'Gemeinsame Fassung ändern':'Mit KI vergleichen'}</button></div>${next()?`<button class="go" id="nxt" style="width:100%;margin-top:10px">Weiter zu ${nm(next())}</button>`:''}`;
 if (s && !edit && !quiz && data.unmarked) h+='<button id="undo-read" class="quiet">Als ungelesen markieren</button>';
 if (!isV(k) && !archived(k) && (!s||edit||due(k))) {
   h+=`<p class="draft-state" role="status">${Object.keys(D).length?"Entwurf auf diesem Gerät geladen":""}</p>`;
 }
 if (s && !edit && !due(k) && D.m!==undefined) h+='<p class="draft-state">Entwurf zum Bearbeiten vorhanden</p>';
 if (archived(k) || (s && !edit && !due(k))) h+='<p id="err" class="err" role="alert" hidden></p>';
 p.innerHTML=h+'</div>';counts()}
function counts(){for(const[a,b,m]of[['note','c1',data.min_summary_chars],['take','c2',data.min_takeaway_chars],['rec','c3',data.review?.min_recall_chars]])if($(a)){const l=clean($(a).value).length;$(b).textContent=l>=m?`${l} Zeichen ✓`:`${l} von ${m} Zeichen`;$(b).classList.toggle('ok',l>=m)}}
const both=s=>s.g?`<p><b>Gemeinsame Fassung</b></p><ul class="both">${s.g.map(i=>`<li>${esc(i.text)}${i.page?` <small class="mut">S. ${i.page}</small>`:''}</li>`).join('')}</ul>`:'';
const fail=e=>{
  $("err").textContent=e.message;
  $("err").hidden=false;
  $("err").scrollIntoView({block:"nearest"});
};
$("panel").addEventListener("input",e=>{
  counts();
  const isRecall=e.target.id==="rec";
  if (isRecall) recall=e.target.value;
  const value=isRecall?{text:recall}:{m:$("note").value,n:$("take").value};
  const stored=Reading.store(data,sel,draftType(sel),value);
  $("panel").querySelector(".draft-state").textContent=stored?"Entwurf auf diesem Gerät gespeichert":"Entwurf nur in diesem Tab verfügbar";
});
$("panel").addEventListener("click", async e=>{
  const b=e.target.closest("button");
  if (!b || b.disabled || b.id==="write-mode") return;
  if (b.dataset.k) {
    const direction=b.getAttribute("aria-label");
    pick(b.dataset.k);
    if (direction) {
      const arrow=$("panel").querySelector(`[aria-label="${direction}"]:not(:disabled)`);
      (arrow || $("panel").querySelector(".paper-nav button:not(:disabled)"))?.focus({preventScroll:true});
    }
    return;
  }
  const k=sel;
  if (b.id==="edit") {edit=true;panel();$("note").focus();return;}
  if (b.id==="stop") {Reading.close();edit=false;panel();return;}
  if (b.id==="cmp") return location.assign(api+"/vergleich#"+k);
  if (b.id==="nxt") return pick(next());
  if (b.id==="show") {
    if (clean(recall).length<data.review.min_recall_chars) return fail(new Error(`Schreib erst mindestens ${data.review.min_recall_chars} Zeichen aus dem Kopf.`));
    quiz=1;
    panel();
    $("panel").querySelector("[data-rate]").focus();
    return;
  }
  if (b.id==="undo-read" && !Reading.confirmUndo()) return;
  const before=data, type=draftType(k);
  b.disabled=true;
  try {
    if (b.dataset.rate) await send(k,"review",{recall,rating:b.dataset.rate});
    else if (b.id==="ok") await send(k,"read",{summary:$("note").value,takeaway:$("take").value});
    else if (b.id==="undo-read" || b.id==="restore") await send(k,b.id==="restore"?"restore":"unread",{});
    else return;
  } catch(error) {
    b.disabled=false;
    if (sel===k) fail(error); else toast(error.message);
    return;
  }
  if (b.dataset.rate || b.id==="ok") Reading.store(before,k,type,null);
  if (sel===k) {Reading.close();choose(k);}
  if (b.id==="undo-read") delete born[k];
  if (b.id==="restore") born[k]=-1e9;
  if (prev) setPrev(false);
  refresh();
  if (sel===k) $("panel").scrollTop=0;
  if (b.id==="undo-read") return toast("Haken entfernt. Deine Notizen bleiben erhalten.");
  if (b.id==="restore") return toast("Ursprünglicher Lesestand wiederhergestellt.");
  if (b.dataset.rate) {
    const d=S[k].d?` Nächste Wiederholung am ${fd(S[k].d)}.`:" Alle Wiederholungen geschafft.";
    if (b.dataset.rate==="sitzt") fire(k,d);
    else toast((b.dataset.rate==="vergessen"?"Kein Problem, das Neuron fängt neu an.":"Teilweise zählt auch.")+d);
    return;
  }
  if (type==="edit") return toast("Notizen gespeichert.",2500);
  fire(k);
  if (mobile.matches) scrollToPart("brain");
});
document.addEventListener("keydown",event=>{
  if (Reading.writer.open || event.altKey || event.metaKey || event.ctrlKey ||
      (!event.target.closest(".cover") && event.target.closest("textarea, input, button, select, a, .scroll, [role=button]"))) return;
  if (!sel || !["ArrowLeft","ArrowRight"].includes(event.key)) return;
  const key=sequence(sel)[event.key==="ArrowRight"?1:0];
  if (key) {
    event.preventDefault();
    const button=$("panel").querySelector(`.paper-nav [data-k="${key}"]`);
    if (button) button.click(); else pick(key);
  }
});

// ---- Netzplan
let zoom=0;
function scaleMap() {
  const graph=$("map");
  const w=graph.viewBox.baseVal.width;
  const scale=1+zoom*.2;
  graph.style.width=`${scale*100}%`;
  graph.style.minWidth=`${w*.76*scale}px`;
  graph.style.maxWidth=`${w*1.12*scale}px`;
  $("zoom-out").disabled=zoom<=-2;
  $("zoom-in").disabled=zoom>=6;
  $("zoom-reset").textContent=zoom?`${Math.round(scale*100)} %`:"Standard";
  $("map-center").disabled=!mapNode();
}
// MAP-CENTER-START
// Scroll offsets that centre a node (svg units x,y) in the scroll area, limited to the scrollable range.
function mapCenter(m) {
  const vals=[m.x,m.y,m.vw,m.vh,m.sw,m.sh,m.ox,m.oy,m.cw,m.ch,m.W,m.H];
  if (!vals.every(Number.isFinite) || m.vw<=0 || m.vh<=0) return null;
  const fit=(v,max)=>Math.max(0,Math.min(Math.max(0,max),v));
  return {
    left:fit(m.ox+m.x*m.sw/m.vw-m.cw/2,m.W-m.cw),
    top:fit(m.oy+m.y*m.sh/m.vh-m.ch/2,m.H-m.ch)
  };
}
// MAP-CENTER-END
function mapNode() {
  return sel ? $("map").querySelector(`.nd[data-k="${sel}"]`) : null;
}
$("map-center").onclick=()=>{
  const node=mapNode(),svg=$("map"),box=svg.parentElement;
  if (!node) return;
  const b=node.getBBox(),r=svg.getBoundingClientRect(),c=box.getBoundingClientRect(),v=svg.viewBox.baseVal;
  const to=mapCenter({x:b.x+b.width/2,y:b.y+b.height/2,vw:v.width,vh:v.height,sw:r.width,sh:r.height,
    ox:r.left-c.left+box.scrollLeft,oy:r.top-c.top+box.scrollTop,cw:box.clientWidth,ch:box.clientHeight,
    W:box.scrollWidth,H:box.scrollHeight});
  if (to) box.scrollTo({left:to.left,top:to.top,behavior:still?"auto":"smooth"});
  node.focus({preventScroll:true});
};
$("zoom-out").onclick=()=>{zoom--;scaleMap()};
$("zoom-in").onclick=()=>{zoom++;scaleMap()};
$("zoom-reset").onclick=()=>{zoom=0;scaleMap()};
function map(){const V=K.filter(k=>(N[k].t==='lean')?area==='lean'||!core.length:all||N[k].o!=='E'||N[k].t===area),ed=reduced(V),T=TR.filter(t=>V.some(k=>N[k].t===t)),CW=158,RH=48,bw=144,bh=36,y={},last={},left=new Set(V),rk=k=>N[k].t==='lean'&&!isL(k)?99:N[k].o==='E'?Math.max(0,...[...anc(k)].map(x=>N[x].o==='E'||!same(x,k)?0:ord(x)))+.5:ord(k);
 while(left.size){const k=[...left].filter(k=>![...anc(k)].some(p=>left.has(p))).sort((a,b)=>rk(a)-rk(b))[0],t=N[k].t;y[k]=Math.max(last[t]??-1,...ed.filter(e=>e[1]===k&&same(...e)).map(e=>y[e[0]]))+1;last[t]=y[k];left.delete(k)}
 const w=T.length*CW,h=(Math.max(0,...Object.values(y))+1)*RH+46,X=k=>T.indexOf(N[k].t)*CW+CW/2,Y=k=>y[k]*RH+62,Q=sel&&V.includes(sel)?new Set([sel,...anc(sel)]):area?new Set(V.filter(k=>N[k].t===area)):null;
 let o=T.map((t,i)=>`<rect x="${i*CW+4}" width="${CW-8}" height="28" rx="6" fill="var(--${t})"/><text x="${i*CW+CW/2}" y="19" text-anchor="middle" font-size="13" font-weight="800" fill="var(--onc)">${A[t][0]}</text>`).join('');
 o+=ed.map(([a,b,d])=>{const x1=X(a),x2=X(b),y1=Y(a)+bh/2,y2=Y(b)-bh/2,on=Q&&Q.has(a)&&Q.has(b),m=Math.max((y2-y1)/2,16),z=x1>x2?1:-1,p=!same(a,b)?`M${x1-z*bw/2} ${Y(a)}C${x1-z*(bw/2+60)} ${Y(a)} ${x2+z*(bw/2+60)} ${Y(b)} ${x2+z*bw/2} ${Y(b)}`:x1===x2&&y[b]-y[a]>1?`M${x1+bw/2} ${Y(a)}C${x1+bw/2+14} ${Y(a)+14} ${x1+bw/2+14} ${Y(b)-14} ${x1+bw/2} ${Y(b)}`:`M${x1} ${y1}C${x1} ${y1+m} ${x2} ${y2-m} ${x2} ${y2}`;return`<path d="${p}" fill="none" stroke="${col(a)}" stroke-width="${on?3.5:2}" opacity="${on?1:Q?.13:.5}"${d?'':' stroke-dasharray="5 5"'}/>`}).join('');
 o+=V.map(k=>{const i=!Q||Q.has(k)||(sel&&!area),done=read(k)&&!isV(k)&&(i||!area),c=isV(k)?'var(--mut)':i||!area?col(k):'var(--ink-3)',l=nm(k);return`<g class="nd" data-k="${k}" tabindex="0" role="button" aria-label="${l}"><rect x="${X(k)-bw/2}" y="${Y(k)-bh/2}" width="${bw}" height="${bh}" rx="18" fill="${done?c:'var(--bg)'}" stroke="${c}" stroke-opacity="${i&&(!Q||Q.has(k))?1:.45}" stroke-width="${k===sel?5:N[k].o==='E'?1.5:3}"/><text x="${X(k)}" y="${Y(k)+4.5}" text-anchor="middle" font-size="${l.length>21?11:l.length>18?12:13.5}" font-weight="600" fill="${done?'var(--onc)':i?'var(--ink)':'var(--mut)'}">${l}</text></g>`}).join('');
 const s=$('map');s.setAttribute('viewBox',`0 0 ${w} ${h}`);s.innerHTML=o;scaleMap()}
const ms=e=>{const g=e.target.closest('.nd');if(g){pick(g.dataset.k);if(e.type==='click')scrollToPart('panel');return true}};$('map').addEventListener('click',ms);$('map').addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&ms(e)){e.preventDefault();$('map').querySelector(`[data-k=${sel}]`).focus()}});

// ---- Roadmap: Abschnitte zu vier Plätzen, {m,s,u} sind Meilensteine. "Alles" zeigt beide Routen, ein Pfad nur seine Paper
const LEG=B.legs.map(([h,s,a])=>[h,s,a.map(x=>x.m?{...x,done:past(x)}:core.find(k=>ord(k)===x)).filter(Boolean)]),
LP=lean.flatMap(k=>[k,...BP.milestones.filter(x=>x.after===k).map(x=>({...x,done:past(x)}))]);
const hook=k=>isL(k)?N[k].s:B.hooks[ord(k)]||'';
const HOME=B.home,home=k=>HOME[k]||[...anc(k)].filter(x=>isC(x)&&same(x,k)).sort((a,b)=>ord(b)-ord(a))[0],twig={};for(const k of K)if(N[k].o==='E'&&N[k].t!=='lean')(twig[home(k)]??=[]).push(k);if(twig.r1&&N.yue)twig.r1.push('yue');
// Pfad: erst die Voraussetzungen aus anderen Pfaden (grau), dann die eigenen Paper in Lesereihenfolge
const pathOf=t=>{const own=K.filter(k=>N[k].t===t&&!isV(k)),rk=k=>isC(k)?ord(k):Math.max(0,...[...anc(k)].filter(x=>isC(x)&&same(x,k)).map(ord))+.5,left=new Set(own),o=[];while(left.size){const k=[...left].filter(k=>![...anc(k)].some(p=>left.has(p))).sort((a,b)=>rk(a)-rk(b))[0];o.push(k);left.delete(k)}
 const pre=[...new Set(own.filter(isC).flatMap(par))].filter(p=>N[p].t!==t&&isC(p)&&same(p,own[0])).sort((a,b)=>ord(a)-ord(b));return{own:o,pre}};
let open=null,anch=null; // offene Karte und die Station, unter der sie steht
const tb=k=>`<button data-r="${k}" style="--c:${col(k)}"${read(k)?' class="done"':''}>${N[k].n}</button>`;
const card=()=>{const k=open,n=N[k],tw=(twig[k]||[]).filter(x=>N[x].t!==area);return`<div class="card" style="--c:${col(k)}"><button class="x" data-r="${k}" aria-label="Schließen">×</button><div><h4>${n.n}</h4><p><small>${link(k)}<br><span class="mut">${src(k)}</span></small></p><p>${n.w}</p></div><div>${n.f?`<p style="padding-right:36px"><b>Achte auf:</b> ${n.f}</p>`:''}${tw.length?`<p style="margin-bottom:6px"><b>Abzweigungen, wenn du mehr willst:</b></p><div class="tw" style="margin-bottom:14px">${tw.map(tb).join('')}</div>`:''}<button class="go" data-go="${k}">${read(k)?'Notizen ansehen':'Öffnen und abhaken'}</button></div></div>`};
const one=()=>innerWidth<=640,perR=()=>innerWidth>1000?2:1;
const four=a=>{const o=[];for(let i=0;i<a.length;i+=4)o.push(['','',a.slice(i,i+4)]);return o};
const win=()=>{const i=LP.findIndex(x=>!x.m&&!read(x)),s=Math.max(0,Math.min(LP.length-8,i<0?99:i-1));return LP.slice(s,s+8)};
function laneHTML(segs,nx){const per=perR(),o=[];for(let i=0;i<segs.length;i+=per){const g=segs.slice(i,i+per),hd=g.some(s=>s[0]);
 o.push(`<div class="rw${(i/per)%2?' rev':''}" style="--per:${per}">${g.map(([h,s,a])=>`<div class="sg">${hd&&(h||!one())?`<div class="hd">${h?`<h3>${h}</h3><small>${s}</small>`:''}</div>`:'<div class="nohd"></div>'}<div class="sts">${a.map(x=>{if(x.m)return`<div class="st ms${x.done()?' done':''}"><i><u>${x.u}</u></i><b>${x.m}</b><span>${x.s}</span></div>`;
  const gr=area&&N[x].t!==area,hk=gr?A[N[x].t][0]:hook(x);return`<button class="st${isC(x)?'':' ex'}${gr?' gr':''}${read(x)?' done':x===nx?' now':''}" data-r="${x}" data-s="1" style="--c:${col(x)}" aria-expanded="${anch===x}"><i>${isC(x)?N[x].o:''}</i><b>${N[x].n}</b>${hk?`<span>${hk}</span>`:''}${x===nx?'<em>Als Nächstes</em>':''}</button>${one()&&open&&anch===x?card():''}`}).join('')}</div></div>`).join('')}${!one()&&open&&g.some(s=>s[2].includes(anch))?card():''}</div>`)}
 return`<div class="lane" data-p="${per*4}"><svg aria-hidden="true"></svg>${o.join('')}</div>`}
function road(){const un=a=>a.find(k=>!read(k));
 $('tabs').innerHTML=[null,...available].map(t=>`<button data-t="${t||''}" aria-pressed="${area===t}"${t?` style="--c:var(--${t})"`:''}>${t?A[t][0]:'Alles'}</button>`).join('');
 for(const b of $('sw').children)b.setAttribute('aria-pressed',b.dataset.v===view);$('road').hidden=view!=='road';$('net').hidden=view!=='map';
 const P=area&&pathOf(area);$('rh').textContent=area?'Dein Pfad: '+A[area][0]:'Deine Route';
 $('ri').textContent=view==='map'?(area?'Dein Pfad ist farbig, alles andere grau. ':'Tippe ein Paper an, um seinen Weg zu sehen. ')+'Durchgezogen: Zitation belegt. Gestrichelt: Empfehlung oder unbestätigte Verbindung.'+(area==='lean'?'':' Den Netzplan zum Projekt findest du im Tab Projekt.')+''
  :area==='lean'?'Deine Projekt-Leseliste. Sie kommt direkt aus papers.json, Änderungen dort erscheinen hier beim nächsten Öffnen.':area?`${P.own.length} Paper. Große Kreise sind Kern, kleine sind Vertiefung.${P.pre.length?' Grau: Voraussetzungen aus anderen Pfaden.':''}`:'Oben die nächsten Paper für dein Forschungsprojekt, darunter Robotik, RL und LLMs. Wähle einen Pfad, um nur seinen Teil samt Vertiefung zu sehen.';
 $('road').innerHTML=area==='lean'?laneHTML(four(LP),next())+(P.own.some(k=>!isL(k))?'<h3 class="lh">Zurückgestellt, nur bei Bedarf</h3>'+laneHTML(four(P.own.filter(k=>!isL(k)))):''):area?laneHTML(four([...P.pre,...P.own]),next()):`<h3 class="lh">Dein Projekt${data.project?': '+esc(data.project):''} <button data-t="lean">Alle ${lean.length} Paper</button></h3>`+laneHTML(four(win()),un(lean))+(LEG.length?'<h3 class="lh" style="margin-top:22px">Robotik, RL und LLMs</h3>'+laneHTML(LEG,un(core)):'');lay()}
function lay(){for(const ln of $('road').querySelectorAll('.lane')){const b=ln.getBoundingClientRect(),s=ln.firstChild,n4=+ln.dataset.p;if(!b.width)continue;const v=one(),q=[...ln.querySelectorAll('.st')].map(e=>{const c=e.firstElementChild.getBoundingClientRect();return{x:c.left+c.width/2-b.left,y:c.top+c.height/2-b.top,c:e.classList.contains('gr')?'var(--ink-3)':e.style.getPropertyValue('--c')||'var(--ink)',d:e.classList.contains('done'),n:e.classList.contains('now')}});
 const L=5,Rr=b.width-5,rad=28,turn=(p,n,right)=>{const X=right?Rr:L,g=right?-rad:rad;return`M${p.x} ${p.y}H${X+g}Q${X} ${p.y} ${X} ${p.y+rad}V${n.y-rad}Q${X} ${n.y} ${X+g} ${n.y}H${n.x}`};
 const seg=q.slice(1).map((n,i)=>{const p=q[i];return{p:v||Math.abs(p.y-n.y)<4?`M${p.x} ${p.y}L${n.x} ${n.y}`:turn(p,n,Math.floor(i/n4)%2===0),n,d:p.d&&n.d,go:n.n}});
 s.innerHTML=`<g fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="${seg.map(x=>x.p).join('')}" stroke="var(--rd)" stroke-width="8"/>${seg.map(x=>x.d?`<path d="${x.p}" stroke="${x.n.c}" stroke-width="8"/>`:x.go?`<path d="${x.p}" stroke="${x.n.c}" stroke-width="4" stroke-dasharray="1 12"/>`:'').join('')}</g>`}}
new ResizeObserver(lay).observe($('road'));for(const q of['(max-width:640px)','(max-width:1000px)'])matchMedia(q).addEventListener('change',road);document.fonts?.ready.then(lay);
$('road').addEventListener('click',e=>{const a=e.target.closest('[data-t]');if(a)return tab(a.dataset.t);const b=e.target.closest('[data-r]');if(!b)return;const k=b.dataset.r;if(b.classList.contains('x')||open===k&&anch===k){const a=anch;open=anch=null;road();$('road').querySelector(`[data-r="${a}"]`)?.focus({preventScroll:true});return}
 open=k;if(b.dataset.s)anch=k;road();$('road').querySelector('.card .x').focus({preventScroll:true});$('road').querySelector('.card').scrollIntoView({block:'nearest',behavior:still?'auto':'smooth'})});
$('tabs').onclick=e=>{const b=e.target.closest('button');if(b){tab(b.dataset.t||null);$('tabs').querySelector('[aria-pressed=true]').focus({preventScroll:true})}};
$('sw').onclick=e=>{const b=e.target.closest('button');if(b){view=b.dataset.v;road()}};
document.addEventListener('click',e=>{const b=e.target.closest('[data-go]');if(b){pick(b.dataset.go);$('hero').scrollIntoView({behavior:still?'auto':'smooth'})}});
function refresh(){const R0=CC.filter(read),me=K.filter(k=>!isV(k)&&read(k)),con=E.filter(([a,b])=>read(a)&&read(b)&&!(isV(a)&&isV(b))).length,d=me.filter(due);
 edges=reduced(K.filter(k=>prev||shown(k)));$('cnt').textContent=me.length?`${R0.length} von ${CC.length} Kernpapern gelesen, ${con} Verbindungen aktiv.${d.length?` ${d.length===1?'Ein Neuron verblasst':d.length+' Neuronen verblassen'}.`:''}`:'Jedes Neuron ist ein Paper. Lies eins, schreib die Kernaussage auf, und es fängt an zu feuern.';
 const sx=$('areas').scrollLeft;$('areas').innerHTML=['',...available].map(t=>{
  const papers=K.filter(k=>(!t||N[k].t===t)&&!isV(k));
  const main=t==='agent'?papers:papers.filter(isC);
  const c=main.length?main:papers,r=c.filter(read).length;
  if(!c.length)return '';
  return`<button data-t="${t}" style="--c:var(--${t||'ink'})" aria-pressed="${(area||'')===t}">${Reading.wave(TR.indexOf(t))}<strong>${t?A[t][0]:'Alles'}</strong><span>${r} von ${c.length}</span><i><b style="width:${r/c.length*100}%"></b></i></button>`}).join('');$('areas').scrollLeft=sx;updateTopics();
 road();
 const M=me.sort((a,b)=>due(b)-due(a)||S[b].r-S[a].r);$('mem').innerHTML=M.length?`<div class="two">${M.map(k=>`<div style="--c:${col(k)}"><h3 style="color:var(--c)">${N[k].n}</h3><small class="mut">${fd(S[k].r)}${due(k)?', heute wiederholen':''}</small><p class="note" style="margin-top:6px">${due(k)?'Verdeckt, bis du es aus dem Kopf aufgeschrieben hast.':esc(S[k].g?S[k].g.map(i=>i.text).join(' '):S[k].m)}</p><button data-go="${k}">${due(k)?'Wiederholen':'Öffnen'}</button></div>`).join('')}</div>`:'<p>Hier sammeln sich deine Kernaussagen.</p>';
 $('due').innerHTML=d.map(k=>`<button data-k="${k}" style="border-color:${col(k)}">↻ ${N[k].n} wiederholen</button>`).join('');
 // Optional overview: only read, unarchived papers that are really due, by due date and then title
 const dueAt=k=>{const t=Date.parse(S[k].d);return Number.isFinite(t)?t:Infinity},queue=d.filter(k=>!archived(k)).sort((a,b)=>dueAt(a)===dueAt(b)?N[a].T.localeCompare(N[b].T,'de'):dueAt(a)<dueAt(b)?-1:1);
 $('due-list').hidden=!queue.length;$('due-sum').textContent=`Fällige Wiederholungen (${queue.length})`;
 $('due-items').innerHTML=queue.map(k=>`<li><button data-k="${k}" style="border-color:${col(k)}"><b>${esc(N[k].n)}</b><small>${esc(N[k].T)}${S[k].d?' · fällig '+fd(S[k].d):''}</small></button></li>`).join('');panel();map();dirty=true}
const strip=$("areas");
function updateTopics() {
  const end=strip.scrollWidth-strip.clientWidth;
  $("topics").classList.toggle("scrollable",end>1);
  $("area-prev").disabled=strip.scrollLeft<1;
  $("area-next").disabled=strip.scrollLeft>=end-1;
}
for (const [id,sign] of [["area-prev",-1],["area-next",1]]) {
  $(id).onclick=()=>strip.scrollBy({left:sign*strip.clientWidth*.8,behavior:still?"instant":"smooth"});
}
strip.addEventListener("scroll",updateTopics,{passive:true});
new ResizeObserver(updateTopics).observe(strip);
function selectTopic(button) {
  const name=button.dataset.t;
  tab(area===name?null:name||null);
  const target=strip.querySelector('[aria-pressed="true"]');
  target?.focus({preventScroll:true});
  if (target) strip.scrollLeft=target.offsetLeft-strip.clientWidth/2+target.clientWidth/2;
  if (mobile.matches) $("panel").scrollIntoView({block:"start",behavior:still?"instant":"smooth"});
}
strip.onclick=e=>{const b=e.target.closest("button");if (b) selectTopic(b);};
strip.onkeydown=e=>{
  if (!["ArrowLeft","ArrowRight"].includes(e.key)) return;
  e.preventDefault();
  (e.key==="ArrowLeft"?e.target.previousElementSibling:e.target.nextElementSibling)?.focus();
};
$('ba').onclick=()=>{all=!all;$('ba').setAttribute('aria-pressed',all);refresh()};
function setPrev(v){prev=v;$('pv').setAttribute('aria-pressed',v);$('pv').textContent=v?'Vorschau beenden':'Vorschau: alles gelesen';const t=performance.now();
 if(v){let i=0;for(const k of[...CC,...K.filter(k=>N[k].o==='E')])if(!read(k)){born[k]=still?-1e9:t+i*(isC(k)?130:60);if(isC(k))fx.push({a:k,t:born[k],d:1300,r:110});i++}toast('Vorschau. So sieht dein Gehirn aus, wenn alles gelesen ist.')}
 else{for(const k of K)if(!read(k))delete born[k];fx=[]}edges=reduced(K.filter(k=>prev||shown(k)));dirty=true}
$('pv').onclick=()=>{setPrev(!prev);if(mobile.matches&&prev)scrollToPart('brain')};
refresh();requestAnimationFrame(frame);

$('due').onclick=e=>{const b=e.target.closest('button');if(b)pick(b.dataset.k)};
// Opens the existing review dialog of the paper; nothing is rated or sent from here
$('due-items').addEventListener('click',e=>{const b=e.target.closest('button');if(b){pick(b.dataset.k);if(mobile.matches)scrollToPart('panel')}});
// ---- Finder: searches the loaded titles and short names only. Choosing a hit opens the panel and never touches the read state.
{
  const input=$("q"),list=$("qres"),status=$("qs");
  let hits=[],cur=-1;
  const fold=s=>String(s??"").normalize("NFD").replace(/\p{M}/gu,"").toLowerCase();
  const setCur=i=>{
    cur=i;
    list.querySelectorAll("[role=option]").forEach((o,j)=>o.setAttribute("aria-selected",String(j===i)));
    if (i>=0) input.setAttribute("aria-activedescendant","qo-"+i); else input.removeAttribute("aria-activedescendant");
  };
  const close=()=>{hits=[];list.hidden=true;list.innerHTML="";input.setAttribute("aria-expanded","false");setCur(-1)};
  const find=text=>{
    const terms=fold(text).split(/\s+/).filter(Boolean);
    if (!terms.length) return [];
    const rank=k=>{const n=fold(N[k].n);return n.startsWith(terms[0])?0:n.includes(terms[0])?1:2};
    return K.filter(k=>!isV(k)&&terms.every(t=>fold(`${k} ${N[k].n} ${N[k].T}`).includes(t)))
      .map((k,i)=>[k,rank(k),i]).sort((a,b)=>a[1]-b[1]||a[2]-b[2]).slice(0,8).map(x=>x[0]);
  };
  const render=()=>{
    hits=find(input.value);
    const typed=clean(input.value);
    list.innerHTML=hits.map((k,i)=>`<li id="qo-${i}" role="option" aria-selected="false" data-k="${k}">${esc(nm(k))}<small>${esc(N[k].T)}</small></li>`).join("");
    list.hidden=!hits.length;
    input.setAttribute("aria-expanded",String(!!hits.length));
    status.textContent=!typed?"":hits.length?`${hits.length===1?"Ein Treffer":hits.length+" Treffer"}. Mit Pfeiltasten wählen.`:"Keine Treffer.";
    setCur(-1);
  };
  const choosePaper=k=>{
    if (!k) return;
    close();
    pick(k);
    $("hero").scrollIntoView({behavior:still?"auto":"smooth"});
  };
  input.addEventListener("input",render);
  input.addEventListener("keydown",e=>{
    if (e.altKey||e.ctrlKey||e.metaKey) return;
    if (e.key==="ArrowDown"||e.key==="ArrowUp") {
      if (!hits.length) return;
      e.preventDefault();
      setCur(e.key==="ArrowDown"?(cur+1)%hits.length:cur<0?hits.length-1:(cur-1+hits.length)%hits.length);
    } else if (e.key==="Enter") {
      if (!hits.length) return;
      e.preventDefault();
      choosePaper(hits[cur<0?0:cur]);
    } else if (e.key==="Escape") {
      if (!hits.length&&!input.value) return;
      e.preventDefault();
      if (hits.length) close(); else {input.value="";status.textContent=""}
    }
  });
  list.addEventListener("mousedown",e=>e.preventDefault());
  list.addEventListener("click",e=>choosePaper(e.target.closest("[data-k]")?.dataset.k));
  $("finder").addEventListener("focusout",e=>{if (!$("finder").contains(e.relatedTarget)) close()});
}
// Abgehakt auf einem anderen Gerät: beim Zurückkommen neu laden, solange hier nichts geschrieben wird
document.addEventListener('visibilitychange',async()=>{if(document.hidden||Reading.writer.open||quiz||edit||recall)return;try{const q=await fetch(api+'/papers/data',{cache:'no-store'});const payload=await q.json();if(!q.ok||Reading.writer.open||quiz||edit||recall||/^(note|take|rec)$/.test(document.activeElement?.id))return;absorb(payload);choose(sel);for(const k of K)if(read(k))born[k]??=-1e9;refresh()}catch{}});
};
(async()=>{const box=document.getElementById('load');
 try{const answer=await fetch(PLOCK.api+'/papers/data',{cache:'no-store'}),payload=await answer.json();if(!answer.ok)throw new Error(payload.error);
  document.getElementById('app').hidden=false;box.hidden=true;start(payload)}
 catch(error){console.error(error);document.getElementById('app').hidden=true;box.hidden=false;box.textContent='Lesepfad nicht erreichbar: '+error.message}})();
