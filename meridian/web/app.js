'use strict';
const $ = (s, parent = document) => parent.querySelector(s);
const all = (s, parent = document) => [...parent.querySelectorAll(s)];
const modal = $('#modal');
const escapeHTML = s => String(s ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c]);
const e = escapeHTML;
const icons = {
  performance:'M3 3v17h18M6 15l5-6 4 3 6-8',
  scenario:'M5 3v18M12 3v18M19 3v18M2 8h6m1 8h6m1-9h6',
  overview:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  accounts:'M2 9h20L12 3 2 9zm2 11h16M6 12v5m6-5v5m6-5v5',
  history:'M3 4v6h6M3 10a9 9 0 1 1 2 8M12 7v6l4 2',
  finn:'M12 2Q13 11 22 12Q13 13 12 22Q11 13 2 12Q11 11 12 2ZM20 2v5m-2.5-2.5h5',
  import:'M12 16V3m-5 5 5-5 5 5M4 14v6h16v-6',
  new:'M12 4v16M4 12h16', arrow:'M4 12h16m-6-6 6 6-6 6',
  wallet:'M20 8H5a2 2 0 0 1 0-4h13v4M3 6v12q0 2 2 2h15V8m0 4h-6v4h6'
};
const icon = name => `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="${icons[name]}"/></svg>`;
all('nav button,header button').forEach(b => b.insertAdjacentHTML('afterbegin', icon(b.dataset.go || b.dataset.act)));
const money = n => n == null ? 'Unknown' : (Number(n)/100).toLocaleString('en-US',{style:'currency',currency:'USD'});
const sign = n => (n>0?'+':'') + money(n);
const pct = n => n == null ? 'N/A' : Number(n).toFixed(2).replace(/\.?0+$/, '') + '%';
const pretty = (iso, year=true) => new Date(iso.slice(0,10)+'T12:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric',year:year?'numeric':undefined});
const when = x => x.date || x.saved.slice(0,10);
const today = () => { const d=new Date(); return new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,10); };
const bar = (n, scale=1) => `<div class="track"><span style="width:${Math.min(100,Number(n||0)*scale)}%"></span></div>`;
const badge = (value) => value == null ? '<span class="badge">Unknown</span>' : value
    ? '<span class="badge warn">Review</span>' : '<span class="badge good">Within limit</span>';
const columns = (labels, body) => `<div class="table"><table><thead><tr>${labels.map(l=>'<th>'+l+'</th>').join('')}</tr></thead><tbody>${body}</tbody></table></div>`;
let state = {rows:[], page:'overview', idx:-1, demo:false, view:'combined', token:null};
let csv = '';
let sectorNames=[];
const sectorsBySymbol=new Map();
const active = () => state.live && state.page!=='history' ? state.sync?.preview : state.rows[state.idx];

async function api(url, data, method='POST'){
  const options = data === undefined ? {} : {method, headers:{'Content-Type':'application/json','X-Meridian':state.token},body:JSON.stringify(data)};
  const resp = await fetch('/api/' + url, options);
  const result = await resp.json();
  if(!resp.ok) throw Error(result.error || 'Request failed.');
  return result;
}

function notify(text='', error=false){
  $('#message').textContent = text;
  $('#message').className = error ? 'error' : '';
}

async function refreshRows(showDemo=false, selected=null){
  const result = await api('snapshots');
  state.token = result.token;
  sectorNames=Object.keys(result.sectorGroups);
  sectorsBySymbol.clear();
  for(const [sector, symbols] of Object.entries(result.sectorGroups)){
    for(const symbol of symbols.split(' ')){
      sectorsBySymbol.set(symbol,{name:sector,source:'Suggested from offline list'});
    }
  }
  // History is oldest first. Rebuild on every load so edits and deletions take effect.
  for(const row of showDemo?[]:result.rows){
    for(const account of row.accounts){
      for(const p of account.positions){
        if(p.kind==='stock'&&sectorNames.includes(p.sector)){
          sectorsBySymbol.set(p.ticker.replace('-', '.'),{name:p.sector,source:'From your saved snapshots'});
        }
      }
    }
  }
  state.demo = showDemo;
  state.rows = showDemo ? (await api('demo')).rows : result.rows;
  state.idx = selected ? state.rows.findIndex(s=>s.id===selected) : state.rows.length-1;
  if(state.idx<0) state.idx=state.rows.length-1;
}
async function load(showDemo=false, selected=null, keepPage=false){
  await refreshRows(showDemo, selected);
  if(state.sync) state.sync=await api('sync');
  state.live = false;
  if(!keepPage) state.page='overview';
  state.view='combined';
  draw();
}

