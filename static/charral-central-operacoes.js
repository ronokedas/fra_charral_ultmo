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

function latestWdoCandle(state){
  const candles=Array.isArray(state?.chart?.candles)?state.chart.candles:[];
  return candles.slice().reverse().find(c=>{
    const o=parseFloat(c.open),h=parseFloat(c.high),l=parseFloat(c.low),v=parseFloat(c.close);
    return [o,h,l,v].every(Number.isFinite)&&l<=Math.min(o,v)&&h>=Math.max(o,v)
      &&(!c.symbol||String(c.symbol).startsWith('WDO'));
  })||null;
}
function priceReference(state){
  const p=state?.price||{},chart=state?.chart||{};
  const live=parseFloat(p.estimadoWdo);
  if(chart.marketOpen===true&&p.confiavel===true&&Number.isFinite(live))
    return {value:live,mode:'live',label:'AO VIVO',source:p.spotFonte||'estimativa local validada',at:p.spotTimestamp||p.atualizadoEm||state.updatedAt||'—',candle:null};
  const candle=latestWdoCandle(state);
  if(candle&&chart.marketOpen!==true)
    return {value:parseFloat(candle.close),mode:chart.status==='closed'?'close':'delayed',label:chart.status==='closed'?'ÚLTIMO FECHAMENTO':'FECHAMENTO ATRASADO',source:candle.source||chart.source||'fonte não informada',at:candle.date||chart.session||'—',candle};
  if(candle&&chart.marketOpen===true)
    return {value:parseFloat(candle.close),mode:'close',label:'SEM COTAÇÃO AO VIVO · ÚLTIMO FECHAMENTO',source:candle.source||chart.source||'fonte não informada',at:candle.date||'—',candle};
  const fallback=parseFloat(p.displayWdo);
  if(Number.isFinite(fallback)&&chart.marketOpen!==true)
    return {value:fallback,mode:'stored',label:'ÚLTIMO VALOR PERSISTIDO',source:p.displayWdoSource||'fonte do backend',at:p.displayWdoAt||p.atualizadoEm||'—',candle:null};
  return {value:null,mode:'unavailable',label:'INDISPONÍVEL',source:'Sem cotação confiável ou fechamento persistido.',at:'—',candle:null};
}

const S = {
  state:null, serverMs:null, serverPerf:0, authHeader:null, config:null, groupsRendered:false,
  sound:true, voice:true, wakeLock:null, speaking:false, audio:null,
  alerts:[], unread:0, seenTouches:new Set(), approachArmed:new Map(),
  newsSent:new Set(), previousPrice:null, pollBusy:false, configBusy:false,
  macroAlert:{direction:null,count:0,lastSnapshot:null,activeDirection:null},
  candles:[], tf:'1', chart:{chart:null,series:null,dataCount:0,lastCandle:null,visibleRange:null,historyOffset:0}
};
const nowMs = () => S.serverMs===null ? null : S.serverMs+(performance.now()-S.serverPerf);
const setConnection = state => {
  const wrap=$('#connWrap'), text=$('#connLabel');
  if(text) text.textContent=state==='ok'?'API CONECTADA':state==='stale'?'API COM ATRASO':'SEM CONEXÃO';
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
    const icon=a.type==='touch'?'i-target':a.type==='news'||a.type==='macro'?'i-zap':a.type==='aprox'?'i-radio':'i-check';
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
  if(item?.value===null||item?.value===undefined)return false;
  if(src.includes('manual'))return true;
  const ms=parseServerTime(state?.nowBrt)||nowMs();if(ms===null)return false;
  const parts=new Intl.DateTimeFormat('en-US',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(ms));
  const current=[parts.find(p=>p.type==='year')?.value,parts.find(p=>p.type==='month')?.value,parts.find(p=>p.type==='day')?.value].join('-');
  const raw=String(params?.operacaoIso||params?.diaOperacao||'').trim();
  const m=raw.match(/^(?:(\d{4})-(\d{2})-(\d{2})|(\d{2})\/(\d{2})\/(\d{4}))/);
  const operation=m?(m[1]?m[1]+'-'+m[2]+'-'+m[3]:m[6]+'-'+m[5]+'-'+m[4]):'';
  const reference=String(params?.diaReferencia||'').trim();
  const refMatch=reference.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  const referenceIso=refMatch?`${refMatch[3]}-${refMatch[2]}-${refMatch[1]}`:reference;
  if(!operation||(operation!==current&&!(operation>current&&referenceIso===current)))return false;
  if(key==='DXY0855')return !!params?.dxyFinal&&src.includes('biquote dxy (broker 1)');
  if(key==='TaxaDI')return src.includes('sgs 4389');
  if(key==='USDComercial')return src.includes('biquote usdbrl');
  if(key==='DiasDI')return src.includes('b3');
  if(key==='DOLAnterior'){
    const brapi=src.match(/^brapi pro (dol[a-z]\d{2}) \| close \(last trade\) (\d{2}\/\d{2}\/\d{4})=/);
    const brapiDate=String(params?.diaReferencia||'').trim();
    const brapiValid=!!brapi&&brapi[2]===brapiDate;
    const investingValid=src.startsWith('investing.com dol · ohlc diário')&&src.endsWith(' · '+brapiDate);
    return brapiValid||investingValid||(src.includes('mesa do dolar')&&src.includes('fechamento'))||(src.includes('noticias agricolas')&&src.includes('b3')&&src.includes('fechamento 10/12/2026')&&src.includes('dolf27'));
  }
  return false;
}
function renderOutlook(outlook){
  const labels={buy:'VIÉS DE COMPRA',sell:'VIÉS DE VENDA',neutral:'NEUTRO',wait:'AGUARDAR'};
  const colors={buy:'g',sell:'r',neutral:'a',wait:'a'};
  $('#outlookLabel').textContent=labels[outlook.side]||labels.wait;
  $('#outlookLabel').className='pill '+(colors[outlook.side]||'a');
  $('#outlookReason').textContent=outlook.reason||'';
}
function independentGroupName(name){
  const value=String(name||'Outros').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
  if(value.includes('cambio')||value.includes('global'))return 'Dólar global';
  if(value.includes('emergente'))return 'Emergentes';
  if(value.includes('juros')||value.includes('di'))return 'Juros / DI';
  if(value.includes('risco')||value.includes('commodit'))return 'Risco / commodities';
  return 'Outros';
}
function renderBias(bias,agenda,marketState){
  if(!bias)return;
  const score=parseFloat(bias.score),coverage=parseFloat(bias.freshPct),confidence=parseFloat(bias.confidence);
  const activeSignals=(bias.signals||[]).filter(signal=>signal.active===true&&signal.stale!==true);
  const concordance=parseFloat(bias.concordance);
  const coverageOk=Number.isFinite(coverage)&&coverage>=60;
  const activeGroups=new Set(activeSignals.map(signal=>independentGroupName(signal.group)));
  const confirmationOk=activeSignals.length>=2&&activeGroups.size>=2&&Number.isFinite(concordance)&&concordance>=60;
  const marketOpen=marketState?.chart?.marketOpen===true&&marketState?.price?.confiavel===true;
  const newsBlocked=['ambar','vermelho','pos'].includes(agenda?.alert?.level);
  const blocked=newsBlocked||marketState?.bcbFlag?.active===true||bias?.bcbFlag===true;
  const wait=!marketOpen||!coverageOk||!confirmationOk||blocked;
  const scoreVisible=!wait&&Number.isFinite(score);
  const sign=Number.isFinite(score)&&score>0?'+':Number.isFinite(score)&&score<0?'−':'';
  $('#scoreVal').innerHTML=scoreVisible?escapeHtml(sign+Math.abs(score))+'<small> /100</small>':'—<small> /100</small>';
  $('#scoreVal').className=scoreVisible?(score>0?'up':score<0?'dn':'nt'):'nt';
  $('#biasLabel').textContent=wait?(activeSignals.length?'AGUARDAR':'AGUARDANDO DADOS FRESCOS'):(bias.label||'SEM CLASSIFICAÇÃO');
  $('#biasLabel').className='pill '+(wait?'a':bias.level>0?'g':bias.level<0?'r':'a');
  $('#gaugeNeedle').style.transform=`rotate(${clamp(Number.isFinite(score)?score:0,-100,100)/100*90}deg)`;
  $('#agreeVal').textContent=Number.isFinite(concordance)?`${number(concordance,0)}%`:'—';
  $('#confidenceVal').textContent=Number.isFinite(confidence)?`${number(confidence,0)}%`:'N/C';
  $('#confidenceVal').title=Number.isFinite(confidence)?'Confiança informada pelo motor':'O backend não fornece confiança calibrada; não é inferida a partir do score.';
  $('#freshVal').textContent=Number.isFinite(coverage)?`${number(coverage,0)}%`:'—';
  const confidenceFill=$('#confidenceFill'),coverageFill=$('#coverageFill');
  if(confidenceFill)confidenceFill.style.width=Number.isFinite(confidence)?`${clamp(confidence,0,100)}%`:'0%';
  if(coverageFill)coverageFill.style.width=Number.isFinite(coverage)?`${clamp(coverage,0,100)}%`:'0%';
  $('#sideScore').textContent=scoreVisible?sign+score:'AGUARDAR';
  $('#sideScore').className='mono '+(scoreVisible?(score>0?'up':score<0?'dn':'nt'):'nt');
  const driverText=signal=>{
    const price=parseFloat(signal.price),change=parseFloat(signal.change);
    const priceText=Number.isFinite(price)?number(price,price<10?4:price<100?3:2):'';
    const unit=signal.kind==='bp'?' bp':'%';
    const changeText=Number.isFinite(change)?signed(change,signal.kind==='bp'?0:2,unit):'';
    return `${signal.name||'Sinal'}${priceText?' '+priceText:''}${changeText?' ('+changeText+')':''}`;
  };
  const ordered=activeSignals.slice().sort((a,b)=>Math.abs(parseFloat(b.contribution)||0)-Math.abs(parseFloat(a.contribution)||0));
  const favor=ordered.filter(x=>parseFloat(x.contribution)>0).slice(0,3);
  const against=ordered.filter(x=>parseFloat(x.contribution)<0).slice(0,3);
  $('#driversFor').textContent=favor.map(driverText).join(' · ')||'Sem fatores frescos';
  $('#driversAgainst').textContent=against.map(driverText).join(' · ')||'Sem fatores frescos';
  $('#driversFor').classList.toggle('up',favor.length>0);
  $('#driversAgainst').classList.toggle('dn',against.length>0);
  const driverRows=$('#driverRows');
  if(driverRows){
    const points=ordered.filter(signal=>Number.isFinite(parseFloat(signal.contribution))).slice(0,5);
    driverRows.innerHTML=points.length?points.map(signal=>{
      const contribution=parseFloat(signal.contribution),direction=contribution>0?'up':contribution<0?'dn':'nt';
      const arrow=contribution>0?'?':contribution<0?'?':'?';
      return `<div class="driver-row ${direction}" title="${escapeHtml(signal.source||'Fonte nao informada')}"><span class="driver-arrow">${arrow}</span><span class="driver-name">${escapeHtml(signal.name||'Sinal')}</span><b class="driver-points">${signed(contribution,0,'')}</b></div>`;
    }).join(''):'<div class="driver-empty">Sem drivers frescos; dados antigos ficam fora do score.</div>';
  }
  $('#scoreVal').title='Escore direcional interno do motor; não representa probabilidade de lucro.';
  $('#confidenceVal').title='Indicador interno do motor; não representa probabilidade de lucro.';
  const daily=marketState?.outlook||{side:'wait',reason:'Aguardando leitura diária do WDO.'};
  const reason= !marketOpen?'Mercado fechado ou cotação WDO não validada; o fechamento é apenas referência.':
    !coverageOk?`Cobertura fresca insuficiente (${Number.isFinite(coverage)?number(coverage,0)+'%':'indisponível'}; mínimo operacional 60%).`:
    !confirmationOk?'Confirmação insuficiente: exige pelo menos dois grupos independentes com sinais frescos e concordância mínima de 60%.':
    blocked?'Bloqueio operacional ativo por notícia ou atuação do BCB.':(daily.reason||'Confluência confirmada pelos dados disponíveis.');
  renderOutlook(wait?{side:'wait',reason}:daily);
  renderMacroAlert(bias,marketState,blocked);
  renderGroups(bias,marketState);
}

