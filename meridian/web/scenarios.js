'use strict';

// This dialog has its own submit handler. It can only request a calculation.
function openCalculator(snapshot) {
  showDialog('What if', `
    <div class="between wrap calc-base"><div><b>${snapshot.origin==='sync'?'Synced portfolio':state.demo?'Example portfolio':'Snapshot #'+snapshot.id} · ${pretty(when(snapshot))}</b>
      <div class="sub">Starting assets ${money(snapshot.report.assets)} · ${money(snapshot.report.invested)} invested</div></div>
      <span class="badge good">Preview only</span></div>
    <div class="tabs calc-tabs" aria-label="Calculator mode">
      <button type="button" data-mode="rebalance">Rebalance</button>
      <button type="button" data-mode="price">Price changes</button>
      <button type="button" data-mode="growth">Future growth</button>
    </div>
    <div id="parameters"></div>
    <div id="projection" aria-live="polite"></div>`,
    '<button type="submit" class="primary">Calculate</button>');
  modal.className = 'calculator';
  const form=$('form',modal), fields=$('#parameters',modal), out=$('#projection',modal);
  const submit=$('[type=submit]',form), error=$('.error',form);
  $('[data-act=close]', $('.end',form)).textContent='Done';
  let mode, sequence=0;
  const drafts={};
  const option=(value,label)=>`<option value="${e(value)}">${e(label)}</option>`;
  const values=()=>Object.fromEntries(new FormData(form));
  const reset=()=>{
    sequence++;
    submit.disabled=false;
    out.replaceChildren();
    error.textContent='';
  };

  function transferFields(draft={}){
    const account=snapshot.accounts[Number($('[name=account]',fields).value)];
    const choices=account.positions.map((p,i)=>option(i,(p.ticker||'Unnamed fund')+' · '+money(p.value)));
    const cash=option('cash','Uninvested cash · '+money(account.cash));
    const from=choices.join('')+(account.cash>0?cash:'');
    if(!from){
      $('#transfer',form).innerHTML='<p class="note">Choose an account with a holding or uninvested cash to rebalance.</p>';
      submit.disabled=true;
      return;
    }
    const to=choices.join('')+(account.cash!==null?cash:'')+option('stock','New stock…')+option('fund','New fund…');
    $('#transfer',form).innerHTML=`
      <div class="fields"><label>Move from<select name="from">${from}</select></label>
      <label>Move to<select name="to">${to}</select></label></div>
      <div class="fields">${input('Amount ($)','amount',draft.amount||'','e.g. 100','inputmode="decimal" required')}
      <div id="new-asset">${input('New symbol (ticker)','ticker',draft.ticker||'','e.g. MSFT')}</div></div>
      <p class="caption">Move a dollar amount inside this account. Buying power is excluded.${account.cash===null?' Enter uninvested cash in Edit snapshot to model cash transfers.':''} New funds start with unknown exposures.</p>`;
    if(draft.from!==undefined) $('[name=from]',form).value=draft.from;
    if(draft.to!==undefined) $('[name=to]',form).value=draft.to;
    targetOptions();
  }

  function targetOptions(){
    const from=$('[name=from]',form).value, to=$('[name=to]',form);
    for(const item of to.options) item.disabled=item.value===from;
    if(to.value===from||!to.value) to.value=[...to.options].find(o=>!o.disabled).value;
    const custom=['fund','stock'].includes(to.value);
    $('#new-asset',form).hidden=!custom;
    $('[name=ticker]',form).required=custom;
  }

  function switchMode(next){
    if(mode) drafts[mode]=values();
    mode=next;
    reset();
    const d=drafts[mode]||{};
    for(const b of all('[data-mode]',form)){
      b.classList.toggle('active',mode===b.dataset.mode);
      b.setAttribute('aria-pressed',String(mode===b.dataset.mode));
    }
    if(mode==='rebalance'){
      fields.innerHTML=`<label>Account<select name="account">${snapshot.accounts.map((a,i)=>option(i,a.name)).join('')}</select></label><div id="transfer"></div>`;
      $('[name=account]',form).value=d.account||'0';
      transferFields(d);
    }else if(mode==='price'){
      const tickers=[...new Set(snapshot.accounts.flatMap(a=>a.positions.map(p=>p.ticker)).filter(Boolean))];
      fields.innerHTML=tickers.length?`
        <div class="fields"><label>Holding<select name="ticker">${tickers.map(t=>option(t,t)).join('')}</select></label>
        ${input('Price change (%)','change',d.change??'-10','e.g. -10 or 15','required')}</div>
        <p class="caption">Changes the selected symbol in every account. Other prices and fund weights stay fixed. A stock move does not reprice funds that hold it.</p>`:
        '<p class="note">This snapshot has no named investments. Try a different snapshot or choose Future growth.</p>';
      submit.disabled=!tickers.length;
      if(d.ticker) $('[name=ticker]',form).value=d.ticker;
    }else{
      fields.innerHTML=`
        <div class="fields three">
        ${input('Monthly contribution ($)','monthly',d.monthly??'0','','required inputmode="decimal"')}
        ${input('Annual return (%)','rate',d.rate??'5','','required')}
        ${input('Years','years',d.years??'10','','required type="number" min="1" max="80" step="1"')}</div>
        <p class="caption">Starts with ${money(snapshot.report.invested)} invested. Assumes a constant effective annual return compounded monthly and deposits at month-end. Excludes cash, taxes, fees and inflation. Illustrative inputs only.</p>`;
    }
    modal.scrollTop=0;
  }

  for(const b of all('[data-mode]',form)) b.addEventListener('click',()=>switchMode(b.dataset.mode));
  form.addEventListener('input',reset);
  form.addEventListener('change',evt=>{
    if(mode!=='rebalance') return;
    if(evt.target.name==='account') transferFields();
    if(['from','to'].includes(evt.target.name)) targetOptions();
  });
  form.addEventListener('submit',async evt=>{
    evt.preventDefault();
    if(submit.disabled) return;
    reset();
    const run=sequence;
    submit.disabled=true;
    try{
      const data=await api('scenario',{...values(),mode,id:snapshot.id,version:snapshot.version,demo:state.demo,scopeIndex:snapshot.scopeIndex});
      if(run!==sequence || !form.isConnected || !modal.open) return;
      out.innerHTML=mode==='growth'?growthResult(data):allocationResult(snapshot,data);
      out.scrollIntoView({block:'nearest',behavior:'smooth'});
    }catch(err){
      if(run===sequence) error.textContent=err.message;
    }finally{
      if(run===sequence) submit.disabled=false;
    }
  });
  switchMode('rebalance');
}