function chart(rows){
  if(!rows.length) return '<div class="note">Save your first snapshot to start tracking changes.</div>';
  if(rows.length<2) return '<div class="note">Save another snapshot to see balance changes over time.</div>';
  const vals = rows.map(s=>s.report.assets/100);
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const span = hi-lo || Math.max(hi*.04,10);
  const low = Math.max(0,lo-span*.14), high=hi+span*.15;
  const x = i=> 78 + i/(rows.length-1)*534;
  const y = v=> 12+(high-v)/(high-low)*129;
  const path = vals.map((v,i)=>(i?'L':'M')+x(i)+' '+y(v)).join(' ');
  const grid = [0,1,2,3].map(i=>{
    const v=low+(high-low)*i/3, h=y(v);
    return `<path d="M78 ${h} H612" stroke="#e1e9eb" stroke-dasharray="4 4"/>
       <text x="65" y="${h+4}" text-anchor="end">${v.toLocaleString('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0,notation:v>99999?'compact':'standard'})}</text>`;
  }).join('');
  const labels=rows.map((s,i)=>i===0 || i===rows.length-1 || (i%Math.ceil(rows.length/5)===0 && x(rows.length-1)-x(i)>98)
    ? `<text x="${x(i)}" y="173" text-anchor="${i===rows.length-1?'end':'middle'}">${pretty(when(s),false)}</text>` : '').join('');
  const dots=rows.map((s,i)=>`<circle cx="${x(i)}" cy="${y(vals[i])}" r="${i===rows.length-1?5:3}" fill="#078472" stroke="white" stroke-width="1.6"><title>${pretty(when(s))} · ${money(s.report.assets)}</title></circle>`).join('');
  return `<svg viewBox="0 0 624 186" role="img" aria-label="Balance by snapshot, ordered by date. Full values in History." font-size="13" fill="#597480">
    <defs><linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#24b797" stop-opacity=".27"/><stop offset="1" stop-color="#24b797" stop-opacity="0"/></linearGradient></defs>
    ${grid}<path d="${path} L612 148 L78 148 Z" fill="url(#shade)"/>
    <path d="${path}" stroke="#078472" stroke-width="3" fill="none" stroke-linejoin="round"/>${dots}${labels}</svg>`;
}