function renderMacroAlert(bias,marketState,suspended){
  const card=$('#biasCard'),banner=$('#macroAlertBanner');
  if(!card||!banner)return;
  const macro=bias?.macroAlert||{},price=marketState?.price||{};
  const collectorTime=parseServerTime(marketState?.updatedAt),currentTime=nowMs();
  const collectorAge=collectorTime!==null&&currentTime!==null?(currentTime-collectorTime)/1000:Infinity;
  const collectorFresh=!marketState?.quotesError&&collectorAge>=-5&&collectorAge<=45;
  const marketConfirmed=collectorFresh&&price.confiavel===true&&price.mesa?.stale===false
    &&finite(price.spotAgeSeconds)&&price.spotAgeSeconds>=0&&price.spotAgeSeconds<=60
    &&Number.isFinite(parseFloat(price.estimadoWdo));
  const qualified=macro.active===true&&marketConfirmed&&!suspended
    &&marketState?.bcbFlag?.active!==true&&bias?.bcbFlag!==true;
  const snapshot=String(marketState?.updatedAt||'');
  if(!qualified){
    if(S.macroAlert.activeDirection){
      pushAlert('info','Alerta macro encerrado','A conflu\u00eancia perdeu os crit\u00e9rios ou a confirma\u00e7\u00e3o do mercado brasileiro.');
    }
    S.macroAlert={direction:null,count:0,lastSnapshot:snapshot||S.macroAlert.lastSnapshot,activeDirection:null};
    card.classList.remove('macro-extreme-buy','macro-extreme-sell');
    banner.classList.remove('on','buy','sell');
    return;
  }
  const direction=macro.direction;
  if(snapshot&&snapshot!==S.macroAlert.lastSnapshot){
    if(S.macroAlert.direction!==direction){
      if(S.macroAlert.activeDirection&&S.macroAlert.activeDirection!==direction){
        pushAlert('info','Vi\u00e9s macro em revers\u00e3o','A dire\u00e7\u00e3o mudou; aguardando uma segunda atualiza\u00e7\u00e3o independente para confirmar.');
      }
      S.macroAlert.direction=direction;S.macroAlert.count=1;S.macroAlert.activeDirection=null;
    }else S.macroAlert.count++;
    S.macroAlert.lastSnapshot=snapshot;
  }
  const confirmed=S.macroAlert.count>=2;
  if(confirmed&&S.macroAlert.activeDirection!==direction){
    S.macroAlert.activeDirection=direction;
    const title=direction==='buy'?'ALERTA MACRO - COMPRA FORTE':'ALERTA MACRO - VENDA FORTE';
    const reasons=(macro.reasons||[]).join(' \u00b7 ')||'Conflu\u00eancia internacional e emergentes alinhada.';
    const message=`Score ${macro.score}/100 - par ${macro.pairScore}/100 - ${reasons}. Confirme o contexto e os n\u00edveis antes de operar.`;
    pushAlert('macro',title,message);
    beep(direction==='buy'?[660,880,1175,880]:[1175,880,660,880],.18,.10);
  }
  const active=confirmed&&S.macroAlert.activeDirection===direction;
  card.classList.toggle('macro-extreme-buy',active&&direction==='buy');
  card.classList.toggle('macro-extreme-sell',active&&direction==='sell');
  banner.classList.toggle('on',active);banner.classList.toggle('buy',active&&direction==='buy');
  banner.classList.toggle('sell',active&&direction==='sell');
  if(active){
    $('#macroAlertTitle').textContent=direction==='buy'?'COMPRA FORTE - D\u00d3LAR':'VENDA FORTE - D\u00d3LAR';
    $('#macroAlertMeta').textContent=`FOR\u00c7A ${macro.score>0?'+':''}${macro.score}/100 - RELATIVO ${macro.pairScore>0?'+':''}${macro.pairScore}/100 - CONCORD\u00c2NCIA ${macro.concordance}% - DADOS FRESCOS ${macro.freshPct}%`;
    $('#macroAlertReasons').textContent=(macro.reasons||[]).join('  |  ');
  }
}
function renderGroups(bias,marketState){
  const host=$('#groupsWrap');if(!host)return;
  const signals=Array.isArray(bias?.signals)?bias.signals:[];
  const definitions=Array.isArray(bias?.groups)?bias.groups:[];
  const names=['Dólar global','Emergentes','Juros / DI','Risco / commodities'].filter(name=>
    signals.some(signal=>independentGroupName(signal.group)===name)||definitions.some(group=>independentGroupName(group.name)===name));
  if(!names.length){host.innerHTML='<p class="note">Sem sinais disponíveis nas fontes consultadas.</p>';return;}
  const groupKey=name=>String(name).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,'-');
  const previousOpen=new Set($$('.grp.open',host).map(el=>el.dataset.grp));
  const hasRendered=host.dataset.rendered==='1';
  host.innerHTML=names.map(name=>{
    const sourceGroups=definitions.filter(item=>independentGroupName(item.name)===name);
    const items=signals.filter(item=>independentGroupName(item.group)===name);
    const displayItems=[...items];
    if(name==='Juros / DI'){
      const di=(marketState?.params?.items||[]).find(item=>item.key==='TaxaDI');
      if(di){
        const valid=sourceValid('TaxaDI',di,marketState.params,marketState);
        displayItems.push({name:'Taxa DI (BCB)',price:di.value,change:di.change??null,weight:null,contribution:null,active:false,stale:!valid,referenceOnly:true,source:di.source,ageMin:di.ageMin});
      }
    }
    const active=items.filter(item=>item.active===true&&item.stale!==true);
    const stale=displayItems.filter(item=>item.stale===true);
    const references=displayItems.filter(item=>item.referenceOnly===true&&!item.stale);
    const scoreFromSignals=active.reduce((sum,item)=>sum+(Number.isFinite(parseFloat(item.contribution))?parseFloat(item.contribution):0),0);
    const sourceScores=sourceGroups.map(group=>parseFloat(group.score)).filter(Number.isFinite);
    const score=active.length?scoreFromSignals:sourceScores.length?sourceScores.reduce((a,b)=>a+b,0):null;
    const state=!active.length?'SEM DADOS FRESCOS':Math.abs(score||0)<15?'NEUTRO':score>0?'PRESSÃO COMPRADORA':'PRESSÃO VENDEDORA';
    const cls=!active.length?'a':Math.abs(score||0)<15?'a':score>0?'g':'r';
    const key=groupKey(name),open=hasRendered?previousOpen.has(key):false;
    const scoreText=score===null?'—':(score>0?'+':'')+number(score,0);
    const previewSignal=displayItems.find(signal=>Number.isFinite(parseFloat(signal.price))||Number.isFinite(parseFloat(signal.change)));
    const previewPrice=previewSignal&&Number.isFinite(parseFloat(previewSignal.price))?number(previewSignal.price,parseFloat(previewSignal.price)<10?4:parseFloat(previewSignal.price)<100?3:2):'—';
    const previewChange=previewSignal&&Number.isFinite(parseFloat(previewSignal.change))?(previewSignal.kind==='bp'?signed(parseFloat(previewSignal.change),0,' bp'):signed(parseFloat(previewSignal.change),2)):'—';
    const previewDirection=!previewSignal?'SEM INDICADOR':previewSignal.stale===true?'ANTIGO · FORA DO ESCORE':previewSignal.referenceOnly===true?'REFERÊNCIA · NÃO PONDERA':previewSignal.active===true?'ATIVO · CONTRIBUI':'INATIVO · FORA DO ESCORE';
    const previewAge=previewSignal&&Number.isFinite(parseFloat(previewSignal.ageMin))?` · ${Math.round(parseFloat(previewSignal.ageMin))}m`:'';
    const previewText=previewSignal?`${previewSignal.name||'Sinal'} ${previewPrice} ${previewChange} · ${previewDirection}${previewAge}`:'Sem indicadores disponíveis.';
    return `<div class="grp ${open?'open':''}" data-grp="${escapeHtml(key)}">
      <button class="grp-h" aria-expanded="${open}"><span class="g-nm">${escapeHtml(name)}</span><span class="g-ct">${active.length} ativos · ${stale.length} antigos${references.length?' · '+references.length+' ref.':''}</span><span class="g-sp"></span><span class="pill g-bias ${cls}">${state}</span><span class="g-contrib mono ${score===null?'nt':score>0?'up':score<0?'dn':'nt'}">${scoreText}</span><svg class="ic chev" style="width:14px;height:14px"><use href="#i-chev"/></svg><span class="g-preview" title="${escapeHtml(previewSignal?.source||previewText)}">${escapeHtml(previewText)}</span></button>
      <div class="grp-b"><div class="grp-bi">${displayItems.map(signal=>{
        const isStale=signal.stale===true,contribution=parseFloat(signal.contribution),change=parseFloat(signal.change),price=parseFloat(signal.price);
        const unit=signal.kind==='bp'?' bp':'%';
        const changeText=Number.isFinite(change)?(change>0?'+':'')+number(change,signal.kind==='bp'?0:2)+unit:'—';
        const priceDigits=Number.isFinite(price)?(price<10?4:price<100?3:2):2;
        const priceText=Number.isFinite(price)?number(price,priceDigits):'—';
        const age=Number.isFinite(parseFloat(signal.ageMin))?` · ${Math.round(parseFloat(signal.ageMin))} min`:'';
        const direction=signal.referenceOnly?'REFERÊNCIA · FORA DO ESCORE':isStale?'ANTIGO · FORA DO ESCORE':signal.active!==true?'INATIVO · FORA DO ESCORE':contribution>0?'PRESSÃO COMPRA':contribution<0?'PRESSÃO VENDA':'NEUTRO';
        const color=isStale?'nt':contribution>0?'up':contribution<0?'dn':'nt';
        const weight=signal.referenceOnly?'REF':`peso ${number(signal.weight,1)}`;
        return `<div class="sig ${isStale?'stale':''}" title="${escapeHtml(signal.source||'Fonte não informada')}" data-sig="${escapeHtml(signal.ticker||signal.name)}"><span class="s-nm">${escapeHtml(signal.name||'Sinal')}</span><span class="s-peso">${weight}</span><span class="s-preco mono">${escapeHtml(priceText)}</span><span class="s-var mono ${color}">${escapeHtml(changeText)}</span><span class="s-dir">${direction}${age}</span></div>`;
      }).join('')}</div></div></div>`;
  }).join('');
  host.dataset.rendered='1';
  $$('.grp-h',host).forEach(btn=>btn.addEventListener('click',()=>{
    const card=btn.closest('.grp'),open=card.classList.toggle('open');
    btn.setAttribute('aria-expanded',String(open));
  }));
}

