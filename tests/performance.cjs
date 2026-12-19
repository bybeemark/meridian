// Optional chart checks using only built-in Node modules. No browser, network or user data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../meridian/web/performance.js'), 'utf8');
const chart = {when: row => row.date || row.saved.slice(0, 10)};
vm.runInNewContext(source, chart);

function sample(date, value, automatic=false) {
  return {
    date, oldestSource: automatic ? date : null, report:{assets:value + 350},
    accounts:[
      {name:'First', cash:100, positions:[{ticker:'ABC',value}]},
      {name:'Second', cash:null, positions:[{ticker:'ABC',value:250}]}
    ]
  };
}

const rows = [
  sample('2025-12-31',100), sample('2026-01-01',175),
  sample('2026-01-01',200,true), sample('2026-01-01',250),
  sample('2026-01-08',300), sample('2026-01-08',400)
];
const totals = chart.dailySeries(rows,'portfolio');
assert.equal(totals.length,3);
assert.equal(totals[1].idx,2);
assert.equal(totals[1].value,550);
assert.equal(totals[2].value,750);
assert.equal(totals[2].day - totals[1].day,7);
assert.equal(chart.withinPeriod(totals,'1W').length,2);
assert.equal(chart.withinPeriod(totals,'YTD').length,2);
assert.equal(chart.withinPeriod(totals,'All').length,3);
assert.equal(chart.dailySeries(rows,'account','First')[1].value,300);
assert.equal(chart.dailySeries(rows,'holding','ABC')[1].value,450);
assert.equal(chart.dailySeries(rows,'holding','XYZ')[1].value,null);
assert.equal(chart.dailySeries(rows,'account','Missing')[0].value,null);
assert.equal(chart.withinPeriod([],'1M').length,0);
console.log('Daily selection, ranges, accounts, combined holdings and missing data passed.');
