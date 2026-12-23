'use strict';

const trend={range:'1W',mode:'balance',holding:''};
const snapshotType=s=>({manual:'Manual',legacy:'CSV',automatic:'Automatic',demo:'Example',
  sync:'Latest sync',reading:'Sync reading'}[s.origin]||'Manual');
const dayNumber=iso=>Date.parse(iso+'T00:00:00Z')/86400000;
const ranges=['1D','1W','1M','3M','YTD','1Y','All'];
const signedPercent=n=>n==null?'—':(n>0?'+':'')+pct(n);
const hhmm=iso=>new Date(iso).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit'});
const formatY=(n,returns)=>returns?signedPercent(n):money(n);

function chartSources(overview,holding){
  const limit=overview&&!state.live?state.idx+1:state.rows.length;
  const rows=state.rows.slice(0,limit);
  const live=state.live&&!state.demo?state.sync?.preview:null;
  if(live){
    // A sync can be older than a later manual save. Never append time in reverse.
    while(rows.length && (when(rows.at(-1))>live.date||
      (when(rows.at(-1))===live.date&&Date.parse(rows.at(-1).saved)>Date.parse(live.saved)))) rows.pop();
  }
  const points=rows.map((raw,idx)=>makePoint(raw,idx,holding));
  if(live){
    const p=makePoint(live,null,holding),last=points.at(-1);
    if(!last||last.date!==p.date||last.balance!==p.balance||last.group!==p.group||
       last.row?.report.cashPartial!==p.row?.report.cashPartial)points.push(p);
  }
  return points;
}
function makePoint(raw,idx,holding){
  const row=scoped(raw),date=when(raw);
  let balance=row?.report.assets??null;
  if(row&&holding){
    const matches=row.accounts.flatMap(a=>a.positions).filter(p=>p.ticker===holding);
    balance=matches.length?matches.reduce((n,p)=>n+p.value,0):null;
  }
  return {row,idx,date,day:dayNumber(date),balance,group:row?groupId(row):null};
}

function periodStart(end,range){
  if(range==='All')return -Infinity;
  if(range==='YTD')return dayNumber(end.date.slice(0,4)+'-01-01');
  return end.day-({'1D':1,'1W':7,'1M':30,'3M':90,'1Y':365}[range]);
}
function windowFor(source,range,entire=false){
  if(!source.length)return {rows:[],clipped:false};
  const end=source.at(-1),first=periodStart(end,range);
  const cutoff=source.findLastIndex(p=>p.day===first);
  const subset=cutoff>=0&&range!=='YTD'?source.slice(cutoff):source.filter(p=>p.day>=first);
  if(entire)return {rows:subset,clipped:false};
  // Don't count adding an account as market movement.
  const start=subset.findLastIndex(p=>p.group!==end.group||p.balance==null)+1;
  return {rows:subset.slice(start),clipped:start>0};
}
function estimate(rows){
  if(rows.length<2)return {reason:'Two comparable observations are needed.'};
  let gain=0,product=1,flows=0;
  const values=[0];
  for(const p of rows.slice(1)){
    const step=p.row?.interval;
    if(!step||step.reason)return {reason:step?.reason||'Missing account data'};
    gain+=step.gain;
    flows+=step.flow;
    product*=step.factor;
    if(!Number.isFinite(product))return {reason:'Check cash flows and balances.'};
    values.push((product-1)*100);
  }
  return {gain,flows,values,rate:values.at(-1)};
}

