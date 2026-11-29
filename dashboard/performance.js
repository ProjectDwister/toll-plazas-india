/* Performance Lab: evidence-qualified national and like-for-like panels. */
"use strict";

function performanceRate(value){
  if(value===null||value===undefined||value==="")return "—";
  const n=Number(value);
  if(!Number.isFinite(n))return "—";
  return (n>0?"+":"")+number(n,1)+"%";
}
function performanceTrendTone(value){
  if(value===null||value===undefined||value==="")return "neutral";
  return Number(value)<0?"down":"up";
}
function monthComparisonChart(records,field,kind){
  const rows=records.slice(-26).filter(x=>x.month);
  const values=rows.map(x=>x[field]===null?null:Number(x[field]));
  const valid=values.filter(x=>x!==null&&Number.isFinite(x));
  if(!valid.length)return '<div class="chart-empty">No comparable '+escapeHTML(kind)+' growth observations for these dates. Missing is not zero.</div>';
  const max=Math.max(1, ...valid.map(v=>Math.abs(v)))*1.12;
  const w=940,h=278,l=54,r=16,top=19,bottom=38,inner=w-l-r,mid=top+(h-top-bottom)/2;
  const step=inner/rows.length,bw=Math.min(23,step*.62);
  let html='<svg viewBox="0 0 '+w+' '+h+'" role="img" aria-label="'+escapeHTML(kind)+' growth over time (percentage)">';
  for(let tick of [-1,0,1]){
    const y=mid-tick*(mid-top);
    html+='<line x1="'+l+'" x2="'+(w-r)+'" y1="'+y+'" y2="'+y+'" stroke="'+(tick===0?"#9fb9c7":"#e2eaf0")+'" stroke-dasharray="'+(tick===0?"0":"3 4")+'"/>';
    html+='<text x="'+(l-9)+'" y="'+(y+4)+'" text-anchor="end" font-size="11" fill="#8194a4">'+escapeHTML(number(tick*max,0))+'%</text>';
  }
  rows.forEach((row,i)=>{
    const v=values[i],x=l+i*step+(step-bw)/2;
    if(v!==null&&Number.isFinite(v)){
      const yy=mid-v/max*(mid-top);
      const height=Math.max(1,Math.abs(mid-yy));
      const y=Math.min(mid,yy);
      const color=v>=0?"#12a896":"#ce745e";
      html+='<rect x="'+x.toFixed(2)+'" y="'+y.toFixed(2)+'" width="'+bw.toFixed(2)+'" height="'+height.toFixed(2)+'" rx="2.5" fill="'+color+'"><title>'+
        escapeHTML(month(row.month)+": "+performanceRate(v))+'</title></rect>';
    }
    const stride=Math.max(1,Math.ceil(rows.length/9));
    if(i%stride===0||i===rows.length-1){
      html+='<text x="'+(x+bw/2).toFixed(2)+'" y="'+(h-11)+'" text-anchor="middle" font-size="11" fill="#8294a4">'+escapeHTML(row.month.slice(2))+'</text>';
    }
  });
  return html+'</svg>';
}

function seasonalityGrid(national){
  const byMonth=new Map(national.map(r=>[r.month,r]));
  const years=[...new Set(national.map(r=>r.month.slice(0,4)))].sort();
  const positive=national.filter(r=>r.collectionCompleteCr!==null).map(r=>Number(r.collectionCompleteCr));
  const low=positive.length?Math.min(...positive):0,high=positive.length?Math.max(...positive):1;
  const names=["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"];
  const cells=years.map(year=>{
    const months=names.map((name,index)=>{
      const key=year+"-"+String(index+1).padStart(2,"0"),row=byMonth.get(key);
      const amount=row&&row.collectionCompleteCr!==null?Number(row.collectionCompleteCr):null;
      if(amount===null){
        return '<td><div class="season-cell unavailable" title="'+escapeHTML(row?"Incomplete amount: "+month(key):"Month not imported")+'">'+(row?"Partial":"—")+'</div></td>';
      }
      const intensity=high>low?(amount-low)/(high-low):.5;
      const opacity=.18+intensity*.78;
      return '<td><div class="season-cell" style="--intensity:'+opacity.toFixed(3)+'" title="'+escapeHTML(month(key)+": "+cr(amount))+'">'+escapeHTML(number(amount,0))+'</div></td>';
    }).join("");
    return '<tr><th scope="row">'+escapeHTML(year)+'</th>'+months+'</tr>';
  }).join("");
  return '<div class="heat-scroll"><table class="heat-table"><thead><tr><th>YEAR</th>'+names.map(n=>'<th>'+n+'</th>').join("")+'</tr></thead><tbody>'+cells+'</tbody></table></div>'+
    '<p class="detail-note">Shading scales across reported complete months, not inflation-adjusted values. Partial and unavailable months are not assigned a colour or a zero amount.</p>';
}