function renderPar(bias){
  const host=$('#pairRows');if(!host)return;
  const signals=Array.isArray(bias?.signals)?bias.signals:[];
  const preferred=['EUR/USD','USD/MXN','EUR/MXN','EUR/BRL','USD/JPY'];
  const pairs=signals.filter(signal=>String(signal.name||'').includes('/'));
  pairs.sort((a,b)=>{
    const ai=preferred.indexOf(a.name),bi=preferred.indexOf(b.name);
    return (ai<0?999:ai)-(bi<0?999:bi)||String(a.name).localeCompare(String(b.name));
  });
  const active=pairs.filter(signal=>signal.active===true&&signal.stale!==true);
  const pair=bias?.pairEuropeMxn||{};
  const score=parseFloat(pair.score),scoreAvailable=active.length>0&&Number.isFinite(score);
  $('#parScore').textContent=scoreAvailable?(score>0?'+':'')+number(score,0):'—';
  $('#parScore').className='mono '+(scoreAvailable?(score>0?'up':score<0?'dn':'nt'):'nt');
  const pairState=scoreAvailable?(pair.label||'PAR CONFIRMADO'):'SEM CONFIRMAÇÃO';
  $('#parLabel').textContent=pairState;
  $('#parLabel').className='pill '+(scoreAvailable?(pair.state==='compradora'?'g':pair.state==='vendedora'?'r':'a'):'a');
  const rowMarkup=signal=>{
    const stale=signal.stale===true,price=parseFloat(signal.price),change=parseFloat(signal.change),contribution=parseFloat(signal.contribution);
    const priceText=Number.isFinite(price)?number(price,price<10?4:price<100?3:2):'—';
    const changeText=Number.isFinite(change)?signed(change,2):'—';
    const status=stale?'ANTIGO · FORA DO SCORE':signal.active!==true?'INATIVO · FORA DO SCORE':contribution>0?'PRESSÃO COMPRADORA':contribution<0?'PRESSÃO VENDEDORA':'NEUTRO · ATIVO';
    const color=stale?'nt':contribution>0?'up':contribution<0?'dn':'nt';
    const age=Number.isFinite(parseFloat(signal.ageMin))?` · ${Math.round(parseFloat(signal.ageMin))}m`:'';
    return `<div class="pair-row ${stale?'stale':''}" title="${escapeHtml(signal.source||'Fonte não informada')}"><span class="pair-name">${escapeHtml(signal.name)}</span><span class="pair-value">${escapeHtml(priceText)}</span><span class="pair-change ${color}">${escapeHtml(changeText)}</span><span class="pair-state">${status}${age}</span></div>`;
  };
  const mainPairs=pairs.slice(0,4),extraPairs=pairs.slice(4);
  host.innerHTML=mainPairs.length?mainPairs.map(rowMarkup).join(''):'<p class="note">Nenhum par cambial disponível no backend.</p>';
  if(extraPairs.length)host.insertAdjacentHTML('beforeend',`<details class="pair-more"><summary>+${extraPairs.length} pares disponíveis</summary><div class="pair-more-list">${extraPairs.map(rowMarkup).join('')}</div></details>`);
  const staleCount=pairs.filter(signal=>signal.stale===true).length;
  $('#parNote').textContent=active.length
    ?`${active.length} par(es) ativo(s); demais inativos ou fora do horário.`
    :staleCount?`${staleCount} pares antigos; todos fora do escore.`:'Sem par com dados frescos para confirmar força relativa.';
}

function findSignal(signals,name){
  const q=String(name).toLowerCase();
  return signals.find(s=>String(s.name||'').toLowerCase()===q)||signals.find(s=>String(s.name||'').toLowerCase().includes(q));
}
function renderPanorama(state){
  const signals=state.bias?.signals||[];
  const map={eur:'EUR/USD',jpy:'USD/JPY',dxy:'DXY'};
  $$('[data-pg]').forEach(el=>{
    const signal=findSignal(signals,map[el.dataset.pg]);
    if(!signal){el.textContent='\u2014';return;}
    el.textContent=signal.kind==='bp'?signed(signal.change,0,' bp'):signed(signal.change,2);
    el.className='mono '+(signal.stale?'stale':parseFloat(signal.contribution)>0?'up':parseFloat(signal.contribution)<0?'dn':'nt');
  });
  const us=state.agenda?.jurosEua;
  for(const [key,field] of [['twoYear','twoYear'],['fiveYear','fiveYear'],['tenYear','tenYear']]){
    const el=$(`[data-usrate="${key}"]`),value=parseFloat(us?.[field]);
    if(el){el.textContent=us?.ok&&Number.isFinite(value)?number(value,2)+'%':'\u2014';el.className='mono '+(us?.ok?'nt':'stale');}
  }
  const usNote=$('[data-usrate-note]');
  if(usNote)usNote.textContent=us?.ok
    ?`Treasury \u00b7 fechamento ${us.data} \u00b7 coleta ${us.atualizadoEm||'\u2014'}. ${us.nota||'Curva di\u00e1ria oficial.'}`
    :'Curva di\u00e1ria Treasury indispon\u00edvel; taxas n\u00e3o ser\u00e3o presumidas.';
  const es=findSignal(signals,'S&P Futuro'),nq=findSignal(signals,'Nasdaq Futuro');
  for(const [signal,id,svg] of [[es,'esVar','#sparkES'],[nq,'nqVar','#sparkNQ']]){
    const val=$('#'+id);if(val){val.textContent=signal?signed(signal.change,2):'\u2014';val.className='sp-v mono '+(!signal||signal.stale?'':parseFloat(signal.contribution)>0?'up':parseFloat(signal.contribution)<0?'dn':'nt');}
    const target=$(svg);if(target)target.innerHTML='';
    const detail=target?.parentElement?.querySelector('.sp-p');
    if(detail)detail.textContent=signal?(signal.stale?'dado antigo \u00b7 fora do score':'varia\u00e7\u00e3o real do feed \u00b7 sem s\u00e9rie intradi\u00e1ria dispon\u00edvel'):'s\u00e9rie n\u00e3o fornecida pelo feed';
  }
  const jb=state.agenda?.jurosBrasil,juros=$('#jurosbr');
  if(juros){
    const rows=$$('.jr',juros);
    const vals=jb?.ok?[
      ['Selic meta',jb.selicMeta,'%'],['CDI',jb.cdiAnual,'% a.a.'],
      [jb.focusSelicProxima?.reuniao?'Focus '+jb.focusSelicProxima.reuniao:'Focus Selic',
        jb.focusSelicProxima?.mediana??jb.focusSelic?.mediana,'%'],['Focus IPCA',jb.focusIpca?.mediana,'%'],
      ['Focus c\u00e2mbio',jb.focusCambio?.mediana,' R$']
    ]:null;
    rows.forEach((row,i)=>{const v=vals?.[i],b=$('b',row);if(i===2)$('span',row).textContent=v?.[0]||'Focus Selic';if(b)b.textContent=v&&v[1]!==null&&v[1]!==undefined?number(v[1],2)+(v[2]||''):'Indisponível';});
    const note=$('#jurosBrMeta');
    if(note)note.textContent=jb?.ok
      ?`BCB SGS \u00b7 Selic ${jb.selicData||'data n\u00e3o informada'} \u00b7 Focus ${jb.focusData||'data n\u00e3o informada'}. Selic/CDI elevados favorecem o carry do real; proje\u00e7\u00f5es Focus mostram a expectativa do mercado.`
      :'Dados de juros Brasil indispon\u00edveis na consulta BCB/Focus; valores n\u00e3o ser\u00e3o presumidos.';
  }
}
function renderPrice(state){
  const p=state.price||{},ref=priceReference(state),value=ref.value,candle=ref.candle;
  const live=ref.mode==='live';
  $('#estPrice').textContent=Number.isFinite(value)?number(value,2):'—';
  $('#estPrice').className='mono '+(live?'up':'');
  const status=$('#priceState');
  status.textContent=ref.label;
  status.className='pill '+(live?'g':ref.mode==='close'?'a':ref.mode==='delayed'||ref.mode==='stored'?'a':'r');
  const references=state.marketReferences||{};
  const usd=references.lastSpot||references.commercialUsd;
  $('#priceBasisLine').hidden=!live&&!usd;
  $('#spotLabel').textContent=live?'Spot':references.lastSpot?'Último spot':'USD comercial de referência';
  $('#spotVal').textContent=live?number(p.spot,1):number(usd?.value,1);
  $('#spotVal').title=live?[p.spotTimestamp,p.spotFonte].filter(Boolean).join(' · '):[usd?.observedAt,usd?.source].filter(Boolean).join(' · ');
  $('#basisVal').parentElement.hidden=!live;
  $('#basisVal').textContent=live&&Number.isFinite(parseFloat(p.basis))?number(p.basis,1)+' pts':'—';
  const candles=state.chart?.candles||[];
  const last=candle||latestWdoCandle(state);
  const previous=last?candles.filter(item=>item.time<last.time&&Number.isFinite(parseFloat(item.close))).at(-1):null;
  const change=last&&previous?(parseFloat(last.close)-parseFloat(previous.close)):null;
  const changePct=last&&previous&&parseFloat(previous.close)!==0?change/parseFloat(previous.close)*100:null;
  const opened=live?parseFloat(p.abertura):parseFloat(last?.open);
  const high=live?parseFloat(p.maxima):parseFloat(last?.high);
  const low=live?parseFloat(p.minima):parseFloat(last?.low);
  $('#priceOpen').textContent=Number.isFinite(opened)?number(opened,2):'—';
  $('#priceHigh').textContent=Number.isFinite(high)?number(high,2):'—';
  $('#priceLow').textContent=Number.isFinite(low)?number(low,2):'—';
  $('#priceChange').textContent=Number.isFinite(changePct)?signed(changePct,2):'—';
  $('#priceChange').parentElement.title=Number.isFinite(changePct)?`Fechamento contra fechamento anterior: ${signed(change,2,' pontos')} (${signed(changePct,2)})`:'Variação contra o fechamento anterior indisponível';
  $('#priceChange').className=Number.isFinite(changePct)?(changePct>0?'up':changePct<0?'dn':'nt'):'';
  const symbol=last?.symbol||state.chart?.symbol||'WDO';
  const date=last?.date||state.chart?.session||'data não informada';
  const source=live?(p.spotFonte||'estimativa WDO validada'):(ref.source||'fonte indisponível');
  const at=live?(p.spotTimestamp||p.atualizadoEm||state.updatedAt||'horário não informado'):date;
  const priceMeta=$('#priceSourceMeta');
  priceMeta.textContent=`${symbol} · ${at} · ${source}`;
  priceMeta.title=priceMeta.textContent;
  $('#sidePrice').textContent=Number.isFinite(value)?number(value,2):'—';
  const dol=references.dol;
  $('#dolClose').textContent=dol?'DOL B3 · '+number(dol.value,2)+' · '+dol.observedAt:'DOL B3 · Indisponível';
  $('#dolClose').title=dol?[dol.source,dol.mesa?.ultimoNegocioEm&&`Mesa em ${dol.mesa.ultimoNegocioEm}: ${number(dol.mesa.preco,2)}`].filter(Boolean).join(' · '):'';
  const levels=(state.extremos||references.extremos)?.levels||{};
  const mini=[['SUP 7p',levels.ext1Sup,'sup'],['SUP 11p',levels.ext2Sup,'sup'],['SUP 14,5p',levels.ext3Sup,'sup'],['INF 7p',levels.ext1Inf,'inf'],['INF 11p',levels.ext2Inf,'inf'],['INF 14,5p',levels.ext3Inf,'inf']];
  $('#miniExt').innerHTML=mini.map(([label,v,cls])=>`<div class="mx ${cls}"><span>${label}</span><b>${number(v,1)}</b></div>`).join('');
  $('#sideUpd').textContent=fmtTime(parseServerTime(state.updatedAt)||nowMs());
}

