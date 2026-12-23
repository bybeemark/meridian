'use strict';

// Conversations stay in this tab. A different source/version starts a new thread.
let finnThread;
function drawFinn(s,source){
  const key=JSON.stringify([s.origin,s.id,s.version,s.saved,s.scopeIndex]);
  if(finnThread?.key!==key) finnThread={key,account:(i=>i<0?'':String(i))(s.accounts.findIndex(a=>/robinhood/i.test(a.name)&&!/roth|ira|digital|crypto/i.test(a.name+' '+a.type))),messages:[],draft:'',busy:false,review:false};
  const t=finnThread, host=$('#content');
  if(s.scopeIndex!=null)t.account='0';
  host.innerHTML=`<div class="finn-nav"><div class="tabs">
      <button id="ask-tab" class="${t.review?'':'active'}" aria-pressed="${!t.review}">Ask FINN</button>
      <button id="review-tab" class="${t.review?'active':''}" aria-pressed="${t.review}">Portfolio review</button>
    </div><span class="badge good">Read-only · No trading</span></div><div id="finn-body"></div>`;
  $('#ask-tab').onclick=()=>{t.review=false;t.extra='';drawFinn(s,source);};
  $('#review-tab').onclick=()=>{t.review=true;t.extra='';drawFinn(s,source);};
  researchTabs(t,s,source);
  if(t.extra){
    if(t.extra==='weekly'&&s.scopeIndex!=null&&!state.demo&&(!/robinhood/i.test(s.accounts[0].name)||
        /roth|ira|digital|crypto|retire|401k/i.test(s.accounts[0].name+' '+s.accounts[0].type))){
      $('#finn-body').innerHTML='<p class="note">Weekly research covers Robinhood stocks only. Choose All accounts or Robinhood above. Portfolio review uses your selected account.</p>';
      return;
    }
    showDesk(t.extra);return;
  }
  if(t.review){$('#finn-body').innerHTML=fullReview(s)+source;return;}
  const stamp=state.demo?'Fictional example':s.origin==='sync'?'Synced '+localStamp(s.saved):'Snapshot #'+s.id+' · '+pretty(when(s));
  const selected=t.account===''?null:s.accounts[Number(t.account)];
  const group=selected?[selected]:s.accounts;
  const totals=new Map();
  for(const a of group) for(const p of a.positions){
    const symbol=p.ticker||'Unnamed fund';
    totals.set(symbol,(totals.get(symbol)||0)+p.value);
  }
  const sorted=[...totals].sort((a,b)=>b[1]-a[1]);
  const invested=sorted.reduce((sum,p)=>sum+p[1],0);
  const ideas=['What are my largest holdings?'];
  const ticker=sorted.find(([name])=>name!=='Unnamed fund')?.[0];
  if(ticker) ideas.push(`How much ${ticker} do I own?`);
  if(ticker&&selected) ideas.push(`What if I moved $25 from ${ticker} to cash?`);
  $('#finn-body').innerHTML=`<div class="grid finn-layout">
    <article class="panel finn-chat">
      <div class="between finn-bar"><div class="row"><div class="finn-star">${icon('finn')}</div>
        <div><h2>Ask FINN</h2><small id="model-status">Checking local setup…</small></div>
      </div><button class="link" id="clear-finn">Clear chat</button></div>
      <div class="finn-scope"><label for="finn-account">Account</label>
        <select id="finn-account">${s.scopeIndex==null?'<option value="">All accounts</option>':''}${s.accounts.map((a,i)=>`<option value="${i}">${e(a.name)}</option>`).join('')}</select>
      </div>
      <div id="finn-log" role="log" aria-label="FINN questions and answers" tabindex="0"></div>
      <div class="quick-finn"><span>Free lookups</span><button data-quick="holdings">Holdings</button>
        <button data-quick="sectors">Sectors</button><button data-quick="cash">Cash</button><button data-quick="overview">Total value</button></div>
      <form id="ask-finn">
        <textarea rows="2" maxlength="500" required aria-label="Question for FINN" placeholder="Ask about a holding or preview a dollar move…"></textarea>
        <button class="primary" type="submit">Ask ${icon('arrow')}</button>
      </form>
      <p class="caption finn-privacy"><span id="sharing">Check Sharing under Profile before asking.</span> Leave out keys and account numbers.</p>
      <div id="finn-setup" hidden class="note">Add your Groq key as meridian_api_key in .env.local. Keep your SnapTrade entries. <button class="link" id="retry-finn">Check again</button></div>
    </article>
    <div class="stack">
      <div id="groq-card"></div>
      <article class="panel finn-context">
        <div class="row">${icon('wallet')} YOUR SELECTION</div>
        <h2>${e(selected?.name||'All accounts')}</h2><div class="finn-total">${money(invested)}</div>
        <small>Invested · ${e(stamp)}</small>
        ${sorted.slice(0,5).map(([name,value])=>`<div class="context-holding"><div class="between"><b>${e(name)}</b><span>${money(value)}</span></div>${bar(value/invested*100)}</div>`).join('')}
        ${sorted.length>5?`<p class="caption">Showing the largest five of ${sorted.length} holdings.</p>`:''}
        <button class="link" data-act="scenario">Open What if ${icon('arrow')}</button>
      </article>
      <article class="panel finn-tips"><h3>Try a question</h3>
        ${ideas.map((q,i)=>`<button data-idea="${i}">${e(q)} ${icon('arrow')}</button>`).join('')}
        <p class="caption">${selected?'Preview one move at a time. Name both symbols or use cash.':'Choose one account above for a dollar preview.'} Each question starts from the selected data.</p>
      </article>
    </div></div>`;
  const menu=$('#finn-account'), form=$('#ask-finn'), input=$('textarea',form);
  const log=$('#finn-log'), clear=$('#clear-finn'), status=$('#model-status'), setup=$('#finn-setup');
  menu.value=t.account;
  input.value=t.draft;
  input.oninput=()=>{t.draft=input.value;};
  input.onkeydown=event=>{
    if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();form.requestSubmit();}
  };
  menu.onchange=()=>{t.account=menu.value;t.messages=[];t.draft='';drawFinn(s,source);};
  clear.onclick=()=>{t.messages=[];input.value=t.draft='';drawFinn(s,source);$('#ask-finn textarea').focus();};
  for(const btn of all('[data-idea]')) btn.onclick=()=>{
    input.value=t.draft=ideas[Number(btn.dataset.idea)];input.focus();
  };
  async function check(){
    try{
      const data=await api('finn/status');
      status.textContent=data.configured?'Groq · GPT-OSS 120B · Key detected':'Local lookups · Groq setup needed';
      setup.hidden=data.configured;
    }catch{status.textContent='Unable to check AI setup';setup.hidden=false;}
  }
  $('#retry-finn').onclick=check;
  check();
  miniUsage();
  api('finn/preferences').then(p=>{
    if(t!==finnThread||!input.isConnected)return;
    t.history=p.history;
    $('#sharing').textContent='Local greetings & lookups. Groq receives '+({question:'your typed question',weights:'your question, preferences and relevant rounded weights',amounts:'your question, preferences, relevant weights and selected totals'}[p.share])+(p.history?' plus recent chat context.':'.');
    if(!t.messages.length) $('.finn-start h2').textContent="Hi "+p.name+", I'm FINN.";
  }).catch(()=>{});
  function render(){
    log.innerHTML=t.messages.length?t.messages.map(m=>{
      const a=m.answer;
      if(a?.paragraphs) return '<div class="finn-turn"><div class="finn-question">'+e(m.question)+'</div>'+
        '<div class="finn-answer"><small>FINN · '+(a.local?'Local':'Groq')+'</small><h3>'+e(a.title)+'</h3>'+
        a.paragraphs.map(p=>'<p>'+e(p)+'</p>').join('')+'</div></div>';
      return `<div class="finn-turn"><div class="finn-question">${e(m.question)}</div>
        ${m.error?`<div class="finn-error" role="alert">${e(m.error)}</div>`:!a?'<div class="sub">Working on your question…</div>':
        `<div class="finn-answer"><small>FINN · ${m.local?'Local':'AI + local math'} · ${e(a.scope)} · ${e(stamp)}</small>
          ${a.greeting?e(a.greeting):""}<h3>${e(a.title)}</h3>
          ${a.rows.length?columns(a.columns,a.rows.map(row=>`<tr>${row.map(v=>`<td>${e(v)}</td>`).join('')}</tr>`).join('')):''}
          <p class="caption">${e(a.note)}</p></div>`}</div>`;
    }).join(''):`<div class="finn-start"><h2>Hi, I'm FINN, your portfolio assistant.</h2>
      <p>I help you understand what you own, spot shared risks and compare a change with staying put. Ask a question or open Weekly review for the evidence.</p>
      <small>${e(stamp)} · Account or source changes clear this chat.</small></div>`;
    log.scrollTop=log.scrollHeight;
    for(const el of [menu,clear,...form.elements,...all('[data-quick],[data-idea]',host)]) el.disabled=t.busy;
    clear.disabled=t.busy||!t.messages.length;
  }
  t.render=render;
  async function ask(quick,question){
    if(t.busy||!question) return;
    const item={question,local:!!quick};
    t.messages.push(item);
    if(t.messages.length>20) t.messages.shift();
    if(!quick) input.value=t.draft='';
    t.busy=true;render();
    try{
      item.answer=await api('finn',{id:s.id,version:s.version,demo:state.demo,scopeIndex:s.scopeIndex,
        account:t.account===''?null:Number(t.account),...(quick?{quick}:{question,history:t.history?t.messages.slice(0,-1).filter(m=>!m.local&&!m.answer?.local&&!m.error).slice(-2).flatMap(m=>[m.question,...(m.answer?.title==='Investment education'?m.answer.paragraphs:[])]):[]})});
    }catch(err){item.error=err.message;}
    finally{
      t.busy=false;miniUsage();
      if(t===finnThread&&state.page==='finn'&&!t.review) t.render();
      if(input.isConnected&&!quick) input.focus({preventScroll:true});
    }
  }
  form.onsubmit=ev=>{ev.preventDefault();ask(null,input.value.trim());};
  for(const b of all('[data-quick]')) b.onclick=()=>ask(b.dataset.quick,b.textContent);
  render();
}