function renderPerformance(overview,trusts,assets,performance){
  const months=overview.national.map(x=>x.month);
  if(!STATE.performanceMonth||!months.includes(STATE.performanceMonth))STATE.performanceMonth=months.at(-1);
  if(!["national","trust","asset"].includes(STATE.performanceScope))STATE.performanceScope="national";
  if(!["mom","yoy"].includes(STATE.performancePeriod))STATE.performancePeriod="yoy";
  const trustNames=new Map(trusts.trusts.map(x=>[x.id,x.name]));
  const assetNames=new Map(assets.assets.map(x=>[x.id,x.name]));
  const source=STATE.performanceScope==="national"?performance.national:
    STATE.performanceScope==="trust"?performance.portfolios:performance.assets;
  const entities=STATE.performanceScope==="trust"?trusts.trusts:
    STATE.performanceScope==="asset"?assets.assets.map(x=>({id:x.id,name:x.name})):[];
  if(STATE.performanceScope!=="national"&&!entities.some(x=>x.id===STATE.performanceId))
    STATE.performanceId=STATE.performanceScope==="trust"&&trustNames.has("irb-invit-fund")?"irb-invit-fund":entities[0]?.id||"";
  const matched=source.filter(x=>x.period===STATE.performancePeriod
    &&(STATE.performanceScope==="national"||x.id===STATE.performanceId));
  const current=matched.find(x=>x.month===STATE.performanceMonth);
  const selectedName=STATE.performanceScope==="national"?"National IHMCL reported network":
    STATE.performanceScope==="trust"?trustNames.get(STATE.performanceId):assetNames.get(STATE.performanceId);
  const ref=STATE.performancePeriod==="mom"?"previous calendar month":"same month of previous year";
  const panelMode=STATE.performanceScope!=="national";
  const completePanel=current?.samePanelComplete;
  const comparable=current?.validPairedPlazas||0;
  const scopeMessage=panelMode?
    "Same physical NHAI toll plazas, the same verified InvIT toll entitlement and asset, and non-missing source amounts and transaction counts in both months.":
    "Comparison of the total reported FASTag network. The number and identity of reporting plazas may change; this is not a same-plaza growth rate.";
  ROOT.innerHTML=head("GROWTH & SEASONALITY","Performance lab",
    "MoM and YoY comparisons built from source-qualified collections. Like-for-like InvIT and road-asset panels avoid attributing growth to acquired or transferred plazas.",
    badge(panelMode?"Same-plaza panel":"Reported network","ok"))+
    '<section class="panel performance-intro"><div class="panel-head"><div><h2 class="panel-title">Build a comparable view</h2><p class="panel-desc">Select the reporting entity and comparison month. Unknown or ineligible periods do not produce synthetic growth.</p></div>'+btnExport("exportPerformance","Download comparison CSV ↓")+'</div>'+
    '<div class="controlrow"><div class="field medium"><label for="performanceScope">SCOPE</label><select id="performanceScope" class="select">'+
    [['national','National network'],['trust','InvIT / Trust'],['asset','Road asset']].map(x=>'<option value="'+x[0]+'"'+selected(x[0],STATE.performanceScope)+'>'+x[1]+'</option>').join("")+'</select></div>'+
    (panelMode?'<div class="field wide"><label for="performanceEntity">ENTITY</label><select id="performanceEntity" class="select">'+entities.map(e=>'<option value="'+escapeHTML(e.id)+'"'+selected(e.id,STATE.performanceId)+'>'+escapeHTML(e.name)+'</option>').join("")+'</select></div>':'')+
    '<div class="field medium"><label for="performancePeriod">COMPARISON</label><select id="performancePeriod" class="select"><option value="yoy"'+selected('yoy',STATE.performancePeriod)+'>Year-on-year</option><option value="mom"'+selected('mom',STATE.performancePeriod)+'>Month-on-month</option></select></div>'+
    '<div class="field medium"><label for="performanceMonth">CURRENT MONTH</label><select id="performanceMonth" class="select">'+months.slice().reverse().map(m=>'<option value="'+m+'"'+selected(m,STATE.performanceMonth)+'>'+escapeHTML(month(m))+'</option>').join("")+'</select></div></div>'+
    '<div class="note"><strong>Comparison policy: </strong>'+escapeHTML(scopeMessage)+'</div></section>'+
    '<div class="page-pretitle performance-label">'+escapeHTML(selectedName||"Source-qualified entity")+
    ' · '+escapeHTML(month(STATE.performanceMonth))+' vs '+escapeHTML(current?month(current.previousMonth):ref)+'</div>'+
    '<div class="metric-grid">'+
    metricCard("ETC COLLECTION GROWTH",performanceRate(current?.collectionGrowthPct),panelMode?number(comparable)+" paired plazas in both months":"Complete source totals required","accent")+
    metricCard("FASTAG TRAFFIC GROWTH",performanceRate(current?.transactionsGrowthPct),
      panelMode?"Same valid physical-plaza panel":"Reported network; changing coverage","blue")+
    metricCard(panelMode?"COMPARABLE PLAZAS":"REPORTING PLAZAS",
      panelMode?number(comparable):number(current?.currentSourceRows),panelMode?
      (number(current?.currentPlazas)+" current / "+number(current?.previousPlazas)+" prior"):
      ("Current vs "+number(current?.previousSourceRows)+" prior"),"gold")+
    metricCard("₹ PER ETC TRANSACTION",
      current?.revenuePerTransactionCurrent==null?"—":"₹"+number(current.revenuePerTransactionCurrent,2),
      "On compared amounts · not the advertised toll tariff","grey")+"</div>"+
    '<div class="columns"><section class="panel"><div class="panel-head"><div><h2 class="panel-title">Monthly percentage change</h2><p class="panel-desc">Bars show observed, eligible source comparisons only. Flat zero means actual zero growth, not missing.</p></div></div>'+
    '<div class="controlrow"><div class="field medium"><label for="performanceMeasure">CHART SERIES</label><select id="performanceMeasure" class="select"><option value="collection">ETC collection change (%)</option><option value="transactions">FASTag transaction change (%)</option></select></div></div>'+
    '<div class="chart" id="performanceChart"></div><div class="legend"><i class="legend-dot"></i><span>Positive growth</span><i class="legend-dot" style="background:#ce745e"></i><span>Negative growth</span></div>'+
    '<p class="detail-note">The plotted baseline is the '+escapeHTML(ref)+'. National figures require complete reported collection months; InvIT and road comparisons require verified common-plaza source data.</p></section>'+
    '<section class="panel"><h2 class="panel-title">Comparison eligibility</h2><p class="panel-desc">Physical plaza and owner coverage qualify what the percentage does—and does not—represent.</p>'+
    '<div class="panel-eligibility" id="eligibility"></div></section></div>'+
    (STATE.performanceScope==="national"?'<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Collection seasonality</h2><p class="panel-desc">Monthly reported ETC collections (₹ crore) across imported years. Hover over a cell for the exact figure.</p></div></div>'+
       seasonalityGrid(overview.national)+'</section>':'')+
    (STATE.performanceScope==="trust"?'<section class="panel"><div class="panel-head"><div><h2 class="panel-title">All trusts · same month</h2><p class="panel-desc">Not a portfolio growth ranking: different trusts can have different matched-panel sizes. Review the comparable plaza count.</p></div></div><div id="performancePeers"></div></section>':'')+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Monthly comparison audit</h2><p class="panel-desc">The denominator, common plaza count and qualifying status remain visible for each comparison.</p></div></div><div id="performanceTable"></div></section>';
  const elements={
    scope:document.getElementById("performanceScope"),
    entity:document.getElementById("performanceEntity"),
    period:document.getElementById("performancePeriod"),
    month:document.getElementById("performanceMonth"),
    measure:document.getElementById("performanceMeasure")
  };
  elements.scope.onchange=e=>{STATE.performanceScope=e.target.value;STATE.performanceId="";renderPerformance(overview,trusts,assets,performance)};
  if(elements.entity)elements.entity.onchange=e=>{STATE.performanceId=e.target.value;renderPerformance(overview,trusts,assets,performance)};
  elements.period.onchange=e=>{STATE.performancePeriod=e.target.value;renderPerformance(overview,trusts,assets,performance)};
  elements.month.onchange=e=>{STATE.performanceMonth=e.target.value;renderPerformance(overview,trusts,assets,performance)};
  function chart(){
    const f=elements.measure.value==="collection"?"collectionGrowthPct":"transactionsGrowthPct";
    document.getElementById("performanceChart").innerHTML=monthComparisonChart(matched,f,elements.measure.value);
  }
  elements.measure.onchange=chart;chart();
  const policy=current?.comparisonStatus||"no eligible comparison";
  const eligibility=document.getElementById("eligibility");
  if(panelMode){
    eligibility.innerHTML='<div class="metric-grid eligibility-mini">'+
      metricCard("PAIRED PHYSICAL PLAZAS",number(current?.validPairedPlazas),"Both source periods","accent")+
      metricCard("CURRENT PANEL COVERAGE",current?.panelCoverageCurrentPct==null?"—":number(current.panelCoverageCurrentPct,1)+"%","Of fully eligible current plazas","blue")+
      metricCard("PREVIOUS PANEL COVERAGE",current?.panelCoveragePreviousPct==null?"—":number(current.panelCoveragePreviousPct,1)+"%","Of fully eligible prior plazas","gold")+
      metricCard("SAME-PLAZA PANEL",completePanel?"Complete":(comparable?"Partial":"Unavailable"),
         niceStatus(policy),"grey")+'</div>'+
      '<div class="note warning">Even a complete matched plaza panel is not necessarily a complete InvIT portfolio: plazas without verified identities or toll-right evidence are outside this comparison. Changes in asset ownership do not get counted as operational growth.</div>'+
      (STATE.performanceScope==="trust"?'<a class="inline-link" href="#invits?id='+encodeURIComponent(STATE.performanceId)+'">Open this InvIT →</a>':
        '<a class="inline-link" href="#assets?id='+encodeURIComponent(STATE.performanceId)+'">Open this asset →</a>');
  }else{
    eligibility.innerHTML='<div class="mini-stat-grid">'+
      detailValue("Source rows · this month",number(current?.currentSourceRows))+
      detailValue("Source rows · previous",number(current?.previousSourceRows))+
      detailValue("Reported collection baseline",current?.collectionGrowthPct===null?"Unavailable":"Complete")+
      '</div><div class="note warning">National growth compares source-complete monthly totals for a changing reporting network. It is not like-for-like plaza growth; month-on-month may be seasonal. The reported average ₹/transaction is not a toll tariff.</div>';
  }
  const selectedRecords=matched.slice(-18).reverse();
  document.getElementById("performanceTable").innerHTML=table([
    "MONTH","BASELINE","COLLECTION CHANGE","TRAFFIC CHANGE",panelMode?"VALID PLAZAS":"SOURCE ROWS","QUALIFICATION"
  ],selectedRecords.map(x=>rowCells([
    '<span class="name">'+escapeHTML(month(x.month))+'</span>',
    escapeHTML(month(x.previousMonth)),
    '<span class="growth-rate '+performanceTrendTone(x.collectionGrowthPct)+'">'+escapeHTML(performanceRate(x.collectionGrowthPct))+'</span>',
    '<span class="growth-rate '+performanceTrendTone(x.transactionsGrowthPct)+'">'+escapeHTML(performanceRate(x.transactionsGrowthPct))+'</span>',
    escapeHTML(number(panelMode?x.validPairedPlazas:x.currentSourceRows)),
    badge(niceStatus(x.comparisonStatus),x.comparisonStatus?.startsWith("complete")?"ok":"warn")
  ])));
  if(STATE.performanceScope==="trust"){
    const peers=performance.portfolios.filter(x=>x.month===STATE.performanceMonth&&x.period===STATE.performancePeriod)
      .sort((a,b)=>(trustNames.get(a.id)||a.id).localeCompare(trustNames.get(b.id)||b.id));
    document.getElementById("performancePeers").innerHTML=table([
      "INVIT","MATCHED PLAZAS","COLLECTION CHANGE","TRAFFIC CHANGE","COVERAGE"
    ],peers.map(x=>rowCells([
      '<span class="name">'+escapeHTML(trustNames.get(x.id)||x.id)+'</span>',
      escapeHTML(number(x.validPairedPlazas)),
      '<span class="growth-rate '+performanceTrendTone(x.collectionGrowthPct)+'">'+escapeHTML(performanceRate(x.collectionGrowthPct))+'</span>',
      '<span class="growth-rate '+performanceTrendTone(x.transactionsGrowthPct)+'">'+escapeHTML(performanceRate(x.transactionsGrowthPct))+'</span>',
      badge(x.samePanelComplete?"Complete panel":x.validPairedPlazas?"Subset only":"Unavailable",
            x.samePanelComplete?"ok":"warn")
    ])));
  }
  document.getElementById("exportPerformance").onclick=()=>downloadCsv(
    "toll-performance-"+STATE.performanceScope+"-"+STATE.performancePeriod+".csv",matched,
    ["month","previousMonth","period","type","id","comparisonStatus","collectionCurrentCr",
     "collectionPreviousCr","collectionGrowthPct","transactionsCurrent","transactionsPrevious",
     "transactionsGrowthPct","revenuePerTransactionCurrent","revenuePerTransactionPrevious",
     ...(panelMode?["currentPlazas","previousPlazas","sharedPhysicalPlazas","validPairedPlazas","samePanelComplete","panelCoverageCurrentPct","panelCoveragePreviousPct"]:["currentSourceRows","previousSourceRows","basis"])]
  );
}
