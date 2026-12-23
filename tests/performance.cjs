// Optional chart checks using only built-in Node modules. No browser, network or user data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../meridian/web/performance.js'), 'utf8');
const app = fs.readFileSync(require.resolve('../meridian/web/app.js'), 'utf8');
const chart = {when: row => row.date || row.saved.slice(0,10), state:{live:false}};
vm.runInNewContext(app.slice(app.indexOf("let accountKey="),app.indexOf("function accountSwitch")),chart);
vm.runInNewContext(source,chart);

function sample(date, value, automatic=false) {
  return {
    date, oldestSource:automatic?date:null, report:{assets:value+350},
    accounts:[
      {name:'First',type:'Individual',cash:100,positions:[{ticker:'ABC',value}]},
      {name:'Second',type:'IRA',cash:null,positions:[{ticker:'ABC',value:250}]}
    ],
    accountViews:[{report:{assets:value+100},interval:{}},{report:{assets:250},interval:{}}]
  };
}
const rows = [
  sample('2025-12-31',100),sample('2026-01-01',175),
  sample('2026-01-01',200,true),sample('2026-01-01',250),
  sample('2026-01-08',300),sample('2026-01-08',400)
];
chart.state.rows=rows;
const pts=chart.chartSources(false,'');
const daily=chart.displayPoints(pts,'All',false,'');
assert.equal(daily.length,3);
assert.equal(daily[1].idx,3); // last observation, even after automatic capture
assert.equal(daily[1].value,600);
assert.equal(daily[2].value,750);
assert.equal(daily[2].day-daily[1].day,7);
assert.equal(chart.windowFor(pts,'1W').rows[0].idx,3);
assert.equal(chart.windowFor(pts,'YTD').rows[0].idx,1);
assert.equal(chart.windowFor(pts,'All').rows.length,6);
assert.equal(chart.windowFor([],'1M').rows.length,0);
assert.equal(chart.chartSources(false,'ABC')[3].balance,500);
assert.equal(chart.chartSources(false,'XYZ')[1].balance,null);
vm.runInNewContext('accountKey=accountId(state.rows[0].accounts[0])',chart);
assert.equal(chart.chartSources(false,'')[3].balance,350);
assert.equal(chart.chartSources(false,'ABC')[3].balance,250);
vm.runInNewContext('accountKey="missing"',chart);
assert.equal(chart.chartSources(false,'')[0].balance,null);
vm.runInNewContext('accountKey=""',chart);
const changed=[{...pts[0],group:'one'},...pts.slice(1)];
assert.equal(chart.windowFor(changed,'1M').rows.length,5);
assert.equal(chart.windowFor(changed,'All',true).rows.length,6);
const example=[{}, {row:{interval:{factor:1.1,flow:50000,gain:10000}}},
  {row:{interval:{factor:0.9,flow:0,gain:-16000}}}];
const result=chart.estimate(example);
assert.equal(result.gain,-6000);
assert.equal(result.flows,50000);
assert(Math.abs(result.rate+1)<1e-9);
assert.equal(chart.estimate([...example,{row:{interval:{reason:'Cash flow unknown'}}}]).rate,undefined);
const prior=[sample('2026-01-07',25),sample('2026-01-07',35),sample('2026-01-08',45)];
chart.state.rows=prior;
const day=chart.windowFor(chart.chartSources(false,''),'1D');
assert.equal(day.rows[0].balance,385);
assert.equal(day.rows.length,2);
console.log('Account selection, ranges, contributions, compounding, holdings and missing-data checks passed.');
