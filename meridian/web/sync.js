'use strict';

const syncDialog=$('#sync-options');
let syncing=false, polling=false, scheduleSaving=false;
const localStamp=iso=>iso?new Date(iso).toLocaleString('en-US',{
  month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit'
}):'Time unknown';

function brokerRange(data){
  const timestamps=data.catalog.filter(m=>m.status==='included')
    .flatMap(m=>[m.cashDate,m.holdingsDate]).filter(Boolean);
  if(!timestamps.length) return '';
  const oldest=new Date(Math.min(...timestamps.map(t=>Date.parse(t))));
  return 'Oldest broker data '+localStamp(oldest);
}

function syncDraftNote(row){
  const info=state.sync;
  const warning=info.error?'Last sync failed. Using the previous portfolio. ':
    (brokerRange(info)||'Check the broker timestamps')+'. '+
    (info.catalog.some(m=>m.notes?.length)?'Review sync notes before saving. ':'');
  return e(warning+(info.capture?.status==='saved'?'Today’s automatic snapshot is already saved. ':'')+
    'This saves a separate manual snapshot.');
}

function captureLabel(data){
  if(!data.settings.autoCapture) return 'Manual snapshots';
  const c=data.capture;
  if(c.status==='saved') return 'Daily snapshot saved';
  if(c.status==='deleted') return 'Daily snapshot deleted';
  if(c.status==='skipped') return 'Snapshot skipped';
  return 'Daily snapshots on';
}

function drawSyncBar(){
  const data=state.sync, live=active()?.origin==='sync', running=syncing||data.busy;
  const bar=$('#sync-bar'), ready=data.preview;
  bar.hidden=false;
  const details=ready?'Retrieved '+localStamp(ready.saved):'No synced holdings yet';
  const problems=data.catalog.some(m=>m.notes?.length);
  const stale=data.catalog.some(m=>m.status==='included'&&[m.cashDate,m.holdingsDate].some(d=>d&&Date.now()-Date.parse(d)>48*3600000));
  const warning=data.error||(!running&&data.capture.reason?'Snapshot skipped. '+data.capture.reason:
    !running&&problems?'Review account notes in Sync settings.':
    stale?'Some broker data is over 48 hours old. Check the dates before saving.':'');
  const mode=[data.settings.onOpen?'On open':'',data.settings.daily?'Daily at '+data.settings.at:''].filter(Boolean).join(' + ')||'Manual only';
  const title=running?'Syncing with SnapTrade…':live?'Synced holdings':ready?'Viewing saved history':'Portfolio sync';
  const badge=running?'running':warning?'attention':live?'current':'';
  bar.innerHTML=`<div class="sync-line ${badge}"><div class="sync-info">
    <svg viewBox="0 0 24 24" width="21" height="21" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 10a8.2 8.2 0 0 0-14-4L3 9m0-5v5h5M4 14a8.2 8.2 0 0 0 14 4l3-3m0 5v-5h-5"/></svg>
    <div><div class="sync-head"><b>${title}</b><span>${e(mode)}</span><span class="capture-state">${captureLabel(data)}</span></div>
    <div class="sub">${e(details)}${live&&!data.error&&brokerRange(data)?' · '+e(brokerRange(data)):''}</div></div></div>
    <div class="sync-buttons">
      ${ready&&!live?'<button data-sync="show">View synced holdings</button>':''}
      <button data-sync="settings" class="link">Sync settings</button>
      <button data-sync="run" ${running?'disabled':''}>${running?'Syncing…':'Sync portfolio'}</button>
    </div></div>
    ${warning?`<div class="sync-warning" role="status">${e(warning)}${data.error&&live?' Showing the last successful sync.':''}</div>`:''}`;
  const primary=$('[data-act=new]');
  primary.lastChild.textContent=live&&data.capture.status==='saved'?'Manual snapshot':live?'Save snapshot':'New snapshot';
}

function showSynced(){
  if(!state.sync.preview) return;
  if(state.demo){
    state.demo=false;
    state.rows=[];
    state.idx=-1;
  }
  state.live=true;
  if(state.page==='history') state.page='overview';
  draw();
}

async function acceptSync(result, select=false){
  const changed=state.sync?.preview?.version!==result.preview?.version;
  const newPoint=result.capture.id!=null && (state.demo||!state.rows.some(s=>s.id===result.capture.id));
  if(newPoint){
    const keep=state.demo||state.idx===state.rows.length-1?null:state.rows[state.idx]?.id;
    await refreshRows(false,keep);
  }
  state.sync=result;
  if(!result.preview) state.live=false;
  if(select&&result.preview&&!modal.open&&!syncDialog.open) showSynced();
  else if(changed||newPoint) draw();
  else drawSyncBar();
}

async function runSync(mode){
  if(syncing||state.sync.busy) return;
  syncing=true;
  drawSyncBar();
  try{
    const result=await api('sync',{mode});
    const success=!result.error&&!result.busy;
    await acceptSync(result,success&&(mode==='manual'||state.page==='overview'));
    if(mode==='manual'&&success&&!result.preview) notify('No funded accounts selected. Check Sync settings.');
  }catch(err){
    notify('Could not reach Meridian. Check that the local server is running, then reload.',true);
  }finally{syncing=false;drawSyncBar();}
}

