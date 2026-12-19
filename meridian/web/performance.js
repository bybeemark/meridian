'use strict';

const trend = {scope:'portfolio', account:'', holding:'', range:'All'};
const snapshotType = s => ({manual:'Manual',legacy:'CSV',automatic:'Automatic',demo:'Example'}[s.origin]||'Manual');
const dayNumber = iso => Date.parse(iso+'T00:00:00Z')/86400000;

function seriesValue(row, scope, key){
  if(scope==='portfolio') return row.report.assets;
  if(scope==='account'){
    const a=row.accounts.find(a=>a.name===key);
    return a?a.positions.reduce((total,p)=>total+p.value,a.cash||0):null;
  }
  const matches=row.accounts.flatMap(a=>a.positions).filter(p=>p.ticker===key);
  return matches.length?matches.reduce((total,p)=>total+p.value,0):null;
}

// Keep one daily observation. An explicit edit of the auto point retains its provenance.
function dailySeries(rows, scope, key){
  const daily=new Map();
  rows.forEach((row,idx)=>{
    const date=when(row);
    if(!daily.get(date)?.row.oldestSource||row.oldestSource){
      daily.set(date,{row,idx,date,day:dayNumber(date),value:seriesValue(row,scope,key)});
    }
  });
  return [...daily.values()].sort((a,b)=>a.day-b.day);
}

function withinPeriod(points,range){
  if(!points.length||range==='All') return points;
  const end=points.at(-1);
  const first=range==='YTD'?dayNumber(end.date.slice(0,4)+'-01-01'):
    end.day-({'1W':7,'1M':30,'3M':90,'1Y':365}[range]||0);
  return points.filter(p=>p.day>=first);
}

function drawPerformance(){
  const host=$('#content');
  const accounts=new Set(), holdings=new Set();
  for(const s of state.rows) for(const a of s.accounts){
    accounts.add(a.name);
    for(const p of a.positions) if(p.ticker) holdings.add(p.ticker);
  }
  const options={account:[...accounts].sort(),holding:[...holdings].sort()};
  if(trend.scope!=='portfolio'&&!options[trend.scope].length) trend.scope='portfolio';
  const choices=options[trend.scope]||[];
  if(choices.length&&!choices.includes(trend[trend.scope])) trend[trend.scope]=choices[0];
  const key=trend[trend.scope];
  const title=trend.scope==='portfolio'?'Portfolio value':key+' value';
  const allDays=dailySeries(state.rows,trend.scope,key);
  const days=withinPeriod(allDays,trend.range);
  const points=days.filter(p=>p.value!=null);
  const start=points[0],end=points.at(-1);
  const change=points.length>1?end.value-start.value:null;
  const down=change<0;
  const percent=change!=null&&start.value?(change/start.value*100):null;
  const periods=['1W','1M','3M','YTD','1Y','All'];
  const scopes=[['portfolio','Portfolio'],['account','Account'],['holding','Holding']];
  const selector=choices.length?`<select aria-label="Choose ${trend.scope}" id="series-choice">
    ${choices.map(c=>`<option ${c===key?'selected':''} value="${e(c)}">${e(c)}</option>`).join('')}</select>`:'';
  const detail=trend.scope==='holding'?'Total recorded market value across accounts. Trades and transfers can change your position size.':
    'Deposits, withdrawals and changes in tracked accounts affect the balance. This chart does not measure investment returns.';
  const missing=days.length-points.length;
  const controls=`<div class="trend-options"><div class="tabs" aria-label="Chart series">
    ${scopes.map(([k,name])=>`<button data-scope="${k}" aria-pressed="${trend.scope===k}" class="${trend.scope===k?'active':''}" ${k!=='portfolio'&&!options[k].length?'disabled':''}>${name}</button>`).join('')}
    </div>${selector}</div>`;
  const filters=`<div class="periods" aria-label="Chart range">${periods.map(p=>`<button data-period="${p}" aria-pressed="${p===trend.range}">${p}</button>`).join('')}</div>`;
  const summary=start?`<div class="trend-head"><div><h2>${e(title)}</h2><div class="trend-value">${money(end.value)}</div>
      <div class="trend-change">${change===null?'One recorded day':`<strong>${sign(change)}${percent==null?'':' ('+(percent>0?'+':'')+pct(percent)+')'}</strong> balance change`}</div>
    </div>${filters}</div>
    <div class="chart-range">${pretty(start.date)}${start===end?'':' – '+pretty(end.date)} · ${points.length} recorded ${points.length===1?'day':'days'}</div>
    <div id="trend-plot" role="slider" tabindex="0" aria-label="Explore recorded values by date" aria-valuemin="1" aria-valuemax="${points.length}"></div>
    <div class="day-reading">
      <div class="day-steps"><button data-step="-1" aria-label="Previous point">&#8249;</button><button data-step="1" aria-label="Next point">&#8250;</button></div>
      <div id="point-info" aria-live="polite"></div><button class="link" id="point-open">View snapshot ${icon('arrow')}</button>
    </div>`:
    `<div class="trend-head"><h2>${e(title)}</h2>${filters}</div><div class="empty trend-empty">${icon('performance')}<h3>${allDays.length?'No values in this range':'Your first point starts here'}</h3>
    <p>${allDays.length?'Choose a longer range or a different series.':'Sync your portfolio or save a manual snapshot. Your next recorded day will start the line.'}</p>
    ${allDays.length?'<button data-period="All">Show all dates</button>':'<button data-act="new">New snapshot</button>'}</div>`;
  host.innerHTML=`<article class="panel performance ${down?'falling':''}">${controls}${summary}
    ${points.length===1?'<p class="trend-hint">A second recorded day in this range will start the line.</p>':''}
    ${missing?'<p class="trend-hint">Dates without this selection are left blank. Missing values are never treated as zero.</p>':''}
    ${points.some(p=>p.row.report.cashPartial)&&trend.scope!=='holding'?'<p class="trend-hint">Some snapshots have unreported cash. Only known amounts are included.</p>':''}
    </article>
    ${points.length?stats(points):''}
    <p class="caption trend-caption">${detail} One point per day uses the automatic snapshot when available, otherwise the last record for that date. Ranges end on the latest saved day. <button class="link" data-go="history">See all snapshots ${icon('arrow')}</button></p>`;
  for(const b of all('[data-scope],[data-period]',host)){
    b.onclick=()=>{
      if(b.dataset.scope) trend.scope=b.dataset.scope;
      if(b.dataset.period) trend.range=b.dataset.period;
      drawPerformance();
      const target=b.dataset.scope?'[data-scope="'+trend.scope+'"]':'[data-period="'+trend.range+'"]';
      $(target,host).focus({preventScroll:true});
    };
  }
  if(choices.length) $('#series-choice').onchange=evt=>{
    trend[trend.scope]=evt.target.value;
    drawPerformance();
    $('#series-choice').focus({preventScroll:true});
  };
  if(start) plotTrend(days,points);
}