function calcStats(items){
  return '<div class="calc-stats">'+items.map(([label,value])=>`<div><small>${label}</small><strong>${value}</strong></div>`).join('')+'</div>';
}

function growthResult(data){
  const {series,start,projected,contributions,growth}=data;
  const years=series.length-1;
  const top=Math.max(1,...series.flatMap(s=>[s.value,s.principal]));
  const x=i=>20+i/years*560;
  const y=v=>154-135*v/top;
  const curve=key=>series.map(p=>x(p.year)+','+y(p[key])).join(' ');
  const ticks=[...new Set([0,Math.floor(years/2),years])];
  return `<section class="panel calc-output"><h2>After ${years} year${years===1?'':'s'}</h2>
    ${calcStats([['Projected investments',money(projected)],['New contributions',money(contributions)],['Growth',sign(growth)]])}
    <svg class="forecast" viewBox="0 0 600 192" role="img" aria-label="Projected investments and starting principal plus contributions by year">
    <path d="M20 19H580 M20 86H580 M20 154H580" stroke="#dae6e5" stroke-dasharray="4 4"/>
    <polygon points="20,154 ${curve('value')} 580,154" fill="#e1f5ee"/>
    <polyline points="${curve('value')}" fill="none" stroke="#007568" stroke-width="3"/>
    <polyline points="${curve('principal')}" fill="none" stroke="#516a86" stroke-dasharray="6 5" stroke-width="2"/>
    ${ticks.map(i=>`<text x="${x(i)}" y="181" fill="#526a76" text-anchor="${i===0?'start':i===years?'end':'middle'}">${i?'Year '+i:'Now'}</text>`).join('')}</svg>
    <p class="sub">Solid line · projected investments &nbsp; / &nbsp; Dashed line · starting balance + contributions</p>
    <p class="caption">Starting balance ${money(start)} plus ${money(contributions)} deposited, with ${sign(growth)} from the assumed return. Actual returns will vary.</p>
    <details><summary>Year-by-year values</summary>${columns(['Year','Principal','Projected investments'],series.map(s=>`<tr><td>${s.year}</td><td>${money(s.principal)}</td><td>${money(s.value)}</td></tr>`).join(''))}</details></section>`;
}

function allocationResult(snapshot,{before,after,accounts}){
  const rows=[];
  for(const [i,a] of accounts.entries()){
    const old=snapshot.accounts[i];
    const values=account=>{
      const m=new Map([['Cash',account.cash]]);
      for(const p of account.positions){
        const name=p.ticker||'Unnamed fund';
        m.set(name,(m.get(name)||0)+p.value);
      }
      return m;
    };
    const prior=values(old), later=values(a);
    for(const key of new Set([...prior.keys(),...later.keys()])){
      const prev=prior.get(key)??0, next=later.get(key)??0;
      if(prev!==next) rows.push(`<tr><td>${e(key)}<div class="sub">${e(a.name)}</div></td><td>${money(prev)}</td><td>${money(next)}</td><td>${sign(next-prev)}</td></tr>`);
    }
  }
  const names=new Set([...after.companies,...before.companies].map(c=>c.name));
  function company(r,name){
    if(!r.invested) return {value:'N/A',flag:null};
    const c=r.companies.find(x=>x.name===name);
    if(!c) return Number(r.companyCoverage)<100?{value:'Unknown',flag:null}:{value:'0%',flag:false};
    return {value:(c.partial?'≥ ':'')+pct(c.combined),flag:c.alert};
  }
  const breakdown=[...names].map(name=>{
    const a=company(before,name), b=company(after,name);
    return `<tr><td>${e(name)}</td><td>${a.value}</td><td>${b.value}</td><td>${badge(b.flag)}</td></tr>`;
  }).join('');
  return `<section class="panel calc-output"><h2>Scenario results</h2>
    ${calcStats([['Tracked assets',money(after.assets)],['Balance change',sign(after.assets-before.assets)],['Above '+pct(snapshot.limit),before.flagged+' → '+after.flagged]])}
    ${rows.length?columns(['Position','Before','After','Change'],rows.join('')):'<p class="caption">No change after rounding to cents.</p>'}
    <h3>Combined exposure</h3>
    ${breakdown?columns(['Company','Before','After','After status'],breakdown):'<p class="caption">No company weights are available.</p>'}
    <p class="caption">Share of invested assets, excluding cash. ≥ marks a lower bound. Company coverage: ${pct(before.companyCoverage)} → ${pct(after.companyCoverage)}.${after.cashPartial?' Unreported cash is excluded.':''}</p></section>`;
}
