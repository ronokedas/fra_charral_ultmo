(function () {
'use strict';
if (window.__charralCentralV2) return;
window.__charralCentralV2 = true;

const $ = (selector, root=document) => root.querySelector(selector);
const $$ = (selector, root=document) => Array.from(root.querySelectorAll(selector));
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const finite = v => typeof v === 'number' && Number.isFinite(v);
const number = (v, digits=1) => v!==null && v!==undefined && v!=='' && Number.isFinite(parseFloat(v))
  ? parseFloat(v).toLocaleString('pt-BR',{minimumFractionDigits:digits,maximumFractionDigits:digits})
  : '—';
const integer = v => v!==null && v!==undefined && v!=='' && Number.isFinite(parseFloat(v)) ? Math.trunc(parseFloat(v)).toLocaleString('pt-BR') : '—';
const signed = (v, digits=2, suffix='%') => {
  if(v===null||v===undefined||v===''||!Number.isFinite(parseFloat(v))) return '—';
  const n=parseFloat(v), sign=n>0?'+':n<0?'−':'';
  return sign+number(Math.abs(n),digits)+suffix;
};
const fmtTime = (ms, seconds=true) => {
  if (!finite(ms)) return '—';
  return new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',hour:'2-digit',minute:'2-digit',...(seconds?{second:'2-digit'}:{})}).format(new Date(ms));
};
const fmtDate = ms => finite(ms)
  ? new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',weekday:'short',day:'2-digit',month:'2-digit',year:'numeric'}).format(new Date(ms))
  : '—';
const fmtHM = ms => fmtTime(ms,false);
const parseServerTime = value => {
  const m=String(value||'').match(/(\d{2})\/(\d{2})\/(\d{4})\s+(\d{2}):(\d{2}):(\d{2})/);
  if(!m) return null;
  return Date.UTC(+m[3],+m[2]-1,+m[1],+m[4]+3,+m[5],+m[6]);
};
const parseUtc = value => {
  if(!value) return null;
  const ms=Date.parse(value);
  return Number.isFinite(ms)?ms:null;
};
const escapeHtml = value => String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const distance = (price, level) => price < level
  ? {points:Math.ceil(level-price),side:'abaixo'}
  : {points:Math.floor(price-level),side:'acima'};

const S = {
  state:null, serverMs:null, serverPerf:0, authHeader:null, config:null, groupsRendered:false,
  sound:true, voice:true, wakeLock:null, speaking:false, audio:null,
  alerts:[], unread:0, seenTouches:new Set(), approachArmed:new Map(),
  newsSent:new Set(), previousPrice:null, pollBusy:false, configBusy:false,
  candles:[], tf:'1', chart:{cv:null,ctx:null,w:0,h:0,dpr:1,cw:22,right:0,hover:null,drag:null,pointers:new Map(),pinch:null,raf:false}
};
const nowMs = () => S.serverMs===null ? null : S.serverMs+(performance.now()-S.serverPerf);
const setConnection = state => {
  const wrap=$('#connWrap'), text=$('#connLabel');
  if(text) text.textContent=state==='ok'?'API ONLINE':state==='stale'?'API COM ALERTA':'SEM CONEXÃO';
  if(wrap) wrap.classList.toggle('paused',state!=='ok');
};
const toast = (type,title,message) => {
  const host=$('#toasts'); if(!host) return;
  while(host.children.length>=4) host.firstElementChild.remove();
  const icon=type==='success'?'i-check':type==='danger'?'i-zap':type==='warn'?'i-zap':'i-radio';
  const el=document.createElement('div'); el.className='toast '+type;
  el.innerHTML=`<svg class="ic"><use href="#${icon}"/></svg><div class="tx"><b></b><span></span></div><button class="close" aria-label="Fechar">×</button>`;
  $('b',el).textContent=title; $('span',el).textContent=message;
  $('.close',el).onclick=()=>el.remove(); host.appendChild(el);
  window.setTimeout(()=>{el.classList.add('out');window.setTimeout(()=>el.remove(),350);},5200);
};
const pushAlert = (type,title,message,time=nowMs()) => {
  S.alerts.unshift({type,title,message,time});
  if(S.alerts.length>60) S.alerts.length=60;
  if(!$('#alertDrawer')?.classList.contains('on')) S.unread++;
  renderAlerts();
};
const renderAlerts = () => {
  const list=$('#alertList'), badge=$('#alertBadge'); if(!list) return;
  if(badge) badge.textContent=S.unread?String(S.unread):'';
  if(!S.alerts.length){list.innerHTML='<div class="dr-empty">Nenhum alerta nesta sessão.</div>';return;}
  list.innerHTML=S.alerts.map(a=>{
    const icon=a.type==='touch'?'i-target':a.type==='news'?'i-zap':a.type==='aprox'?'i-radio':'i-check';
    return `<div class="al ${a.type}"><div class="al-ic"><svg class="ic"><use href="#${icon}"/></svg></div><div><div class="al-t">${escapeHtml(a.title)}</div><div class="al-m">${escapeHtml(a.message)}</div><div class="al-time">${escapeHtml(fmtTime(a.time))} BRT</div></div></div>`;
  }).join('');
};
const openDrawer = open => {
  $('#alertDrawer')?.classList.toggle('on',open);
  $('#scrim')?.classList.toggle('on',open);
  if(open){S.unread=0;renderAlerts();$('#btnCloseDrawer')?.focus();}
};
const unlockAudio = () => {
  if(!S.sound) return;
  if(!S.audio){
    try{S.audio=new (window.AudioContext||window.webkitAudioContext)();}catch(_){}
  }
  if(S.audio?.state==='suspended') S.audio.resume().catch(()=>{});
};
const beep = (freqs=[880,1320],duration=.13,gap=.08) => {
  if(!S.sound||!S.audio||S.audio.state!=='running') return;
  const start=S.audio.currentTime;
  freqs.forEach((freq,i)=>{
    const osc=S.audio.createOscillator(),gain=S.audio.createGain();
    osc.frequency.value=freq;osc.type='sine';
    gain.gain.setValueAtTime(.0001,start+i*(duration+gap));
    gain.gain.exponentialRampToValueAtTime(.12,start+i*(duration+gap)+.015);
    gain.gain.exponentialRampToValueAtTime(.0001,start+i*(duration+gap)+duration);
    osc.connect(gain);gain.connect(S.audio.destination);
    osc.start(start+i*(duration+gap));osc.stop(start+i*(duration+gap)+duration+.02);
  });
};
const speak = text => {
  if(!S.voice||!('speechSynthesis' in window)) return;
  try{
    speechSynthesis.cancel();
    const utterance=new SpeechSynthesisUtterance(text);
    utterance.lang='pt-BR';utterance.rate=1.03;
    const voice=speechSynthesis.getVoices().find(v=>v.lang?.toLowerCase().startsWith('pt-br'))||speechSynthesis.getVoices().find(v=>v.lang?.toLowerCase().startsWith('pt'));
    if(voice) utterance.voice=voice;
    speechSynthesis.speak(utterance);
  }catch(_){}
};
const copyText = async (value,message) => {
  try{
    if(navigator.clipboard?.writeText) await navigator.clipboard.writeText(String(value));
    else{
      const el=document.createElement('textarea');el.value=String(value);el.style.position='fixed';el.style.opacity='0';
      document.body.appendChild(el);el.select();
      if(!document.execCommand('copy')) throw new Error('copy failed');
      el.remove();
    }
    toast('success','Copiado',message);
  }catch(_){toast('warn','Não foi possível copiar','Copie o conteúdo manualmente.');}
};
function renderClock(){
  const ms=nowMs();
  if(ms===null){$('#clock').textContent='--:--:--';$('#clockDate').textContent='aguardando servidor';return;}
  $('#clock').textContent=fmtTime(ms);
  $('#clockDate').textContent=fmtDate(ms)+' BRT';
}
function sourceValid(key,item,params,state){
  const src=String(item?.source||'').toLowerCase();
  if(item?.value===null||item?.value===undefined||params?.ok===false)return false;
  const ms=parseServerTime(state?.nowBrt)||nowMs();if(ms===null)return false;
  const parts=new Intl.DateTimeFormat('en-US',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(ms));
  const current=[parts.find(p=>p.type==='year')?.value,parts.find(p=>p.type==='month')?.value,parts.find(p=>p.type==='day')?.value].join('-');
  const raw=String(params?.operacaoIso||params?.diaOperacao||'').trim();
  const m=raw.match(/^(?:(\d{4})-(\d{2})-(\d{2})|(\d{2})\/(\d{2})\/(\d{4}))/);
  const operation=m?(m[1]?m[1]+'-'+m[2]+'-'+m[3]:m[6]+'-'+m[5]+'-'+m[4]):'';
  if(!operation||operation!==current)return false;
  if(key==='DXY0855')return !!params?.dxyFinal&&src.includes('biquote dxy (broker 1)');
  if(key==='TaxaDI')return src.includes('sgs 4389');
  if(key==='USDComercial')return src.includes('biquote usdbrl');
  if(key==='DiasDI')return src.includes('b3');
  if(key==='DOLAnterior')return src.includes('mesa do dólar')||src.includes('mesa do dolar');
  return false;
}
function renderBias(bias,agenda){
  if(!bias) return;
  const score=parseFloat(bias.score)||0, sign=score>0?'+':score<0?'−':'';
  $('#scoreVal').innerHTML=escapeHtml(sign+Math.abs(score))+'<small> /100</small>';
  $('#scoreVal').className=score>0?'up':score<0?'dn':'nt';
  $('#biasLabel').textContent=bias.label||'SEM CLASSIFICAÇÃO';
  $('#biasLabel').className='pill '+(Math.abs(score)<15?'a':score>0?'g':'r');
  $('#gaugeNeedle').style.transform=`rotate(${clamp(score,-100,100)/100*90}deg)`;
  $('#agreeVal').textContent=finite(bias.concordance)?`${bias.concordance}%`:'—';
  $('#freshVal').textContent=finite(bias.freshPct)?`${bias.freshPct}%`:'—';
  $('#sideScore').textContent=sign+score;
  $('#sideScore').className='mono '+(score>0?'up':score<0?'dn':'nt');
  $('#driversFor').textContent=(bias.favor||[]).join(' · ')||'—';
  $('#driversAgainst').textContent=(bias.against||[]).join(' · ')||'—';
  const suspend=agenda?.alert?.level==='ambar'||agenda?.alert?.level==='vermelho'||agenda?.alert?.level==='pos';
  $('#biasSuspend').classList.toggle('on',!!suspend);
  if(suspend){
    const ev=agenda.alert.event, end=(parseUtc(ev?.timeUtc)||nowMs())+5*60000;
    $('#suspendCount').textContent=countdown(Math.max(0,end-(nowMs()||end)));
  }
  renderGroups(bias);
}
function renderGroups(bias){
  const host=$('#groupsWrap');if(!host)return;
  const groups=bias.groups||[],signals=bias.signals||[];
  if(!groups.length){host.innerHTML='<p class="note">Grupos indisponíveis no motor de confluências.</p>';return;}
  const groupKey=name=>String(name).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,'-');
  const previousOpen=new Set($$('.grp.open',host).map(el=>el.dataset.grp));
  const hasRendered=host.dataset.rendered==='1';
  host.innerHTML=groups.map((g,i)=>{
    const items=signals.filter(s=>s.group===g.name);
    const buys=items.filter(s=>s.active&&!s.stale&&parseFloat(s.contribution)>0).length;
    const sells=items.filter(s=>s.active&&!s.stale&&parseFloat(s.contribution)<0).length;
    const score=parseFloat(g.score)||0, state=Math.abs(score)<15?'NEUTRO':score>0?'VIÉS DE ALTA':'VIÉS DE BAIXA';
    const cls=Math.abs(score)<15?'':score>0?'g':'r',key=groupKey(g.name),open=hasRendered?previousOpen.has(key):i<2;
    return `<div class="grp ${open?'open':''}" data-grp="${escapeHtml(key)}">
      <button class="grp-h" aria-expanded="${open}"><span class="g-nm">${escapeHtml(g.name)}</span><span class="g-ct">${buys} vs ${sells}</span><span class="g-sp"></span><span class="pill g-bias ${cls}">${state}</span><span class="g-contrib mono ${score>0?'up':score<0?'dn':'nt'}">${score>0?'+':''}${score}</span><svg class="ic chev" style="width:14px;height:14px"><use href="#i-chev"/></svg></button>
      <div class="grp-b"><div class="grp-bi">${items.map(s=>{
        const stale=!!s.stale, contribution=parseFloat(s.contribution)||0, change=parseFloat(s.change);
        const unit=s.kind==='bp'?' bp':'%';
        const val=Number.isFinite(change)?(change>0?'+':'')+number(change,s.kind==='bp'?0:2)+unit:'—';
        const dir=stale?'dado velho · fora do score':!s.active?'inativo / fora do horário':contribution>0?'pressão de compra':contribution<0?'pressão de venda':'neutro';
        return `<div class="sig ${stale?'stale':''}" data-sig="${escapeHtml(s.ticker||s.name)}"><span class="s-nm">${escapeHtml(s.name)}</span><span class="s-peso">peso ${number(s.weight,1)}</span><span class="s-var mono ${stale?'':contribution>0?'up':contribution<0?'dn':'nt'}">${escapeHtml(val)}</span><span class="s-dir">${escapeHtml(dir)}</span></div>`;
      }).join('')}</div></div></div>`;
  }).join('');
  host.dataset.rendered='1';
  $$('.grp-h',host).forEach(btn=>btn.addEventListener('click',()=>{
    const card=btn.closest('.grp'),open=card.classList.toggle('open');
    btn.setAttribute('aria-expanded',String(open));
  }));
}
function renderPar(bias){
  const pair=bias?.pairEuropeMxn;if(!pair)return;
  const eu=parseFloat(pair.europeChange),mx=parseFloat(pair.mxnChange),score=parseFloat(pair.score)||0;
  $('#euVar').textContent=signed(eu,2);$('#euVar').className='var '+(eu<0?'dn':'up');
  $('#mxVar').textContent=signed(mx,2);$('#mxVar').className='var '+(mx<0?'dn':'up');
  const state=pair.state||'neutra';
  $('#euChip').textContent=eu>0?'COMPRADA':eu<0?'VENDIDA':'NEUTRA';
  $('#euChip').className='pill '+(eu>0?'g':eu<0?'r':'a');
  $('#mxChip').textContent=mx>0?'COMPRADO':mx<0?'VENDIDO':'NEUTRO';
  $('#mxChip').className='pill '+(mx>0?'g':mx<0?'r':'a');
  $('#parScore').textContent=(score>0?'+':'')+score;
  $('#parScore').className=score>0?'up':score<0?'dn':'nt';
  $('#parLabel').textContent=pair.label||'PAR NEUTRO';
  $('#parLabel').className='pill '+(state==='compradora'?'g':state==='vendedora'?'r':'a');
  $('#parMarker').style.left=((clamp(score,-100,100)+100)/2)+'%';
  $('#parNote').textContent=pair.explain||'Sem confluência suficiente no par.';
}
function findSignal(signals,name){
  const q=String(name).toLowerCase();
  return signals.find(s=>String(s.name||'').toLowerCase()===q)||signals.find(s=>String(s.name||'').toLowerCase().includes(q));
}
function renderPanorama(state){
  const signals=state.bias?.signals||[];
  const map={eur:'EUR/USD',jpy:'USD/JPY',dxy:'DXY',zf:'Juros EUA 5 anos (ZF)',zn:'Juros EUA 10 anos (ZN)'};
  $$('[data-pg]').forEach(el=>{
    const s=findSignal(signals,map[el.dataset.pg]);if(!s){el.textContent='—';return;}
    el.textContent=s.kind==='bp'?signed(s.change,0,' bp'):signed(s.change,2);
    el.className='mono '+(s.stale?'stale':parseFloat(s.contribution)>0?'up':parseFloat(s.contribution)<0?'dn':'nt');
  });
  const es=findSignal(signals,'S&P Futuro'),nq=findSignal(signals,'Nasdaq Futuro');
  for(const [s,id,svg] of [[es,'esVar','#sparkES'],[nq,'nqVar','#sparkNQ']]){
    const val=$('#'+id);if(val){val.textContent=s?signed(s.change,2):'—';val.className='sp-v mono '+(!s||s.stale?'':parseFloat(s.contribution)>0?'up':parseFloat(s.contribution)<0?'dn':'nt');}
    const target=$(svg);if(target)target.innerHTML='';
    const detail=target?.parentElement?.querySelector('.sp-p');
    if(detail)detail.textContent=s?(s.stale?'dado antigo · fora do score':'variação real do feed · sem série intradiária disponível'):'série não fornecida pelo feed';
  }
  const jb=state.agenda?.jurosBrasil,juros=$('#jurosbr');
  if(juros){
    const rows=$$('.jr',juros);
    const vals=jb?.ok?[
      ['Selic meta',jb.selicMeta,'%'],['CDI',jb.cdiAnual,'% a.a.'],
      ['Focus Selic',jb.focusSelic?.mediana,'%'],['Focus IPCA',jb.focusIpca?.mediana,'%'],
      ['Focus câmbio',jb.focusCambio?.mediana,' R$']
    ]:null;
    rows.forEach((row,i)=>{const v=vals?.[i],b=$('b',row);if(b)b.textContent=v&&v[1]!==null&&v[1]!==undefined?number(v[1],2)+(v[2]||''):'—';});
    const note=juros.querySelector('.note');if(note&&!jb?.ok)note.textContent='Dados de juros Brasil indisponíveis na consulta BCB/Focus.';
  }
}
function renderPrice(state){
  const p=state.price||{},price=parseFloat(p.estimadoWdo),spot=parseFloat(p.spot),basis=parseFloat(p.basis),priceOk=Number.isFinite(price)&&p.confiavel!==false;
  $('#estPrice').textContent=priceOk?integer(price):'—';
  $('#spotVal').textContent=Number.isFinite(spot)?number(spot,1):'—';
  $('#basisVal').textContent=Number.isFinite(basis)?number(basis,1)+' pts':'—';
  $('#dolRefVal').textContent=!p.mesa?.stale&&Number.isFinite(parseFloat(p.mesa?.preco))?integer(p.mesa.preco):'—';
  $('#estUpdated').textContent=p.spotTimestamp||p.atualizadoEm||state.updatedAt||'—';
  $('#sidePrice').textContent=priceOk?integer(price):'—';
  const status=$('#precoCard .pill');
  if(status){
    const hasQuote=Number.isFinite(price),staleMesa=p.mesa?.stale===true;
    status.textContent=!hasQuote?(staleMesa?'B3 DESATUALIZADA':'SEM COTAÇÃO'):staleMesa?'B3 DESATUALIZADA':p.confiavel===false?'DIVERGÊNCIA B3':'ESTIMATIVA';
    status.className='pill '+(!hasQuote||staleMesa||p.confiavel===false?'a':'t');
  }
  const levels=state.extremos?.levels||{};
  const mini=[['SUP 7p',levels.ext1Sup,'sup'],['SUP 11p',levels.ext2Sup,'sup'],['SUP 14,5p',levels.ext3Sup,'sup'],['INF 7p',levels.ext1Inf,'inf'],['INF 11p',levels.ext2Inf,'inf'],['INF 14,5p',levels.ext3Inf,'inf']];
  $('#miniExt').innerHTML=mini.map(([label,v,cls])=>`<div class="mx ${cls}"><span>${label}</span><b>${number(v,1)}</b></div>`).join('');
  $('#sideUpd').textContent=fmtTime(parseServerTime(state.updatedAt)||nowMs());
}
function renderLevels(state){
  const levels=state.levels||{},price=state.price?.confiavel===false?NaN:parseFloat(state.price?.estimadoWdo);
  const defs=[['max','maxima','Máxima · MaxDol','#FFB020'],['abe','abertura','Abertura · AberturaDol','#4DA3FF'],['pj','precoJusto','Preço Justo','#A78BFA'],['min','minima','Mínima · MinDol','#2DD4BF']];
  $('#levelRows').innerHTML=defs.map(([key,field,name,color])=>{
    const v=parseFloat(levels[field]),valid=Number.isFinite(v),d=valid&&Number.isFinite(price)?distance(price,v):null;
    const enabled=S.config?.levelAlerts?.[field]!==false;
    return `<div class="lv" data-level="${key}"><span class="lv-ic" style="background:${color}"></span>
      <div class="lv-info"><span class="nm">${name}</span><span class="vl">${valid?number(v,1):'aguardando'}</span></div>
      <div class="lv-right"><span class="lv-dist mono">${d?`${d.points} pts ${d.side}`:'—'}</span><span class="lv-ctx">${levels.provisorio?'nível provisório':'nível fixo do pregão'}</span></div>
      <button class="bell" data-alert="${key}" aria-pressed="${enabled}" title="Alternar alerta de ${name}"><svg class="ic" style="width:15px;height:15px"><use href="#${enabled?'i-bell':'i-bell-off'}"/></svg></button></div>`;
  }).join('');
}
const EXT_DEFS=[
  ['s7','ext1Sup','EXT1 SUP −7','#FF5C6C'],['s11','ext2Sup','EXT2 SUP +11','#FF5C6C'],['s145','ext3Sup','EXT3 SUP +14,5','#FF5C6C'],
  ['i7','ext1Inf','EXT1 INF +7','#3ADF7C'],['i11','ext2Inf','EXT2 INF −11','#3ADF7C'],['i145','ext3Inf','EXT3 INF −14,5','#3ADF7C']
];
function renderExtremosVtc(state){
  const ext=state.extremos,price=state.price?.confiavel===false?NaN:parseFloat(state.price?.estimadoWdo),levelsAll=state.levelsAll||[];
  if(ext){
    const sub=$('#extremosSub');if(sub)sub.textContent=`Pregão anterior ${ext.referencia||'—'} · ${ext.contrato||'contrato não informado'} máxima ${number(ext.maximaAnterior,1)} · mínima ${number(ext.minimaAnterior,1)} · ${ext.fonte||'fonte não informada'}. Não substitui DOL cheio.`;
    $('#extRows').innerHTML=EXT_DEFS.map(([id,key,label,color])=>{
      const v=parseFloat(ext.levels?.[key]),d=Number.isFinite(v)&&Number.isFinite(price)?distance(price,v):null;
      const item=levelsAll.find(x=>x.key===key),confluence=item?.confluence>=2;
      return `<div class="ext-row" data-ext="${id}"><span class="code" style="color:${color}">${label}</span><span class="val">${number(v,1)}</span>${confluence?'<span class="flame">◆ confluência</span>':''}<span class="dist mono">${d?`${d.points} pts ${d.side}`:'—'}</span></div>`;
    }).join('');
  }else $('#extRows').innerHTML='<p class="note">Aguardando máxima e mínima do pregão anterior.</p>';
  const vtc=state.vtc||{},vl=vtc.levels||{},status=vtc.status||'aguardando';
  $('#vtcStatus').textContent=status==='fechado'?`Formado ${vtc.fechadoEm||''} · FRP0 ${number(vtc.frp0,1)} (${vtc.frp0Fonte||'—'}).`
    :status==='aguardando'?'Aguardando a primeira PTAX oficial após 10:15 BRT.'
    :status==='aguardando-ptax'?'Horário atingido; aguardando publicação do boletim de abertura BCB.'
    :status==='aguardando-preco'?'PTAX publicada; aguardando preço confiável para calcular FRP0.'
    :status==='aguardando-validacao'?'Aguardando validação da fonte central; VTC legado ocultado.':'Sem pregão hoje.';
  const vdefs=[['resAlta','vtcResAlta','VTC RES ALTA','#F06BFF'],['resBaixa','vtcResBaixa','VTC RES BAIXA','#A78BFA'],['supBaixa','vtcSupBaixa','VTC SUP BAIXA','#2DD4BF'],['supAlta','vtcSupAlta','VTC SUP ALTA','#4DA3FF']];
  $('#vtcRows').innerHTML=vdefs.map(([id,key,label,color])=>{
    const v=parseFloat(vl[key]),valid=status==='fechado'&&Number.isFinite(v),d=valid&&Number.isFinite(price)?distance(price,v):null;
    const item=levelsAll.find(x=>x.key===key);
    return `<div class="vtc-row" data-vtc="${id}"><span class="code" style="color:${color}">${label}</span><span class="val ${valid?'':'wait'}">${valid?number(v,1):'aguardando'}</span>${d?`<span class="sub">${d.points} pts ${d.side}</span>`:''}${item?.confluence>=2?'<span class="flame">◆</span>':''}</div>`;
  }).join('');
  const partials=vtc.ptaxParciais||[];
  if(status==='fechado'&&Number.isFinite(parseFloat(vtc.ptax))){
    $('#ptaxVal').textContent=`R$ ${number(parseFloat(vtc.ptax)/1000,4)} · ${vtc.ptaxHora||'boletim abertura'}`;
    $('#ptaxVal').style.color='var(--ink)';$('#ptaxVal').style.fontSize='22px';
    $('#ptaxBadge').textContent='BCB OFICIAL';$('#ptaxBadge').className='pill g';
  }else{
    $('#ptaxVal').textContent=status==='aguardando'?'— · 1ª parcial após 10:15 BRT':'aguardando boletim oficial BCB';
    $('#ptaxVal').style.color='var(--faint)';$('#ptaxVal').style.fontSize='14px';
    $('#ptaxBadge').textContent='AGUARDANDO';$('#ptaxBadge').className='pill a';
  }
  const partialHost=$('#ptaxPartials');
  if(partialHost)partialHost.innerHTML=partials.length?partials.map(p=>`<span>${escapeHtml(p.tipo)} ${escapeHtml(p.hora)} · <b>${number(parseFloat(p.venda)/1000,4)}</b></span>`).join(''):'';
}
function renderParams(params){
  if(!params)return;
  const items=params.items||[],meta=$('#paramsMeta');
  if(meta)meta.textContent=`Base ${params.diaReferencia||'—'} → pregão ${params.diaOperacao||'—'} · coletado ${params.atualizadoEm||'—'}`;
  const defs=[['DOLAnterior','pts',0],['DXY0855','%',2],['TaxaDI','% a.a.',3],['USDComercial','pts',0],['DiasDI','pregões',0]];
  $('#paramsGrid').innerHTML=defs.map(([key,unit,digits],i)=>{
    const item=items.find(x=>x.key===key),valid=sourceValid(key,item,params);
    let value='AGUARDANDO VALIDAÇÃO',raw='';
    if(valid){
      const n=parseFloat(item.value);
      const display=key==='TaxaDI'?Math.trunc(n*1000)/1000:['USDComercial','DOLAnterior','DiasDI'].includes(key)?Math.trunc(n):Number(n.toFixed(digits));
      value=number(display,digits);raw=String(display);
    }
    const badge=key==='DXY0855'?(valid?'<span class="pill g" style="font-size:8px;padding:1px 5px">REAL 08:55</span>':'<span class="pill a" style="font-size:8px;padding:1px 5px">PENDENTE</span>'):'';
    return `<div class="param"><button class="copy" data-copy="${escapeHtml(raw)}" title="Copiar ${key}" ${valid?'':'disabled'}><svg class="ic"><use href="#i-copy"/></svg></button>
      <div class="p-idx">${i+1}</div><div class="p-nm">${key} ${badge}</div><div class="p-vl">${value} <small>${unit}</small></div>
      <div class="p-src">${escapeHtml(item?.source||'fonte ainda não validada')}</div></div>`;
  }).join('');
  const checks=params.checks||[];const check=$('#paramsChecks');
  if(check)check.textContent=checks.length?checks.join(' · '):'Validações de origem aguardando retorno do backend.';
}
function renderSummary(preOpen){
  const target=$('#resumoText');if(!target)return;
  const text=preOpen&&(preOpen.text||preOpen.summary||preOpen.message||preOpen.resumo||preOpen.conteudo);
  target.textContent=typeof text==='string'&&text.trim()?text:'Resumo de pré-abertura ainda não gerado para este pregão.';
}
function countdown(ms){
  const s=Math.max(0,Math.floor(ms/1000));
  return [Math.floor(s/3600),Math.floor(s%3600/60),s%60].map(n=>String(n).padStart(2,'0')).join(':');
}
function renderEvent(agenda){
  const events=(agenda.events||agenda.eventosHoje||[]).filter(e=>e.tierA);
  const now=nowMs()||Date.now();
  const isPublished=e=>e.actual!==null&&e.actual!==undefined&&e.actual!==''||e.atual!==null&&e.atual!==undefined&&e.atual!=='';
  const ev=events.find(e=>{const t=parseUtc(e.timeUtc);return t!==null&&t>=now&&!isPublished(e);})||events.find(e=>{const t=parseUtc(e.timeUtc);return t!==null&&t>=now;})||null;
  const chip=$('#evtChip');
  if(!ev){
    $('#evtCount').textContent='—';$('#evtCount').className='mono up';
    $('#evtName').textContent='Nenhum evento 3★ futuro informado pela agenda.';
    $('#evtState').textContent='SEM EVENTO';$('#evtState').className='pill';
    $('#evtBar').style.width='100%';$('#evtPrev').textContent='—';$('#evtAnt').textContent='—';
    $('#evtHint').textContent=agenda.verified?'Agenda confirmada; sem evento 3★ futuro.':'Agenda ainda não validada.';
    chip?.classList.add('done');chip?.classList.remove('soon');$('#evtChipTime').textContent='sem evento 3★';return;
  }
  const t=parseUtc(ev.timeUtc),rem=t-now,minutes=Math.ceil(rem/60000),soon=rem<=15*60000&&rem>=0;
  $('#evtCount').textContent=countdown(rem);$('#evtCount').className='mono'+(soon?' soon':'');
  $('#evtName').textContent=`${ev.title||ev.name||'Evento'} (${ev.country||'—'}) · ${ev.timeBrt||fmtHM(t)+' BRT'}`;
  $('#evtPrev').textContent=String(ev.forecast??ev.prev??'—');
  $('#evtAnt').textContent=String(ev.previous??ev.ant??'—');
  $('#evtState').textContent=soon?'EM BREVE':'AGUARDANDO';$('#evtState').className='pill '+(soon?'a':'b');
  $('#evtBar').style.width=clamp(100-(rem/(24*60*60000))*100,0,100)+'%';
  chip?.classList.toggle('soon',soon);chip?.classList.remove('done');
  $('#evtChipTime').textContent=minutes>=60?`3★ em ${Math.floor(minutes/60)}h${String(minutes%60).padStart(2,'0')}min`:`3★ em ${minutes}min`;
  for(const e of events){
    const et=parseUtc(e.timeUtc);if(et===null)continue;
    const delta=et-now;
    for(const threshold of [15,5]){
      const alertKey=String(e.title||e.name||'evento')+':'+String(e.timeUtc)+':'+threshold;
      if(delta<=threshold*60000&&delta>(threshold-1)*60000&&!S.newsSent.has(alertKey)&&S.config?.alertNews!==false){
        S.newsSent.add(alertKey);
        const title=`Notícia 3★ em ${threshold} min`,message=`${e.title} (${e.country||'—'}) · ${e.timeBrt||fmtHM(et)+' BRT'}. Revise risco e exposição.`;
        pushAlert('news',title,message);toast('warn',title,message);beep([990,740],.13);
      }
    }
  }
}
function renderAgenda(state){
  const agenda=state.agenda||{},events=agenda.events||agenda.eventosHoje||[],rows=$('#agendaRows');
  const ordered=[...events].sort((a,b)=>(parseUtc(a.timeUtc)||0)-(parseUtc(b.timeUtc)||0)),now=nowMs()||Date.now();
  const tier=ordered.filter(e=>e.tierA);
  $('#agendaStats').textContent=agenda.verified
    ?`${tier.length} evento(s) de 3 estrelas na janela consultada · ${agenda.baseDoDia||''}`
    :'Calendário econômico não confirmado pela fonte; eventos não serão presumidos.';
  rows.innerHTML=ordered.length?ordered.map(e=>{
    const t=parseUtc(e.timeUtc),mins=t===null?null:Math.round((t-now)/60000);
    const actual=e.actual??e.atual??null,forecast=e.forecast??e.prev??'—',previous=e.previous??e.ant??'—';
    const published=actual!==null&&actual!==undefined&&actual!=='';
    const soon=!published&&mins!==null&&mins<=15&&mins>=0;
    const state=published?'<span class="pill g">DIVULGADO</span>':soon?`<span class="pill a">EM ${Math.max(0,mins)} MIN</span>`:'<span class="pill b">AGUARDANDO</span>';
    return `<div class="ag-row ${soon?'soon':''}">
      <div class="ag-time"><b class="mono">${escapeHtml(e.timeBrt||(t?fmtHM(t)+' BRT':'—'))}</b><span>${escapeHtml(e.country||'')}</span></div>
      <span class="ag-stars">${e.tierA?'★★★':'★★'}</span>
      <div class="ag-main"><div class="nm">${escapeHtml(e.title||e.name||'Evento')} <span class="cur">${escapeHtml(e.country||'')}</span> ${state}</div>
      <div class="hint">${escapeHtml(e.rotulo||e.description||'Evento econômico monitorado pela agenda.')}</div></div>
      <div class="ag-nums"><div><span>forecast</span><b class="mono">${escapeHtml(forecast)}</b></div>
      <div><span>anterior</span><b class="mono">${escapeHtml(previous)}</b></div>
      <div><span>atual</span><b class="mono ${published?'up':''}">${published?escapeHtml(actual):'—'}</b></div></div>
    </div>`;
  }).join(''):'<div class="dr-empty">Nenhum evento restante informado pela agenda.</div>';
  renderEvent(agenda);
}
function renderHeader(state){
  const b=state.bcbFlag||{},chip=$('#bcbChip');
  if(chip){chip.classList.toggle('evt',!!b.active);chip.title=b.active?`BCB atuou desde ${b.since||'hoje'}`:'Registrar atuação do BCB';}
  setConnection(state.updatedAt?'ok':'stale');
  $('#footUpdated').textContent=state.updatedAt||'—';
}
function fireTouch(touch){
  const name=touch.level||'Nível',price=parseFloat(touch.price),value=parseFloat(touch.value);
  const message=`Preço estimado ${number(price,1)} · nível ${number(value,1)}. Confirme o gatilho e o contexto no proprio CHARRAL antes de agir.`;
  pushAlert('touch','Toque — '+name,message);toast('warn','Toque em nível',message);beep([880,1320]);speak(`Toque em ${name}. Preço estimado ${integer(price)}.`);
  $('#lastTouch').innerHTML=`Último toque: <b>${escapeHtml(name)}</b> (preço ${number(price,1)}, nível ${number(value,1)}) às ${escapeHtml(fmtTime(parseUtc(touch.ts)||nowMs()))} BRT. Confirme o gatilho e o contexto no proprio CHARRAL antes de agir.`;
  const key=touch.level,aliases={maxima:'max',abertura:'abe',precoJusto:'pj',minima:'min'};
  const row=$$('[data-level],[data-ext]').find(el=>el.dataset.level===(aliases[key]||key)||el.dataset.ext===key);
  if(row){row.classList.remove('touched');void row.offsetWidth;row.classList.add('touched');}
}
function renderTouches(touches,initial=false){
  if(!Array.isArray(touches)||!touches.length)return;
  const latest=touches[0];
  if(initial)touches.forEach(t=>S.seenTouches.add(t.id));
  else touches.slice().reverse().forEach(t=>{if(!S.seenTouches.has(t.id)){S.seenTouches.add(t.id);fireTouch(t);}});
  if(latest){
    const time=parseUtc(latest.ts);
    $('#lastTouch').innerHTML=`Último toque: <b>${escapeHtml(latest.level||'Nível')}</b> (preço ${number(latest.price,1)}, nível ${number(latest.value,1)}) às ${escapeHtml(fmtTime(time))} BRT.`;
  }
}
function checkLevels(state){
  const p=parseFloat(state.price?.estimadoWdo),cfg=S.config||{alertApproach:true,approachDistance:state.config?.approachDistance||5};
  if(!Number.isFinite(p)||state.price?.confiavel===false||cfg.alertApproach===false)return;
  const approach=Math.max(1,parseFloat(cfg.approachDistance||state.config?.approachDistance)||5);
  for(const item of state.levelsAll||[]){
    if(item.group==='vtc'&&parseFloat(item.confluence)<2)continue;
    const value=parseFloat(item.value);if(!Number.isFinite(value))continue;
    const key=String(item.key),d=Math.abs(p-value);
    let armed=S.approachArmed.get(key);if(armed===undefined)armed=d>approach+5;
    if(d>approach+5){S.approachArmed.set(key,true);continue;}
    if(d<=approach&&d>2&&armed){
      S.approachArmed.set(key,false);
      const msg=`Preço a ${Math.round(d)} pts de ${item.name} (${number(value,1)}).`;
      pushAlert('aprox','Aproximação de nível',msg);toast('info','Aproximação',msg);beep([660],.12);
    }
  }
}
function buildCandles(history){
  const minutes=new Map();
  for(const p of history||[]){
    const epoch=parseFloat(p.epoch),value=parseFloat(p.price);if(!Number.isFinite(epoch)||!Number.isFinite(value))continue;
    const bucket=Math.floor(epoch/60)*60,c=minutes.get(bucket);
    if(!c)minutes.set(bucket,{t:bucket,o:value,h:value,l:value,c:value});
    else{c.h=Math.max(c.h,value);c.l=Math.min(c.l,value);c.c=value;}
  }
  return Array.from(minutes.values()).sort((a,b)=>a.t-b.t);
}
function aggregateCandles(tf){
  const source=S.candles;if(!source.length)return [];
  if(tf==='P'){
    const now=nowMs()||Date.now(),day=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(now));
    const rows=source.filter(c=>new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(c.t*1000))===day);
    return rows;
  }
  const minutes=parseFloat(tf),map=new Map();
  for(const c of source){
    const bucket=Math.floor(c.t/(minutes*60))*(minutes*60),old=map.get(bucket);
    if(!old)map.set(bucket,{t:bucket,o:c.o,h:c.h,l:c.l,c:c.c});
    else{old.h=Math.max(old.h,c.h);old.l=Math.min(old.l,c.l);old.c=c.c;}
  }
  return Array.from(map.values()).sort((a,b)=>a.t-b.t);
}
const CH=S.chart;
function chartResize(){
  if(!CH.cv)return;
  const r=CH.cv.parentElement.getBoundingClientRect();CH.dpr=Math.min(window.devicePixelRatio||1,2);
  CH.w=r.width;CH.h=r.height;CH.cv.width=Math.max(1,Math.round(r.width*CH.dpr));CH.cv.height=Math.max(1,Math.round(r.height*CH.dpr));
  CH.ctx.setTransform(CH.dpr,0,0,CH.dpr,0,0);chartDraw();
}
function chartSchedule(){if(CH.raf)return;CH.raf=true;requestAnimationFrame(()=>{CH.raf=false;chartDraw();});}
function confluenceZones(state){
  const items=(state.levelsAll||[]).filter(x=>Number.isFinite(parseFloat(x.value))),raw=[];
  for(let i=0;i<items.length;i++)for(let j=i+1;j<items.length;j++){
    const a=parseFloat(items[i].value),b=parseFloat(items[j].value);
    if(items[i].group!==items[j].group&&Math.abs(a-b)<=7)raw.push({lo:Math.min(a,b),hi:Math.max(a,b)});
  }
  raw.sort((a,b)=>a.lo-b.lo);const merged=[];
  raw.forEach(z=>{const last=merged[merged.length-1];if(last&&z.lo<=last.hi)last.hi=Math.max(last.hi,z.hi);else merged.push({...z});});
  return merged;
}
function chartDraw(){
  if(!CH.ctx||!CH.w||!CH.h)return;
  const ctx=CH.ctx,data=aggregateCandles(S.tf),n=data.length,AX=68,TOP=12,BOT=24,pw=Math.max(20,CH.w-AX),ph=Math.max(20,CH.h-TOP-BOT);
  ctx.clearRect(0,0,CH.w,CH.h);
  if(!n){ctx.fillStyle='#8FA6B2';ctx.font='12px "IBM Plex Mono",monospace';ctx.textAlign='center';ctx.fillText('Histórico real ainda indisponível',CH.w/2,CH.h/2);$('#chartLegend').textContent='—';return;}
  const xFor=i=>pw-(n-1-i+CH.right)*CH.cw-CH.cw/2,iAt=x=>n-1+CH.right-(pw-x)/CH.cw;
  const i0=Math.max(0,Math.floor(iAt(0))-1),i1=Math.min(n-1,Math.ceil(iAt(pw))+1);
  let mn=Infinity,mx=-Infinity;for(let i=i0;i<=i1;i++){mn=Math.min(mn,data[i].l);mx=Math.max(mx,data[i].h);}
  const state=S.state||{},levels=state.levels||{},ext=state.extremos?.levels||{},vtc=state.vtc?.levels||{};
  const allValues=[levels.maxima,levels.abertura,levels.precoJusto,levels.minima,...Object.values(ext),...Object.values(vtc),state.price?.estimadoWdo].filter(v=>v!==null&&v!==undefined&&Number.isFinite(parseFloat(v)));
  allValues.forEach(v=>{mn=Math.min(mn,parseFloat(v));mx=Math.max(mx,parseFloat(v));});
  const padY=Math.max(3,(mx-mn)*.12);mn-=padY;mx+=padY;
  const yFor=p=>TOP+(mx-p)/(mx-mn)*ph,steps=[1,2,2.5,5,10,20,25,50,100],step=steps.find(s=>s>=(mx-mn)/5)||100;
  ctx.font='10px "IBM Plex Mono",monospace';ctx.textBaseline='middle';
  for(let p=Math.ceil(mn/step)*step;p<=mx;p+=step){const y=yFor(p);ctx.strokeStyle='rgba(94,234,212,.07)';ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(pw,y);ctx.stroke();ctx.fillStyle='#5E7482';ctx.textAlign='left';ctx.fillText(number(p,1),pw+7,y);}
  confluenceZones(state).forEach(z=>{
    if(z.hi<mn||z.lo>mx)return;
    const y1=yFor(Math.min(z.hi,mx)),y2=yFor(Math.max(z.lo,mn));
    ctx.fillStyle='rgba(34,211,238,.08)';ctx.fillRect(0,y1,pw,Math.max(1,y2-y1));
    if(y2-y1>14){ctx.fillStyle='rgba(34,211,238,.5)';ctx.font='8px "IBM Plex Mono",monospace';ctx.textAlign='left';ctx.fillText('CONFLUÊNCIA',6,(y1+y2)/2);}
  });
  const tags=[];
  const line=(v,color,label,dash=[])=>{
    if(v===null||v===undefined||!Number.isFinite(parseFloat(v))||parseFloat(v)<mn||parseFloat(v)>mx)return;
    const y=yFor(parseFloat(v));ctx.strokeStyle=color;ctx.globalAlpha=.78;ctx.setLineDash(dash);ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(pw,y);ctx.stroke();ctx.setLineDash([]);ctx.globalAlpha=1;tags.push({y,color,label});
  };
  line(levels.maxima,'#FFB020','MÁX');line(levels.abertura,'#4DA3FF','ABE');line(levels.precoJusto,'#A78BFA','P.JUSTO');line(levels.minima,'#2DD4BF','MÍN');
  EXT_DEFS.forEach(([id,key,label,color])=>line(ext[key],color,label,[5,4]));
  line(vtc.vtcResAlta,'#F06BFF','VRA',[2,3]);line(vtc.vtcResBaixa,'#A78BFA','VRB',[2,3]);line(vtc.vtcSupBaixa,'#2DD4BF','VSB',[2,3]);line(vtc.vtcSupAlta,'#4DA3FF','VSA',[2,3]);
  const bw=Math.max(3,CH.cw*.62);
  for(let i=i0;i<=i1;i++){const c=data[i],x=xFor(i);if(x<-CH.cw||x>pw+CH.cw)continue;
    const color=c.c>=c.o?'#3ADF7C':'#FF5C6C';ctx.strokeStyle=color;ctx.lineWidth=1.1;ctx.beginPath();ctx.moveTo(x,yFor(c.h));ctx.lineTo(x,yFor(c.l));ctx.stroke();
    const yO=yFor(c.o),yC=yFor(c.c),top=Math.min(yO,yC),height=Math.max(1.5,Math.abs(yO-yC));
    ctx.fillStyle=c.c>=c.o?'rgba(58,223,124,.86)':'rgba(255,92,108,.86)';ctx.fillRect(x-bw/2,top,bw,height);
  }
  const live=state.price?.confiavel===false?NaN:parseFloat(state.price?.estimadoWdo);
  if(Number.isFinite(live)){const y=yFor(live);ctx.strokeStyle='#22D3EE';ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(pw,y);ctx.stroke();ctx.setLineDash([]);tags.push({y,color:'#22D3EE',label:integer(live)});}
  tags.sort((a,b)=>a.y-b.y);for(let i=1;i<tags.length;i++)if(tags[i].y-tags[i-1].y<14)tags[i].y=tags[i-1].y+14;
  tags.forEach(t=>{const y=clamp(t.y,TOP+7,CH.h-BOT-7),w=AX-8;ctx.fillStyle=t.color;if(ctx.roundRect){ctx.beginPath();ctx.roundRect(pw+3,y-7,w,14,3);ctx.fill();}else ctx.fillRect(pw+3,y-7,w,14);ctx.fillStyle='#07131A';ctx.textAlign='center';ctx.font='9px "IBM Plex Mono",monospace';ctx.fillText(t.label,pw+3+w/2,y+.5);});
  ctx.fillStyle='#5E7482';ctx.textAlign='center';const every=Math.max(1,Math.ceil(70/CH.cw));
  for(let i=i0;i<=i1;i+=every){const x=xFor(i);if(x>20&&x<pw-20)ctx.fillText(fmtHM(data[i].t*1000),x,CH.h-9);}
  if(CH.hover&&!CH.drag){const {x,y}=CH.hover;if(x<pw&&y>TOP&&y<CH.h-BOT){
    const idx=clamp(Math.round(iAt(x)),0,n-1),c=data[idx],cx=xFor(idx);
    ctx.strokeStyle='rgba(233,244,244,.35)';ctx.setLineDash([3,4]);ctx.beginPath();ctx.moveTo(cx,TOP);ctx.lineTo(cx,CH.h-BOT);ctx.stroke();ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(pw,y);ctx.stroke();ctx.setLineDash([]);
    const pv=mx-(y-TOP)/ph*(mx-mn);ctx.fillStyle='#152232';ctx.fillRect(pw+3,y-7,AX-8,14);ctx.fillStyle='#E9F4F4';ctx.textAlign='center';ctx.fillText(number(pv,1),pw+3+(AX-8)/2,y+.5);updateLegend(c);
  }}else updateLegend(data[clamp(Math.round(iAt(pw)),0,n-1)]||data[n-1]);
}
function updateLegend(c){
  if(!c)return;const delta=c.c-c.o,pct=c.o?(delta/c.o)*100:0;
  $('#chartLegend').textContent=`${fmtDate(c.t*1000)} ${fmtHM(c.t*1000)} · A ${number(c.o,1)} · M ${number(c.h,1)} · m ${number(c.l,1)} · F ${number(c.c,1)} · ${signed(delta,1,'')} (${signed(pct,2)})`;
}
function initChart(){
  CH.cv=$('#chartCanvas');if(!CH.cv)return;CH.ctx=CH.cv.getContext('2d');
  const widths={'1':22,'5':34,'15':44,'60':60,'180':70,'P':90};CH.cw=widths[S.tf];
  if(window.ResizeObserver)new ResizeObserver(chartResize).observe(CH.cv.parentElement);else window.addEventListener('resize',chartResize);
  CH.cv.addEventListener('pointerdown',e=>{
    CH.cv.setPointerCapture(e.pointerId);CH.pointers.set(e.pointerId,{x:e.offsetX,y:e.offsetY});
    if(CH.pointers.size===2){const p=Array.from(CH.pointers.values());CH.pinch={d0:Math.hypot(p[0].x-p[1].x,p[0].y-p[1].y),cw0:CH.cw};CH.drag=null;}
    else CH.drag={x:e.offsetX,right0:CH.right};
  });
  CH.cv.addEventListener('pointermove',e=>{
    if(CH.pointers.has(e.pointerId))CH.pointers.set(e.pointerId,{x:e.offsetX,y:e.offsetY});
    if(CH.pinch&&CH.pointers.size===2){const p=Array.from(CH.pointers.values()),d=Math.hypot(p[0].x-p[1].x,p[0].y-p[1].y);CH.cw=clamp(CH.pinch.cw0*d/CH.pinch.d0,6,90);chartSchedule();return;}
    if(CH.drag){const dx=e.offsetX-CH.drag.x;CH.right=clamp(CH.drag.right0+dx/CH.cw,-5,Math.max(0,aggregateCandles(S.tf).length-3));chartSchedule();return;}
    if(e.pointerType==='mouse'){CH.hover={x:e.offsetX,y:e.offsetY};chartSchedule();}
  });
  const up=e=>{CH.pointers.delete(e.pointerId);if(CH.pointers.size<2)CH.pinch=null;if(!CH.pointers.size)CH.drag=null;};
  CH.cv.addEventListener('pointerup',up);CH.cv.addEventListener('pointercancel',up);
  CH.cv.addEventListener('pointerleave',()=>{CH.hover=null;chartSchedule();});
  CH.cv.addEventListener('wheel',e=>{
    e.preventDefault();const data=aggregateCandles(S.tf),n=data.length,pw=CH.w-68;if(!n)return;
    const idx=n-1+CH.right-(pw-e.offsetX)/CH.cw,f=e.deltaY<0?1.12:1/1.12;
    CH.cw=clamp(CH.cw*f,6,90);CH.right=clamp(idx-(n-1)+(pw-e.offsetX)/CH.cw,-5,Math.max(0,n-3));chartSchedule();
  },{passive:false});
  CH.cv.addEventListener('dblclick',()=>{CH.cw=widths[S.tf];CH.right=0;chartSchedule();});
  $('#tfBtns').addEventListener('click',e=>{
    const btn=e.target.closest('.tf');if(!btn)return;
    $$('.tf').forEach(x=>x.classList.toggle('active',x===btn));S.tf=btn.dataset.tf;CH.cw=widths[S.tf];CH.right=0;chartSchedule();
  });
  chartResize();
}
function updateChart(state){
 S.candles=buildCandles(state.priceHistory||[]);
 chartSchedule();
}
function renderState(state,initial=false){
  S.state=state;
  const parsed=parseServerTime(state.nowBrt);if(parsed!==null){S.serverMs=parsed;S.serverPerf=performance.now();}
  renderClock();renderHeader(state);renderBias(state.bias,state.agenda);renderPar(state.bias);
  renderPanorama(state);renderPrice(state);renderLevels(state);renderExtremosVtc(state);
  renderParams(state.params);renderSummary(state.preOpen);renderAgenda(state);renderTicker(state);
  renderTouches(state.touches,initial);checkLevels(state);updateChart(state);
  $('#footUpdated').textContent=state.updatedAt||'—';
  if(state.price?.confiavel===false)setConnection('stale');
}
async function pollState(initial=false){
  if(S.pollBusy)return;S.pollBusy=true;
  try{
    const response=await fetch('/api/state',{cache:'no-store'});if(!response.ok)throw new Error(`HTTP ${response.status}`);
    const state=await response.json();renderState(state,initial);setConnection(state.updatedAt?'ok':'stale');
  }catch(error){setConnection('error');if(initial)toast('danger','Sem conexão','Não foi possível carregar /api/state.');}
  finally{S.pollBusy=false;}
}
const apiFetch = async (url,options={}) => {
  const headers=new Headers(options.headers||{});headers.set('Cache-Control','no-cache');
  if(S.authHeader)headers.set('Authorization',S.authHeader);
  return fetch(url,{...options,headers,cache:'no-store'});
};
async function loadConfig(){
  const response=await apiFetch('/api/config');if(response.status===401)throw new Error('Sessão administrativa expirada.');
  if(!response.ok)throw new Error(`HTTP ${response.status}`);
  const data=await response.json();S.config=data.config||{};applyConfigToForm();return S.config;
}
function applyConfigToForm(){
  const c=S.config||{};$('#cfgGate').style.display='none';$('#cfgForm').classList.add('on');
  $('#waApi').value='';$('#waApi').placeholder=c.whatsappApiConfigured?'URL já configurada no servidor · vazio mantém a configuração':'https:// endereço da API (opcional)';
  $('#waDest').value='';$('#waDest').placeholder=c.whatsappDestinationConfigured?'Destino configurado no servidor — vazio mantém o atual':'5511999999999 ou ID do grupo';$('#waMaster').checked=!!c.whatsappEnabled;
  $('#vtcStress').value=parseFloat(c.vtcStress??10);$('#aproxPts').value=parseFloat(c.approachDistance??5);
  $('#deltaLow').value=parseFloat(c.vtcDeltaBaixa??.0045)*100;$('#deltaHigh').value=parseFloat(c.vtcDeltaAlta??.005)*100;
  $('#frp0').value=c.vtcFrp0Manual??'';
  $('#ckToque').checked=c.alertTouch!==false;$('#ckAprox').checked=c.alertApproach!==false;
  $('#ckNews').checked=c.alertNews!==false;$('#ckResumo').checked=c.alertPreOpen!==false;$('#agendaAlertToggle').checked=c.alertNews!==false;
  S.config.levelAlerts=c.levelAlerts||{maxima:true,abertura:true,precoJusto:true,minima:true};
  if(S.state)renderLevels(S.state);
}
async function login(){
  const password=$('#cfgPass').value;if(!password){toast('warn','Senha necessária','Informe a senha administrativa.');return;}
  $('#btnLogin').disabled=true;
  try{
    const response=await fetch('/api/config/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password})});
    const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||'Falha na autenticação.');
    S.authHeader='Basic '+btoa(unescape(encodeURIComponent(`${result.user}:${password}`)));
    $('#cfgPass').value='';await loadConfig();toast('success','Acesso liberado','Configurações carregadas do backend.');
  }catch(error){$('#cfgGate').classList.remove('shake');void $('#cfgGate').offsetWidth;$('#cfgGate').classList.add('shake');toast('danger','Falha no login',error.message);}
  finally{$('#btnLogin').disabled=false;}
}
function configPayload(){
  const payload={
    whatsappEnabled:$('#waMaster').checked,
    alertTouch:$('#ckToque').checked,alertApproach:$('#ckAprox').checked,
    alertNews:$('#ckNews').checked,alertPreOpen:$('#ckResumo').checked,
    approachDistance:Math.max(1,Math.min(50,Math.trunc(parseFloat($('#aproxPts').value)||5))),
    vtcStress:parseFloat($('#vtcStress').value),vtcDeltaBaixa:parseFloat($('#deltaLow').value)/100,
    vtcDeltaAlta:parseFloat($('#deltaHigh').value)/100,vtcFrp0Manual:$('#frp0').value===''?null:parseFloat($('#frp0').value),
    levelAlerts:S.config?.levelAlerts||{maxima:true,abertura:true,precoJusto:true,minima:true}
  };
  const apiUrl=$('#waApi').value.trim(),destination=$('#waDest').value.trim();
  if(apiUrl)payload.whatsappApiUrl=apiUrl;
  if(destination)payload.whatsappDestination=destination;
  return payload;
}
async function saveConfig(payload=configPayload(),quiet=false){
  if(!S.authHeader){toast('warn','Acesso necessário','Entre na área protegida antes de salvar.');return false;}
  if(S.configBusy)return false;S.configBusy=true;
  try{
    const response=await apiFetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||`HTTP ${response.status}`);
    S.config=result.config||S.config;applyConfigToForm();if(!quiet)toast('success','Configurações salvas','Persistência confirmada pelo backend.');
    if(S.state){renderLevels(S.state);renderExtremosVtc(S.state);}return true;
  }catch(error){toast('danger','Falha ao salvar',error.message);return false;}
  finally{S.configBusy=false;}
}
async function testWhatsApp(){
  if(!S.authHeader){toast('warn','Acesso necessário','Entre na área protegida antes de testar o WhatsApp.');return;}
  if(!$('#waMaster').checked||!$('#waDest').value.trim()){toast('warn','Envio não configurado','Ative o envio e informe o destino.');return;}
  if(!window.confirm('Enviar uma mensagem real de teste para o destino configurado?'))return;
  $('#btnTestWa').disabled=true;
  try{
    const response=await apiFetch('/api/config/test-whatsapp',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.detail||result.error||'Falha no envio.');
    pushAlert('info','Teste WhatsApp',result.detail||'Mensagem aceita pela API.');toast('success','Teste enviado',result.detail||'A API confirmou o envio.');
  }catch(error){toast('danger','Falha no WhatsApp',error.message);}
  finally{$('#btnTestWa').disabled=false;}
}
function toggleLevelAlert(button){
  const key=button.dataset.alert,map={max:'maxima',abe:'abertura',pj:'precoJusto',min:'minima'},field=map[key];if(!field)return;
  const current=S.config?.levelAlerts||{maxima:true,abertura:true,precoJusto:true,minima:true};
  const next={...current,[field]:button.getAttribute('aria-pressed')!=='true'};
  if(!S.config)S.config={levelAlerts:next};else S.config.levelAlerts=next;
  button.setAttribute('aria-pressed',String(next[field]));$('use',button).setAttribute('href',next[field]?'#i-bell':'#i-bell-off');
  if(S.authHeader)saveConfig({levelAlerts:next},true);
  else toast('info','Alerta desta sessão',`Preferência ${next[field]?'ativada':'desativada'}; entre para persistir no servidor.`);
}
async function requestWake(){
  try{
    if(!('wakeLock' in navigator)){toast('warn','Wake Lock indisponível','Este navegador não oferece Wake Lock.');return;}
    S.wakeLock=await navigator.wakeLock.request('screen');
    S.wakeLock.addEventListener('release',()=>{$('#btnWake').classList.remove('wake-on');$('#btnWake').setAttribute('aria-pressed','false');});
    $('#btnWake').classList.add('wake-on');$('#btnWake').setAttribute('aria-pressed','true');
  }catch(_){toast('warn','Wake Lock negado','Não foi possível manter a tela acesa.');}
}
function setupInteractions(){
  document.addEventListener('pointerdown',unlockAudio,{once:true});
  $('#btnSound').addEventListener('click',()=>{
    S.sound=!S.sound;$('#btnSound').setAttribute('aria-pressed',String(S.sound));$('use',$('#btnSound')).setAttribute('href',S.sound?'#i-vol':'#i-vol-x');
    $('#btnSound').title=`Som dos alertas (${S.sound?'ligado':'desligado'})`;if(S.sound)unlockAudio();
    toast('info',S.sound?'Som ligado':'Som desligado',S.sound?'Alertas sonoros ativos.':'Alertas sonoros silenciados.');
  });
  $('#btnWake').addEventListener('click',async()=>{
    if(S.wakeLock){await S.wakeLock.release();S.wakeLock=null;$('#btnWake').setAttribute('aria-pressed','false');$('#btnWake').classList.remove('wake-on');}
    else await requestWake();
  });
  $('#btnAlerts').addEventListener('click',()=>openDrawer(true));$('#btnCloseDrawer').addEventListener('click',()=>openDrawer(false));
  $('#scrim').addEventListener('click',()=>openDrawer(false));$('#btnClearAlerts').addEventListener('click',()=>{S.alerts=[];S.unread=0;renderAlerts();});
  $('#evtChip').addEventListener('click',()=>location.hash='#agendaCard');
  $('#bcbChip').addEventListener('click',async()=>{
    const active=!S.state?.bcbFlag?.active;
    try{await fetch('/api/bcb-flag',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({active})});await pollState();toast('info',active?'BCB atuou':'BCB retomado',active?'Flag de atuação ativada.':'Flag de atuação desativada.');}
    catch(_){toast('danger','Falha','Não foi possível atualizar a flag do BCB.');}
  });
  $('#voiceToggle').addEventListener('change',e=>{S.voice=e.target.checked;toast('info',S.voice?'Voz de toque ligada':'Voz de toque desligada','Anúncio pt-BR nos toques detectados.');});
  $('#agendaAlertToggle').addEventListener('change',e=>{$('#ckNews').checked=e.target.checked;if(!S.config)S.config={alertNews:e.target.checked,alertApproach:true,approachDistance:5};else S.config.alertNews=e.target.checked;if(S.authHeader)saveConfig();});
  $('#btnLogin').addEventListener('click',login);$('#cfgPass').addEventListener('keydown',e=>{if(e.key==='Enter')login();});
  $('#btnShowApi').addEventListener('click',()=>{const input=$('#waApi'),show=input.type==='password';input.type=show?'text':'password';$('#btnShowApi').style.color=show?'var(--teal)':'';});
  $('#btnSaveCfg').addEventListener('click',()=>saveConfig());$('#btnTestWa').addEventListener('click',testWhatsApp);
  $('#btnOuvir').addEventListener('click',function(){
    if(!('speechSynthesis' in window)){toast('warn','Sem suporte a voz','Este navegador não oferece síntese de voz.');return;}
    if(S.speaking){speechSynthesis.cancel();S.speaking=false;this.querySelector('use').setAttribute('href','#i-play');this.querySelector('span').textContent='Ouvir resumo';return;}
    const text=$('#resumoText').textContent,utterance=new SpeechSynthesisUtterance(text);utterance.lang='pt-BR';utterance.rate=1.02;
    const voice=speechSynthesis.getVoices().find(v=>v.lang?.toLowerCase().startsWith('pt-br'))||speechSynthesis.getVoices().find(v=>v.lang?.toLowerCase().startsWith('pt'));
    if(voice)utterance.voice=voice;S.speaking=true;this.querySelector('use').setAttribute('href','#i-stop');this.querySelector('span').textContent='Parar';
    utterance.onend=utterance.onerror=()=>{S.speaking=false;this.querySelector('use').setAttribute('href','#i-play');this.querySelector('span').textContent='Ouvir resumo';};speechSynthesis.speak(utterance);
  });
  $('#btnCopiarResumo').addEventListener('click',()=>copyText($('#resumoText').textContent,'Resumo pronto para colar.'));
  document.addEventListener('click',e=>{
    const copy=e.target.closest('[data-copy]');if(copy&&!copy.disabled){copyText(copy.dataset.copy,'Valor copiado.');return;}
    const alert=e.target.closest('[data-alert]');if(alert){toggleLevelAlert(alert);return;}
  });
  $('#aproxPts').addEventListener('change',()=>{if(S.authHeader)saveConfig();});
  ['vtcStress','deltaLow','deltaHigh','frp0'].forEach(id=>$('#'+id).addEventListener('change',()=>{if(S.authHeader)saveConfig();}));
  ['waMaster','ckToque','ckAprox','ckNews','ckResumo','waDest'].forEach(id=>$('#'+id).addEventListener('change',()=>{if(S.authHeader)saveConfig();}));
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('#alertDrawer').classList.contains('on'))openDrawer(false);});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){renderClock();pollState();if(S.wakeLock?.released)requestWake();}});
}
function setupScroll(){
  const cards=$$('.card');
  if(window.IntersectionObserver){
    const reveal=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting){e.target.classList.add('in');reveal.unobserve(e.target);}}),{threshold:.08});
    cards.forEach((c,i)=>{c.style.transitionDelay=(i%3)*70+'ms';reveal.observe(c);});
    const ids=['grafico','niveis','extremos','vtc','confluencias','parametros','agendaCard','configuracoes'];
    const spy=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting)$$('[data-spy]').forEach(a=>a.classList.toggle('active',a.dataset.spy===e.target.id));}),{rootMargin:'-40% 0px -55% 0px'});
    ids.forEach(id=>{const el=document.getElementById(id);if(el)spy.observe(el);});
    const bias=$('#biasCard');
    if(bias){const op=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting)$$('[data-spy]').forEach(a=>a.classList.toggle('active',a.dataset.spy==='operacao'));}),{rootMargin:'-30% 0px -60% 0px'});op.observe(bias);}
  }else cards.forEach(c=>c.classList.add('in'));
}
function renderTicker(state){
  const track=$('#tickerTrack');if(!track)return;
  const sig=state.bias?.signals||[],defs=[['WDO','est'],['DXY','dxy'],['EUR/USD','eur'],['USD/JPY','jpy'],['USD/MXN','mxn'],['BRENT','brent'],['VIX','vix'],['ES','es'],['NQ','nq'],['SELIC','selic'],['CDI','cdi'],['PTAX','ptax']];
  const signalMap={dxy:'DXY',eur:'EUR/USD',jpy:'USD/JPY',mxn:'USD/MXN',brent:'Brent',vix:'VIX',es:'S&P Futuro',nq:'Nasdaq Futuro'};
  const value=id=>{
    if(id==='est')return state.price?.confiavel!==false&&Number.isFinite(parseFloat(state.price?.estimadoWdo))?integer(state.price.estimadoWdo):'—';
    if(id==='ptax')return Number.isFinite(parseFloat(state.vtc?.ptax))?number(parseFloat(state.vtc.ptax)/1000,4):'aguardando';
    const s=findSignal(sig,signalMap[id]||id);if(s)return s.stale?'—':s.kind==='bp'?signed(s.change,0,' bp'):signed(s.change,2);
    const jb=state.agenda?.jurosBrasil;if(id==='selic')return jb?.ok?number(jb.selicMeta,2)+'%':'—';if(id==='cdi')return jb?.ok?number(jb.cdiAnual,2)+'%':'—';return '—';
  };
  if(track.dataset.ready!=='1'){
    const entries=defs.map(([name,id])=>'<span class="tk"><b>'+name+'</b><span class="mono" data-tk="'+id+'">—</span></span>').join('');
    track.innerHTML=entries+entries;track.dataset.ready='1';
  }
  $$('[data-tk]',track).forEach(el=>{el.textContent=value(el.dataset.tk);});
}
function tick(){
  renderClock();if(!S.state)return;
  const agenda=S.state.agenda||{},events=(agenda.events||[]).filter(e=>e.tierA),now=nowMs();
  if(now!==null){
    const active=events.find(e=>{const t=parseUtc(e.timeUtc);return t!==null&&now>=t-15*60000&&now<=t+5*60000;});
    if(active){$('#biasSuspend').classList.add('on');$('#suspendCount').textContent=countdown((parseUtc(active.timeUtc)||now)+5*60000-now);}
    else if(!agenda.alert)$('#biasSuspend').classList.remove('on');
    renderEvent(agenda);
  }
}
async function boot(){
  setupInteractions();setupScroll();initChart();renderAlerts();
  $('#alertBadge').textContent='';$('#scoreVal').textContent='—';$('#estPrice').textContent='—';
  await pollState(true);window.setInterval(()=>pollState(false),5000);window.setInterval(tick,1000);renderClock();
}
boot().catch(error=>{console.error('CHARRAL boot:',error);setConnection('error');});
})();