function summary(s){
  const r=s.report;
  const live=s.origin==='sync', saved=live?state.rows:state.rows.slice(0,state.idx+1);
  return `<article class="panel hero"><div class="between wrap"><h2>Tracked assets</h2>
  <button class="link" data-go="performance">View performance ${icon('arrow')}</button></div>
  <div class="balance">${money(r.assets)}</div>
  <div class="muted">${live?'Synced holdings · Chart shows saved history only':r.delta===null?'First recorded balance':`<span class="change ${r.delta<0?'neg':''}">${sign(r.delta)}</span> since ${pretty(when(state.rows[state.idx-1]))} · includes cash flows`}</div>
  <div class="graph">${chart(saved)}</div>
  <div class="totals"><div><small>Invested</small><strong>${money(r.invested)}</strong></div>
  <div><small>Uninvested cash</small><strong>${money(r.cash)}</strong></div>
  <div><small>Buying power¹</small><strong>${money(r.power)}</strong></div></div>
  <div class="caption">¹ Buying power is excluded.${r.cashPartial?' Some cash balances are unknown.':''}</div></article>`;
}
function finn(s){
  const r=s.report;
  return `<article class="panel finn"><div class="row">${icon('finn')} FINN REVIEW</div>
  <h2>${e(r.title)}</h2>
  <p>${r.flagged} ${r.flagged===1?'company exceeds':'companies exceed'} your ${pct(s.limit)} threshold based on known holdings. ${r.companyCoverage===null?'':pct(r.companyCoverage)+' of investments mapped to companies.'}</p>
  <div class="next"><b>Next check</b><p>${e(r.action)}</p></div>
  <button data-go="finn">Ask FINN ${icon('arrow')}</button></article>`;
}
function exposure(s){
  const r=s.report, mode=state.view;
  const tabs=['combined','direct','sectors'].map(k=>`<button data-view="${k}" class="${k===mode?'active':''}" aria-pressed="${k===mode}">${k[0].toUpperCase()+k.slice(1)}</button>`).join('');
  const combined=mode==='combined', sector=mode==='sectors';
  const list=sector ? r.sectors : [...r.companies].filter(c=>combined||c.directCents).sort((a,b)=>b[mode]-a[mode]);
  const rows=list.map(c=>{
    const share=sector?c.pct:c[mode], partial=combined&&c.partial;
    const amount=sector?c.cents:c[mode+'Cents'];
    const flag=combined?c.alert:c.directAlert;
    const prefix=partial?'≥ ':'';
    return `<tr><td><b>${e(c.name)}</b></td><td>${prefix}${money(amount)}</td><td><div class="barrow">${bar(share)}<b>${prefix}${pct(share)}</b></div></td>${sector?'':'<td>'+badge(flag)+'</td>'}</tr>`;
  }).join('');
  return `<article class="panel"><div class="between wrap"><h2>Exposure</h2><div class="tabs">${tabs}</div></div>
  <div class="sub">${sector?'Mapped sector weights':combined?'Direct shares plus known fund holdings':'Shares held outside funds'} · % of invested assets</div>
  ${rows?columns(sector?['Sector','Amount','Share']:['Company','Amount','Share','Status'],rows):'<p class="note">No data for this view yet.</p>'}
  <p class="caption">${sector?'Missing sector weights remain unassigned.':'Review above '+pct(s.limit)+', using unrounded values. '+(combined?'≥ indicates a lower bound.':'')} Cash is excluded.</p></article>`;
}
function coverage(s){
  return `<article class="panel"><h2>Coverage</h2><div class="coverage">${['Company','Sector'].map((item,i)=>{
    const v=i?s.report.sectorCoverage:s.report.companyCoverage;
    return `<div><div class="between"><span>${item}</span><b>${pct(v)}</b></div>${bar(v)}</div>`;
  }).join('')}</div><p class="caption">Share of invested dollars assigned to known companies and sectors.</p></article>`;
}
function accountList(s,full=false){
  return `<article class="panel"><div class="between"><h2>Accounts</h2>${full?'':'<button class="link" data-go="accounts">Details '+icon('arrow')+'</button>'}</div>
  ${s.accounts.map(a=>{
    const total=a.positions.reduce((n,p)=>n+p.value,a.cash||0);
    return `<div class="acct"><div class="row"><span class="tile">${icon('wallet')}</span><div><b>${e(a.name)}</b><div class="sub">${e(a.type)}</div></div></div><strong>${money(total)}</strong></div>
    ${full?`<p class="caption">Uninvested cash ${money(a.cash)} · Buying power ${money(a.power)} (excluded)</p>
      ${columns(['Holding','Type','Market value'],a.positions.map(p=>`<tr><td>${e(p.ticker||'Unknown fund')}</td><td>${e(p.kind)} ${e(p.sector)}</td><td>${money(p.value)}</td></tr>`).join(''))}
      ${a.positions.filter(p=>p.kind==='fund').map(p=>`<div class="detail"><b>${e(p.ticker||'Unknown fund')} breakdown</b><div class="sub">Source: ${e(p.source||'Unknown')} · As of ${e(p.asOf||'unknown')}</div>
        ${['weights','sectors'].map((k,i)=>`<p class="caption">${i?'Sectors':'Companies'} · ${Object.entries(p[k]).map(([name,v])=>e(name)+' '+pct(v)).join(' · ')||'Unknown'}</p>`).join('')}</div>`).join('')}`:''}`;
  }).join('')}</article>`;
}
function fullReview(s){
  const r=s.report;
  return `<div class="grid"><div class="stack"><article class="panel">
    <h2>${e(r.title)}</h2>
    <p class="caption">FINN uses local calculations and the values you supplied. Flags are for review only.</p>
    <div class="detail"><h3>What changed</h3>
    ${r.delta==null?'<p class="caption">Save another snapshot to compare balances.</p>':
     `<p class="caption">Since ${pretty(when(state.rows[state.idx-1]))}, tracked assets changed by ${sign(r.delta)}. Net deposits &amp; withdrawals: ${s.flow==null?'unknown':sign(s.flow)}.</p>
      <p class="caption">${r.residual==null?'Insufficient information to reconcile the change.':'After removing external flows: '+sign(r.residual)+'.'} This is a balance comparison. No return is estimated.</p>`}</div>
    <div class="detail"><h3>Next check</h3><p>${e(r.action)}</p></div>
    ${r.issues.length>1?'<div class="detail"><h3>Other missing or dated inputs</h3><ul>'+r.issues.slice(1).map(x=>'<li>'+e(x)+'</li>').join('')+'</ul></div>':''}
    <div class="detail"><h3>How to read the numbers</h3><p class="caption">Assets = investments + uninvested cash. Combined exposure = direct dollars + each fund's value × its company weight. Both views divide by total investments. GOOG and GOOGL share one Alphabet total.</p></div>
    </article>${exposure(s)}</div><div class="stack">${coverage(s)}${accountList(s)}</div></div>`;
}
function history(){
  return `<article class="panel"><h2>Saved snapshots</h2><p class="caption">Newest valuation first. Legacy exports use the original save date when valuation is unknown.</p>
  ${columns(['Valuation','Type','Invested','Tracked assets','Change',''],state.rows.map((s,i)=>`<tr class="${state.idx===i?'chosen':''}">
  <td><b>${pretty(when(s))}</b><div class="sub">#${s.id} · ${s.date?'Valued':'Saved'}</div></td>
  <td>${snapshotType(s)}</td><td>${money(s.report.invested)}</td>
  <td>${money(s.report.assets)}</td><td>${s.report.delta===null?'—':sign(s.report.delta)}</td>
  <td><button data-open="${i}">View</button> ${state.demo?'':'<button data-edit="'+i+'">Edit</button>'}</td></tr>`).reverse().join(''))}</article>`;
}
function draw(){
  const s=active(), page=state.page;
  if(state.sync) drawSyncBar();
  $('[data-act="scenario"]').disabled=!s;
  const titles={overview:'Portfolio overview',performance:'Performance',accounts:'Accounts',history:'History',finn:'FINN'};
  $('#heading').textContent=titles[page];
  document.title=titles[page]+' · Meridian';
  all('nav button').forEach(b=>b.classList.toggle('active',b.dataset.go===page));
  $('#demo').hidden=!state.demo;
  $('#demo').innerHTML=state.demo?'<span><b>Example portfolio</b> · Fictional data, never saved</span><button data-act="exit">Exit example</button>':'';
  $('#dateline').innerHTML=page==='performance'?'Market value from saved snapshots · USD':s?.origin==='sync' ? 'SnapTrade · '+s.accounts.length+' account'+(s.accounts.length===1?'':'s')+' · Latest sync' :
  s ? `${s.date?'Valued':'Saved'} ${pretty(when(s))} · ${s.accounts.length} account${s.accounts.length===1?'':'s'}
  ${s.report.age>=14?'<span class="badge warn">Update due</span>':''}
  ${!state.demo&&page!=='history'?'<button class="link edit-current" data-edit="'+state.idx+'">Edit snapshot</button>':''}
  ${state.idx<state.rows.length-1?'<button class="link" data-act="latest">Return to latest</button>':''}` : 'Private, local portfolio tracking';
  if(page==='performance'){drawPerformance();return;}
  if(page==='finn'&&!s){emptyFinn();return;}
  if(!s){
    if(page==='history'&&state.sync?.preview){
      $('#content').innerHTML='<article class="panel"><h2>No saved snapshots yet</h2><p class="caption">Open synced holdings and choose Save snapshot to start a history.</p></article>';
      return;
    }
    $('#content').innerHTML=`<article class="panel empty"><span class="tile">${icon('overview')}</span><h2>Start with your first snapshot</h2>
    <p>Enter your accounts and holdings or import a Holdings CSV. Your history stays on this computer.</p><button data-act="demo">Explore a fictional portfolio ${icon('arrow')}</button></article>`;
    return;
  }
  const source=s.origin==='sync'?'<p class="caption">Read-only SnapTrade data. Check broker timestamps in Sync settings.</p>':`<p class="caption">Saved ${e(s.saved)}${s.imported?' · Stored in SQLite '+e(s.imported)+' UTC':''}</p>`;
  if(page==='finn'){drawFinn(s,source);return;}
  $('#content').innerHTML= page==='history'?history():page==='accounts'?accountList(s,true)+source:
    `<div class="stack"><div class="grid">${summary(s)}${finn(s)}</div>
    <div class="grid">${exposure(s)}<div class="stack">${accountList(s)}${coverage(s)}</div></div></div>`;
}
const amount = n => n==null?'':(n/100).toFixed(2);
const helpText={
  date:'The day these balances were measured. Use the same date for every account in this snapshot.',
  limit:'Meridian flags a company when its share of invested dollars exceeds this percentage. This never triggers a trade.',
  flow:'Deposits minus withdrawals since the last snapshot. A $100 deposit and $30 withdrawal means 70. Use a negative amount for a net withdrawal. Exclude transfers between your accounts.',
  cash:'Money you own that is sitting in the account outside your investments. Count it once. Enter 0 if you have none, or leave blank if unknown.',
  power:'The amount your broker lets you spend. It may overlap with cash or include borrowing. Meridian never adds this field to assets.',
  ticker:'The short code your broker uses for an investment, such as NVDA for NVIDIA or FZROX for a mutual fund.',
  value:'Enter the total value of this holding on the valuation date. For example, 5 shares worth $150 each have a market value of $750.',
  sector:'A broad business category. Check the suggestion or choose a sector. Meridian remembers your choice when you save. If unsure, choose Unknown.',
  asOf:'The date covered by the fund disclosure. This can be earlier than your snapshot date.',
  source:'Where you found the breakdown, such as the name of a fund fact sheet. Meridian does not open links.'
};
let fieldId=0;
function field(label,key,control){
  const id='field-'+(++fieldId);
  const help=helpText[key];
  const info=help?`<button class="info" type="button" aria-label="About ${e(label)}" aria-describedby="${id}-tip">i</button>
    <span class="tip" id="${id}-tip" role="tooltip" hidden>${e(help)}</span>`:'';
  return `<div class="form-field"><div class="field-title"><label for="${id}">${e(label)}</label>${info}</div>
    ${control(`id="${id}" ${help?'aria-describedby="'+id+'-tip"':''}`)}</div>`;
}
const input = (label,key,value='',hint='',extra='') => field(label,key,attrs=>`<input ${attrs} name="${key}" value="${e(value)}" placeholder="${e(hint)}" ${extra}>`);
const monetary = (label,key,value,hint='Unknown')=>input(label,key,amount(value),hint,'inputmode="decimal"');
// A single visible tip, clamped to the form so it also works in narrow dialogs.
function clearHelp(){
  for(const tip of all('.tip:not([hidden])',modal)) tip.hidden=true;
}
function showHelp(button){
  clearHelp();
  const tip=button.nextElementSibling;
  tip.hidden=false;
  const anchor=button.getBoundingClientRect(), bounds=modal.getBoundingClientRect();
  const x=Math.max(bounds.left+8,Math.min(anchor.x-24,bounds.right-tip.offsetWidth-8));
  const y=anchor.bottom+tip.offsetHeight+10<bounds.bottom?anchor.bottom+6:anchor.top-tip.offsetHeight-6;
  tip.style.left=x+'px';
  tip.style.top=Math.max(bounds.top+4,y)+'px';
}
for(const event of ['focusin','pointerover','click']){
  modal.addEventListener(event,evt=>{
    if(evt.target.matches('.info')) showHelp(evt.target);
    else if(event!=='pointerover') clearHelp();
  });
}
modal.addEventListener('pointerout',evt=>{
  if(evt.target.matches('.info')&&evt.pointerType==='mouse'&&evt.target!==document.activeElement) clearHelp();
});
modal.addEventListener('focusout',clearHelp);
modal.addEventListener('scroll',clearHelp,true);
window.addEventListener('resize',clearHelp);
modal.addEventListener('cancel',evt=>{
  if($('.tip:not([hidden])',modal)){ evt.preventDefault(); clearHelp(); }
});
function weightText(map){
  return Object.entries(map||{}).map(([k,v])=>k+' '+v).join('\n');
}
function sectorField(current=''){
  const names=current&&!sectorNames.includes(current)?[...sectorNames,current]:sectorNames;
  return field('Sector','sector',attrs=>`<select ${attrs} name="sector">
    <option value="">Unknown</option>
    ${names.map(s=>`<option ${current===s?'selected':''} value="${e(s)}">${e(s)}</option>`).join('')}
  </select>`);
}

