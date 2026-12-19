'use strict';
const finnViews={weekly:'Weekly review',watch:'Watchlist',journal:'Track record',usage:'Groq usage',prefs:'Profile'};
const researchCall=(action,fields={})=>api('finn/research',{...fields,action});
const qty=n=>n==null?'—':Number(n).toLocaleString('en-US');
const countLabel=(n,label)=>qty(n)+' '+label+(n===1?'':'s');
const stamp=t=>new Date(t*1000).toLocaleString('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
const usd=n=>n==null?'—':money(n*100);
const move=n=>n==null?'—':`<span class="${n<0?'down':'up'}">${n>0?'+':''}${pct(n)}</span>`;
const tabsMarkup=()=>Object.entries(finnViews).map(([id,label])=>`<button data-desk="${id}">${label}</button>`).join('');
function researchTabs(t,s,source){
  const tabs=$('.finn-nav .tabs');
  tabs.insertAdjacentHTML('beforeend',tabsMarkup());
  if(t.extra)for(const b of all('button',tabs)){
    b.classList.toggle('active',b.dataset.desk===t.extra);
    b.setAttribute('aria-pressed',String(b.dataset.desk===t.extra));
  }
  for(const b of all('[data-desk]',tabs))b.onclick=()=>{t.extra=b.dataset.desk;t.review=false;drawFinn(s,source);};
}
function emptyFinn(){
  $('#content').innerHTML=`<div class="finn-nav"><div class="tabs">${tabsMarkup()}</div></div><div id="finn-body"></div>`;
  for(const b of all('[data-desk]'))b.onclick=()=>{
    all('[data-desk]').forEach(x=>x.classList.toggle('active',x===b));showDesk(b.dataset.desk);
  };
  $('[data-desk="usage"]').click();
}
function meter(label,current,limit){
  const n=Math.min(100,100*current/limit);
  return `<div class="quota ${n>85?'warm':''}"><div class="between"><span>${label}</span><b>${qty(current)} <small>/ ${qty(limit)}</small></b></div>${bar(n)}</div>`;
}
async function miniUsage(){
  const host=$('#groq-card');
  if(!host)return;
  try{
    const {day:d,limits:l}=await api('finn/usage');
    host.innerHTML=`<article class="panel"><div class="between"><b>Groq · Today</b><button class="link" id="details-usage">Details ↗</button></div>
      ${meter('Tokens',d.tokens,l.tokens)}${meter('Requests',d.requests,l.requests)}
      <small>Local activity · ${d.missing?countLabel(d.missing,'call')+' without token counts':'Daily reference limits'}</small></article>`;
    $('#details-usage',host).onclick=()=>$('[data-desk="usage"]').click();
  }catch{host.textContent='Usage unavailable.';}
}
function usagePage({limits:l,day:d,minute:m,recent,week}){
  const h=recent.find(r=>Object.keys(r.headers).length);
  return `<div class="grid"><article class="panel"><div class="between"><h2>Groq usage</h2><button data-refresh>Refresh</button></div>
  <p class="caption">FINN on this computer · GPT-OSS 120B · Since local midnight</p>
  ${meter('Reported tokens',d.tokens,l.tokens)}${meter('Requests attempted',d.requests,l.requests)}
  <div class="stats">${stat('Input',qty(d.input))}${stat('Output',qty(d.output))}${stat('Avg / reported call',d.requests>d.missing?qty(Math.round(d.tokens/(d.requests-d.missing))):'—')}</div>
  <p class="caption">${countLabel(d.missing,'missing usage report')} · ${countLabel(d.errors,'failed request')} · ${qty(d.cached)} cached input tokens reported</p>
  </article><article class="panel"><h3>Last 60 seconds</h3>${meter('Tokens',m.tokens,l.tpm)}${meter('Requests',m.requests,l.rpm)}
  <p class="caption">${h?`Groq reported ${qty(h.headers['remaining-requests'])} daily requests and ${qty(h.headers['remaining-tokens'])} minute tokens left at ${stamp(h.stamp)}.`:'Provider limits appear after a response includes headers.'}</p></article></div>
  <article class="panel"><h3>Last 7 days</h3>
  <div class="stats">${['Chat','Weekly','Research'].map(k=>{const a=week.find(x=>x.purpose===k);return stat(k+' · '+countLabel(a?.requests||0,'call'),qty(a?.tokens||0)+' tokens')}).join('')}</div>
  <p class="caption">Local totals include cached tokens and may differ from shared organization limits, reset times and other apps. Missing counts stay unknown. Edit reference limits in Profile.</p></article>
  <article class="panel"><h3>Recent calls</h3>${recent.length?columns(['Local time','Activity','HTTP','Input','Output','Total'],recent.map(r=>`<tr><td>${stamp(r.stamp)}</td><td>${e(r.purpose)}</td><td>${r.status||'Offline'}</td><td>${qty(r.input)}</td><td>${qty(r.output)}</td><td>${qty(r.total)}</td></tr>`).join('')):'<p class="caption">No calls recorded yet. Local lookups use zero Groq tokens.</p>'}</article>`;
}
const stat=(label,n)=>`<div><small>${e(label)}</small><strong>${e(n)}</strong></div>`;
function profile(p){
  const select=(k,label,options)=>`<label>${label}<select name="${k}">${Object.entries(options).map(([v,txt])=>`<option value="${v}" ${p[k]===v?'selected':''}>${txt}</option>`).join('')}</select></label>`;
  const box=(k,label)=>`<label class="tick"><input type="checkbox" name="${k}" ${p[k]?'checked':''}>${label}</label>`;
  const num=(k,label,max=100000000)=>`<label>${label}<input type="number" name="${k}" min="${max===100?0.01:1}" step="${max===100?'0.01':'1'}" max="${max}" value="${p[k]??''}" placeholder="Unset"></label>`;
  return `<form id="finn-prefs" class="stack">
  <div class="grid"><article class="panel"><h2>FINN profile</h2>
  <p class="caption">Financial Intelligence and Navigation Network · Investment education and portfolio research</p>
  <div class="fields"><label>Preferred name · local<input name="name" maxlength="48" required value="${e(p.name)}"></label>
  ${select('level','Experience',{Beginner:'Beginner',Intermediate:'Intermediate',Advanced:'Advanced'})}
  ${num('humor','Humor / 10',10)}${num('curiosity','Curiosity / 10',10)}</div>
  <label>Investment preferences<textarea rows="4" name="goals" maxlength="420" required>${e(p.goals)}</textarea></label>
  <h3>Sharing with Groq</h3>
  ${select('share','Portfolio context',{question:'Question only',weights:'Relevant weights and preferences',amounts:'Allow relevant dollar totals too'})}
  <p class="caption">Questions can include anything you type. Extra context may include your goals, experience, tone and up to 20 symbols with rounded weights. Amounts allows invested total for relevant questions and proposed dollar sizes in briefs. Keep secrets out.</p>
  ${box('history','Include up to two prior chat turns for follow-ups in this tab.')}
  </article><div class="stack"><article class="panel"><h3>Flexible guidelines</h3><p class="caption">Weekly review only. Leave blank to disable. These never trigger trades.</p>
  ${num('company','Company %',100)}${num('sector','Sector %',100)}${num('industry','Industry %',100)}</article>
  <article class="panel"><h3>Groq reference limits</h3>${num('tokens','Daily tokens')}${num('requests','Daily requests')}${num('tpm','Tokens per minute')}${num('rpm','Requests per minute')}<p class="caption">For display only. Check your organization’s actual plan.</p></article></div></div>
  <article class="panel"><h3>Background work</h3><p class="caption">Uses the existing Windows daily sync task while your computer is on. Enable it under Sync settings. Public price lookups can reveal symbols. Alerts appear inside Meridian.</p>
  ${box('weekly','Refresh after the first successful scheduled sync each week, starting Saturday.')}
  ${box('filings','Check selected material 8-K filings daily. Requires SEC_CONTACT in .env.local.')}
  ${box('autoBrief','Use one Groq call per weekly refresh cycle. Sends public data for up to six selected tickers and news headlines, plus any enabled context.')}
  </article><div class="between"><small>Saved locally in finn.db · No trading permissions</small><button class="primary">Save profile</button></div></form>`;
}
function bindProfile(p,body){
  $('#finn-prefs',body).onsubmit=async ev=>{
    ev.preventDefault();
    const form=ev.target,raw={};
    for(const [k,v] of Object.entries(p)){
      const el=form.elements[k];
      raw[k]=el.type==='checkbox'?el.checked:el.type==='number'?(el.value===''?null:Number(el.value)):el.value.trim();
    }
    try{
      await researchCall('prefs',{prefs:raw});
      if(finnThread && (raw.share!==p.share || raw.history!==p.history || raw.name!==p.name))finnThread.messages=[];
      Object.assign(p,raw);
      notify('FINN profile saved locally. Refresh your report to apply new guidelines.');
    }
    catch(err){notify(err.message,true);}
  };
}
function reviewHeader(data){
  const r=data.report, busy=data.job.busy;
  return `<article class="desk-hero">
   <div class="between"><small>${state.demo?'FICTIONAL PRACTICE':'ROBINHOOD ONLY'} · WEEKLY REVIEW</small>
   ${state.demo?'':`<button data-run ${busy?'disabled':''}>${busy?'Refreshing…':r?'Refresh review':'Run first review'}</button>`}</div>
   <h2>${r?(r.outdated?'Refresh before making comparisons.':e(r.headline)):'Every holding, once a week.'}</h2>
   <p>${r?`Week ending ${pretty(r.end)} · Holdings ${r.snapshot?pretty(r.snapshot):'unavailable'} · ${e(r.source)}`:'FINN compares your stocks with their peers and searches the S&P 500. Keeping your holdings is always an option.'}</p>
   ${r?`<div class="stats">${stat('Stocks reviewed',r.rows.length)}${stat('Prices covered',r.ranked.length+' / '+r.universe)}${stat('Weekly drops ≥ 10%',r.drops.length)}</div>`:''}
   <p id="job-text" role="status">${e(data.job.message)}</p>
  </article>
  ${r?.changes&&!r.outdated?`<article class="panel"><h3>Since ${pretty(r.changes.since)}</h3>
    <p>${r.changes.items.map(e).join('<br>')||'No change in the holdings list or FINN’s assessments.'}</p></article>`:''}
  ${state.demo?'':`<p class="caption">A scan downloads public membership, filings and price data. Symbols may reach market providers. The first scan can take many minutes. Keep the local server running. ${data.prefs.autoBrief?'Weekly AI brief enabled.':'No automatic Groq call.'}</p>`}
  ${r?.warnings.length?`<div class="note">${r.warnings.map(e).join('<br>')}</div>`:''}`;
}
function tableRows(r,rows,portfolio=false){
  if(!rows.length)return '<p class="caption">No matching stocks.</p>';
  return columns(['Stock',portfolio?'Weight':'Score / 100','1W','1M','3M','6M','1Y',portfolio?'Assessment':'Sector'],rows.map(p=>{
    const x=r.book[p.symbol]||{moves:[null,null,null,null,null]};
    return `<tr><td><button class="link" data-stock="${e(p.symbol)}">${e(p.symbol)}</button></td>
       <td>${portfolio?pct(p.weight):x.score??'—'}</td>${x.moves.map(n=>`<td>${move(n)}</td>`).join('')}
       <td>${portfolio?`<span class="badge ${p.status==='Hold'?'good':'warn'}">${e(p.status)}</span>`:e(x.sector)}</td></tr>`;
  }).join(''));
}
function impact(rows){
  return columns(['Exposure','Before','After'],rows.map(p=>`<tr><td>${e(p.name)} · ${e(p.level)}</td><td>${pct(p.before)}</td><td>${pct(p.after)} ${p.flag?'· Review':''}</td></tr>`).join(''));
}
function overviewResearch(data){
  const r=data.report;
  let html=reviewHeader(data);
  if(!state.demo)html+=`<article class="panel"><div class="between"><h3>Material filings</h3><button data-events>Check SEC</button></div>
    <p class="caption">${e(data.eventStatus||'Optional · Bankruptcy, listing notices and unreliable financials. Requires SEC_CONTACT.')}</p>
    ${data.events.map(v=>`<p class="note">${e(v.date)} · ${e(v.symbol)} · ${e(v.title)} · ${secLink(v.cik)} <button data-dismiss="${e(v.id)}">Mark read</button></p>`).join('')}</article>`;
  if(!r)return html;
  const port=r.portfolio;
  html+=`${r.memo&&!r.outdated?`<article class="panel"><h2>FINN’s weekly take</h2><p class="prose">${e(r.memo)}</p><small>Groq · Verify against the dated sources below.</small></article>`:''}
  <article class="panel"><h2>Inside your portfolio</h2><p class="caption">Select any symbol to inspect the evidence. Price changes include periods before purchase and exclude dividends.</p>
  ${tableRows(r,r.rows,true)}
  <small>SPY price comparison · ${r.benchmark.map((x,i)=>['1W','1M','3M','6M','1Y'][i]+' '+move(x)).join(' · ')}</small>
  ${r.rows.map(p=>`<p class="caption"><b>${e(p.symbol)}</b> · ${e(p.why)}<br>Ownership case · ${e(data.watch[p.symbol]?.note||'Unknown. Add your reason for owning this stock in Watchlist.')}</p>`).join('')}</article>
  <article class="panel"><h3>One thing to learn this week</h3>
  <p>${r.drops.length?'A 10% price drop can still leave a stock expensive if earnings fell faster. Compare its valuation with similar companies and check what changed in the business.':'A company and its sector can move together. Open a holding to compare its trend with the median company in its sector over the same period.'}</p></article>
  ${r.rows.length?`<div class="grid"><article class="panel"><h3>Sector exposure</h3>${weights(port.sectors)}
  <small>Unmapped ${money(port.unknown)} · company coverage ${pct(port.companyCoverage)}</small></article>
  <article class="panel"><h3>Shared industries</h3>${weights(port.industries)}<p class="caption">Direct positions with known industries. Different sectors can still share a risk.</p></article></div>
  <article class="panel"><h3>Company exposure</h3>${weights(port.companies)}
   ${port.flags.map(x=>`<p class="note">${e(x)}</p>`).join('')}<small>Known fund weights included. Guidelines prompt review only.</small></article>`:''}
  <article class="panel"><h2>Compare with staying put</h2>
  <p class="caption">${r.outdated||r.stale?'Refresh holdings before modeling a change.':'Compare an idea against the holding you would give up. Estimates exclude taxes, trading costs and price changes.'}</p>
  ${r.outdated||r.stale?'':r.proposals.map(p=>`<details><summary>Illustration · ${money(p.cents)} from ${e(p.source)} to ${e(p.destination)}</summary>
  <p>${e(p.destination)} scored ${r.book[p.destination].score}/100. Sales and profit grew and its price relative to annual earnings is at or below the peer median. Growth could slow or earnings could be out of date.</p>
  <p>${p.source==='CASH'?'Keeping the cash preserves flexibility.':e(p.source)+' · '+e(r.rows.find(row=>row.symbol===p.source)?.why)+' Keeping it avoids turnover and preserves potential recovery.'} Check the latest results, cost basis and tax impact first. This example uses up to 2% of invested assets, capped at the source.</p>${impact(p.impact)}</details>`).join('')}
  ${r.rows.length&&!state.demo&&!r.outdated&&!r.stale?`<form id="swap" class="desk-form"><label>From<select name="source">${r.rows.map(p=>`<option>${e(p.symbol)}</option>`).join('')}<option value="CASH">Cash · ${money(port.cash)}</option></select></label><label>To<input name="symbol" placeholder="Ticker" required maxlength="12"></label><label>Amount ($)<input name="amount" required type="number" min=".01" step=".01"></label><button>Compare</button></form><div id="impact"></div>`:''}</article>
  <article class="panel"><div class="between"><h2>Market screen</h2><small>Research priorities only</small></div>
   ${r.growthCount!=null?`<p class="caption">Comparable sales and earnings growth · ${r.growthCount} of ${r.universe} listings</p>`:''}
   <div class="desk-form"><select id="filter" aria-label="Research screen"><option value="ranked">Ranked stocks</option><option value="growth">Growth screen</option><option value="drops">Weekly drops ≥ 10%</option><option value="strong">Further review</option><option value="all">All symbols</option></select>
   <input id="find-stock" placeholder="Search ticker, name or sector" aria-label="Search stocks"></div>
   <div class="market-list" id="rankings"></div><details><summary>How scores work</summary>
   <p class="caption">Health, annual growth, valuation and trend each carry 20 points. Relative performance and pullback carry 10 each. Missing data earns no points. Peer medians use industry groups of five or more, otherwise sectors. Scores aren't success probabilities. Verify splits and distributions.</p></details>
   <p class="caption">${state.demo?'Fictional data':`<a href="https://github.com/datasets/s-and-p-500-companies" target="_blank" rel="noreferrer">Membership</a> · <a href="https://github.com/datasets/s-and-p-500-companies-financials" target="_blank" rel="noreferrer">Annual reports</a> · DataHub / CC BY-SA · Calculations by Meridian`}</p></article>`;
  return html;
}
function weights(values){
  return Object.entries(values||{}).map(([k,n])=>`<div class="context-holding"><div class="between"><b>${e(k)}</b>${pct(n)}</div>${bar(n)}</div>`).join('')||'<p class="caption">No mapped exposure.</p>';
}
function secLink(cik){
  return /^\d+$/.test(cik)?`<a href="https://www.sec.gov/edgar/browse/?CIK=${cik}" target="_blank" rel="noreferrer">SEC filings ↗</a>`:'';
}

function watchNote(v){
  const labels={valueCase:'Valuation',risk:'Key risk',nextEvent:'Next check',revisit:'Reconsider if'};
  return `<div>${e(v.note)}<br><small>Saved ${e(v.date)}${v.asof?' · '+e(v.asof)+' close '+usd(v.price)+' · P/E '+(v.pe?.toFixed(2)??'—'):''}</small>
    ${Object.entries(labels).filter(([k])=>v[k]).map(([k,label])=>`<p class="caption">${label} · ${e(v[k])}</p>`).join('')}</div>`;
}
function watchPage(data){
  const r=data.report;
  return `<article class="panel"><h2>My watchlist</h2>
    <p class="caption">Pin a research idea and the next event to check. A new symbol is included on the next refresh.</p>
    ${state.demo?'':`<form id="pin" class="desk-form"><input name="symbol" maxlength="12" placeholder="Ticker" aria-label="Ticker" required><input name="note" required maxlength="300" placeholder="Reason or next event" aria-label="Reason"><button class="primary">Save idea</button>
      <details class="pin-extra"><summary>Optional research notes</summary><div class="fields">
      <label>Valuation assumption<input name="valueCase" maxlength="180"></label><label>Key risk<input name="risk" maxlength="180"></label>
      <label>Next check<input name="nextEvent" maxlength="180"></label><label>Reconsider if<input name="revisit" maxlength="180"></label>
      </div></details></form>`}
    ${Object.entries(data.watch).map(([k,v])=>`<div class="pin-row"><button class="link" data-stock="${e(k)}">${e(k)}</button>
      <div>${watchNote(v)}${v.revisions?.length?`<details><summary>Earlier notes</summary>${v.revisions.map(watchNote).join('')}</details>`:''}</div>
      <div class="row"><button data-edit-pin="${e(k)}">Edit</button><button data-unpin="${e(k)}">Remove</button></div></div>`).join('')}</article>
    <article class="panel"><h2>FINN’s watchlist</h2><p class="caption">Quiet research ideas from the most recent screen. Strong growth or a steep drop with supporting financials.</p>
    ${r?tableRows(r,r.autoWatch.map(k=>r.book[k])):'Run a weekly review first.'}</article>`;
}
function journal(data){
  return `<article class="panel"><h2>Paper recommendations</h2><p class="caption">The first weekly assessment is recorded for each signal. No trades are placed. Outcomes use adjusted prices from the next available close after publication. Compare against SPY and holding what you own. Taxes and costs excluded.</p>
    ${data.records.length?data.records.map(x=>`<details><summary>${e(x.issued)} · ${e(x.symbol)} · ${e(x.signal)} · ${usd(x.price)}</summary>
     <p>${e(x.why)}</p><small>Week ending ${e(x.asof)} · Entry ${e(x.entry||'pending')}</small>
     ${columns(['Period','Stock','SPY','Replacement source'],[30,90,182,365,1095].map((n,i)=>`<tr><td>${['30 days','90 days','6 months','1 year','3 years'][i]}</td><td>${move(x.results[n]?.stock)}</td><td>${move(x.results[n]?.spy)}</td><td>${move(x.results[n]?.alternative)}</td></tr>`).join(''))}</details>`).join(''):'<div class="note">No live paper calls yet. Your first eligible review starts this record.</div>'}
  </article>`;
}
function showStock(k,r){
  const x=r?.book[k];
  if(!x){notify('Run a review to fetch this symbol.',true);return;}
  const d=document.createElement('dialog');
  d.className='stock-desk';
  document.body.append(d);
  d.innerHTML=`<div class="dialogtop"><h2>${e(k)} · ${e(x.name)}</h2><button data-close>Close</button></div>
    <div class="pad stack">
    <article class="panel"><small>${e(x.sector)} / ${e(x.industry||'Unclassified')} · ${e(r.source)}</small>
    <div class="stats">${stat(x.asof||'No price',usd(x.price))}${stat('Score / 100',x.score??'—')}${stat('Points covered',x.coverage)}</div>
    <p>${x.dip?'Down at least 10% this week. Verify why the price moved. ':''}${e(r.rows.find(v=>v.symbol===k)?.why||'Review profitability, valuation and downside before considering a change.')}</p>
    <p class="caption">${Object.entries(x.points).map(([a,v])=>e(a)+' '+v).join(' · ')}</p>
    ${columns(['Price change','1W','1M','3M','6M','1Y'],[[k,x.moves],['Sector median',x.sectorMoves],['SPY',r.benchmark]].map(([label,series])=>`<tr><td>${e(label)}</td>${(series||Array(5).fill(null)).map(n=>`<td>${move(n)}</td>`).join('')}</tr>`).join(''))}
    <small>Sector median uses at least five priced index listings. All periods use price changes before dividends.</small>
    <small>50-day average ${usd(x.ma50)} · 200-day ${usd(x.ma200)} · Peer 3M ${move(x.peer3)}</small></article>
    <article class="panel"><h3>Annual evidence</h3><small>Fiscal year ${e(x.year||'unknown')} · Filed ${e(x.filed||'unknown')} ${secLink(x.cik)}</small>
    <div class="stats">${stat('Revenue',usd(x.revenue))}${stat('Net income',usd(x.profit))}${stat('Operating cash flow',usd(x.operating))}
    ${stat('Sales growth',pct(x.revenueGrowth))}${stat('Earnings growth',pct(x.profitGrowth))}${stat('Noncurrent LT debt',usd(x.debt))}
    ${stat('Net margin',x.margin==null?'—':pct(100*x.margin))}${stat('Price / annual EPS',x.pe?.toFixed(2)??'—')}${stat('Peer median',x.peerPE?.toFixed(2)??'—')}</div>
    <small>Annual EPS can lag recent earnings or splits. A low multiple can reflect weak expectations. Verify at the source.</small></article>
    ${state.demo?'':`<article class="panel"><h3>Second opinion</h3><p class="caption">Sends this ticker to Google News. Groq receives public evidence, unverified headlines and any context enabled in Profile. One request.</p>
    <div class="desk-form"><button id="memo" class="primary" ${r.outdated?'disabled':''}>Ask FINN</button><button id="replay">Replay prior drops</button></div>
    <div id="finding"></div></article>`}</div>`;
  d.onclose=()=>d.remove();
  $('[data-close]',d).onclick=()=>d.close();
  d.showModal();
  if(state.demo)return;
  const area=$('#finding',d);
  for(const b of all('.desk-form button',d))b.onclick=async()=>{
    all('.desk-form button',d).forEach(x=>x.disabled=true);
    area.textContent='Checking evidence…';
    try{
      const a=await researchCall(b.id,{symbol:k});
      if(b.id==='replay'){
        area.innerHTML=`<p class="caption">Historical study of 10% weekly drops. Entry the following week, exit 90 days after the signal. Non-overlapping periods with adjusted data only. Current symbols, survivorship bias, no fees. This tests one rule.</p>${a.length?columns(['Signal','Entry','Stock','SPY'],a.map(x=>`<tr><td>${e(x.date)}</td><td>${e(x.entry)}</td><td>${move(x.stock)}</td><td>${move(x.spy)}</td></tr>`).join('')):'No complete periods found.'}`;
      }else{
        area.innerHTML=`<p class="prose">${e(a.text)}</p>${a.articles.map(v=>`<p><a href="${e(v.url)}" rel="noreferrer" target="_blank">${e(v.title)}</a> · ${e(v.date)}</p>`).join('')}`;
      }
    }catch(err){area.textContent=err.message;}
    finally{all('.desk-form button',d).forEach(x=>x.disabled=x.id==='memo'&&r.outdated);}
  };
}
async function showDesk(id){
  const host=$('#finn-body');
  host.innerHTML='<div class="stack desk">Loading…</div>';
  const body=host.firstElementChild;
  const reload=()=>{if(body.isConnected)showDesk(id);};
  try{
    if(id==='usage'){
      body.innerHTML=usagePage(await api('finn/usage'));
      $('[data-refresh]',body).onclick=reload;return;
    }
    if(id==='prefs'){
      if(state.demo){body.textContent='Exit the fictional example to edit your profile.';return;}
      const prefs=await api('finn/preferences');body.innerHTML=profile(prefs);bindProfile(prefs,body);return;
    }
    const data=await researchCall(state.demo?'sample':'view');
    const r=data.report;
    body.innerHTML=id==='watch'?watchPage(data):id==='journal'?journal(data):overviewResearch(data);
    if(!body.isConnected)return;
    body.onclick=async ev=>{
      const b=ev.target.closest('button');
      if(!b||b.closest('form'))return;
      const a=b.dataset;
      if(a.stock)return showStock(a.stock,r);
      if(a.editPin){
        const form=$('#pin',body),v=data.watch[a.editPin];
        for(const el of all('input',form))el.value=el.name==='symbol'?a.editPin:v[el.name]||'';
        $('details',form).open=true;
        form.elements.note.focus();
        return;
      }
      b.disabled=true;
      try{
        if(a.run!=null)await researchCall('run');
        if(a.unpin)await researchCall('watch',{symbol:a.unpin,remove:true});
        if(a.events!=null)await researchCall('filings');
        if(a.dismiss)await researchCall('dismiss',{id:a.dismiss});
        reload();alertCount();
      }catch(err){notify(err.message,true);b.disabled=false;}
    };
    const find=$('#find-stock',body);
    if(find){
      const filter=$('#filter',body);
      const update=()=>{
        const keys=filter.value==='all'?Object.keys(r.book).sort():r[filter.value];
        const query=find.value.trim().toLowerCase();
        const rows=keys.map(k=>r.book[k]).filter(x=>[x.name,x.symbol,x.sector,x.industry].join(' ').toLowerCase().includes(query));
        $('#rankings',body).innerHTML=tableRows(r,rows);
      };
      filter.onchange=update;find.oninput=update;update();
    }
    for(const form of all('form',body))form.onsubmit=async ev=>{
      ev.preventDefault();
      try{
        const raw=Object.fromEntries(new FormData(form));
        if(form.id==='pin'){await researchCall('watch',raw);reload();}
        else $('#impact',body).innerHTML=impact(await researchCall('compare',raw));
      }catch(err){if(form.id==='swap')$('#impact',body).textContent=err.message;else notify(err.message,true);}
    };
    if(data.job.busy&&id==='weekly'){
      const check=async()=>{
        if(!body.isConnected)return;
        try{
          const state=await researchCall('job');
          if(!state.busy)return reload();
          $('#job-text',body).textContent=state.message;
          setTimeout(check,3000);
        }catch{if(body.isConnected)$('#job-text',body).textContent='Connection paused. Reopen the review to check progress.';}
      };
      setTimeout(check,2500);
    }
  }catch(err){body.textContent=err.message;}
}
async function alertCount(){
  try{
    const {count}=await api('finn/alerts');
    const nav=$('nav [data-go="finn"]');
    $('.events',nav)?.remove();
    if(count&&!state.demo)nav.insertAdjacentHTML('beforeend',`<b class="badge warn events" title="Material filings in Weekly review">${count}</b>`);
  }catch{}
}
document.addEventListener('DOMContentLoaded',()=>{alertCount();setInterval(alertCount,300000);});