function intradayPoints(points){
  if(!points.length)return points;
  const end=points.at(-1).date;
  const first=points.filter(p=>p.date!==end).slice(-1);
  const current=points.filter(p=>p.date===end);
  const group=points.at(-1).group;
  if(state.live&&!state.demo&&state.sync?.capture.status==='saved'){
    for(const reading of state.sync.observations||[]){
      if(reading.date!==end)continue;
      const accounts=reading.balances.filter(a=>!accountKey||accountId(a)===accountKey);
      if(!accounts.length||groupId({accounts})!==group)continue;
      const time=Date.parse(reading.saved);
      if(current.some(p=>Date.parse(p.row.saved)===time))continue;
      current.push({date:end,group,row:{origin:'reading',saved:reading.saved},idx:null,
        value:accounts.reduce((s,a)=>s+a.assets,0)});
    }
  }
  current.sort((a,b)=>Date.parse(a.row.saved)-Date.parse(b.row.saved));
  // Historical valuation dates need not match when a manual entry was typed.
  const clock=current.every(p=>new Date(p.row.saved).toLocaleDateString('sv-SE')===end);
  return [...first,...current].map((p,i)=>({...p,day:i,
    label:p.date!==end?pretty(p.date,false):clock?hhmm(p.row.saved):'#'+p.row.id}));
}
function displayPoints(rows,range,returns,holding,values){
  const data=rows.map((p,i)=>({...p,value:returns?values[i]:p.balance}));
  if(range==='1D'&&!holding&&!returns)return intradayPoints(data);
  if(range==='1D')return data.map((p,i)=>({...p,day:i,label:p.date===data.at(-1).date?
    (new Date(p.row?.saved).toLocaleDateString('sv-SE')===p.date?hhmm(p.row.saved):'#'+p.row?.id):pretty(p.date,false)}));
  const daily=new Map();
  for(const p of data)daily.set(p.date,p);
  return [...daily.values()];
}
function metricCards(source,returns){
  return `<div class="pulse">${[['1D','1 day'],['1W','1 week'],['1M','1 month'],['All','Since start']].map(([k,title])=>{
    const {rows}=windowFor(source,k);
    const start=rows[0],end=rows.at(-1);
    const change=rows.length>1?end.balance-start.balance:null;
    const amount=returns?estimate(rows).gain:change;
    const partial=rows.length>1&&start.day>periodStart(end,k);
    const detail=rows.length<2?'More data needed':amount==null?'Check flows':partial||k==='All'?'From '+pretty(start.date,false):pretty(start.date,false)+' – '+pretty(end.date,false);
    return `<button data-period="${k}" class="pulse-cell"><small>${title}</small>
      <strong class="${amount>0?'change':amount<0?'neg':''}">${amount==null?'—':sign(amount)}</strong><small>${detail}</small></button>`;
  }).join('')}</div>`;
}
function drawPerformance(overview=false){
  const host=$(overview?'#performance-card':'#content');
  const tickers=new Set();
  if(!overview){
    for(const row of [...state.rows,...(state.live&&state.sync?.preview?[state.sync.preview]:[])]){
      for(const a of scoped(row)?.accounts||[])for(const p of a.positions)if(p.ticker)tickers.add(p.ticker);
    }
    if(!tickers.has(trend.holding))trend.holding='';
  }
  const holding=overview?'':trend.holding;
  const returns=!holding&&trend.mode==='returns';
  const range=trend.range;
  const source=chartSources(overview,holding);
  const synced=source.at(-1)?.row?.origin==='sync';
  const base=returns&&synced?source.slice(0,-1):source;
  const {rows,clipped}=windowFor(base,range,!!holding||(!returns&&range==='All'));
  const result=estimate(rows);
  const days=returns&&!result.values?[]:displayPoints(rows,range,returns,holding,result.values);
  const points=days.filter(p=>p.value!=null);
  const start=points[0],end=points.at(-1);
  const delta=points.length>1&&(!holding||end.date===base.at(-1).date)&&!days.some(d=>d.value==null)&&
    !rows.some(p=>p.group!==rows.at(-1).group)?end.value-start.value:null;
  const percent=delta!=null&&start.value?delta/start.value*100:null;
  const current=overview?scoped(active()):source.at(-1)?.row;
  const label=holding?holding+' position':returns?'Estimated gain / loss':accountKey?'Account value':'Portfolio value';
  const titleValue=returns?result.gain==null?'—':sign(result.gain):
    holding&&end?.date!==base.at(-1)?.date?'—':money(end?.value);
  const modes=`<div class="tabs plot-tabs" aria-label="Display">
    ${[['balance','Balance'],['returns','Return']].map(([k,label])=>`<button data-unit="${k}" class="${k===trend.mode?'active':''}" aria-pressed="${k===trend.mode}">${label}</button>`).join('')}</div>`;
  const filters=`<div class="periods" aria-label="Chart range">${ranges.map(k=>`<button data-period="${k}" aria-pressed="${range===k}">${k}</button>`).join('')}</div>`;
  const status=returns?(result.values?`<strong>${signedPercent(result.rate)}</strong> after ${sign(result.flows)} net cash flow`:'Cash-adjusted return'):
    delta==null?(points.length===1?'One observation':points.length?'Different coverage across dates':'No observations'):
      `<strong>${sign(delta)}${percent==null?'':' ('+signedPercent(percent)+')'}</strong> balance change`;
  const action=state.demo||holding||state.rows.length<2?'':'<button class="link" data-act="flows">Review cash flows</button>';
  const empty=returns?result.reason:'No values in this range.';
  const hints=[];
  if(clipped&&rows.length)hints.push('Comparing the same accounts since '+pretty(rows[0].date,false)+'. See Balance → All for older records.');
  if(!returns&&range==='All'&&rows.some(p=>p.group!==rows.at(-1).group))hints.push('Tracked accounts changed. Totals across that change are not comparable.');
  if(returns&&synced)hints.push('Returns use saved snapshots. Save the latest sync to include it.');
  if(rows.some(p=>p.row?.report.cashPartial)&&!holding)hints.push('Some cash is missing. Totals include confirmed amounts only.');
  if(holding&&days.some(p=>p.value==null))hints.push('Gaps mean no position was recorded. They are not zero balances.');
  if(!returns&&range==='1D')hints.push('Readings are spaced in order of retrieval. Broker prices can lag.');
  if(points.length===1)hints.push('One reading so far. Choose a longer range or check after your next sync.');
  const info=holding?'Trades and transfers also affect position value.':returns?
    'Estimates assume cash flows at the end of each interval and link the percentage changes.':'Balance changes include deposits and withdrawals.';
  const card=`<article class="panel performance ${(returns?result.rate:delta)<0?'falling':''}">
    <div class="between wrap"><h2>${e(label)}</h2>${holding?'':modes}</div>
    <div class="trend-value">${titleValue}</div><div class="trend-change">${status}</div>
    ${returns&&current?`<small>Selected balance · ${money(current.report.assets)} · ${pretty(when(current))}</small>`:''}
    <div class="trend-head">${filters}<small>${start?pretty(start.date,false)+(start.date!==end.date?' – '+pretty(end.date,false):''):''}</small></div>
    ${points.length?`<div id="trend-plot" role="slider" tabindex="0" aria-label="Explore chart observations" aria-valuemin="1" aria-valuemax="${points.length}"></div>
      <div class="day-reading"><div class="day-steps"><button data-step="-1" aria-label="Previous point">‹</button><button data-step="1" aria-label="Next point">›</button></div>
      <div id="point-info" aria-live="polite"></div><button class="link" id="point-open">View snapshot ${icon('arrow')}</button></div>`:
      `<div class="chart-empty"><h3>${e(empty)}</h3><p>${result.reason==='Cash flow unknown'&&returns?'Confirm deposits, transfers and withdrawals for these dates. Enter zero only if no money moved.':'Choose a longer range or save another snapshot.'}</p></div>`}
    ${hints.map(h=>`<p class="trend-hint">${e(h)}</p>`).join('')}
    <div class="chart-foot"><span>${info}</span>${action}</div>
    ${!holding?metricCards(base,returns):''}
    ${overview&&current?`<div class="totals"><div><small>Invested</small><strong>${money(current.report.invested)}</strong></div>
      <div><small>Uninvested cash</small><strong>${money(current.report.cash)}</strong></div>
      <div><small>Buying power¹</small><strong>${money(current.report.power)}</strong></div></div>
      <div class="chart-foot"><span>¹ Excluded from total value.</span><button class="link" data-go="performance">View performance ${icon('arrow')}</button></div>`:''}
    </article>`;
  host.innerHTML=(overview?'':`<div class="trend-options"><label>Chart <select id="series-choice" aria-label="Portfolio or holding"><option value="">Account selection</option>
      ${[...tickers].sort().map(k=>`<option value="${e(k)}" ${k===holding?'selected':''}>${e(k)}</option>`).join('')}</select></label>
    <button class="link" data-go="history">See snapshots ${icon('arrow')}</button></div>`)+card+
    (overview?'':'<p class="caption">Longer ranges show the last reading per day. Returns include all eligible intervals between saved observations. Periods end on the latest date shown. Short histories use the dates available.</p>');
  for(const button of all('[data-period],[data-unit]',host)){
    button.onclick=()=>{
      if(button.dataset.period)trend.range=button.dataset.period;
      if(button.dataset.unit)trend.mode=button.dataset.unit;
      drawPerformance(overview);
      $(button.dataset.period?'.periods [aria-pressed=true]':'.plot-tabs [aria-pressed=true]',host)?.focus({preventScroll:true});
    };
  }
  if(!overview)$('#series-choice').onchange=event=>{trend.holding=event.target.value;drawPerformance();};
  plotObserver?.disconnect();
  if(points.length)plotTrend(days,points,returns,range==='1D');
}