function renderLevels(state){
  const levels=state.levels||{},params=state.params||{},items=params.items||[];
  const dolItem=items.find(item=>item.key==='DOLAnterior'),dxyItem=items.find(item=>item.key==='DXY0855');
  const dolMissing=!Number.isFinite(parseFloat(dolItem?.value));
  const daysItem=items.find(item=>item.key==='DiasDI');
  const daysMissing=!Number.isFinite(parseFloat(daysItem?.value));
  const missingKeys=items.filter(item=>!Number.isFinite(parseFloat(item.value))).map(item=>item.key);
  const dxyPrevious=!params.dxyFinal&&!String(dxyItem?.source||'').toLowerCase().includes('manual')&&params.dxyAnteriorData&&dxyItem?.value!==null&&dxyItem?.value!==undefined;
  const status=$('#levelStatus');
  if(status){
    status.className='level-status '+(!state.levels?'pending':levels.provisorio?'pending':'ok');
    if(!state.levels){
      const dxyText=dxyPrevious?`DXY ${params.dxyAnteriorData}: ${signed(dxyItem.value,2)} (refer\u00eancia provis\u00f3ria)`:'DXY 08:55 aguardando valida\u00e7\u00e3o';
      status.textContent=dolMissing
        ?`N\u00edveis Frajola bloqueados: falta o fechamento do DOL cheio de ${params.diaReferencia||'D-1'}. ${dxyText}. O DXY final do preg\u00e3o ser\u00e1 capturado ap\u00f3s a vela 08:50\u201308:55 BRT.`
        :`N\u00edveis bloqueados: ${missingKeys.length?missingKeys.join(', ')+' pendente(s)':'valida\u00e7\u00e3o da base pendente'}. ${dxyText}.`;
    }else{
      status.textContent=levels.provisorio
        ?`N\u00edveis PROVIS\u00d3RIOS com DXY do \u00faltimo preg\u00e3o (${params.dxyAnteriorData||'D-1'}). Ser\u00e3o finalizados ap\u00f3s a vela exata 08:50\u201308:55 BRT.`
        :'N\u00edveis finais do preg\u00e3o: base di\u00e1ria e DXY 08:55 validados.';
    }
  }
  const price=priceReference(state).value;
  const defs=[['max','maxima','MAXDOL','#F16B70'],['abe','abertura','ABERTURADOL','#F2CC48'],['pj','precoJusto','PRE\u00c7O JUSTO','#31D99F'],['min','minima','MINDOL','#31D99F']];
  const descriptions={max:'Resist\u00eancia principal / limite superior do dia',abe:'Refer\u00eancia da abertura do preg\u00e3o',pj:'Refer\u00eancia de equil\u00edbrio (valor te\u00f3rico)',min:'Suporte principal / limite inferior do dia'};
  $('#levelRows').innerHTML=defs.map(([key,field,name,color])=>{
    const value=parseFloat(levels[field]),valid=!!state.levels&&Number.isFinite(value),d=valid&&Number.isFinite(price)?distance(price,value):null;
    const enabled=S.config?.levelAlerts?.[field]!==false;
    const context=!state.levels?(dolMissing?'bloqueado: DOL cheio pendente':daysMissing?'bloqueado: vencimento DOL / DiasDI pendente':'bloqueado: demais valida\u00e7\u00f5es pendentes'):levels.provisorio?'base provis\u00f3ria \u00b7 DXY D-1':'n\u00edvel fixo do preg\u00e3o';
    return `<div class="lv" data-level="${key}"><span class="lv-ic" style="background:${color}"></span>
      <div class="lv-info"><span class="nm">${name}</span><span class="vl">${valid?number(value,1):dolMissing?'aguardando DOL':daysMissing?'aguardando DiasDI':'aguardando validacao'}</span><span class="lv-description">${descriptions[key]}</span></div>
      <div class="lv-right"><span class="lv-dist mono">${d?`${d.points} pts ${d.side}`:'\u2014'}</span><span class="lv-ctx">${context}</span></div>
      <button class="copy-value" data-copy="${valid?value.toFixed(1).replace('.',','):''}" aria-label="Copiar ${name}" ${valid?'':'disabled'}>Copiar</button>
      <button class="bell" data-alert="${key}" aria-pressed="${enabled}" title="Alternar alerta de ${name}"><svg class="ic" style="width:15px;height:15px"><use href="#${enabled?'i-bell':'i-bell-off'}"/></svg></button></div>`;
  }).join('');
}
const EXT_DEFS=[
  ['s7','ext1Sup','EXT1 SUP −7','#FF5C6C'],['s11','ext2Sup','EXT2 SUP +11','#FF5C6C'],['s145','ext3Sup','EXT3 SUP +14,5','#FF5C6C'],
  ['i7','ext1Inf','EXT1 INF +7','#3ADF7C'],['i11','ext2Inf','EXT2 INF −11','#3ADF7C'],['i145','ext3Inf','EXT3 INF −14,5','#3ADF7C']
];
function renderExtremosVtc(state){
  const ext=state.extremos||state.marketReferences?.extremos,price=priceReference(state).value,levelsAll=state.levelsAll||[];
  if(ext){
    const sub=$('#extremosSub');if(sub)sub.textContent=`Pregão anterior ${ext.referencia||'—'} · WDO máxima ${number(ext.maximaAnterior,1)} · mínima ${number(ext.minimaAnterior,1)}.`;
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
  const ptax=state.marketReferences?.ptax;
  if(ptax&&Number.isFinite(parseFloat(ptax.value))){
    $('#ptaxVal').textContent=`R$ ${number(parseFloat(ptax.value)/1000,4)} · ${ptax.observedAt}`;
    $('#ptaxVal').style.color='var(--ink)';$('#ptaxVal').style.fontSize='22px';
    $('#ptaxBadge').textContent=status==='fechado'?'BCB OFICIAL':'ÚLTIMO BOLETIM BCB';$('#ptaxBadge').className='pill '+(status==='fechado'?'g':'a');
  }else{
    $('#ptaxVal').textContent=status==='aguardando'?'— · 1ª parcial após 10:15 BRT':'aguardando boletim oficial BCB';
    $('#ptaxVal').style.color='var(--faint)';$('#ptaxVal').style.fontSize='14px';
    $('#ptaxBadge').textContent='AGUARDANDO';$('#ptaxBadge').className='pill a';
  }
  const partialHost=$('#ptaxPartials');
  if(partialHost)partialHost.innerHTML=partials.length?partials.map(p=>`<span>${escapeHtml(p.tipo)} ${escapeHtml(p.hora)} · <b>${number(parseFloat(p.venda)/1000,4)}</b></span>`).join(''):'';
}
function renderParams(params,state){
  if(!params)return;
  const items=params.items||[],meta=$('#paramsMeta');
  const dxyItem=items.find(item=>item.key==='DXY0855');
  const dxyPrevious=!params.dxyFinal&&!String(dxyItem?.source||'').toLowerCase().includes('manual')&&params.dxyAnteriorData&&dxyItem?.value!==null&&dxyItem?.value!==undefined;
  if(meta){
    const dxyLabel=String(dxyItem?.source||'').toLowerCase().includes('manual')?'DXY manual \u00b7 provis\u00f3rio':params.dxyFinal?'DXY 08:55 final':dxyPrevious?`DXY ${params.dxyAnteriorData} provis\u00f3rio at\u00e9 08:55`:'DXY 08:55 pendente';
    meta.textContent=`Base ${params.diaReferencia||'\u2014'} \u00b7 preg\u00e3o ${params.diaOperacao||'\u2014'} \u00b7 coletado ${params.atualizadoEm||'\u2014'} \u00b7 ${dxyLabel}`;
  }
  const defs=[['DOLAnterior','pts',0],['DXY0855','%',2],['TaxaDI','% a.a.',3],['USDComercial','pts',0],['DiasDI','preg\u00f5es',0]];
  $('#paramsGrid').innerHTML=defs.map(([key,unit,digits],i)=>{
    const item=items.find(x=>x.key===key),previous=key==='DXY0855'&&dxyPrevious;
    const n=parseFloat(item?.value);
    const available=Number.isFinite(n);
    const valid=available&&(sourceValid(key,item,params,state)||previous);
    const integerPoints=key==='DOLAnterior'||key==='USDComercial';
    const raw=available?(integerPoints?String(Math.trunc(n)):n.toFixed(digits)):'';
    const value=available?(integerPoints?raw:key==='DXY0855'?signed(n,digits,''):number(n,digits)):'INDISPONÍVEL';
    let badge='';
    const manual=String(item?.source||'').toLowerCase().includes('manual');
    if(manual)badge='<span class="pill b" style="font-size:8px;padding:1px 5px">MANUAL</span>';
    if(key==='DXY0855'&&!manual)badge=params.dxyFinal
      ?'<span class="pill g" style="font-size:8px;padding:1px 5px">REAL 08:55</span>'
      :previous?'<span class="pill b" style="font-size:8px;padding:1px 5px">\u00daLTIMO PREG\u00c3O</span>'
      :'<span class="pill a" style="font-size:8px;padding:1px 5px">PENDENTE</span>';
    if(key==='DOLAnterior'&&!available)badge='<span class="pill r" style="font-size:8px;padding:1px 5px">DOL PENDENTE</span>';
    if(key==='DOLAnterior'&&valid&&!manual)badge='<span class="pill g" style="font-size:8px;padding:1px 5px">FECHAMENTO D-1</span>';
    if(available&&!valid)badge='<span class="pill a" style="font-size:8px;padding:1px 5px">REFERÊNCIA</span>';
    let source=previous?(params.dxyAnteriorFonte||item?.source):item?.source;
    if(key==='DXY0855'&&source){
      const m=source.match(/^Biquote DXY \(Broker 1\) M5 ([^;]+) close=([0-9.]+); Yahoo DX-Y\.NYB same candle=([0-9.]+) (.*)$/);
      if(m)source=`Yahoo DX-Y.NYB M5 ${m[1]} close=${m[3]}; Biquote DXY same candle=${m[2]} ${m[4]}`;
    }
    return `<div class="param" title="${escapeHtml(source||'fonte ainda não validada')}"><button class="copy-value" data-copy="${escapeHtml(raw)}" aria-label="Copiar ${key}" ${available?'':'disabled'}><svg class="ic"><use href="#i-copy"/></svg>Copiar</button>
      <div class="p-idx">${i+1}</div><div class="p-nm">${key} ${badge}</div><div class="p-vl${available?'':' pending'}">${value}${available?` <small>${unit}</small>`:''}</div>
      <div class="p-src">${escapeHtml(source||'fonte ainda n\u00e3o validada')}</div></div>`;
  }).join('');
  const checks=params.checks||[],notes=[];
  if(!Number.isFinite(parseFloat(items.find(item=>item.key==='DOLAnterior')?.value)))notes.push('Fechamento DOL cheio pendente \u2014 MaxDol, MinDol e Abertura aguardam esse dado.');
  if(dxyPrevious)notes.push(`DXY ${params.dxyAnteriorData} ${signed(dxyItem.value,2)} \u00b7 refer\u00eancia provis\u00f3ria; a vela do preg\u00e3o atual s\u00f3 fecha \u00e0s 08:55 BRT.`);
  const check=$('#paramsChecks');
  if(check)check.textContent=[...notes,...checks].join(' \u00b7 ')||'Fontes e par\u00e2metros validados pelo backend.';
}
function buildParamsClipboard(){
  const params=S.state?.params||{},items=params.items||[];
  const item=key=>items.find(value=>value.key===key);
  const get=key=>{
    const value=parseFloat(item(key)?.value);
    return Number.isFinite(value)?value:null;
  };
  const dol=get('DOLAnterior'),dxy=get('DXY0855'),di=get('TaxaDI'),usd=get('USDComercial'),days=get('DiasDI');
  const dxyText=dxy===null?'PENDENTE':params.dxyFinal?`${signed(dxy,2)} \u00b7 final 08:55`:`${signed(dxy,2)} \u00b7 \u00faltimo preg\u00e3o ${params.dxyAnteriorData||'D-1'} \u00b7 PROVIS\u00d3RIO`;
  return [
    'CHARRAL \u2014 PAR\u00c2METROS DI\u00c1RIOS',
    `Refer\u00eancia: ${params.diaReferencia||'\u2014'}`,
    `Preg\u00e3o: ${params.diaOperacao||'\u2014'}`,
    `DOLAnterior (DOL cheio): ${dol===null?'PENDENTE \u2014 fechamento n\u00e3o validado':String(Math.trunc(dol))+' pontos'}`,
    `DXY0855: ${dxyText}`,
    `TaxaDI: ${di===null?'PENDENTE':number(di,3)+'% a.a.'}`,
    `USDComercial: ${usd===null?'PENDENTE':String(Math.trunc(usd))+' pontos'}`,
    `DiasDI: ${days===null?'PENDENTE':number(days,0)+' preg\u00f5es'}`,
    'Ajuste F10: \u00b124 pontos',
    `N\u00edveis Frajola: ${S.state?.levels?(S.state.levels.provisorio?'PROVIS\u00d3RIOS':'FINAIS'):'BLOQUEADOS at\u00e9 validar DOL cheio'}`
  ].join('\n');
}
function renderSummary(preOpen,state){
  const bias=state?.bias||{},coverage=parseFloat(bias.freshPct),confidence=parseFloat(bias.confidence),agreement=parseFloat(bias.concordance);
  const active=(bias.signals||[]).filter(signal=>signal.active===true&&signal.stale!==true);
  const activeGroups=new Set(active.map(signal=>independentGroupName(signal.group)));
  const sessionOpen=state?.chart?.marketOpen===true;
  const quoteValid=state?.price?.confiavel===true&&Number.isFinite(parseFloat(state?.price?.estimadoWdo));
  const marketOpen=sessionOpen&&quoteValid;
  const agendaBlocked=['ambar','vermelho','pos'].includes(state?.agenda?.alert?.level);
  const blocked=agendaBlocked||state?.bcbFlag?.active===true||bias.bcbFlag===true;
  const enough=marketOpen&&Number.isFinite(coverage)&&coverage>=60&&active.length>=2&&activeGroups.size>=2&&Number.isFinite(agreement)&&agreement>=60&&!blocked;
  const rawSide=state?.outlook?.side;
  const decision=enough&&rawSide==='buy'?'COMPRA':enough&&rawSide==='sell'?'VENDA':'AGUARDAR';
  const status=blocked?'SUSPENSO':!sessionOpen?'MERCADO FECHADO':!quoteValid?'COTAÇÃO NÃO VALIDADA':!enough?'DADOS INSUFICIENTES':'CONFIRMAÇÃO ATIVA';
  const biasText=bias.label||'VIÉS NÃO CLASSIFICADO';
  $('#decisionLabel').textContent=decision;
  $('#decisionLabel').style.color=decision==='COMPRA'?'var(--green)':decision==='VENDA'?'var(--red)':'var(--amber)';
  $('#decisionStatus').textContent=status;
  $('#decisionStatus').className='pill '+(decision==='COMPRA'?'g':decision==='VENDA'?'r':'a');
  $('#decisionBias').textContent=`VIÉS PRINCIPAL: ${biasText}`;
  $('#decisionConfidence').textContent=Number.isFinite(confidence)?`${number(confidence,0)}%`:'N/C';
  $('#decisionConfidence').title='Indicador interno do motor; não representa probabilidade de lucro.';
  $('#decisionCoverage').textContent=Number.isFinite(coverage)?`${number(coverage,0)}%`:'—';
  $('#decisionAgreement').textContent=Number.isFinite(agreement)?`${number(agreement,0)}%`:'—';
  const reasons=[];
  if(!sessionOpen)reasons.push('Mercado fechado; o último fechamento é referência, não sinal intradiário.');
  else if(!quoteValid)reasons.push('Pregão aberto, mas a cotação WDO não foi validada; usar o último fechamento apenas como referência.');
  if(!Number.isFinite(coverage)||coverage<60)reasons.push(`Cobertura fresca insuficiente (${Number.isFinite(coverage)?number(coverage,0)+'%':'indisponível'}; mínimo operacional 60%).`);
  if(active.length<2||activeGroups.size<2||!Number.isFinite(agreement)||agreement<60)reasons.push('Confirmação independente insuficiente: são necessários pelo menos dois grupos frescos distintos.');
  if(blocked)reasons.push('Bloqueio operacional ativo por notícia ou atuação do BCB.');
  const daily=state?.outlook?.reason||'Sem leitura diária validada pelo backend.';
  $('#decisionScenario').textContent=(reasons.length?reasons.join(' '):daily);
  $('#decisionScenario').title=$('#decisionScenario').textContent;
  $('#decisionStrategy').textContent=enough
    ?'Leitura informativa, sem garantia de resultado. O motor não fornece estratégia parametrizada; valide gatilho, stop e alvo no Profit Pro.'
    :'Leitura informativa, sem garantia de resultado. Estratégia não sugerida: faltam cotação confiável, cobertura fresca e confirmação.';
  $('#decisionStrategy').title=$('#decisionStrategy').textContent;
  const preText=preOpen&&(preOpen.text||preOpen.summary||preOpen.message||preOpen.resumo||preOpen.conteudo);
  const summary=[
    `DECISÃO: ${decision} · ${status}`,
    `VIÉS PRINCIPAL: ${biasText}`,
    `SCORE: ${enough&&Number.isFinite(parseFloat(bias.score))?number(bias.score,0)+'/100':'indisponível'} · CONFIANÇA: ${Number.isFinite(confidence)?number(confidence,0)+'%':'não informada'} · COBERTURA: ${Number.isFinite(coverage)?number(coverage,0)+'%':'indisponível'} · CONCORDÂNCIA: ${Number.isFinite(agreement)?number(agreement,0)+'%':'indisponível'}`,
    `CENÁRIO: ${reasons.length?reasons.join(' '):daily}`,
    `ESTRATÉGIA: ${$('#decisionStrategy').textContent}`,
    preText&&String(preText).trim()?`RESUMO DO BACKEND: ${String(preText).trim()}`:''
  ].filter(Boolean).join('\n');
  $('#resumoText').textContent=summary;
}

function countdown(ms){
  const s=Math.max(0,Math.floor(ms/1000));
  return [Math.floor(s/3600),Math.floor(s%3600/60),s%60].map(n=>String(n).padStart(2,'0')).join(':');
}
function renderEvent(agenda){
  const all=agenda.events||agenda.eventosHoje||[];
  const relevant=all.filter(event=>event.tierA===true||String(event.impact||'').toUpperCase()==='ALTO'||Number(event.estrelas)>=3);
  const now=nowMs()||Date.now();
  const isPublished=event=>{const value=String(event.actual??event.atual??'').trim().toLowerCase();return !!value&&!['aguardando','—','-','n/a'].includes(value);};
  const upcoming=relevant.filter(event=>{const t=parseUtc(event.timeUtc);return t!==null&&t>=now&&!isPublished(event);})
    .sort((a,b)=>parseUtc(a.timeUtc)-parseUtc(b.timeUtc));
  const ev=upcoming[0]||null,chip=$('#evtChip');
  if(!ev){
    $('#evtCount').textContent='—';$('#evtCount').className='mono';
    $('#evtName').textContent=agenda.verified?'Nenhum evento relevante futuro com horário confirmado.':'Agenda econômica ainda não validada.';
    $('#evtCountry').textContent='PAÍS —';$('#evtImpact').textContent='IMPACTO —';
    $('#evtState').textContent='SEM EVENTO';$('#evtState').className='pill';
    $('#evtBar').style.width='0%';$('#evtPrev').textContent='—';$('#evtAnt').textContent='—';
    $('#evtHint').textContent='Sem evento confirmado para contagem regressiva.';
    chip?.classList.add('done');chip?.classList.remove('soon');$('#evtChipTime').textContent='sem evento confirmado';return;
  }
  const t=parseUtc(ev.timeUtc),hasExact=ev.tierA===true&&ev.timeMode!=='date'&&!String(ev.timeBrt||'').toLowerCase().includes('horário não divulgado');
  const country=ev.country==='BRL'?'BRASIL':ev.country==='USD'?'EUA':(ev.country||'—');
  const impact=String(ev.impact||'NÃO INFORMADO').toUpperCase();
  $('#evtCountry').textContent=country;
  $('#evtImpact').textContent=`IMPACTO ${impact}${Number(ev.estrelas)>=3?' · 3★':''}`;
  $('#evtName').textContent=`${ev.title||ev.name||'Evento econômico'} · ${ev.timeBrt||fmtHM(t)+' BRT'}`;
  $('#evtPrev').textContent=String(ev.forecast??ev.prev??'—');
  $('#evtAnt').textContent=String(ev.previous??ev.ant??'—');
  if(!hasExact||t===null){
    $('#evtCount').textContent='HORA PENDENTE';$('#evtCount').className='mono nt';
    $('#evtState').textContent='SEM HORA OFICIAL';$('#evtState').className='pill a';
    $('#evtBar').style.width='0%';
    $('#evtHint').textContent=`${ev.timeBrt||'Horário BRT não divulgado'} · sem contagem regressiva e sem alerta temporal.`;
    chip?.classList.add('done');chip?.classList.remove('soon');$('#evtChipTime').textContent=`${country} · horário pendente`;
    return;
  }
  const rem=t-now,minutes=Math.ceil(rem/60000),soon=rem<=15*60000&&rem>=0;
  $('#evtCount').textContent=countdown(rem);$('#evtCount').className='mono'+(soon?' soon':'');
  $('#evtState').textContent=soon?'EM BREVE':'AGUARDANDO';$('#evtState').className='pill '+(soon?'a':'b');
  $('#evtBar').style.width=clamp(100-(rem/(24*60*60000))*100,0,100)+'%';
  $('#evtHint').textContent=`${ev.timeBrt||fmtHM(t)+' BRT'} · ${impact} · ${ev.source||'fonte não informada'}`;
  chip?.classList.toggle('soon',soon);chip?.classList.remove('done');
  $('#evtChipTime').textContent=minutes>=60?`3★ em ${Math.floor(minutes/60)}h${String(minutes%60).padStart(2,'0')}min`:`3★ em ${minutes}min`;
  for(const event of relevant){
    if(event.tierA!==true)continue;
    const eventTime=parseUtc(event.timeUtc);if(eventTime===null)continue;
    const delta=eventTime-now;
    for(const threshold of [15,5]){
      const alertKey=String(event.title||event.name||'evento')+':'+String(event.timeUtc)+':'+threshold;
      if(delta<=threshold*60000&&delta>(threshold-1)*60000&&!S.newsSent.has(alertKey)&&S.config?.alertNews!==false){
        S.newsSent.add(alertKey);
        const title=`Notícia 3★ em ${threshold} min`,message=`${event.title} (${event.country||'—'}) · ${event.timeBrt||fmtHM(eventTime)+' BRT'}. Revise risco e exposição.`;
        pushAlert('news',title,message);toast('warn',title,message);beep([990,740],.13);
      }
    }
  }
}

function renderAgenda(state){
  const agenda=state.agenda||{},events=agenda.events||agenda.eventosHoje||[],rows=$('#agendaRows');
  const ordered=[...events].sort((a,b)=>(parseUtc(a.timeUtc)||0)-(parseUtc(b.timeUtc)||0)),now=nowMs()||Date.now();
  const tier=ordered.filter(event=>event.tierA),brl=ordered.filter(event=>event.country==='BRL').length,usd=ordered.filter(event=>event.country==='USD').length;
  $('#agendaStats').textContent=agenda.verified
    ?`Brasil ${brl} \u00b7 EUA ${usd} \u00b7 ${tier.length} evento(s) 3\u2605 com hor\u00e1rio exato. ${agenda.baseDoDia||''}`
    :'Calend\u00e1rio Brasil/EUA n\u00e3o confirmado pelas fontes; eventos n\u00e3o ser\u00e3o presumidos.';
  const renderRow=e=>{
    const time=parseUtc(e.timeUtc),mins=time===null?null:Math.round((time-now)/60000);
    const actual=e.actual??e.atual??null,actualText=String(actual??'').trim().toLowerCase();
    const published=!!actualText&&!['aguardando','\u2014','-','n/a'].includes(actualText);
    const dateOnly=e.timeMode==='date',soon=!published&&!dateOnly&&mins!==null&&mins<=15&&mins>=0;
    const status=published?'<span class="pill g">DIVULGADO</span>':dateOnly?'<span class="pill b">SEM HOR\u00c1RIO</span>':soon?`<span class="pill a">EM ${Math.max(0,mins)} MIN</span>`:'<span class="pill b">AGUARDANDO</span>';
    const country=e.country==='BRL'?'BRASIL':e.country==='USD'?'EUA':e.country||'\u2014';
    const sourceUrl=String(e.sourceUrl||'').startsWith('https://')?String(e.sourceUrl):'';
    const source=e.source?`Fonte: ${escapeHtml(e.source)}`:'';
    const sourceLink=sourceUrl?` \u00b7 <a href="${escapeHtml(sourceUrl)}" target="_blank" rel="noopener noreferrer">abrir fonte</a>`:'';
    const description=e.description||e.rotulo||'Evento econ\u00f4mico monitorado pela agenda.';
    const stars=Number(e.estrelas)|| (e.tierA?3:2);
    return `<div class="ag-row ${soon?'soon':''}">
      <div class="ag-time"><b class="mono">${escapeHtml(e.timeBrt||(time?fmtHM(time)+' BRT':'\u2014'))}</b><span>${country}</span></div>
      <span class="ag-stars">${stars>=3?'\u2605\u2605\u2605':stars===2?'\u2605\u2605':'\u2605'}</span>
      <div class="ag-main"><div class="nm">${escapeHtml(e.title||e.name||'Evento')} <span class="cur">${country}</span> ${status}</div>
      <div class="hint">${escapeHtml(description)}</div>
      ${source?`<div class="ag-source">${source}${sourceLink}</div>`:''}</div>
      <div class="ag-nums"><div><span>forecast</span><b class="mono">${escapeHtml(e.forecast??e.prev??'\u2014')}</b></div>
      <div><span>anterior</span><b class="mono">${escapeHtml(e.previous??e.ant??'\u2014')}</b></div>
      <div><span>atual</span><b class="mono ${published?'up':''}">${published?escapeHtml(actual):'\u2014'}</b></div></div>
    </div>`;
  };
  const groups=[{key:'BRL',label:'BRASIL \u00b7 BCB / IBGE'},{key:'USD',label:'ESTADOS UNIDOS \u00b7 FED / BLS'}];
  const grouped=groups.map(group=>{
    const list=ordered.filter(event=>event.country===group.key);
    return list.length?`<section class="ag-country-group"><div class="ag-country-head">${group.label} \u00b7 ${list.length} evento(s)</div>${list.map(renderRow).join('')}</section>`:'';
  }).join('');
  const other=ordered.filter(event=>!['BRL','USD'].includes(event.country));
  rows.innerHTML=ordered.length?grouped+(other.length?other.map(renderRow).join(''):''):'<div class="dr-empty">Nenhum evento restante informado pelas fontes.</div>';
  renderEvent(agenda);
}
function renderHeader(state){
  const b=state.bcbFlag||{},chip=$('#bcbChip'),chart=state.chart||{},price=state.price||{};
  if(chip){chip.classList.toggle('evt',!!b.active);chip.title=b.active?`BCB atuou desde ${b.since||'hoje'}`:'Registrar atuação do BCB';}
  const symbol=chart.symbol||'WDO';
  $('#sessionContract').textContent=`WDO · ${symbol.replace(/^WDO/,'')}`;
  const market=$('#marketChip'),sessionOpen=chart.marketOpen===true;
  const quoteValid=price.confiavel===true&&Number.isFinite(parseFloat(price.estimadoWdo));
  if(market){
    market.textContent=sessionOpen?(quoteValid?'PREGÃO ABERTO':'PREGÃO ABERTO · DADOS PENDENTES'):'MERCADO FECHADO';
    market.className='chip market-chip '+(sessionOpen&&quoteValid?'open':sessionOpen?'pending':'closed');
    market.title=sessionOpen?(quoteValid?'Sessão aberta e cotação WDO validada':'Sessão aberta, mas a cotação WDO ainda não foi validada'):'Sessão B3 fechada';
  }
  setConnection(state.quotesError?'error':'ok');
  $('#footUpdated').textContent=state.updatedAt||'—';
}

function fireTouch(touch){
  const name=touch.level||'Nível',price=parseFloat(touch.price),value=parseFloat(touch.value);
  const message=`Preço estimado ${number(price,1)} · nível ${number(value,1)}. Confirme o gatilho no Profit Pro.`;
  pushAlert('touch','Toque — '+name,message);toast('warn','Toque em nível',message);beep([880,1320]);speak(`Toque em ${name}. Preço estimado ${integer(price)}.`);
  $('#lastTouch').innerHTML=`Último toque: <b>${escapeHtml(name)}</b> (preço ${number(price,1)}, nível ${number(value,1)}) às ${escapeHtml(fmtTime(parseUtc(touch.ts)||nowMs()))} BRT. Confirme o gatilho no Profit Pro.`;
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
function aggregateCandles(tf){
  const source=S.candles;if(!source.length)return [];
  if(tf==='1d')return source;
  const minutes=parseFloat(tf),map=new Map();
  const open=CH.sessionStart;
  for(const c of source){
    const bucket=open+Math.floor((c.t-open)/(minutes*60))*(minutes*60),old=map.get(bucket);
    if(!old)map.set(bucket,{t:bucket,o:c.o,h:c.h,l:c.l,c:c.c});
    else{old.h=Math.max(old.h,c.h);old.l=Math.min(old.l,c.l);old.c=c.c;}
  }
  return Array.from(map.values()).sort((a,b)=>a.t-b.t);
}
const CH=S.chart;
function chartFormatTime(value){
  if(CH.displayedDaily)return chartFormatDate(value);
  const stamp=typeof value==='number'?value:Date.UTC(value.year,value.month-1,value.day)/1000;
  return new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(stamp*1000));
}
function chartFormatDate(value){
  const stamp=typeof value==='number'?value:Date.UTC(value.year,value.month-1,value.day)/1000;
  return new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',day:'2-digit',month:'2-digit',year:'2-digit'}).format(new Date(stamp*1000));
}
function chartLegend(c){
  if(!c){$('#chartLegend').textContent='-';return;}
  const delta=c.close-c.open,pct=c.open?(delta/c.open)*100:0;
  const fallback=CH.dailyFallback?`${S.tf==='60'?'H1':'M'+S.tf} indisponível · exibindo 1D | `:'';
  $('#chartLegend').textContent=`${fallback}${chartFormatDate(c.time)}${CH.displayedDaily?'':' '+chartFormatTime(c.time)} | A ${number(c.open,1)} | M ${number(c.high,1)} | m ${number(c.low,1)} | F ${number(c.close,1)} | Desde a abertura: ${signed(delta,1,' pts')} (${signed(pct,2)})`;
}
function chartCreate(){
  const host=$('#chartContainer');if(!host||!window.LightweightCharts)throw new Error('TradingView Lightweight Charts indisponível');
  CH.chart=LightweightCharts.createChart(host,{
    autoSize:true,
    layout:{background:{type:LightweightCharts.ColorType.Solid,color:'#07111A'},textColor:'#8FA6B2',fontFamily:'"IBM Plex Mono",monospace',fontSize:10,attributionLogo:true},
    grid:{vertLines:{color:'rgba(94,234,212,.055)'},horzLines:{color:'rgba(94,234,212,.075)'}},
    crosshair:{mode:LightweightCharts.CrosshairMode.Normal,vertLine:{color:'rgba(233,244,244,.38)',width:1,style:LightweightCharts.LineStyle.Dashed,labelBackgroundColor:'#15303A'},horzLine:{color:'rgba(233,244,244,.38)',width:1,style:LightweightCharts.LineStyle.Dashed,labelBackgroundColor:'#15303A'}},
    rightPriceScale:{visible:true,borderColor:'#243744',autoScale:true,scaleMargins:{top:.08,bottom:.12},entireTextOnly:false},
    timeScale:{borderColor:'#243744',timeVisible:S.tf!=='1d',secondsVisible:false,rightOffset:8,barSpacing:8,minBarSpacing:2,maxBarSpacing:36,lockVisibleTimeRangeOnResize:true,tickMarkFormatter:chartFormatTime},
    localization:{locale:'pt-BR',timeFormatter:chartFormatTime,priceFormatter:value=>number(value,1)},
    handleScroll:{mouseWheel:true,pressedMouseMove:true,horzTouchDrag:true,vertTouchDrag:false},
    handleScale:{axisPressedMouseMove:{time:true,price:true},axisDoubleClickReset:{time:true,price:true},mouseWheel:true,pinch:true},
    kineticScroll:{mouse:true,touch:true}
  });
  CH.series=CH.chart.addSeries(LightweightCharts.CandlestickSeries,{
    upColor:'#3ADF7C',downColor:'#FF5C6C',borderUpColor:'#3ADF7C',borderDownColor:'#FF5C6C',wickUpColor:'#3ADF7C',wickDownColor:'#FF5C6C',
    borderVisible:true,wickVisible:true,priceLineVisible:false,lastValueVisible:false,priceFormat:{type:'price',precision:1,minMove:.5}
  });
  CH.priceLines=[];
  CH.chart.subscribeCrosshairMove(param=>{
    if(!param||param.time===undefined){chartLegend(CH.lastCandle);return;}
    const candle=param.seriesData.get(CH.series);chartLegend(candle||CH.lastCandle);
  });
  CH.chart.timeScale().subscribeVisibleLogicalRangeChange(range=>{CH.visibleRange=range;});
  $('#chartFit').addEventListener('click',()=>{CH.historyOffset=0;updateChart(S.state);});
  $('#chartPrev').addEventListener('click',()=>{CH.historyOffset+=20;updateChart(S.state);});
  $('#chartNext').addEventListener('click',()=>{CH.historyOffset=Math.max(0,CH.historyOffset-20);updateChart(S.state);});
  $('#chartReference').addEventListener('click',()=>{CH.showUsdBrl=!CH.showUsdBrl;CH.historyOffset=0;updateChart(S.state);});
  $('#tfBtns').addEventListener('click',event=>{
    const button=event.target.closest('[data-tf]');
    if(!button||!S.state||CH.showUsdBrl)return;
    S.tf=button.dataset.tf;
    CH.historyOffset=0;
    updateChart(S.state);
  });
}
function chartZoom(factor){
  if(!CH.chart)return;const scale=CH.chart.timeScale(),range=scale.getVisibleLogicalRange();
  if(!range)return;const center=(range.from+range.to)/2,half=Math.max(2,(range.to-range.from)*factor/2);
  scale.setVisibleLogicalRange({from:center-half,to:center+half});
}
function chartSetData(data,fit=false){
  if(!CH.chart||!CH.series)return;
  const oldCount=CH.dataCount,range=CH.chart.timeScale().getVisibleLogicalRange();
  const mapped=data.map(c=>({time:c.t,open:c.o,high:c.h,low:c.l,close:c.c}));
  CH.series.setData(mapped);CH.dataCount=mapped.length;CH.lastCandle=mapped[mapped.length-1]||null;
  if(fit||!range){CH.chart.timeScale().fitContent();}
  else{
    const delta=CH.dataCount-oldCount,atRight=range.to>=oldCount-3;
    const shift=atRight?delta:0;
    CH.chart.timeScale().setVisibleLogicalRange({from:range.from+shift,to:range.to+shift});
  }
  if(CH.lastCandle)chartLegend(CH.lastCandle);else chartLegend(null);
}
function initChart(){
  CH.dataCount=0;CH.chart=null;CH.series=null;CH.lastCandle=null;
  chartCreate();
}
const WDO_CONTINUOUS = 'BMFBOVESPA:WDO1!';
function updateTradingView(symbol,interval){
  const host=$('#chartTradingView');
  const key=symbol?`${symbol}/${interval}`:'';
  host.hidden=!key;
  if(host.dataset.chartKey===key)return;
  host.dataset.chartKey=key;
  host.replaceChildren();
  if(!key)return;
  const container=document.createElement('div');
  container.className='tradingview-widget-container';
  const widget=document.createElement('div');
  widget.className='tradingview-widget-container__widget';
  const credit=document.createElement('div');
  credit.className='tradingview-widget-copyright';
  const link=document.createElement('a');
  link.href=`https://www.tradingview.com/symbols/${symbol.replace(':','-')}/`;
  link.target='_blank';
  link.rel='noopener noreferrer';
  link.textContent='Dados e gráfico por TradingView';
  credit.append(link);
  const script=document.createElement('script');
  script.src='https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js';
  script.async=true;
  script.textContent=JSON.stringify({
    autosize:true,symbol,interval,timezone:'America/Sao_Paulo',theme:'dark',style:'1',
    locale:'br',allow_symbol_change:false,hide_top_toolbar:true,hide_side_toolbar:true,
    hide_volume:true,save_image:false
  });
  script.addEventListener('error',()=>{
    if(host.dataset.chartKey!==key)return;
    CH.failedTradingViewKey=key;
    updateChart(S.state);
  });
  container.append(widget,credit,script);
  host.append(container);
}
function updateChart(state){
  const chart=state.chart||{};
  const reference=chart.reference||{},showingReference=CH.showUsdBrl===true;
  const daily=S.tf==='1d';
  const intraday=chart.intraday||{};
  const tvInterval=daily?'D':S.tf;
  const tvSymbol=!showingReference&&CH.failedTradingViewKey!==`${WDO_CONTINUOUS}/${tvInterval}`
    ?WDO_CONTINUOUS:null;
  const dailyFallback=!showingReference&&!daily&&!tvSymbol&&!intraday.candles?.length&&!!chart.candles?.length;
  if(CH.dailyFallback!==dailyFallback)CH.historyOffset=0;
  CH.dailyFallback=dailyFallback;
  CH.displayedDaily=showingReference||daily||CH.dailyFallback;
  for(const button of $$('#tfBtns [data-tf]')){
    const active=button.dataset.tf===(showingReference?'1d':S.tf);
    button.classList.toggle('active',active);
    button.setAttribute('aria-pressed',String(active));
    button.disabled=showingReference&&button.dataset.tf!=='1d';
    button.title=button.disabled?'A comparação USDBRLUSDT está disponível em 1D.':'';
  }
  const all=(showingReference?reference.candles:CH.displayedDaily?chart.candles:intraday.candles)||[];
  const size=CH.displayedDaily?20:all.length;
  const sliceEnd=Math.max(0,all.length-CH.historyOffset);
  const shown=all.slice(Math.max(0,sliceEnd-size),sliceEnd);
  const session=shown.at(-1)?.date||chart.expectedSession||'—';
  $('#chartTitle').textContent=showingReference?'USD/BRL':'WDO \u00b7 '+(chart.symbol||'WDOF27').replace(/^WDO/,'')+' (Mini-D\u00f3lar)';
  $('#chartStatus').textContent=showingReference?'REFERÊNCIA 24/7':chart.status==='closed'?'PREGÃO FECHADO':chart.status==='delayed'?'ÚLTIMO WDO DISPONÍVEL':'WDO AGUARDANDO BRAPI';
  $('#chartStatus').className='pill '+(showingReference?'a':chart.status==='closed'?'b':chart.status==='delayed'?'a':'r');
  const lastShown=shown.at(-1),candleSource=lastShown?.source||chart.source||'fonte não informada';
  $('#chartSourceNote').textContent=showingReference
    ?`${reference.source} · ${reference.symbol} · US$ / R$ · referência separada do WDO B3.`
    :`${candleSource} · ${chart.symbol||'WDO'} · ${lastShown?.date||'aguardando OHLC completo'} · ${chart.status==='closed'?'fechamento do último pregão':chart.status==='delayed'?'último fechamento atrasado':'fechamento não confirmado'}.`;
  $('#chartReference').hidden=!showingReference&&!reference.candles?.length;
  $('#chartReference').textContent=showingReference?'Mostrar WDO B3':'Comparar USDBRLUSDT';
  updateTradingView(tvSymbol,tvInterval);
  if(tvSymbol){
    const interval=daily?'1D':S.tf==='60'?'H1':'M'+S.tf;
    const detail=`${interval} · WDO1! contínuo · TradingView/B3 · dados com atraso de 15 min`;
    $('#chartTitle').textContent='WDO1! · Mini-Dólar';
    $('#chartStatus').textContent='B3 · ATRASO DE 15 MIN';
    $('#chartSourceNote').textContent=detail;
    $('#chartLegend').textContent=detail;
    $('#chartPrev').disabled=true;
    $('#chartFit').disabled=true;
    $('#chartNext').disabled=true;
    $('#chartEmpty').hidden=true;
    return;
  }
  $('#chartFit').disabled=!CH.chart;
  if(CH.dailyFallback){
    $('#chartStatus').textContent='EXIBINDO 1D';
    $('#chartSourceNote').textContent='A fonte ainda não retornou velas intradiárias. Exibindo o histórico diário do WDO.';
  }else if(!daily&&!showingReference){
    $('#chartStatus').textContent=shown.length?'WDO INTRADIÁRIO':'SEM VELAS INTRADIÁRIAS';
    $('#chartSourceNote').textContent=shown.length
      ? `${intraday.source} · ${intraday.symbol} · ${intraday.session}`
      : 'A fonte ainda não retornou velas por minuto deste contrato. Selecione 1D para ver os fechamentos.';
  }
  $('#chartPrev').disabled=!CH.chart||sliceEnd<=size;
  $('#chartNext').disabled=!CH.chart||CH.historyOffset===0;
  $('#chartEmpty').hidden=!!CH.chart&&shown.length>0;
  $('#chartEmpty').textContent=daily||showingReference?'Sem velas disponíveis.':'Aguardando velas reais de WDO. Histórico diário disponível em 1D.';
  if(!CH.chart)return;
  S.candles=shown.map(c=>({t:c.time,o:c.open,h:c.high,l:c.low,c:c.close}));
  CH.sessionStart=intraday.sessionStart;
  CH.chart.timeScale().applyOptions({timeVisible:!CH.displayedDaily});
  const seriesKey=`${session}|${S.tf}|${CH.displayedDaily}|${showingReference}|${CH.historyOffset}`;
  const changed=CH.seriesKey!==seriesKey;
  CH.seriesKey=seriesKey;
  chartSetData(aggregateCandles(CH.displayedDaily?'1d':S.tf),changed);
}
function renderState(state,initial=false){
  S.state=state;
  const parsed=parseServerTime(state.nowBrt);if(parsed!==null){S.serverMs=parsed;S.serverPerf=performance.now();}
  renderClock();renderHeader(state);renderBias(state.bias,state.agenda,state);renderPar(state.bias);
  renderPanorama(state);renderPrice(state);renderLevels(state);renderExtremosVtc(state);
  renderParams(state.params,state);renderSummary(state.preOpen,state);renderAgenda(state);renderTicker(state);
  renderTouches(state.touches,initial);checkLevels(state);updateChart(state);
  $('#footUpdated').textContent=state.updatedAt||'—';
}
async function pollState(initial=false){
  if(S.pollBusy)return;S.pollBusy=true;
  try{
    const response=await fetch('/api/state',{cache:'no-store'});if(!response.ok)throw new Error(`HTTP ${response.status}`);
    const state=await response.json();renderState(state,initial);setConnection(state.quotesError?'stale':'ok');
  }catch(error){
    setConnection('error');
    renderOutlook({side:'wait',reason:'Sem atualização do servidor.'});
    $('#chartStatus').textContent='SEM CONEXÃO';
    $('#chartStatus').className='pill a';
    if(initial)toast('danger','Sem conexão','Não foi possível carregar /api/state.');
  }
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
  $('#brapiApiKey').value='';
  $('#brapiKeyStatus').textContent=c.brapiApiKeyConfigured?'Chave cadastrada no servidor · campo vazio mantém a atual':'Não configurada';
  $('#waApi').value='';$('#waApi').placeholder=c.whatsappApiConfigured?'URL já configurada no servidor · vazio mantém a configuração':'https:// endereço da API (opcional)';
  $('#waDest').value='';$('#waDest').placeholder=c.whatsappDestinationConfigured?'Destino configurado no servidor — vazio mantém o atual':'5511999999999 ou ID do grupo';$('#waMaster').checked=!!c.whatsappEnabled;
  $('#vtcStress').value=parseFloat(c.vtcStress??10);$('#aproxPts').value=parseFloat(c.approachDistance??5);
  $('#deltaLow').value=parseFloat(c.vtcDeltaBaixa??.0045)*100;$('#deltaHigh').value=parseFloat(c.vtcDeltaAlta??.005)*100;
  $('#frp0').value=c.vtcFrp0Manual??'';
  const mp=c.manualParams||{},mv=mp.values||{};
  for(const [key,id] of Object.entries({DOLAnterior:'manualDOLAnterior',DXY0855:'manualDXY0855',TaxaDI:'manualTaxaDI',USDComercial:'manualUSDComercial',DiasDI:'manualDiasDI'}))$('#'+id).value=mv[key]??'';
  $('#manualParamsStatus').textContent=Object.keys(mv).length?`Sobrescritas manuais ativas \u00b7 preg\u00e3o ${mp.operacao||'atual'}`:'Sem sobrescritas manuais \u00b7 coleta autom\u00e1tica';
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
async function saveManualParams(clear=false){
  if(!S.authHeader){toast('warn','Acesso necess\u00e1rio','Entre na \u00e1rea protegida antes de alterar par\u00e2metros.');return;}
  const values={};
  for(const [key,id] of Object.entries({DOLAnterior:'manualDOLAnterior',DXY0855:'manualDXY0855',TaxaDI:'manualTaxaDI',USDComercial:'manualUSDComercial',DiasDI:'manualDiasDI'})){
    const raw=clear?'':$('#'+id).value.trim();values[key]=raw===''?null:Number(raw);
    if(values[key]!==null&&!Number.isFinite(values[key])){toast('warn','Valor inv\u00e1lido',`Confira ${key}.`);return;}
  }
  const button=clear?$('#btnClearManualParams'):$('#btnSaveManualParams');button.disabled=true;
  try{
    const response=await apiFetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({manualParams:{values}})});
    const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||`HTTP ${response.status}`);
    S.config=result.config||S.config;applyConfigToForm();await pollState(false);
    toast('success',clear?'Par\u00e2metros autom\u00e1ticos restaurados':'Par\u00e2metros manuais salvos',clear?'As fontes autom\u00e1ticas voltaram a alimentar o painel.':'N\u00edveis e par\u00e2metros foram recalculados com os valores informados.');
  }catch(error){toast('danger','Falha nos par\u00e2metros',error.message);}
  finally{button.disabled=false;}
}
async function saveBrapiKey(){
  if(!S.authHeader){toast('warn','Acesso necessário','Entre na área administrativa.');return;}
  const input=$('#brapiApiKey'),value=input.value.trim();
  if(!value){toast('warn','Chave necessária','Cole a nova chave da brapi.dev.');return;}
  const button=$('#btnSaveBrapiKey');button.disabled=true;
  try{
    const response=await apiFetch('/api/config/brapi-key',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({apiKey:value})});
    const result=await response.json();
    if(!response.ok||!result.ok)throw new Error(result.error||('HTTP '+response.status));
    input.value='';
    $('#brapiKeyStatus').textContent='Chave cadastrada no servidor';
    S.config.brapiApiKeyConfigured=true;
    toast('success','Chave BRAPI salva','Credencial armazenada no servidor; nenhum valor foi retornado.');
  }catch(error){toast('danger','Falha ao salvar BRAPI',error.message);}
  finally{button.disabled=false;}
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
  const cockpitButton=$('#btnCockpit');
  const cockpitSupported=()=>window.matchMedia('(min-width:1600px) and (min-height:850px)').matches;
  if(cockpitSupported())document.body.classList.add('cockpit');
  const requestedSection=document.getElementById(location.hash.slice(1));
  if(requestedSection&&getComputedStyle(requestedSection).display==='none'){
    document.body.classList.remove('cockpit');
    cockpitButton?.setAttribute('aria-pressed','false');
    if(cockpitButton)cockpitButton.textContent='Completo';
    requestAnimationFrame(()=>requestedSection.scrollIntoView({block:'start'}));
  }
  if(cockpitButton)cockpitButton.addEventListener('click',()=>{
    if(!cockpitSupported()){toast('info','Cockpit Full HD','O modo compacto fica disponível em monitores Full HD.');return;}
    const active=document.body.classList.toggle('cockpit');
    if(active)$$('[data-spy]').forEach(a=>a.classList.toggle('active',a.dataset.spy==='operacao'));
    cockpitButton.setAttribute('aria-pressed',String(active));
    cockpitButton.textContent=active?'Cockpit':'Completo';
    window.dispatchEvent(new Event('resize'));
  });
  const revealHiddenSection=event=>{
    const link=event.target.closest('a[data-spy]');if(!link)return;
    const target=document.querySelector(link.getAttribute('href'));if(!target||getComputedStyle(target).display!=='none')return;
    event.preventDefault();document.body.classList.remove('cockpit');
    if(cockpitButton){cockpitButton.setAttribute('aria-pressed','false');cockpitButton.textContent='Completo';}
    history.replaceState(null,'',link.getAttribute('href'));
    requestAnimationFrame(()=>target.scrollIntoView({behavior:'smooth',block:'start'}));
    window.dispatchEvent(new Event('resize'));
  };
  $('#side')?.addEventListener('click',revealHiddenSection);
  $('#bnav')?.addEventListener('click',revealHiddenSection);
  const syncResponsiveMode=()=>{
    if(!cockpitSupported()&&document.body.classList.contains('cockpit')){
      document.body.classList.remove('cockpit');
      if(cockpitButton){cockpitButton.setAttribute('aria-pressed','false');cockpitButton.textContent='Completo';}
    }
  };
  window.addEventListener('resize',syncResponsiveMode,{passive:true});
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
  $('#btnSaveBrapiKey').addEventListener('click',saveBrapiKey);
  $('#brapiApiKey').addEventListener('keydown',e=>{if(e.key==='Enter')saveBrapiKey();});
  $('#btnSaveCfg').addEventListener('click',()=>saveConfig());$('#btnTestWa').addEventListener('click',testWhatsApp);$('#btnSaveManualParams').addEventListener('click',()=>saveManualParams(false));$('#btnClearManualParams').addEventListener('click',()=>saveManualParams(true));
  $('#btnOuvir').addEventListener('click',function(){
    if(!('speechSynthesis' in window)){toast('warn','Sem suporte a voz','Este navegador não oferece síntese de voz.');return;}
    if(S.speaking){speechSynthesis.cancel();S.speaking=false;this.querySelector('use').setAttribute('href','#i-play');this.querySelector('span').textContent='Ouvir resumo';return;}
    const text=$('#resumoText').textContent,utterance=new SpeechSynthesisUtterance(text);utterance.lang='pt-BR';utterance.rate=1.02;
    const voice=speechSynthesis.getVoices().find(v=>v.lang?.toLowerCase().startsWith('pt-br'))||speechSynthesis.getVoices().find(v=>v.lang?.toLowerCase().startsWith('pt'));
    if(voice)utterance.voice=voice;S.speaking=true;this.querySelector('use').setAttribute('href','#i-stop');this.querySelector('span').textContent='Parar';
    utterance.onend=utterance.onerror=()=>{S.speaking=false;this.querySelector('use').setAttribute('href','#i-play');this.querySelector('span').textContent='Ouvir resumo';};speechSynthesis.speak(utterance);
  });
  $('#btnCopiarResumo').addEventListener('click',()=>copyText($('#resumoText').textContent,'Resumo pronto para colar.'));
  $('#btnCopyParams').addEventListener('click',()=>copyText(buildParamsClipboard(),'Par\u00e2metros di\u00e1rios copiados.'));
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
    const spy=new IntersectionObserver(entries=>{
      if(document.body.classList.contains('cockpit')){
        $$('[data-spy]').forEach(a=>a.classList.toggle('active',a.dataset.spy==='operacao'));return;
      }
      entries.forEach(e=>{if(e.isIntersecting)$$('[data-spy]').forEach(a=>a.classList.toggle('active',a.dataset.spy===e.target.id));});
    },{rootMargin:'-40% 0px -55% 0px'});
    ids.forEach(id=>{const el=document.getElementById(id);if(el)spy.observe(el);});
    const bias=$('#biasCard');
    if(bias){const op=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting)$$('[data-spy]').forEach(a=>a.classList.toggle('active',a.dataset.spy==='operacao'));}),{rootMargin:'-30% 0px -60% 0px'});op.observe(bias);}
  }else cards.forEach(c=>c.classList.add('in'));
}
function renderTicker(state){
  const track=$('#tickerTrack');if(!track)return;
  const signals=state.bias?.signals||[],params=state.params||{},items=params.items||[];
  const map={dxy:'DXY',eur:'EUR/USD',jpy:'USD/JPY',mxn:'USD/MXN',brent:'Brent',vix:'VIX',es:'S&P Futuro',nq:'Nasdaq Futuro'};
  const defs=[['WDO','wdo'],['DOL D-1','dol'],['DI','di'],['DXY','dxy'],['EUR/USD','eur'],['USD/MXN','mxn'],['USD/JPY','jpy'],['ES','es'],['NQ','nq'],['VIX','vix'],['CDI','cdi'],['PTAX','ptax']];
  const value=id=>{
    if(id==='wdo'){const ref=priceReference(state);return Number.isFinite(ref.value)?number(ref.value,2)+(ref.mode==='live'?' AO VIVO': ' FECH.'):'—';}
    if(id==='dol'){const item=state.marketReferences?.dol;return item?number(item.value,2)+' · '+item.observedAt:'Indisponível';}
    if(id==='di'){const item=items.find(x=>x.key==='TaxaDI');return Number.isFinite(parseFloat(item?.value))?number(item.value,2)+'% · REF.':'Indisponível';}
    if(id==='ptax'){const item=state.marketReferences?.ptax;return item?number(item.value/1000,4)+' · REF.':'Indisponível';}
    const signal=findSignal(signals,map[id]||id);
    if(signal){
      const price=parseFloat(signal.price),change=parseFloat(signal.change);
      const priceText=Number.isFinite(price)?number(price,price<10?4:price<100?3:2):'';
      const changeText=Number.isFinite(change)?(signal.kind==='bp'?signed(change,0,' bp'):signed(change,2)):'';
      if(!priceText&&!changeText)return 'Indisponível';
      const observed=parseUtc(signal.observedAt);
      const suffix=signal.stale===true?(finite(observed)?`ÚLT. ${fmtDate(observed)} ${fmtHM(observed)}`:'ÚLTIMO DADO'):'';
      return [priceText,changeText,suffix].filter(Boolean).join(' · ');
    }
    const rates=state.agenda?.jurosBrasil;
    if(id==='cdi')return rates?.ok&&Number.isFinite(parseFloat(rates.cdiAnual))?number(rates.cdiAnual,2)+'%':'—';
    return '—';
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
  setupInteractions();setupScroll();renderAlerts();
  try{initChart();}catch(error){
    CH.chart=null;
    $('#chartEmpty').textContent='O componente do gráfico está indisponível.';
    console.error(error);
  }
  $('#alertBadge').textContent='';$('#scoreVal').textContent='—';$('#estPrice').textContent='—';
  await pollState(true);window.setInterval(()=>pollState(false),5000);window.setInterval(tick,1000);renderClock();
}
boot().catch(error=>{console.error('CHARRAL boot:',error);setConnection('error');});
})();