function accountOption(m,settings){
  const checked=!settings.excluded.includes(m.key);
  const labels={included:'Included',empty:'Empty · hidden until funded',excluded:'Excluded',
    closed:'Closed',error:'Needs review',pending:'Waiting for sync'};
  const status=labels[m.status]||'Unknown';
  const stamp=m.holdingsDate||m.cashDate?`<div class="sub">Balances ${e(localStamp(m.cashDate))} · Holdings ${e(localStamp(m.holdingsDate))}</div>`:'';
  return `<div class="choice"><label>
    <input type="checkbox" name="account" value="${e(m.key)}" ${checked?'checked':''}>
    <span>${e(m.name)}<small>${status}</small></span><b>${m.net==null?'':money(m.net)}</b>
    </label>${stamp}${[m.error,...(m.notes||[])].filter(Boolean).map(n=>`<p class="sync-alert">${e(n)}</p>`).join('')}</div>`;
}

function syncSettings(){
  const data=state.sync, s=data.settings;
  syncDialog.innerHTML=`<form><div class="dialogtop between"><h2 id="sync-title">Sync settings</h2>
    <button type="button" data-cancel aria-label="Close">&times;</button></div>
    <div class="pad"><div class="between"><h3>When to sync</h3><span class="badge good">Read-only</span></div>
    <p class="caption">You can always use Sync portfolio for an extra refresh.</p>
    <div class="sync-group">
      <label><input type="checkbox" name="onOpen" ${s.onOpen?'checked':''}><span>When I open Meridian<small>Refresh when the dashboard loads.</small></span></label>
      <label><input type="checkbox" name="daily" ${s.daily?'checked':''}><span>Every day<small>Local computer time</small></span>
        <input type="time" name="at" aria-label="Daily sync time" required value="${e(s.at)}" ${!s.daily?'disabled':''}></label>
    </div>
    <p class="caption">Enabling daily sync creates a Windows task. It can run with Meridian closed while you're signed in. Windows can catch up after sleep. Turning it off removes the task.</p>
    <h3>Snapshot history</h3>
    <div class="sync-group"><label><input type="checkbox" name="autoCapture" ${s.autoCapture?'checked':''}>
      <span>Save the first complete sync each day<small>Later syncs only refresh the dashboard. You can still save a manual snapshot.</small></span>
    </label></div>
    <h3>Linked accounts</h3>
    <p class="caption">Choose accounts to track. Empty accounts stay hidden until funded. Excluding an account leaves saved snapshots intact.</p>
    <div class="sync-group">${data.catalog.map(m=>accountOption(m,s)).join('')||'<p class="caption">Run Sync portfolio to find accounts.</p>'}</div>
    <p class="caption">${data.attempted?'Last attempt '+e(localStamp(data.attempted))+' · '+e({open:'On open',manual:'Manual',daily:'Scheduled'}[data.mode]):'No sync attempts yet.'}</p>
    </div><div class="end"><div class="error" role="alert"></div><button type="button" data-cancel>Cancel</button>
    <button type="submit" class="primary" ${syncing||data.busy?'disabled':''}>${syncing||data.busy?'Sync in progress':'Save settings'}</button></div></form>`;
  const form=$('form',syncDialog), controls=form.elements;
  const time=controls.namedItem('at'), daily=controls.namedItem('daily');
  daily.onchange=()=>{time.disabled=!daily.checked;};
  for(const b of all('[data-cancel]',form)) b.onclick=()=>syncDialog.close();
  form.onsubmit=async evt=>{
    evt.preventDefault();
    if(scheduleSaving) return;
    const excluded=all('[name=account]:not(:checked)',form).map(box=>box.value);
    const payload={revision:data.revision,onOpen:controls.namedItem('onOpen').checked,
      daily:daily.checked,at:daily.checked?time.value:s.at,autoCapture:controls.namedItem('autoCapture').checked,excluded};
    scheduleSaving=true;
    const submit=$('[type=submit]',form);
    submit.textContent='Saving…';
    for(const item of form.elements) item.disabled=true;
    try{
      const result=await api('sync/settings',payload);
      syncDialog.close();
      await acceptSync(result);
      notify('Sync settings saved.');
      if(JSON.stringify(excluded)!==JSON.stringify(s.excluded)) await runSync('manual');
    }catch(err){
      for(const item of form.elements) item.disabled=false;
      time.disabled=!daily.checked;
      submit.textContent='Save settings';
      $('.error',form).textContent=err.message;
    }finally{scheduleSaving=false;}
  };
  syncDialog.showModal();
  syncDialog.scrollTop=0;
}
syncDialog.addEventListener('cancel',evt=>{if(scheduleSaving) evt.preventDefault();});
$('#sync-bar').addEventListener('click',evt=>{
  const action=evt.target.closest('button')?.dataset.sync;
  if(action==='settings') syncSettings();
  if(action==='run') runSync('manual');
  if(action==='show') showSynced();
});

async function pollSync(){
  if(syncing||polling||document.hidden||modal.open||syncDialog.open) return;
  polling=true;
  try{
    const previous=state.sync, result=await api('sync');
    if(state.sync!==previous||syncing||modal.open||syncDialog.open) return;
    if(result.revision!==previous.revision||result.busy!==previous.busy||result.capture.day!==previous.capture.day){
      const fresh=result.preview?.version!==previous.preview?.version;
      await acceptSync(result,fresh&&state.page!=='history'&&(state.live||state.idx===state.rows.length-1||state.demo));
    }
  }catch{notify('Sync status unavailable. Check the server and reload Meridian.',true);}
  finally{polling=false;}
}

async function startSync(){
  const data=await api('sync');
  await acceptSync(data,state.page!=='history');
  if(data.settings.onOpen||data.settings.daily) await runSync('open');
  if(!state.rows.length&&!state.sync.preview&&!state.sync.attempted&&!modal.open) await load(true,null,true);
  setInterval(pollSync,15000);
  document.addEventListener('visibilitychange',pollSync);
}
