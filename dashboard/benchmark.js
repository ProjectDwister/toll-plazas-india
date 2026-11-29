/* Seven-trust benchmarking with eligibility-qualified like-for-like cohorts. */
"use strict";
function benchmarkMetricValue(r,metric){
  return r&&r[metric]!==null&&r[metric]!==undefined?Number(r[metric]):null;
}
function renderBenchmark(invits,perf,overview){
  const months=overview.national.map(x=>x.month).reverse();
  if(!months.includes(STATE.benchmarkMonth))STATE.benchmarkMonth=months[0];
  if(!["yoy","mom"].includes(STATE.benchmarkPeriod))STATE.benchmarkPeriod="yoy";
  if(!["collectionGrowthPct","transactionsGrowthPct","revenuePerTransactionCurrent","collectionCurrentCr"].includes(STATE.benchmarkMetric))
    STATE.benchmarkMetric="collectionGrowthPct";
  if(!["0","1","3","5"].includes(STATE.benchmarkMin))STATE.benchmarkMin="1";
  const monthRows=new Map(perf.portfolios.filter(r=>r.month===STATE.benchmarkMonth&&r.period===STATE.benchmarkPeriod).map(r=>[r.id,r]));
  const scopeRows=new Map(invits.records.filter(r=>r.month===STATE.benchmarkMonth).map(r=>[r.id,r]));
  const metrics=[
    ["collectionGrowthPct","ETC collection change (%)"],
    ["transactionsGrowthPct","FASTag transaction change (%)"],
    ["revenuePerTransactionCurrent","₹ per ETC transaction"],
    ["collectionCurrentCr","Matched same-plaza collections (₹ cr)"]
  ];
  const labels=new Map(metrics);
  const trusts=invits.trusts.map(t=>({
    id:t.id,name:t.name,...(monthRows.get(t.id)||{}),monthly:scopeRows.get(t.id)
  }));
  ROOT.innerHTML=head("INVESTMENT RESEARCH","InvIT benchmarking",
    "Compare operating road InvITs on eligible like-for-like traffic and collections, keeping toll-right dates and common-plaza coverage visible.",
    badge(invits.trusts.length+" trusts · source-qualified","ok"))+
    '<div class="note warning"><strong>Comparison policy:</strong> only source rows with verified full-month toll rights to the same InvIT and concession in both periods enter a like-for-like panel. Different trusts have different panel coverage, so a ranking is an analytical screen—not a comparison of complete portfolio revenue or returns.</div>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Peer comparison</h2><p class="panel-desc">Choose the month, growth horizon and metric. Non-comparable or annuity-only trusts remain visible without fabricated zeroes.</p></div>'+btnExport("benchmarkExport","Export peer screen ↓")+'</div>'+
    '<div class="controlrow"><div class="field medium"><label for="benchmarkMonth">REPORT MONTH</label><select id="benchmarkMonth" class="select">'+months.map(m=>'<option value="'+m+'"'+selected(m,STATE.benchmarkMonth)+'>'+escapeHTML(month(m))+'</option>').join("")+'</select></div>'+
    '<div class="field medium"><label for="benchmarkPeriod">PERIOD</label><select id="benchmarkPeriod" class="select"><option value="yoy"'+selected("yoy",STATE.benchmarkPeriod)+'>Year-on-year</option><option value="mom"'+selected("mom",STATE.benchmarkPeriod)+'>Month-on-month</option></select></div>'+
    '<div class="field wide"><label for="benchmarkMetric">COMPARE</label><select id="benchmarkMetric" class="select">'+metrics.map(x=>'<option value="'+x[0]+'"'+selected(x[0],STATE.benchmarkMetric)+'>'+escapeHTML(x[1])+'</option>').join("")+'</select></div>'+
    '<div class="field medium"><label for="benchmarkMin">MINIMUM COMMON PLAZAS</label><select class="select" id="benchmarkMin">'+
    [["0","Any qualifying panel"],["1","At least 1"],["3","At least 3"],["5","At least 5"]].map(x=>'<option value="'+x[0]+'"'+selected(x[0],STATE.benchmarkMin)+'>'+x[1]+'</option>').join("")+'</select></div></div>'+
    '<div class="metric-grid" id="benchmarkCards"></div><div class="columns"><div class="panel benchmark-chart-panel"><h2 class="panel-title">Peer benchmark</h2><p class="panel-desc" id="benchmarkDescription"></p><div id="benchmarkBars" class="benchmark-bars"></div></div>'+
    '<div class="panel"><h2 class="panel-title">Like-for-like panel quality</h2><p class="panel-desc">Compare the data coverage before comparing percentage growth.</p><div id="benchmarkCoverage"></div></div></div>'+
    '<div class="panel"><div class="panel-head"><div><h2 class="panel-title">Full peer scorecard</h2><p class="panel-desc">Direct links open each trust's dated attribution history.</p></div></div><div id="benchmarkTable"></div></div></section>';
  function draw(){
    const now=STATE.benchmarkMonth,metric=STATE.benchmarkMetric,min=Number(STATE.benchmarkMin);
    const base=perf.portfolios.filter(r=>r.month===now&&r.period===STATE.benchmarkPeriod);
    const compare=base.map(r=>({
      ...r,name:invits.trusts.find(x=>x.id===r.id)?.name||r.id,
      monthStatus:scopeRows.get(r.id)?.status||"unknown",
      eligible:(r.validPairedPlazas>=min&&r.validPairedPlazas>0&&r[metric]!==null)
    }));
    const qualified=compare.filter(r=>r.eligible).sort((a,b)=>Number(b[metric])-Number(a[metric]));
    const unmatched=compare.filter(r=>!r.eligible).sort((a,b)=>a.name.localeCompare(b.name));
    const highest=qualified[0],lowest=qualified.at(-1),denom=compare.filter(r=>r.validPairedPlazas>0).length;
    document.getElementById("benchmarkCards").innerHTML=
      metricCard("ELIGIBLE INVITS",number(qualified.length),compare.length+" researched trusts","accent")+
      metricCard("BEST METRIC",highest?metric==="collectionCurrentCr"?cr(highest[metric]):metric==="revenuePerTransactionCurrent"?"₹"+number(highest[metric],2):alertSigned(highest[metric]):"—",highest?highest.name:"No comparable entity","blue")+
      metricCard("WORST METRIC",lowest?metric==="collectionCurrentCr"?cr(lowest[metric]):metric==="revenuePerTransactionCurrent"?"₹"+number(lowest[metric],2):alertSigned(lowest[metric]):"—",lowest?lowest.name:"No comparable entity","gold")+
      metricCard("TRUSTS WITH COMMON PLAZAS",number(denom),"Even one matched plaza ≠ full portfolio","grey");
    document.getElementById("benchmarkDescription").textContent=labels.get(metric)+" · "+month(now)+" vs "+
      month(qualified[0]?.previousMonth||base[0]?.previousMonth)+" · qualified same-plaza panel only";
    if(qualified.length){
      const max=Math.max(1,...qualified.map(r=>Math.abs(Number(r[metric]))));
      document.getElementById("benchmarkBars").innerHTML=qualified.map(r=>{
        const v=Number(r[metric]),width=Math.max(.8,Math.abs(v)/max*100);
        const value=metric==="collectionCurrentCr"?cr(v):metric==="revenuePerTransactionCurrent"?"₹"+number(v,2):alertSigned(v);
        return '<div class="bar-group"><div class="bar-label"><span><a class="inline-link" href="#invits?id='+encodeURIComponent(r.id)+'">'+escapeHTML(r.name)+'</a></span><strong class="'+(v<0?"growth-rate down":"growth-rate up")+'">'+escapeHTML(value)+'</strong></div>'+
        '<div class="bar-track"><div class="bar-fill '+(v<0?"negative":"")+'" style="width:'+width.toFixed(2)+'%"></div></div>'+
        '<span class="foot-label">'+number(r.validPairedPlazas)+" common plazas · "+niceStatus(r.comparisonStatus)+'</span></div>';
      }).join("");
    }else document.getElementById("benchmarkBars").innerHTML='<div class="chart-empty">No trusts have a comparable eligible panel for this period and minimum plaza count.</div>';
    const complete=compare.filter(r=>r.samePanelComplete).length;
    const withMissing=compare.length-complete;
    document.getElementById("benchmarkCoverage").innerHTML=
      '<div class="mini-stat-grid">'+detailValue("Complete eligible panels",number(complete))+detailValue("Partial / missing panels",number(withMissing))+detailValue("Eligible trust comparisons",number(qualified.length))+'</div>'+
      '<div class="note warning">A complete comparison panel covers all *eligible linked* plazas in both periods. It does not imply the portfolio is complete. Assets without accepted IDs, missing source amounts or legal proof remain outside the panel.</div>';
    document.getElementById("benchmarkTable").innerHTML=table(
      ["TRUST","COMMON PLAZAS","ETC YoY/MoM","TRANSACTION YoY/MoM","₹ / TRANSACTION","₹ CR · SAME PLAZAS","PANEL"],
      [...qualified,...unmatched].map(r=>rowCells([
        '<a class="inline-link" href="#invits?id='+encodeURIComponent(r.id)+'">'+escapeHTML(r.name)+'</a>',
        escapeHTML(number(r.validPairedPlazas)),
        '<span class="growth-rate '+performanceTrendTone(r.collectionGrowthPct)+'">'+escapeHTML(r.validPairedPlazas?performanceRate(r.collectionGrowthPct):"—")+'</span>',
        '<span class="growth-rate '+performanceTrendTone(r.transactionsGrowthPct)+'">'+escapeHTML(r.validPairedPlazas?performanceRate(r.transactionsGrowthPct):"—")+'</span>',
        r.revenuePerTransactionCurrent===null?"—":'₹'+escapeHTML(number(r.revenuePerTransactionCurrent,2)),
        escapeHTML(cr(r.collectionCurrentCr)),
        badge(r.samePanelComplete?"Complete linked panel":r.validPairedPlazas?"Partial subset":niceStatus(r.monthStatus),r.samePanelComplete?"ok":"warn")
      ])));
    document.getElementById("benchmarkExport").onclick=()=>downloadCsv(
      "invit-benchmark-"+STATE.benchmarkMonth+"-"+STATE.benchmarkPeriod+".csv",
      [...qualified,...unmatched],
      ["month","previousMonth","id","name","comparisonStatus","currentPlazas","previousPlazas","validPairedPlazas",
       "samePanelComplete","panelCoverageCurrentPct","panelCoveragePreviousPct",
       "collectionGrowthPct","transactionsGrowthPct","revenuePerTransactionCurrent","revenuePerTransactionPrevious",
       "collectionCurrentCr","collectionPreviousCr","monthStatus"]
    );
  }
  for(const [id,key] of [["benchmarkMonth","benchmarkMonth"],["benchmarkPeriod","benchmarkPeriod"],
    ["benchmarkMetric","benchmarkMetric"],["benchmarkMin","benchmarkMin"]]){
    document.getElementById(id).onchange=e=>{STATE[key]=e.target.value;renderBenchmark(invits,perf,overview)};
  }
  draw();
}