let plotObserver;
function plotTrend(days,points,returns,intraday){
  const root=$('#trend-plot');
  let index=points.length-1, xs=[], ys=[];
  const single=days.length===1;
  const times=days.at(-1).day-days[0].day;
  let lo=points[0].value,hi=lo;
  for(const p of points){lo=Math.min(lo,p.value);hi=Math.max(hi,p.value);}
  const pad=Math.max((hi-lo)*.14,hi===lo?Math.abs(hi)*.02:0,returns ? .01 : 2);
  const bottom=returns?lo-pad:Math.max(0,lo-pad),top=hi+pad;
  function plot(){
    const w=root.clientWidth,h=root.clientHeight;
    if(!w||!h) return;
    const small=w<540, margin=small?73:91, right=w-14;
    const x=p=>single?(right+margin)/2:margin+(p.day-days[0].day)*(right-margin)/times;
    const y=p=>26+(top-p.value)/(top-bottom)*(h-66);
    xs=points.map(x);
    ys=points.map(y);
    const grid=Array.from({length:5},(_,i)=>{
      const v=top-i*(top-bottom)/4, level=26+i*(h-66)/4;
      const dollar=v/100;
      const label=returns?v.toFixed(top-bottom<.1?3:2)+'%':
        '$'+dollar.toLocaleString('en-US',{maximumFractionDigits:top-bottom<500?2:top-bottom<2000?1:0});
      return `<text x="${margin-10}" y="${level+4}" text-anchor="end">${label}</text><path d="M${margin} ${level}H${right}" class="guide"/>`;
    }).join('');
    const tickCount=Math.min(small?3:6,days.length);
    const ticks=Array.from({length:tickCount},(_,i)=>{
      const nearest=Math.round(i*(days.length-1)/Math.max(1,tickCount-1));
      const f=single ? .5 : intraday?nearest/(days.length-1):i/(tickCount-1);
      const date=new Date((days[0].day+Math.round(f*times))*86400000);
      const label=intraday?e(days[nearest].label):date.toLocaleDateString('en-US',{month:'short',...times>360?{year:'2-digit'}:{day:'numeric'},timeZone:'UTC'});
      const align=single?'middle':!i?'start':i===tickCount-1?'end':'middle';
      return `<text x="${margin+f*(right-margin)}" y="${h-10}" text-anchor="${align}">${label}</text>`;
    }).join('');
    const sections=[];
    let current=[];
    for(const p of days){
      if(p.value!=null){if(current.length&&current.at(-1).group!==p.group)current=[];if(!current.length) sections.push(current);current.push(p);}
      else current=[];
    }
    const curves=sections.map(segment=>{
      const path=segment.map((p,i)=>(i?'L':'M')+x(p)+' '+y(p)).join(' ');
      const fill=path+' L'+x(segment.at(-1))+' '+(h-40)+' L'+x(segment[0])+' '+(h-40)+' Z';
      const markers=segment.length===1||points.length<=24?segment.map(p=>`<circle cx="${x(p)}" cy="${y(p)}" r="3.4" fill="var(--curve)" stroke="white" stroke-width="1.4"/>`).join(''):'';
      return `<path d="${fill}" fill="url(#trend-fill)"/><path d="${path}" fill="none" stroke="var(--curve)" stroke-width="2.7" stroke-linejoin="round" stroke-linecap="round"/>${markers}`;
    }).join('');
    root.innerHTML=`<svg width="${w}" height="${h}" aria-hidden="true"><defs><linearGradient id="trend-fill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="var(--curve)" stop-opacity=".24"/><stop offset="100%" stop-color="var(--curve)" stop-opacity=".015"/>
      </linearGradient></defs>${grid}${ticks}${curves}
      <line id="cursor-line" y1="15" y2="${h-40}" stroke="var(--curve)" stroke-dasharray="4 4" opacity=".7"/>
      <g id="cursor-dot"><circle r="11" fill="var(--curve)" fill-opacity=".14"/><circle r="5.5" stroke="white" stroke-width="2.2" fill="var(--curve)"/></g>
      </svg><div class="trend-tip" hidden></div>`;
    update(index,false);
  }
  function update(n,tip=true){
    if(!root.isConnected||!xs.length) return;
    index=Math.max(0,Math.min(points.length-1,n));
    const item=points[index], date=intraday&&item.label!==pretty(item.date,false)?
      pretty(item.date,false)+' · '+item.label:pretty(item.date), value=formatY(item.value,returns);
    root.setAttribute('aria-valuenow',index+1);
    root.setAttribute('aria-valuetext',date+' '+value);
    const line=$('#cursor-line',root);
    line.setAttribute('x1',xs[index]);line.setAttribute('x2',xs[index]);
    $('#cursor-dot',root).setAttribute('transform','translate('+xs[index]+' '+ys[index]+')');
    const box=$('.trend-tip',root);
    box.hidden=!tip;
    if(tip){
      box.innerHTML=`<small>${date}</small><b>${value}</b>`;
      box.style.left=Math.max(0,Math.min(root.clientWidth-box.offsetWidth,xs[index]-box.offsetWidth/2))+'px';
      box.style.top=(ys[index]>box.offsetHeight+15?ys[index]-box.offsetHeight-13:ys[index]+14)+'px';
    }
    $('#point-info').innerHTML=`<b>${value}</b> <span>${date} · ${snapshotType(item.row)}</span>`;
    $('#point-open').hidden=item.idx==null;
    if(item.idx!=null)$('#point-open').dataset.open=item.idx;
    else delete $('#point-open').dataset.open;
    $('[data-step="-1"]').disabled=index===0;
    $('[data-step="1"]').disabled=index===points.length-1;
  }
  root.onpointerdown=root.onpointermove=evt=>{
    const pos=evt.clientX-root.getBoundingClientRect().left;
    let nearest=0;
    for(let i=1;i<xs.length;i++) if(Math.abs(xs[i]-pos)<Math.abs(xs[nearest]-pos)) nearest=i;
    update(nearest);
  };
  root.onpointerleave=()=>update(index,false);
  root.onkeydown=evt=>{
    const target={ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:points.length-1}[evt.key];
    if(target!==undefined){evt.preventDefault();update(target);}
  };
  for(const button of all('[data-step]')) button.onclick=()=>update(index+Number(button.dataset.step));
  plotObserver?.disconnect();
  plotObserver=new ResizeObserver(()=>{if(root.isConnected) plot();});
  plotObserver.observe(root);
  plot();
}

