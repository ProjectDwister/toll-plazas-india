/* Vehicle-class analysis: six source classes, missingness preserved. */
"use strict";
const vehicleColors=["#0c9189","#3987bd","#90a8d2","#e8b260","#b27b9f","#758c9f"];

function vehicleScopeRows(data,scope,id){
  const list=scope==="national"?data.national:scope==="invit"?data.invits:
    scope==="asset"?data.assets:data.states;
  const key=scope==="invit"?"invitId":scope==="asset"?"assetId":scope==="state"?"state":null;
  return key?list.filter(r=>r[key]===id):list;
}
function vehicleClassBar(items,valueKey,labels){
  const total=items.reduce((a,r)=>a+Number(r[valueKey]||0),0);
  if(total<=0)return '<div class="chart-empty">No observed class values in the selected reporting month.</div>';
  return '<div class="vehicle-stack" role="img" aria-label="Known source vehicle-class mix">'+
    items.map((r,i)=>'<div class="vehicle-stack-piece" style="width:'+(Number(r[valueKey]||0)/total*100).toFixed(3)+'%;background:'+vehicleColors[i%vehicleColors.length]+'">'+
      '<span class="sr-only">'+escapeHTML(labels.get(r.class)||r.class)+" "+escapeHTML(number(Number(r[valueKey]||0)/total*100,2))+'%</span></div>').join("")+
    '</div><div class="vehicle-legend">'+items.map((r,i)=>
     '<div class="vehicle-legend-item"><span class="vehicle-swatch" style="background:'+vehicleColors[i%vehicleColors.length]+'"></span>'+
     '<span>'+escapeHTML(labels.get(r.class)||r.class)+'</span>'+
     '<strong>'+escapeHTML(number(Number(r[valueKey]||0)/total*100,1))+'%</strong></div>').join("")+'</div>';
}
function renderVehicles(vehicles,trusts,assets){
  const months=[...new Set(vehicles.national.map(r=>r.month))].reverse();
  if(!months.includes(STATE.vehicleMonth))STATE.vehicleMonth=months[0];
  if(!["national","invit","asset","state"].includes(STATE.vehicleScope))STATE.vehicleScope="national";
  if(!["collection","transactions"].includes(STATE.vehicleMetric))STATE.vehicleMetric="collection";
  if(!vehicles.classes.some(x=>x.id===STATE.vehicleClass))STATE.vehicleClass=vehicles.classes[0].id;
  const scope=STATE.vehicleScope;
  const options=scope==="invit"?trusts.trusts:
    scope==="asset"?assets.assets.map(x=>({id:x.id,name:x.name})):
    scope==="state"?[...new Set(vehicles.states.map(r=>r.state))].sort().map(s=>({id:s,name:s})):[];
  if(scope!=="national"&&!options.some(x=>x.id===STATE.vehicleId))STATE.vehicleId=options[0]?.id||"";
  const labels=new Map(vehicles.classes.map(x=>[x.id,x.label]));
  const filtered=vehicleScopeRows(vehicles,scope,STATE.vehicleId);
  const latest=vehicles.classes.map(x=>filtered.find(r=>r.month===STATE.vehicleMonth&&r.class===x.id)||
    {month:STATE.vehicleMonth,class:x.id,observedRows:0,transactionsKnown:null,transactionsComplete:null,
     collectionKnownCr:null,collectionCompleteCr:null,missingCollectionRows:0,missingTransactionRows:0});
  const amount=latest.reduce((n,x)=>n+Number(x.collectionKnownCr||0),0);
  const volume=latest.reduce((n,x)=>n+Number(x.transactionsKnown||0),0);
  const missing=latest.reduce((n,x)=>n+x.missingCollectionRows,0);
  const label=scope==="national"?"India · all reported IHMCL plazas":
    options.find(x=>x.id===STATE.vehicleId)?.name||"Unselected segment";
  ROOT.innerHTML=head("TRANSACTION MIX","Vehicle-class analytics",
    "Six original IHMCL vehicle classes, reported ETC amount, transaction volume, percentage mix and implied average revenue per ETC transaction.",
    badge("Six PDF vehicle classes","ok"))+
    '<div class="note warning"><strong>Scope:</strong> National figures use every original reported source row. The InvIT/asset view includes only verified full-month eligible toll-right records. State views contain only accepted, nonduplicate NHAI plaza identities. Class subtotals are not silently reconciled to the PDF grand total when source figures differ.</div>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Choose a segment</h2><p class="panel-desc">Missing class cells remain unknown; the displayed mix uses only known class values.</p></div>'+btnExport("vehicleExport","Download class data ↓")+'</div>'+
    '<div class="controlrow"><div class="field medium"><label for="vehicleScope">VIEW</label><select id="vehicleScope" class="select">'+
    [["national","India · all reported"],["invit","InvIT / Trust"],["asset","Road asset"],["state","State / UT · matched NHAI"]].map(x=>
    '<option value="'+x[0]+'"'+selected(x[0],STATE.vehicleScope)+'>'+x[1]+'</option>').join("")+'</select></div>'+
    (scope!=="national"?'<div class="field wide"><label for="vehicleId">ENTITY</label><select id="vehicleId" class="select">'+
    options.map(x=>'<option value="'+escapeHTML(x.id)+'"'+selected(x.id,STATE.vehicleId)+'>'+escapeHTML(x.name)+'</option>').join("")+'</select></div>':'')+
    '<div class="field medium"><label for="vehicleMonth">MONTH</label><select id="vehicleMonth" class="select">'+months.map(m=>
    '<option value="'+m+'"'+selected(m,STATE.vehicleMonth)+'>'+escapeHTML(month(m))+'</option>').join("")+'</select></div>'+
    '<div class="field medium"><label for="vehicleMetric">SHARE BY</label><select id="vehicleMetric" class="select"><option value="collection"'+selected("collection",STATE.vehicleMetric)+'>Toll collections (₹)</option><option value="transactions"'+selected("transactions",STATE.vehicleMetric)+'>FASTag transactions</option></select></div></div></section>'+
    '<div class="page-pretitle performance-label">'+escapeHTML(label)+' · '+escapeHTML(month(STATE.vehicleMonth))+'</div>'+
    '<div class="metric-grid">'+metricCard("CLASS COLLECTIONS · KNOWN",cr(amount),"Sum of available class fields","accent")+
      metricCard("CLASS ETC TRANSACTIONS",number(volume),"Known vehicle-class transaction cells","blue")+
      metricCard("MISSING AMOUNT CELLS",number(missing),"Across six classes and selected rows","gold")+
      metricCard("AVERAGE ₹ / TRANSACTION",volume>0&&missing===0?"₹"+number(amount*10000000/volume,2):"—",
      missing>0?"Unavailable · incomplete amount cells":"Derived from class subtotals","grey")+'</div>'+
    '<div class="columns"><section class="panel"><div class="panel-head"><div><h2 class="panel-title">Six-class composition</h2><p class="panel-desc">Percentage of known class subtotals; partial class amounts are explicitly marked.</p></div></div><div id="vehicleStack"></div></section>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Class trend</h2><p class="panel-desc">Historical observations for the selected vehicle class and source entity.</p></div></div>'+
    '<div class="controlrow"><div class="field medium"><label for="vehicleClass">VEHICLE CLASS</label><select id="vehicleClass" class="select">'+vehicles.classes.map(x=>
    '<option value="'+escapeHTML(x.id)+'"'+selected(x.id,STATE.vehicleClass)+'>'+escapeHTML(x.label)+'</option>').join("")+'</select></div></div>'+
    '<div class="chart" id="vehicleTrend"></div><p class="detail-note">The same segment can contain different toll plazas over time. For a like-for-like trend, use Performance lab or Toll Collection Alerts.</p></section></div>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Vehicle class scorecard</h2><p class="panel-desc">Amounts use owner-confirmed INR, 1 crore = ₹1,00,00,000. ₹ per transaction is shown only when the entire selected class has both complete amount and transaction cells.</p></div></div><div id="vehicleTable"></div></section>';
  const valKey=STATE.vehicleMetric==="collection"?"collectionKnownCr":"transactionsKnown";
  document.getElementById("vehicleStack").innerHTML=vehicleClassBar(latest,valKey,labels);
  const denominator=latest.reduce((n,x)=>n+Number(x[valKey]||0),0);
  document.getElementById("vehicleTable").innerHTML=table(
    ["VEHICLE CLASS","ETC TRANSACTIONS","COLLECTIONS (₹ CR)","MIX","₹ / ETC TRANSACTION","DATA QUALITY"],
    latest.map(r=>rowCells([
      '<span class="name">'+escapeHTML(labels.get(r.class)||r.class)+'</span>',
      escapeHTML(number(r.transactionsKnown)),escapeHTML(cr(r.collectionKnownCr)),
      escapeHTML(denominator>0?number(Number(r[valKey]||0)/denominator*100,1)+"%":"—"),
      r.collectionCompleteCr!==null&&r.transactionsComplete!==null&&r.transactionsComplete>0?
        "₹"+escapeHTML(number(Number(r.collectionCompleteCr)*10000000/r.transactionsComplete,2)):"—",
      r.missingCollectionRows||r.missingTransactionRows?
        badge("Partial · "+(r.missingCollectionRows+r.missingTransactionRows)+" missing cells","warn"):
        r.observedRows?badge("Complete class cells","ok"):badge("No reported rows","neutral")
    ])));
  function trend(){
    const arr=filtered.filter(x=>x.class===STATE.vehicleClass).sort((a,b)=>a.month.localeCompare(b.month))
      .map(r=>({month:r.month,metric:STATE.vehicleMetric==="collection"?r.collectionKnownCr:r.transactionsKnown}));
    document.getElementById("vehicleTrend").innerHTML=svgChart(arr,"metric",{
      label:labels.get(STATE.vehicleClass)+" historical "+STATE.vehicleMetric,
      money:STATE.vehicleMetric==="collection",
    });
  }
  document.getElementById("vehicleClass").onchange=e=>{STATE.vehicleClass=e.target.value;trend()};
  trend();
  for(const [id,key] of [["vehicleScope","vehicleScope"],["vehicleId","vehicleId"],
    ["vehicleMonth","vehicleMonth"],["vehicleMetric","vehicleMetric"]]){
    const control=document.getElementById(id);
    if(control)control.onchange=e=>{STATE[key]=e.target.value;if(key==="vehicleScope")STATE.vehicleId="";renderVehicles(vehicles,trusts,assets)};
  }
  document.getElementById("vehicleExport").onclick=()=>downloadCsv(
    "vehicle-class-"+STATE.vehicleScope+"-"+STATE.vehicleId+"-"+STATE.vehicleMonth+".csv",latest,
    ["month","class","observedRows","transactionsKnown","transactionsComplete","collectionKnownCr","collectionCompleteCr",
     "missingCollectionRows","missingTransactionRows"]
  );
}