function stats(points){
  const low=points.reduce((a,b)=>a.value<b.value?a:b);
  const high=points.reduce((a,b)=>a.value>b.value?a:b);
  return `<div class="panel trend-stats">${[['Start',points[0]],['Low',low],['High',high],['Latest',points.at(-1)]].map(
    ([label,p])=>`<div><small>${label}</small><strong>${money(p.value)}</strong><small>${pretty(p.date)}</small></div>`).join('')}</div>`;
}

let plotObserver;
function plotTrend(days,points){
  const root=$('#trend-plot');
  let index=points.length-1, xs=[], ys=[];
  const single=days.length===1;
  const times=days.at(-1).day-days[0].day;
  let lo=points[0].value,hi=lo;
  for(const p of points){lo=Math.min(lo,p.value);hi=Math.max(hi,p.value);}
  const pad=Math.max((hi-lo)*.14,hi===lo?hi*.02:0,2);
  const bottom=Math.max(0,lo-pad),top=hi+pad;
  function plot(){
    const w=root.clientWidth,h=root.clientHeight;
    if(!w||!h) return;
    const small=w<540, margin=small?56:80, right=w-14;
    const x=p=>single?(right+margin)/2:margin+(p.day-days[0].day)*(right-margin)/times;
    const y=p=>26+(top-p.value)/(top-bottom)*(h-66);
    xs=points.map(x);
    ys=points.map(y);
    const grid=Array.from({length:5},(_,i)=>{
      const v=top-i*(top-bottom)/4, level=26+i*(h-66)/4;
      const dollar=v/100;
      const label=dollar>=100000||small&&dollar>=10000?'$'+dollar.toLocaleString('en-US',{notation:'compact',maximumFractionDigits:2}):
        '$'+dollar.toLocaleString('en-US',{maximumFractionDigits:top-bottom<500?2:top-bottom<2000?1:0});
      return `<text x="${margin-10}" y="${level+4}" text-anchor="end">${label}</text><path d="M${margin} ${level}H${right}" class="guide"/>`;
    }).join('');
    const tickCount=Math.min(small?3:6,days.length);
    const ticks=Array.from({length:tickCount},(_,i)=>{
      const f=tickCount===1 ? 0.5 : i/(tickCount-1);
      const date=new Date((days[0].day+Math.round(f*times))*86400000);
      const label=date.toLocaleDateString('en-US',{month:'short',...times>360?{year:'2-digit'}:{day:'numeric'},timeZone:'UTC'});
      const align=single?'middle':!i?'start':i===tickCount-1?'end':'middle';
      return `<text x="${margin+f*(right-margin)}" y="${h-10}" text-anchor="${align}">${label}</text>`;
    }).join('');
    const sections=[];
    let current=[];
    for(const p of days){
      if(p.value!=null){if(!current.length) sections.push(current);current.push(p);}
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
    const item=points[index], date=pretty(item.date), value=money(item.value);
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
    $('#point-open').dataset.open=item.idx;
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