function flowEditor(){
  const edits=[];
  // Only include accounts that were present at both ends of the interval.
  for(let i=1;i<state.rows.length;i++){
    const row=state.rows[i],prev=state.rows[i-1];
    if(!row.date||!prev.date||!scoped(row)||!scoped(prev))continue;
    const known=row.previousId===prev.id&&groupId(row)===groupId(prev)?row.flow:null;
    const fields=row.accounts.map((a,j)=>{
      if(accountKey&&accountKey!==accountId(a)||!prev.accounts.some(old=>accountId(old)===accountId(a)))return '';
      const fixed=known!=null&&row.accounts.length===1;
      return `<label>${e(a.name)}<input type="text" inputmode="decimal" data-flow-index="${j}" maxlength="32"
        value="${amount(fixed?known:row.flowEntries[j])}" placeholder="Unknown" ${fixed?'disabled':''}></label>`;
    }).join('');
    if(fields)edits.push({row,prev,known,fields});
  }
  const html=edits.map(({row,prev,known,fields},i)=>`<section class="flow-line" data-interval="${i}">
    <b>${pretty(prev.date,false)} (#${prev.id}) → ${pretty(row.date)} (#${row.id})</b>
    ${known==null?'':`<small>Recorded portfolio flow ${sign(known)} · Edit the snapshot to change this total.</small>`}
    <div class="fields">${fields}</div></section>`).reverse().join('');
  showDialog('Review cash flows',`<p>For each account, enter what you added minus what you withdrew between snapshots. Include transfers into one account and out of the other. Omit purchases, sales and dividends.</p>
    <p class="caption">Example: 100 for a deposit, -50 for a withdrawal, 0 for no movement. A blank stays unknown. This updates local performance calculations only.</p>
    ${html?'<button type="button" id="zero-flows">Fill all blanks in this form with $0</button>':'<p class="note">No matching pairs of dated snapshots yet.</p>'}
    ${html}`,html?'<button type="submit" class="primary">Save cash flows</button>':'');
  modal.className='flows';
  if(!html)return;
  $('#zero-flows',modal).onclick=()=>{
    for(const el of all('input:enabled',modal))if(el.value.trim()==='')el.value='0';
    $('.error',modal).textContent='Check all dates before saving.';
  };
  $('form',modal).onsubmit=async ev=>{
    ev.preventDefault();
    const updates=[];
    for(const section of all('[data-interval]',modal)){
      const {row,prev}=edits[Number(section.dataset.interval)];
      const amounts=row.flowEntries.map(amount);
      for(const el of all('[data-flow-index]:enabled',section))amounts[Number(el.dataset.flowIndex)]=el.value.trim();
      if(amounts.some((v,i)=>v!==amount(row.flowEntries[i])))updates.push({
        id:row.id,version:row.version,before:prev.version,previousId:prev.id,original:row.flowEntries,amounts});
    }
    if(!updates.length){modal.close();return;}
    const submit=$('[type=submit]',modal);
    submit.disabled=true;
    try{
      await api('flows',{edits:updates});
      await refreshRows(false,state.rows[state.idx]?.id);
      modal.close();draw();notify('Cash flows saved. Return estimates updated.');
    }catch(err){errorMessage(err);}finally{submit.disabled=false;}
  };
}