function updateSymbol(area,fillMissing=false){
  const input=$('[name=ticker]',area);
  const code=input.value.trim().toUpperCase();
  const stock=$('[name=kind]',area).value==='stock';
  const name=stock?'Stock symbol (ticker)':'Fund symbol (ticker)';
  const label=input.closest('.form-field');
  $('label',label).textContent=name;
  $('.info',label).setAttribute('aria-label','About '+name);
  input.placeholder=stock?'e.g. NVDA':'e.g. FZROX';
  if(!stock||(!fillMissing&&area.dataset.symbol===code)) return;
  area.dataset.symbol=code;
  const suggestion=sectorsBySymbol.get(code.replace('-', '.'));
  $('[name=sector]',area).value=suggestion?.name||'';
  $('.sector-status',area).textContent=code?(suggestion?.source||'Choose a sector if known'):'';
}

function positionForm(p={}){
  const fund=p.kind==='fund';
  return `<div class="position" data-symbol="${e(fund?'':p.ticker||'')}">
    <div class="fields first">
      <label>Holding type<select name="kind"><option value="stock">Stock</option><option value="fund" ${fund?'selected':''}>Fund / ETF</option></select></label>
      ${input(fund?'Fund symbol (ticker)':'Stock symbol (ticker)','ticker',p.ticker,fund?'e.g. FZROX':'e.g. NVDA','maxlength="24" autocapitalize="characters" spellcheck="false"')}
      ${monetary('Current market value ($)','value',p.value,'0.00')}
      <div class="stock" ${fund?'hidden':''}>${sectorField(p.sector)}</div>
      <button type="button" class="remove" data-act="remove-position" aria-label="Remove position">Remove</button>
    </div>
    <div class="sector-status sub" aria-live="polite" ${fund?'hidden':''}></div>
    <details class="fund" ${fund?'':'hidden'}>
      <summary>Fund breakdown &amp; sources (optional)</summary>
      <p class="caption">Enter one name and percentage per line. Blank means unknown. Use the same disclosure date for both lists.</p>
      <div class="fields">
      <label>Company weights (%)<textarea name="weights" rows="3" placeholder="NVDA 5&#10;GOOGL 3">${e(weightText(p.weights))}</textarea></label>
      <label>Sector weights (%)<textarea name="sectors" rows="3" placeholder="Information Technology 30&#10;Health Care 15">${e(weightText(p.sectors))}</textarea></label>
      ${input('Disclosure source','source',p.source,'Fund fact sheet')}${input('As of','asOf',p.asOf,'','type="date" max="'+today()+'"')}
      </div>
      </details></div>`;
}
function accountForm(a={}){
  return `<section class="panel edit-account">
    <div class="between"><h3>Account</h3><button type="button" class="remove" data-act="remove-account">Remove account</button></div>
    <div class="fields four">${input('Account name','name',a.name,'e.g. Personal')}
    ${input('Type','type',a.type || 'Brokerage','e.g. Roth IRA')}
    ${monetary('Uninvested cash ($)','cash',a.cash)}${monetary('Buying power (optional)','power',a.power,'Optional')}</div>
    <div class="positions">${(a.positions||[{}]).map(positionForm).join('')}</div>
    <button class="add" type="button" data-act="add-position">+ Add holding</button>
    </section>`;
}
function showDialog(title, body, buttons, editing=null){
  modal.editing=editing;
  modal.className='';
  const remove = editing?'<button type="button" class="delete" data-act="delete">Delete snapshot</button>':'';
  modal.innerHTML=`<form><div class="dialogtop between"><h2 id="modal-title">${title}</h2>
    <button type="button" data-act="close" aria-label="Close">✕</button></div>
    <div class="pad">${body}</div>
    <div class="end"><div class="error" role="alert"></div>${remove}<button type="button" data-act="close">Cancel</button>${buttons}</div></form>`;
  modal.showModal();
  modal.scrollTop=0;
}
function editor(editing=null){
  const old=state.demo?null:(editing||active());
  const banner=editing?'Editing snapshot #'+editing.id+' · '+pretty(when(old))+' · '+money(old.report.assets)+'. Changes replace this record.'+
      (editing.origin==='automatic'?' Saving marks this as a manual edit.':'')+
      (!editing.date?' Leave the valuation date blank if unknown.':'')
    : old?.origin==='sync'?syncDraftNote(old):old?'Copied from '+pretty(when(old))+'. Update all values before saving. Original records stay unchanged.':'';
  showDialog(editing?'Edit snapshot':'New snapshot',`
    ${banner?'<p class="note">'+banner+'</p>':''}
    <div class="fields snapshot-basics">${input('Valuation date','date',editing?editing.date:old?.origin==='sync'?old.date:today(),'','type="date" '+(editing&&!editing.date?'':'required ')+'max="'+today()+'"')}
      ${old?'<div class="draft-total"><small>Starting value</small><b>'+money(old.report.assets)+'</b></div>':''}</div>
    <details class="advanced"><summary>Deposits, withdrawals &amp; review threshold (optional)</summary>
    <div class="fields">
      ${input('Review above (%)','limit',old?.limit||'2','','required inputmode="decimal"')}
      ${input('Net deposits & withdrawals ($)','flow',amount(editing?.flow),'Unknown')}</div>
    <p class="caption">Enter deposits minus withdrawals since your last snapshot. Exclude transfers between your own accounts.</p>
    </details>
    ${editing?'<label class="flow-confirm" hidden><input type="checkbox" name="confirmFlow"> I checked the flow for the current comparison dates.</label>':''}
    ${old?.origin==='sync'?'<details class="review-accounts"><summary>Review or change '+old.accounts.length+' synced account'+(old.accounts.length===1?'':'s')+'</summary>':''}
    <div id="accounts">${(old?.accounts||[{}]).map(accountForm).join('')}</div>
    <button type="button" data-act="add-account">+ Add account</button>${old?.origin==='sync'?'</details>':''}<div id="estimate"></div>`,
    '<button type="button" data-act="estimate">Preview</button><button class="primary" type="submit">'+(editing?'Save changes':'Save snapshot')+'</button>',editing);
  if(editing) showFlowCheck();
  else if(old){
    // Suggest missing sectors in the new draft without changing the historical snapshot.
    for(const area of all('.position',modal)){
      if(!$('[name=sector]',area).value) updateSymbol(area,true);
    }
  }
}
function showFlowCheck(){
  const old=modal.editing;
  const i=state.rows.indexOf(old);
  const previous=i>0?state.rows[i-1].id:null;
  const changed=previous!==old.previousId||$('[name=date]',modal).value!==(old.date||'');
  $('.flow-confirm',modal).hidden=!changed||!$('[name=flow]',modal).value.trim();
}
function formValues(){
  const get=(key,root=modal)=>$('[name="'+key+'"]',root).value.trim();
  const fields=(root,keys)=>Object.fromEntries(keys.map(k=>[k,get(k,root)]));
  const old=modal.editing;
  const target=old?{id:old.id,version:old.version,confirmFlow:$('[name=confirmFlow]',modal).checked}:{};
  return {...target,...fields(modal,['date','limit','flow']),accounts:all('.edit-account',modal).map(a=>({
    ...fields(a,['name','type','cash','power']),
    positions:all('.position',a).map(p=>fields(p,['kind','ticker','value','sector','source','asOf','weights','sectors']))
  }))};
}
function importer(){
  csv='';
  showDialog('Import Holdings CSV',`
    <p>Choose the original export. Meridian checks every row before saving and skips copies already in history.</p>
    <p class="caption">Use a UTF-8 CSV with the original eight columns. The source file is left unchanged. Legacy data has no uninvested cash amount, valuation date or disclosure source.</p>
    <label class="detail">Holdings CSV<input type="file" accept=".csv,text/csv" id="file"></label>
    <div id="check"></div>`,'<button type="submit" class="primary" disabled>Import snapshots</button>');
}
function errorMessage(err){
  if(modal.open) $('.error',modal).textContent=err.message;
  else notify(err.message,true);
}
modal.addEventListener('invalid',evt=>{
  for(const section of all('details',modal)) if(section.contains(evt.target)) section.open=true;
},true);
modal.addEventListener('input',evt=>{
  const area=evt.target.closest('.position');
  if(area&&evt.target.name==='ticker') updateSymbol(area);
  if(area&&evt.target.name==='sector') $('.sector-status',area).textContent='';
  if(modal.editing&&['date','flow'].includes(evt.target.name)) showFlowCheck();
  if($('#estimate')) $('#estimate').replaceChildren();
  $('.error',modal).textContent='';
});
modal.addEventListener('change',async evt=>{
  const item=evt.target;
  if(item.name==='date'&&modal.editing) $('[name=confirmFlow]',modal).checked=false;
  if(item.name==='kind'){
    const area=item.closest('.position');
    $('.fund',area).hidden=item.value!=='fund';
    $('.stock',area).hidden=item.value==='fund';
    $('.sector-status',area).hidden=item.value==='fund';
    updateSymbol(area);
  }
  if(item.id!=='file') return;
  const file=item.files[0], button=$('button[type="submit"]',modal);
  button.disabled=true;
  csv='';
  $('#check').replaceChildren();
  if(!file) return;
  try{
    if(file.size>1900000) throw Error('Choose a CSV under 1.9 MB.');
    const content=await file.text();
    const result=await api('import/preview',{csv:content});
    if(!item.isConnected||file!==item.files[0]) return;
    csv=content;
    const dupes=result.rows.filter(x=>x.status==='duplicate').length;
    $('#check').innerHTML=`<div class="note">${result.ready} ready · ${dupes} duplicates · ${result.errors} invalid. ${result.errors?'Correct the rows in a copy before importing.':'Nothing saved yet.'}</div>`+
      columns(['Line','Save time (UTC)','Invested','Result'],result.rows.map(row=>`<tr><td>${row.line}</td><td>${e(row.date?.slice(0,19).replace('T',' '))}</td><td>${row.assets?money(row.assets):'—'}</td><td>${e(row.message||row.status)}</td></tr>`).join(''));
    button.disabled=!!result.errors||!result.ready;
  }catch(err){errorMessage(err);}
});
modal.addEventListener('submit',async evt=>{
  evt.preventDefault();
  if(modal.classList.contains('calculator')) return;
  const button=$('button[type="submit"]',modal);
  if(button.disabled) return;
  button.disabled=true;
  try{
    const importing=!!$('#file');
    const old=modal.editing;
    const result=await (importing?api('import',{csv}):old?api('snapshots/'+old.id,formValues(),'PUT'):api('snapshots',formValues()));
    if(result.errors) throw Error('Correct the invalid rows first.');
    await load(false,result.id);
    modal.close();
    notify(importing?result.added+' snapshots imported. Duplicates were skipped.':old?'Snapshot updated. Comparisons refreshed.':'Snapshot saved to local history.');
    window.scrollTo(0,0);
  }catch(err){errorMessage(err);}finally{button.disabled=false;}
});
document.addEventListener('click',async evt=>{
  const b=evt.target.closest('button');
  if(!b||b.type==='submit'&&b.form) return;
  const {act,go,view,open,edit}=b.dataset;
  if(!modal.open) notify();
  try{
    if(go){state.page=go;draw();window.scrollTo(0,0);}
    if(view){state.view=view;draw();}
    if(open!==undefined || act==='latest'){
      state.live=false;
      state.idx=open===undefined?state.rows.length-1:Number(open);
      state.page='overview';draw();window.scrollTo(0,0);
    }
    if(act==='new') editor();
    if(edit!==undefined&&!state.demo) editor(state.rows[Number(edit)]);
    if(act==='scenario'&&active()) openCalculator(active());
    if(act==='delete'&&modal.editing){
      const s=modal.editing;
      $('#delete-info').textContent='Snapshot #'+s.id+' · '+pretty(when(s))+' · '+money(s.report.assets)+' tracked'+
        (s.oldestSource?' · Sync will not recreate this day’s automatic snapshot.':'');
      $('#confirm-delete').showModal();
    }
    if(act==='keep') $('#confirm-delete').close();
    if(act==='confirm-delete'&&modal.editing&&$('#confirm-delete').open){
      const s=modal.editing;
      $('#confirm-delete').close();
      await api('snapshots/'+s.id,{version:s.version,confirm:s.id},'DELETE');
      const stay=active()?.id!==s.id?active()?.id:null;
      await load(false,stay);
      modal.close();
      notify('Deleted snapshot #'+s.id+'. History refreshed.');
      window.scrollTo(0,0);
    }
    if(act==='import') importer();
    if(act==='close') modal.close();
    if(act==='exit'||act==='demo') await load(act==='demo');
    if(act==='add-account'){
      $('#accounts').insertAdjacentHTML('beforeend',accountForm());
      $('#accounts').lastElementChild.querySelector('input').focus();
    }
    if(act==='add-position'){
      const list=$('.positions',b.closest('section'));
      list.insertAdjacentHTML('beforeend',positionForm());
      list.lastElementChild.querySelector('input').focus();
    }
    if(act==='remove-position') b.closest('.position').remove();
    if(act==='remove-account') b.closest('.edit-account').remove();
    if(act?.startsWith('add-')||act?.startsWith('remove-')) $('#estimate').replaceChildren();
    if(act==='estimate'){
      const result=await api('review',formValues());
      const area=$('#estimate');
      area.innerHTML=`<div class="note"><b>Preview · ${money(result.assets)} tracked</b><p>${e(result.title)}</p><p>${e(result.action)}</p></div>`;
      area.scrollIntoView({block:'center'});
    }
  }catch(err){errorMessage(err);}
});
document.addEventListener('DOMContentLoaded',async()=>{
  try{
    await load(false,null,true);
    await startSync();
  }catch(err){errorMessage(err);}
});
