/* India Toll Intelligence — source-qualified ETC analytics. */
"use strict";
const ROOT = document.getElementById("main");
const ROUTES = ["overview","alerts","benchmark","vehicles","geography","invits","performance","assets","plazas","quality"];
const TITLES = {overview:"Overview",alerts:"Toll collection alerts",benchmark:"InvIT benchmarking",vehicles:"Vehicle-class analysis",geography:"State geography",invits:"InvIT portfolios",performance:"Performance lab",assets:"Road assets",plazas:"Toll plazas",quality:"Data quality"};
const cache = new Map();
const STATE = {
  year:"all",series:"collection",trust:"irb-invit-fund",asset:"",
  assetMode:"all",assetTrust:"all",assetSearch:"",
  plaza:"",plazaSearch:"",plazaState:"all",plazaMapped:false,
  reviewPriority:"all",reviewSearch:"",route:"overview",
  performanceScope:"national",performancePeriod:"yoy",performanceMonth:"",performanceId:"",
  alertMonth:"",alertPeriod:"yoy",alertEntity:"all",alertDirection:"all",alertConfidence:"all",
  alertSort:"absAmount",alertMinChange:"10",alertSearch:"",alertAsset:"",alertInvit:"",alertDetail:"",
  benchmarkMonth:"",benchmarkPeriod:"yoy",benchmarkMetric:"collectionGrowthPct",benchmarkMin:"1",
  vehicleMonth:"",vehicleScope:"national",vehicleMetric:"collection",vehicleClass:"car_jeep",vehicleId:"",
  geoMonth:"",geoMetric:"collection",geoState:""
};
let VIEW_TOKEN=0;
let PLAZA_INDEX=null;
let sourceRevision;
let revisionRequest;
let reportYears=[];

async function readData(name, revision = "") {
  const query = revision ? "?v=" + encodeURIComponent(revision) : "";
  const response = await fetch("./data/" + name + ".json" + query, {cache:"no-store"});
  if (!response.ok) throw Error("Could not load " + name + " (" + response.status + ").");
  return response.json();
}

function checkRevision() {
  if (!revisionRequest) {
    revisionRequest = readData("freshness")
      .then(freshness => {
        const revision = freshness.checkedAt;
        if (!revision || Number.isNaN(Date.parse(revision))) throw Error("Invalid data timestamp.");
        const changed = revision !== sourceRevision;
        if (changed) {
          sourceRevision = revision;
          cache.clear();
          PLAZA_INDEX = null;
        }
        cache.set("freshness", Promise.resolve(freshness));
        return changed;
      })
      .finally(() => { revisionRequest = null; });
  }
  return revisionRequest;
}

function escapeHTML(x){
  return String(x??"").replaceAll("&","&amp;").replaceAll("<","&lt;")
    .replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#39;");
}
function number(x,digits=0){
  if(x===null||x===undefined||x==="")return "—";
  const n=Number(x);return Number.isFinite(n)?n.toLocaleString("en-IN",{maximumFractionDigits:digits,minimumFractionDigits:0}):"—";
}
function cr(x){return x===null||x===undefined||x===""?"—":"₹"+number(x,2)+" cr";}
function compact(x){const n=Number(x);if(!Number.isFinite(n))return "—";if(Math.abs(n)>=1e9)return (n/1e9).toFixed(1)+"bn";if(Math.abs(n)>=1e6)return(n/1e6).toFixed(1)+"m";if(Math.abs(n)>=1e3)return(n/1e3).toFixed(0)+"k";return n.toFixed(0);}
function month(m){if(!m)return "—";const [year,num]=m.split("-").map(Number);return new Date(Date.UTC(year,num-1,1)).toLocaleDateString("en-IN",{month:"short",year:"numeric",timeZone:"UTC"});}
function selected(v,current){return v===current?" selected":""}
function dateOptions(){return ["all",...reportYears].map(y=>'<option value="'+y+'"'+selected(y,STATE.year)+'>'+(y==="all"?"All available":y)+'</option>').join("");}
function isObserved(r){return r && r.rows>0 && r.collectionKnownCr!==null;}
function matchYear(rows){return STATE.year==="all"?rows:rows.filter(r=>r.month.startsWith(STATE.year));}
function get(name) {
  if (!cache.has(name)) {
    const request = readData(name, sourceRevision).catch(error => {
      if (cache.get(name) === request) cache.delete(name);
      throw error;
    });
    cache.set(name, request);
  }
  return cache.get(name);
}

function metricCard(label,value,sub,tone="grey"){
  return '<div class="metric-card '+tone+'"><div class="metric-label">'+escapeHTML(label)+'</div><div class="metric-value">'+escapeHTML(value)+'</div><div class="metric-foot">'+escapeHTML(sub)+'</div></div>';
}
function badge(text,tone="neutral"){return '<span class="pill '+tone+'">'+escapeHTML(text)+'</span>';}
function statusTone(s){
  if(!s)return "neutral";
  const v=String(s);
  if(v==="complete_portfolio_etc"||v==="complete_observed_plaza_inventory"||v==="complete")return "ok";
  if(v.includes("gap")||v.includes("partial")||v.includes("unverified")||v.includes("missing"))return "warn";
  return "neutral";
}
function niceStatus(s){return String(s||"unknown").replaceAll("_"," ");}
function notice(text){return '<div class="note warning">'+escapeHTML(text)+'</div>';}
function svgChart(rows,property,{label="Series",money=true,incompleteKey=null}={}){
  const vals=rows.map(r=>r[property]===null||r[property]===undefined?null:Number(r[property]));
  const indexes=vals.map((v,i)=>v===null?-1:i).filter(i=>i>=0&&Number.isFinite(vals[i]));
  if(!indexes.length)return '<div class="chart-empty">No verified matched observations for this selection. Missing is not zero.</div>';
  const W=880,H=290,L=65,R=20,T=20,B=40,IW=W-L-R,IH=H-T-B;
  const high=Math.max(1,...indexes.map(i=>vals[i]))*1.11;
  const xx=i=>L+(rows.length===1?IW/2:i*IW/(rows.length-1));
  const yy=v=>T+IH*(1-v/high);
  let out='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+escapeHTML(label)+' chart"><rect width="'+W+'" height="'+H+'" fill="transparent"/>';
  for(let z=0;z<=4;z++){
    const y=T+IH*z/4;
    out+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+y+'" y2="'+y+'" stroke="#e4edf3" stroke-dasharray="3 5"/>';
    out+='<text x="'+(L-10)+'" y="'+(y+4)+'" text-anchor="end" fill="#8294a4" font-size="12">'+escapeHTML(compact(high*(1-z/4)))+'</text>';
  }
  let segment=[];
  function finish(){if(segment.length>1)out+='<path d="'+segment.map((i,k)=>(k?"L":"M")+xx(i).toFixed(2)+" "+yy(vals[i]).toFixed(2)).join(" ")+'" fill="none" stroke="#0c9189" stroke-width="3.3" stroke-linejoin="round" stroke-linecap="round"/>';segment=[];}
  vals.forEach((v,i)=>{if(v===null||!Number.isFinite(v))finish();else segment.push(i);});finish();
  for(const i of indexes){
    const poor=incompleteKey?rows[i][incompleteKey]===null:false;
    const color=poor?"#dfa343":"#0c928a";
    out+='<circle cx="'+xx(i).toFixed(2)+'" cy="'+yy(vals[i]).toFixed(2)+'" r="'+(poor?4.6:3.3)+'" fill="'+color+'" stroke="#fff" stroke-width="1.3"><title>'+escapeHTML(month(rows[i].month)+": "+(money?cr(vals[i]):number(vals[i],2))+(poor?" (known subtotal; incomplete)":""))+'</title></circle>';
  }
  const step=Math.max(1,Math.ceil(rows.length/8));
  rows.forEach((r,i)=>{if(i%step!==0&&i!==rows.length-1)return;out+='<text x="'+xx(i).toFixed(2)+'" y="'+(H-12)+'" text-anchor="middle" fill="#8294a4" font-size="11">'+escapeHTML(r.month.slice(2))+'</text>'});
  return out+"</svg>";
}
function chartControl(){return '<div class="controlrow"><div class="field"><label for="filterYear">YEAR</label><select id="filterYear" class="select">'+dateOptions()+'</select></div><div class="field medium"><label for="filterMetric">METRIC</label><select class="select" id="filterMetric"><option value="collection"'+selected("collection",STATE.series)+'>ETC collections · ₹ crore</option><option value="transactions"'+selected("transactions",STATE.series)+'>FASTag transactions</option></select></div></div>';}
function chartFilters(cb){
  const year=document.getElementById("filterYear"),metric=document.getElementById("filterMetric");
  if(year)year.onchange=e=>{STATE.year=e.target.value;cb()};
  if(metric)metric.onchange=e=>{STATE.series=e.target.value;cb()};
}
function table(headers,records){
  const h='<thead><tr>'+headers.map(x=>'<th>'+escapeHTML(x)+'</th>').join("")+'</tr></thead>';
  return '<div class="table-scroller"><table class="table">'+h+'<tbody>'+records.join("")+'</tbody></table></div>';
}
function rowCells(values){
  return "<tr>"+values.map(v=>"<td>"+v+"</td>").join("")+"</tr>";
}
function sourcePdf(url){if(!/^https:\/\/(www\.)?ihmcl\.co\.in\//.test(url||""))return "—";return '<a class="inline-link" target="_blank" rel="noopener noreferrer" href="'+escapeHTML(url)+'">PDF ↗</a>';}
function downloadCsv(filename,records,headers){
  const csv=[headers.map(csvCell).join(",")].concat(records.map(r=>headers.map(h=>csvCell(r[h])).join(","))).join("\r\n");
  const url=URL.createObjectURL(new Blob(["\ufeff",csv],{type:"text/csv;charset=utf-8"}));
  const a=document.createElement("a");a.href=url;a.download=filename;document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);
}
function csvCell(value){
  let text=String(value??"");
  // Keep signed numerical growth rates numeric; guard spreadsheet formulas.
  if(/^\s*[=+@]/.test(text)||/^\s*-(?!\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*$)/.test(text))text="'"+text;
  return '"'+text.replaceAll('"','""')+'"';
}
function head(pre,title,subtitle,extra=""){
  return '<div class="page-header"><div class="page-heading-row"><div><div class="page-pretitle">'+escapeHTML(pre)+'</div><h1 class="page-title">'+escapeHTML(title)+'</h1><p class="page-desc">'+escapeHTML(subtitle)+'</p></div>'+extra+'</div></div>';
}
function btnExport(id="exportButton",text="Export CSV ↓"){return '<button type="button" class="btn" id="'+id+'">'+escapeHTML(text)+'</button>';}
function detailValue(label,value){return '<div class="mini-stat"><b>'+escapeHTML(value)+'</b><span>'+escapeHTML(label)+'</span></div>'}
function setEntityLink(route,id){
  if(!id)return;
  const address="#"+route+"?id="+encodeURIComponent(id);
  if(location.hash!==address)history.replaceState(null,"",address);
}
function makeShareButton(id){
  return '<button type="button" class="btn" id="'+id+'" title="Copy a link to this selected entity">Copy link ↗</button>';
}
function copyEntityLink(route,id,button){
  const url=location.origin+location.pathname+"#"+route+"?id="+encodeURIComponent(id);
  if(navigator.clipboard?.writeText){
    navigator.clipboard.writeText(url).then(()=>{
      const old=button.textContent;button.textContent="Copied ✓";
      setTimeout(()=>{if(button.isConnected)button.textContent=old},1800);
    }).catch(()=>window.prompt("Copy this dashboard link",url));
  }else window.prompt("Copy this dashboard link",url);
}
function noData(){return '<tr><td colspan="8" class="empty-state">No observations meet these filters.</td></tr>'}

function renderOverview(o,inv){
  const a=o.national,latest=a[a.length-1],total=latest.collectionCompleteCr!==null?latest.collectionCompleteCr:latest.collectionKnownCr;
  const oldMonth=latest.month.slice(0,4)*1-1+"-"+latest.month.slice(5);
  const previousYear=a.find(x=>x.month===oldMonth);
  const comparableGrowth=latest.collectionCompleteCr!==null && previousYear?.collectionCompleteCr!=null
    && Number(previousYear.collectionCompleteCr)>0
      ?(Number(latest.collectionCompleteCr)/Number(previousYear.collectionCompleteCr)-1)*100:null;
  const amountPerTxn=latest.collectionCompleteCr!==null && latest.transactions>0
    ?Number(latest.collectionCompleteCr)*10000000/latest.transactions:null;
  const cards='<div class="metric-grid">'+
    metricCard("LATEST REPORT",month(latest.month),a.length+" consecutive months","blue")+
    metricCard("NATIONAL ETC COLLECTIONS",cr(total),latest.collectionCompleteCr===null?"Known subtotal · incomplete rows":"Complete reported source rows","accent")+
    metricCard("FASTAG TRANSACTIONS",number(latest.transactions),"Latest monthly source report","gold")+
    metricCard("NHAI IDENTITY COVERAGE",number(latest.linkedPct,2)+"%","Matched source rows in latest month","grey")+
    "</div>";
  ROOT.innerHTML=head("TRAFFIC MONITOR","National toll overview","Monthly FASTag transactions and reported ETC collections, with source completeness and identity coverage retained.",badge(o.manifest.start+" to "+o.manifest.end,"ok"))+
    cards+'<div class="alerts-overview-link"><div><div class="banner-kicker">AUTOMATED TOLL MONITOR</div><strong>Unusual toll collection movement? Flag anything over ±10%.</strong><p>Review upward and downward deviations at the plaza, road-asset and InvIT level. Each flag links back to source-qualified history, with matched ownership and panel coverage shown.</p></div><a class="btn primary" href="#alerts">Open Toll Collection Alerts →</a></div>'+
    '<div class="insight-banner"><div><div class="banner-kicker">NEW · EVIDENCE-GATED ANALYTICS</div><strong>How much is traffic translating into collections?</strong><p>Latest complete ETC observations: '+(amountPerTxn===null?"no amount per transaction available":"₹"+escapeHTML(number(amountPerTxn,2))+" per reported FASTag transaction")+'. '+(comparableGrowth===null?"The year-on-year collection baseline is incomplete or unavailable.":"Reported-network year-on-year collection change: "+escapeHTML((comparableGrowth>=0?"+":"")+number(comparableGrowth,1))+"%.")+' These are not toll tariffs or like-for-like network growth.</p></div><a href="#performance" class="btn primary">Explore Performance lab →</a></div>'+
    '<div class="columns"><section class="panel"><div class="panel-head"><div><h2 class="panel-title">India · monthly collection trend</h2><p class="panel-desc">Known amounts include partial months where some plaza values are missing. Amber markers indicate incomplete sources.</p></div>'+btnExport("exportNational")+'</div>'+chartControl()+'<div class="chart" id="nationalChart"></div><div class="legend"><i class="legend-dot"></i><span>Reported observations</span><i class="legend-dot amber"></i><span>Incomplete collection month</span></div><p class="detail-note" id="nationalNote"></p></section>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Latest InvIT comparison</h2><p class="panel-desc">Matched ETC subtotals only, not an audited portfolio ranking.</p></div></div><div id="comparison" class="comparison"></div>'+notice("Trust holdings verified only through earlier reporting dates are not carried into the latest month. HAM-only portfolios are not allocated toll income.")+'</section></div>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Source coverage by month</h2><p class="panel-desc">Complete values require no missing collection amounts. The PDF link opens the underlying IHMCL source.</p></div></div><div id="nationalTable"></div></section>';
  function refresh(){
    const picked=matchYear(a),col=STATE.series==="collection";
    document.getElementById("nationalChart").innerHTML=svgChart(picked,col?"collectionKnownCr":"transactions",{money:col,label:col?"National ETC collections":"FASTag transactions",incompleteKey:col?"collectionCompleteCr":null});
    const missing=picked.reduce((sum,r)=>sum+r.missingAmountRows,0),disagreements=picked.reduce((sum,r)=>sum+r.sourceAmountDisagreements,0);
    document.getElementById("nationalNote").textContent=picked.length+" report months · "+number(missing)+" missing collection rows · "+number(disagreements)+" source amount/class-sum disagreements. Monetary scale is user-confirmed INR; raw PDF headings are not explicitly labelled.";
  }
  chartFilters(refresh);refresh();
  const latestMonth=inv.records.filter(r=>r.month===latest.month && r.collectionKnownCr!==null).sort((a,b)=>Number(b.collectionKnownCr)-Number(a.collectionKnownCr));
  const max=Math.max(1,...latestMonth.map(r=>Number(r.collectionKnownCr)));
  document.getElementById("comparison").innerHTML=latestMonth.length?latestMonth.map(r=>'<div class="bar-group"><div class="bar-label"><span>'+escapeHTML(r.name)+'</span><strong>'+escapeHTML(cr(r.collectionKnownCr))+'</strong></div><div class="bar-track"><div class="bar-fill" style="width:'+Math.max(1,(Number(r.collectionKnownCr)/max*100)).toFixed(2)+'%"></div></div><div class="foot-label">'+escapeHTML(r.status.replaceAll("_"," "))+'</div></div>').join(""):'<div class="empty-state">No source-qualified InvIT amounts for this month.</div>';
  const last=a.slice(-14).reverse();
  document.getElementById("nationalTable").innerHTML=table(["MONTH","ETC COLLECTIONS (₹ CR)","FASTAG TRANSACTIONS","MISSING","NHAI MATCH","SOURCE"],last.map(r=>rowCells([
    '<span class="name">'+escapeHTML(month(r.month))+'</span>',
    '<span class="name">'+escapeHTML(cr(r.collectionCompleteCr===null?r.collectionKnownCr:r.collectionCompleteCr))+'</span> '+badge(r.collectionCompleteCr===null?"Partial":"Complete",r.collectionCompleteCr===null?"warn":"ok"),
    escapeHTML(number(r.transactions)),escapeHTML(number(r.missingAmountRows)),
    escapeHTML(number(r.linkedPct,2)+"%"),sourcePdf(r.pdf)
  ])));
  document.getElementById("exportNational").onclick=()=>downloadCsv("india-toll-national-"+latest.month+".csv",a,["month","sourceRows","transactions","collectionKnownCr","collectionCompleteCr","missingAmountRows","sourceAmountDisagreements","linkedRows","assetLinkedRows","invitAttributedRows","pdf"]);
}
function renderInvits(o,d){
  const defaultTrust=d.trusts.some(x=>x.id===STATE.trust)?STATE.trust:d.trusts[0].id;STATE.trust=defaultTrust;
  const selectedTrust=d.trusts.find(x=>x.id===STATE.trust);
  const records=d.records.filter(x=>x.id===STATE.trust).sort((a,b)=>a.month.localeCompare(b.month));
  const latest=o.national[o.national.length-1].month,latestRow=records.find(x=>x.month===latest);
  setEntityLink("invits",STATE.trust);
  ROOT.innerHTML=head("PORTFOLIO MONITOR","InvIT portfolio explorer","Historical toll rights are date-bounded. Partial matched ETC values are shown separately from complete portfolio totals.",badge(d.trusts.length+" researched trusts","ok"))+
    '<div class="controlrow"><div class="field wide"><label for="trustPick">SELECT INVIT</label><select id="trustPick" class="select">'+d.trusts.map(x=>'<option value="'+escapeHTML(x.id)+'"'+selected(x.id,STATE.trust)+'>'+escapeHTML(x.name)+'</option>').join("")+'</select></div>'+makeShareButton("shareInvit")+'</div>'+
    '<div class="metric-grid">'+metricCard("LATEST OBSERVED MATCHED",cr(latestRow?.collectionKnownCr),latestRow?.status?niceStatus(latestRow.status):"Not observed","accent")+
    metricCard("VERIFIED TOLL ASSETS",number(latestRow?.assetsEligible),"Full-month entitlement count","blue")+
    metricCard("MATCHED PLAZAS",number(latestRow?.plazas),"Source identity + asset linkage","gold")+
    metricCard("COMPLETE PORTFOLIO ETC",cr(latestRow?.collectionCompleteCr),latestRow?.collectionCompleteCr!==null?"Verified complete scope":"Unavailable — not zero","grey")+"</div>"+
    '<div class="columns"><section class="panel"><div class="panel-head"><div><h2 class="panel-title">Monthly matched collection</h2><p class="panel-desc">Owner-verified toll rights; source subtotals can change as the portfolio changes.</p></div>'+btnExport("exportTrust")+'</div>'+chartControl()+'<div id="trustChart" class="chart"></div><div class="note" id="trustScope"></div></section>'+
    '<section class="panel"><h2 class="panel-title">Latest attribution quality</h2><p class="panel-desc">A reported ownership gap means evidence is outdated; it does not prove divestment.</p><div class="mini-stat-grid" id="trustQuality"></div><div class="detail-note" id="trustFoot"></div></section></div>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Month-by-month attribution</h2><p class="panel-desc">The complete-total column is blank unless independent portfolio and plaza coverage criteria pass.</p></div></div><div id="trustTable"></div></section>';
  document.getElementById("trustPick").onchange=e=>{STATE.trust=e.target.value;renderInvits(o,d)};
  document.getElementById("shareInvit").onclick=e=>copyEntityLink("invits",STATE.trust,e.currentTarget);
  function refresh(){
    const filtered=matchYear(records),col=STATE.series==="collection";
    document.getElementById("trustChart").innerHTML=svgChart(filtered,col?"collectionKnownCr":"transactionsKnown",{money:col,label:col?"Matched ETC collections":"InvIT matched transactions",incompleteKey:col?"collectionCompleteCr":null});
    const complete=filtered.filter(x=>x.collectionCompleteCr!==null).length;
    document.getElementById("trustScope").textContent=complete+" of "+filtered.length+" months have complete portfolio ETC totals. Other plotted collection amounts are known matched subtotals only. Full-month toll eligibility is checked separately from physical road traffic.";
    const last=filtered.slice(-14).reverse();
    document.getElementById("trustTable").innerHTML=table(["MONTH","KNOWN SUBTOTAL","COMPLETE ETC","MATCHED PLAZAS","FULL-MONTH ASSETS","STATUS"],last.map(r=>rowCells([
      '<span class="name">'+escapeHTML(month(r.month))+'</span>',
      escapeHTML(cr(r.collectionKnownCr)),r.collectionCompleteCr===null?"—":'<span class="name">'+escapeHTML(cr(r.collectionCompleteCr))+'</span>',
      escapeHTML(number(r.plazas)),escapeHTML(number(r.assetsEligible)),
      badge(niceStatus(r.status),statusTone(r.status))
    ])));
  }
  chartFilters(refresh);refresh();
  document.getElementById("trustQuality").innerHTML=detailValue("Fully verified toll assets",number(latestRow?.assetsEligible))+detailValue("Assets with matched rows",number(latestRow?.matchedAssets))+detailValue("Ownership observation gaps",number(latestRow?.ownershipGapAssets));
  document.getElementById("trustFoot").textContent="Latest source month "+month(latest)+". Asset coverage and owner entitlement may be incomplete. HAM/annuity portfolios are excluded from InvIT toll-income allocation.";
  document.getElementById("exportTrust").onclick=()=>downloadCsv("invit-"+STATE.trust+".csv",records,["month","id","name","status","assetsEligible","matchedAssets","ownershipGapAssets","plazas","rows","collectionKnownCr","collectionCompleteCr","transactionsKnown","transactionsComplete"]);
}
function renderAssets(d,trusts){
  const all=d.assets, trusted=new Map(trusts.trusts.map(x=>[x.id,x.name]));
  const latestMonth=d.records[d.records.length-1]?.month||"";
  const recordIndex=new Map();
  for(const r of d.records){if(!recordIndex.has(r.id))recordIndex.set(r.id,[]);recordIndex.get(r.id).push(r)}
  for(const arr of recordIndex.values())arr.sort((a,b)=>a.month.localeCompare(b.month));
  function available(){
    const q=STATE.assetSearch.toLowerCase().trim();
    return all.filter(a=>(STATE.assetTrust==="all"||a.historicalTrustIds.includes(STATE.assetTrust))
      &&(STATE.assetMode==="all"||a.mode===STATE.assetMode)
      &&(!q||[a.name,a.spv,a.id].join(" ").toLowerCase().includes(q)));
  }
  let filtered=available();if(!filtered.some(a=>a.id===STATE.asset))STATE.asset=filtered[0]?.id||"";
  ROOT.innerHTML=head("CONCESSION-LEVEL ANALYTICS","Road asset explorer","Compare BOT, TOT, HAM and annuity assets. Physical ETC observations do not automatically become InvIT toll income.",badge(all.length+" researched assets","ok"))+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Asset directory</h2><p class="panel-desc">Filter by project mode or historical trust association; historical affiliation is not a current ownership assertion.</p></div>'+btnExport("exportAssets")+'</div><div class="controlrow"><div class="field wide"><label for="assetSearch">SEARCH NAME / SPV</label><input id="assetSearch" class="input" type="search" placeholder="Search road assets" value="'+escapeHTML(STATE.assetSearch)+'"></div><div class="field medium"><label for="assetTrust">HISTORICAL TRUST</label><select id="assetTrust" class="select"><option value="all">All trusts</option>'+trusts.trusts.map(t=>'<option value="'+escapeHTML(t.id)+'"'+selected(t.id,STATE.assetTrust)+'>'+escapeHTML(t.name)+'</option>').join("")+'</select></div><div class="field"><label for="assetMode">ROAD MODE</label><select id="assetMode" class="select">'+["all",...new Set(all.map(x=>x.mode).filter(Boolean))].map(v=>'<option value="'+escapeHTML(v)+'"'+selected(v,STATE.assetMode)+'>'+(v==="all"?"All modes":escapeHTML(v))+'</option>').join("")+'</select></div></div><div class="foot-label" id="assetResult"></div><div id="assetList"></div></section>'+
    '<section class="panel" id="assetDetail"><div class="empty-state">Choose a road asset to explore its data.</div></section>';
  const filteredRows=()=>available();
  function directory(){
    filtered=filteredRows();
    document.getElementById("assetResult").textContent=filtered.length+" of "+all.length+" researched road assets";
    const shown=filtered.slice(0,60);
    document.getElementById("assetList").innerHTML=table(["ROAD ASSET","MODE","SPV","LATEST MATCHED ETC","INVENTORY","EXPLORE"],shown.map(a=>{
      const r=(recordIndex.get(a.id)||[]).at(-1);
      return rowCells(['<span class="name">'+escapeHTML(a.name)+'</span>',badge(a.mode,a.hasTollRights?"ok":"neutral"),
        escapeHTML(a.spv),escapeHTML(cr(r?.collectionKnownCr)),
        r?.assetCovered?badge("Covered","ok"):badge("Partial / unknown","warn"),
        '<button class="action" type="button" data-asset="'+escapeHTML(a.id)+'">View data →</button>']);
    }));
    if(filtered.length>60)document.getElementById("assetResult").textContent+=" · showing first 60; narrow your search";
    document.querySelectorAll("[data-asset]").forEach(b=>b.onclick=()=>{STATE.asset=b.dataset.asset;detail();document.getElementById("assetDetail").scrollIntoView({block:"start",behavior:"smooth"})});
  }
  function detail(){
    const a=all.find(x=>x.id===STATE.asset),panel=document.getElementById("assetDetail");
    if(!a){panel.innerHTML='<div class="empty-state">No asset matches these filters.</div>';return}
    const arows=recordIndex.get(a.id)||[],last=arows.at(-1),tids=a.historicalTrustIds.map(x=>trusted.get(x)||x);
    setEntityLink("assets",a.id);
    panel.innerHTML='<div class="detail-head"><div><div class="section-kicker">ASSET DETAIL</div><h2 class="detail-name">'+escapeHTML(a.name)+'</h2><div class="detail-meta">'+escapeHTML(a.spv)+'</div><div class="taglist">'+badge(a.mode,a.hasTollRights?"ok":"neutral")+tids.map(x=>'<span class="tag">'+escapeHTML(x)+' · historical</span>').join("")+'</div></div><div class="controlrow" style="margin:0">'+makeShareButton("shareAsset")+btnExport("exportAsset")+'</div></div>'+
      '<div class="metric-grid">'+metricCard("LATEST MATCHED ETC",cr(last?.collectionKnownCr),"Observed scope only","accent")+
      metricCard("COMPLETE ASSET ETC",cr(last?.collectionCompleteCr),"Only if every expected plaza is observed","blue")+
      metricCard("PLAZAS OBSERVED",number(last?.observedPlazas),"Expected: "+number(last?.expectedPlazas),"gold")+
      metricCard("REPORT STATUS",niceStatus(last?.status),"No unverified attribution","grey")+'</div>'+
      '<div class="panel-head"><h2 class="panel-title">Asset traffic history</h2><div class="controlrow" style="margin:0"><div class="field"><label for="assetYear">YEAR</label><select class="select" id="assetYear">'+dateOptions()+'</select></div><div class="field medium"><label for="assetMetric">METRIC</label><select class="select" id="assetMetric"><option value="collection"'+selected("collection",STATE.series)+'>ETC collections · ₹ crore</option><option value="transactions"'+selected("transactions",STATE.series)+'>FASTag transactions</option></select></div></div></div><div class="chart" id="assetChart"></div><p class="detail-note">These are physical plaza observations. Ownership attribution depends separately on dated toll rights; HAM/annuity roads cannot be treated as InvIT toll income.</p>'+
      '<div id="assetDetailTable"></div>';
    function refresh(){
      const yr=STATE.year,filtered=arows.filter(r=>yr==="all"||r.month.startsWith(yr)),collection=STATE.series==="collection";
      document.getElementById("assetChart").innerHTML=svgChart(filtered,collection?"collectionKnownCr":"transactionsKnown",{label:"Asset monthly observations",money:collection,incompleteKey:collection?"collectionCompleteCr":null});
      document.getElementById("assetDetailTable").innerHTML=table(["MONTH","KNOWN ETC","COMPLETE ETC","PLAZAS SEEN","STATUS"],filtered.slice(-12).reverse().map(r=>rowCells([
        escapeHTML(month(r.month)),escapeHTML(cr(r.collectionKnownCr)),escapeHTML(cr(r.collectionCompleteCr)),
        escapeHTML(number(r.observedPlazas)),badge(niceStatus(r.status),statusTone(r.status))
      ])));
    }
    document.getElementById("assetYear").onchange=e=>{STATE.year=e.target.value;refresh()};
    document.getElementById("assetMetric").onchange=e=>{STATE.series=e.target.value;refresh()};
    document.getElementById("exportAsset").onclick=()=>downloadCsv("asset-"+a.id+".csv",arows,["month","id","status","rows","collectionKnownCr","collectionCompleteCr","transactionsKnown","transactionsComplete","observedPlazas","expectedPlazas"]);
    document.getElementById("shareAsset").onclick=e=>copyEntityLink("assets",a.id,e.currentTarget);
    refresh();
  }
  directory();detail();
  document.getElementById("assetSearch").oninput=e=>{STATE.assetSearch=e.target.value;directory()};
  document.getElementById("assetTrust").onchange=e=>{STATE.assetTrust=e.target.value;directory()};
  document.getElementById("assetMode").onchange=e=>{STATE.assetMode=e.target.value;directory()};
  document.getElementById("exportAssets").onclick=()=>downloadCsv("toll-road-asset-directory.csv",available().map(a=>({
    ...a, historicalTrustIds:a.historicalTrustIds.join("; ")})),["id","name","spv","mode","hasTollRights","historicalTrustIds"]);
}
function buildPlazaIndex(d){
  if(PLAZA_INDEX?.source===d)return PLAZA_INDEX;
  const map=new Map();
  for(const r of d.records){if(!map.has(r.id))map.set(r.id,[]);map.get(r.id).push(r)}
  for(const rows of map.values())rows.sort((a,b)=>a.month.localeCompare(b.month));
  PLAZA_INDEX={source:d,monthsById:map};return PLAZA_INDEX;
}
function renderPlazas(o,d){
  const index=buildPlazaIndex(d),all=d.plazas;
  const states=[...new Set(all.map(p=>p.state).filter(Boolean))].sort();
  function available(){
    const q=STATE.plazaSearch.toLowerCase().trim();
    return all.filter(p=>(STATE.plazaState==="all"||p.state===STATE.plazaState)
      &&(!STATE.plazaMapped||p.assetIds.length>0)
      &&(!q||[p.name,p.nhaiId,p.code,p.state,p.id].join(" ").toLowerCase().includes(q)));
  }
  let listing=available();
  if(!listing.some(p=>p.id===STATE.plaza))STATE.plaza=listing[0]?.id||"";
  ROOT.innerHTML=head("PLAZA-LEVEL TRAFFIC","Toll plaza explorer","Search accepted NHAI identities, inspect vehicle transactions and monthly ETC amounts, and trace asset attribution decisions.",badge(all.length+" linked plaza identities","ok"))+
    '<div class="note warning">Only corroborated, non-duplicate NHAI source identities appear here. '+number(d.unresolvedSourceRowsNotInThisView)+' source rows lack an accepted ID; '+number(d.excludedDuplicateRows)+' ambiguous duplicate plaza-month rows are excluded. See Data quality for unresolved cases.</div>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Plaza directory</h2><p class="panel-desc">Data is sourced from original IHMCL monthly reports and linked against the official NHAI register.</p></div>'+btnExport("exportPlazas")+'</div>'+
    '<div class="controlrow"><div class="field wide"><label for="plazaSearch">PLAZA NAME / ID / CODE</label><input class="input" type="search" id="plazaSearch" placeholder="e.g. Charoti, Tumkur, 1119" value="'+escapeHTML(STATE.plazaSearch)+'"></div>'+
    '<div class="field medium"><label for="plazaState">STATE</label><select id="plazaState" class="select"><option value="all">All states</option>'+states.map(s=>'<option value="'+escapeHTML(s)+'"'+selected(s,STATE.plazaState)+'>'+escapeHTML(s)+'</option>').join("")+'</select></div>'+
    '<label class="field" style="display:flex;flex-direction:row;align-items:center;gap:8px;justify-content:end"><input id="plazaMapped" type="checkbox"'+(STATE.plazaMapped?" checked":"")+'> Research asset linked</label></div>'+
    '<div class="foot-label" id="plazaResult"></div><div id="plazaList"></div></section>'+
    '<section class="panel" id="plazaDetail"><div class="empty-state">Select a toll plaza to inspect traffic history.</div></section>';
  function directory(){
    listing=available();
    document.getElementById("plazaResult").textContent=listing.length+" matching physical plaza identities"+(listing.length>70?" · showing first 70; type to narrow":"");
    document.getElementById("plazaList").innerHTML=table(["PLAZA","NHAI ID","STATE","NETC CODE","RESEARCH ASSETS","EXPLORE"],listing.slice(0,70).map(p=>rowCells([
      '<span class="name">'+escapeHTML(p.name)+'</span>',escapeHTML(p.nhaiId||"—"),escapeHTML(p.state||"—"),
      escapeHTML(p.code||"—"),escapeHTML(number(p.assetIds.length)),
      '<button type="button" class="action" data-plaza="'+escapeHTML(p.id)+'">History →</button>'
    ])));
    document.querySelectorAll("[data-plaza]").forEach(b=>b.onclick=()=>{STATE.plaza=b.dataset.plaza;detail();document.getElementById("plazaDetail").scrollIntoView({block:"start",behavior:"smooth"})});
  }
  function detail(){
    const p=all.find(x=>x.id===STATE.plaza),panel=document.getElementById("plazaDetail");
    if(!p){panel.innerHTML='<div class="empty-state">Select a matched toll plaza.</div>';return}
    const months=index.monthsById.get(p.id)||[],last=months.at(-1),latestReport=o.national.at(-1).month;
    setEntityLink("plazas",p.id);
    panel.innerHTML='<div class="detail-head"><div><div class="section-kicker">OFFICIAL NHAI PLAZA</div><h2 class="detail-name">'+escapeHTML(p.name)+'</h2><p class="detail-meta">NHAI '+escapeHTML(p.nhaiId)+' · '+escapeHTML(p.state||"State not available")+' · NETC code '+escapeHTML(p.code||"not available")+'</p><div class="taglist"><span class="tag">NH '+escapeHTML(p.road||"—")+'</span>'+p.assetIds.map(a=>'<span class="tag">Research asset '+escapeHTML(a)+'</span>').join("")+'</div></div><div class="controlrow" style="margin:0">'+makeShareButton("sharePlaza")+btnExport("exportPlaza")+'</div></div>'+
    '<div class="metric-grid">'+metricCard("LAST OBSERVED MONTH",month(last?.month),months.length+" months of accepted history","blue")+
    metricCard("LATEST ETC COLLECTION",cr(last?.collectionCr),last?.collectionCr===null?"Source collection missing":"Plaza reported collections","accent")+
    metricCard("FASTAG TRANSACTIONS",number(last?.transactions),"For most recent observed plaza month","gold")+
    metricCard("INVIT ATTRIBUTION",last?.invitId?"Dated match":"Not assigned",last?.invitId||"Ownership/physical mapping may be incomplete","grey")+"</div>"+
    '<div class="panel-head"><h2 class="panel-title">Monthly toll plaza activity</h2><div class="controlrow" style="margin:0"><div class="field"><label for="plazaYear">YEAR</label><select class="select" id="plazaYear">'+dateOptions()+'</select></div><div class="field medium"><label for="plazaMetric">METRIC</label><select class="select" id="plazaMetric"><option value="collection"'+selected("collection",STATE.series)+'>ETC collections · ₹ crore</option><option value="transactions"'+selected("transactions",STATE.series)+'>FASTag transactions</option></select></div></div></div><div id="plazaChart" class="chart"></div>'+
    '<div class="note">Plaza history reflects physical ETC reporting, not automatically InvIT income. An asset/owner label appears only when the dated attribution checks pass. Latest national source month: '+escapeHTML(month(latestReport))+'.</div><div id="plazaHistory"></div>';
    function refresh(){
      const filtered=matchYear(months),col=STATE.series==="collection";
      document.getElementById("plazaChart").innerHTML=svgChart(filtered,col?"collectionCr":"transactions",{label:"Plaza monthly traffic",money:col});
      document.getElementById("plazaHistory").innerHTML=table(["MONTH","COLLECTION","TRANSACTIONS","ATTRIBUTION","INVIT","SOURCE"],filtered.slice(-14).reverse().map(r=>rowCells([
        escapeHTML(month(r.month)),escapeHTML(cr(r.collectionCr)),escapeHTML(number(r.transactions)),
        badge(niceStatus(r.attribution),statusTone(r.attribution)),escapeHTML(r.invitId||"—"),
        sourcePdf(o.national.find(n=>n.month===r.month)?.pdf)
      ])));
    }
    document.getElementById("plazaYear").onchange=e=>{STATE.year=e.target.value;refresh()};
    document.getElementById("plazaMetric").onchange=e=>{STATE.series=e.target.value;refresh()};
    document.getElementById("exportPlaza").onclick=()=>downloadCsv("toll-plaza-"+p.id.replaceAll(":","-")+".csv",months,["month","id","collectionCr","transactions","attribution","assetId","invitId"]);
    document.getElementById("sharePlaza").onclick=e=>copyEntityLink("plazas",p.id,e.currentTarget);
    refresh();
  }
  directory();detail();
  document.getElementById("plazaSearch").oninput=e=>{STATE.plazaSearch=e.target.value;directory()};
  document.getElementById("plazaState").onchange=e=>{STATE.plazaState=e.target.value;directory()};
  document.getElementById("plazaMapped").onchange=e=>{STATE.plazaMapped=e.target.checked;directory()};
  document.getElementById("exportPlazas").onclick=()=>downloadCsv("india-toll-plaza-identities.csv",available().map(x=>({...x,assetIds:x.assetIds.join("; ")})),["id","nhaiId","name","state","code","road","assetIds"]);
}
function renderQuality(o,d){
  const latest=o.national.at(-1),q=d,priorityCounts=q.review.reduce((obj,r)=>(obj[r.priority]=(obj[r.priority]||0)+1,obj),{});
  ROOT.innerHTML=head("EVIDENCE & VALIDATION","Data quality centre","A transparent audit of missing collection values, unresolved plaza identities and dated InvIT ownership limits.",badge("Independent validation passed","ok"))+
    '<div class="metric-grid">'+metricCard("MISSING AMOUNT ROWS",number(q.missingAmountRows),"Unknown; never zero-filled","gold")+
    metricCard("SOURCE AMOUNT DIFFERENCES",number(q.amountDisagreementRows),"Printed total vs vehicle-class sums","blue")+
    metricCard("UNRESOLVED SOURCE IDENTITIES",number(q.unresolvedIdentities),"Not attributed to inferred NHAI IDs","grey")+
    metricCard("LATEST REPORT",month(latest.month),"58 consecutive reported months","accent")+"</div>"+
    '<div class="columns"><section class="panel"><div class="panel-head"><div><h2 class="panel-title">Identity matching coverage</h2><p class="panel-desc">Percentage of original source rows linked to a corroborated NHAI identity; not a revenue share.</p></div></div><div class="chart" id="qualityChart"></div><p class="detail-note">Official names and both administrative offices must agree or have evidence-backed reviewed aliases.</p></section>'+
    '<section class="panel"><h2 class="panel-title">Ownership observation gaps</h2><p class="panel-desc">Current eligibility cannot be inferred from an earlier quarter-end disclosure.</p><div id="ownershipGaps"></div>'+notice("No match, no collection or no verified owner are different statuses. None should be interpreted as a verified zero.")+'</section></div>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Monthly source completeness</h2><p class="panel-desc">Missing amounts and class-sum discrepancies are traced to original monthly IHMCL PDFs.</p></div>'+btnExport("exportQualityMonths")+'</div><div id="qualityMonths"></div></section>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Prioritised identity review</h2><p class="panel-desc">Unresolved source identities and researched portfolio plazas stay excluded until corroborated.</p></div>'+btnExport("exportReview","Download full review CSV ↓")+'</div>'+
    '<div class="controlrow"><div class="field medium"><label for="priorityPick">REVIEW PRIORITY</label><select class="select" id="priorityPick"><option value="all">All priorities</option>'+["P0","P1","P2","P3"].map(x=>'<option value="'+x+'"'+selected(x,STATE.reviewPriority)+'>'+x+" · "+(priorityCounts[x]||0)+'</option>').join("")+'</select></div><div class="field wide"><label for="reviewSearch">SEARCH EXCEPTION</label><input type="search" id="reviewSearch" class="input" placeholder="Plaza, asset or exception" value="'+escapeHTML(STATE.reviewSearch)+'"></div></div><div class="foot-label" id="reviewCount"></div><div id="reviewList"></div></section>'+
    '<section class="panel"><h2 class="panel-title">NETC / NHAI identity reconciliation</h2><p class="panel-desc">NETC identifiers are distinct from NHAI IDs, including state-highway toll plazas.</p><div id="netcList"></div></section>'+
    '<section class="panel"><h2 class="panel-title">Financial interpretation</h2><div class="note"><strong>Currency:</strong> 1 source collection unit = ₹1 based on the repository owner’s 29 November 2026 confirmation; ₹ crore = INR ÷ 10,000,000. The original IHMCL PDF headings do not print an explicit currency unit. <strong>Scope:</strong> ETC amounts are not audited concessionaire revenue, all-mode toll receipts or InvIT distributions.</div><a class="inline-link" target="_blank" rel="noopener noreferrer" href="https://github.com/ProjectDwister/toll-plazas-india/blob/main/data/asset-analytics/currency-validation.json">Independent INR conversion audit ↗</a></section>';
  const pct=o.national.map(r=>({month:r.month,pct:r.linkedPct}));
  document.getElementById("qualityChart").innerHTML=svgChart(pct,"pct",{label:"NHAI identity-linked rows %",money:false});
  const gaps=q.ownershipGaps;
  document.getElementById("ownershipGaps").innerHTML=gaps.length?table(["INVIT","LATEST-MONTH OWNERSHIP GAP ASSETS","STATUS"],gaps.map(x=>rowCells([
    '<span class="name">'+escapeHTML(x.invit_name)+'</span>',escapeHTML(number(x.assets_with_unverified_ownership_observations)),
    badge(niceStatus(x.data_status),"warn")
  ]))):'<div class="empty-state">No ownership gap found in the latest reporting month.</div>';
  document.getElementById("qualityMonths").innerHTML=table(["MONTH","SOURCE ROWS","MISSING AMOUNT","TOTAL DIFFS","COLLECTION SCOPE","ORIGINAL SOURCE"],o.national.slice().reverse().map(r=>rowCells([
    escapeHTML(month(r.month)),escapeHTML(number(r.sourceRows)),escapeHTML(number(r.missingAmountRows)),
    escapeHTML(number(r.sourceAmountDisagreements)),badge(r.collectionCompleteCr===null?"Incomplete":"Complete",r.collectionCompleteCr===null?"warn":"ok"),sourcePdf(r.pdf)
  ])));
  function reviewList(){
    const search=STATE.reviewSearch.toLowerCase().trim();
    const list=q.review.filter(x=>(STATE.reviewPriority==="all"||x.priority===STATE.reviewPriority)
      &&(!search||[x.name,x.assetId,x.action,x.netc].join(" ").toLowerCase().includes(search)));
    document.getElementById("reviewCount").textContent=list.length+" matching review items"+(list.length>80?" · showing first 80; narrow your filters or download the full queue":"");
    document.getElementById("reviewList").innerHTML=table(["PRIORITY","PLAZA / IDENTITY","ASSET","AFFECTED ROWS","NEXT EVIDENCE ACTION"],list.slice(0,80).map(x=>rowCells([
      badge(x.priority,x.priority==="P0"?"bad":x.priority==="P1"?"warn":"neutral"),
      '<span class="name">'+escapeHTML(x.name)+'</span>',escapeHTML(x.assetId||"—"),escapeHTML(number(x.rows)),escapeHTML(x.action)
    ])));
  }
  reviewList();
  document.getElementById("priorityPick").onchange=e=>{STATE.reviewPriority=e.target.value;reviewList()};
  document.getElementById("reviewSearch").oninput=e=>{STATE.reviewSearch=e.target.value;reviewList()};
  document.getElementById("netcList").innerHTML=table(["PLAZA","NETC CODE","NETWORK","STATUS"],q.netc.map(x=>rowCells([
    '<span class="name">'+escapeHTML(x.name)+'</span>',escapeHTML(x.code),escapeHTML(x.stateType),badge(niceStatus(x.status),statusTone(x.status))
  ])));
  document.getElementById("exportQualityMonths").onclick=()=>downloadCsv("source-quality-months.csv",o.national,["month","sourceRows","transactions","collectionKnownCr","collectionCompleteCr","missingAmountRows","sourceAmountDisagreements","linkedRows","linkedPct","pdf"]);
  document.getElementById("exportReview").onclick=()=>downloadCsv("priority-identity-review.csv",q.review.map(x=>({...x,months:x.months.join(" to ")})),["priority","type","name","assetId","sourceIdentity","months","rows","candidateNhaiIds","netc","netcStatus","action"]);
}
async function navigate(){
  const view=location.hash.slice(1).split("?")[0]||"alerts",route=ROUTES.includes(view)?view:"alerts";
  STATE.route=route;
  const params=new URLSearchParams(location.hash.split("?")[1]||"");
  const selectedId=params.get("id");
  if(selectedId && selectedId.length<150){
    if(route==="invits")STATE.trust=selectedId;
    if(route==="assets")STATE.asset=selectedId;
    if(route==="plazas")STATE.plaza=selectedId;
  }
  if(route==="plazas"&&params.has("state")){
    const stateName=params.get("state");
    if(stateName && stateName.length<100){STATE.plazaState=stateName;STATE.plaza="";}
  }
  if(route==="alerts") {
    STATE.alertMonth = /^\d{4}-\d{2}$/.test(params.get("month") || "") ? params.get("month") : "";
    STATE.alertDetail = params.get("detail")?.slice(0, 170) || "";
    STATE.alertPeriod = ["yoy","mom","both"].includes(params.get("compare")) ? params.get("compare") : "yoy";
  }
  if(route==="quality"&&params.has("search")){
    const term=params.get("search");
    if(term&&term.length<150)STATE.reviewSearch=term;
  }
  const token=++VIEW_TOKEN;
  document.querySelectorAll("[data-route]").forEach(el=>{const active=el.dataset.route===route;el.classList.toggle("is-active",active);if(active)el.setAttribute("aria-current","page");else el.removeAttribute("aria-current")});
  document.getElementById("breadcrumb").textContent=TITLES[route];
  document.title=TITLES[route]+" | India Toll Intelligence";
  ROOT.setAttribute("aria-busy","true");
  ROOT.innerHTML='<div class="loading-screen"><div class="loading-ring" aria-hidden="true"></div><p>Loading '+escapeHTML(TITLES[route].toLowerCase())+'…</p></div>';
  try{
    if (!sourceRevision) await checkRevision().catch(() => false);
    if (token !== VIEW_TOKEN) return;
    if (route !== "geography") mapCleanup();
    // Source freshness is independent of the selected analytics route.
    // A network/validation failure must not break older, verified dashboards.
    const heartbeat=get("freshness").catch(()=>null);
    const needed=route==="overview"?["overview","invits"]:
      route==="alerts"?["alerts","plazas","invits","assets","overview"]:
      route==="benchmark"?["overview","invits","performance"]:
      route==="vehicles"?["vehicles","invits","assets"]:
      route==="geography"?["geography","overview"]:
      route==="invits"?["overview","invits"]:
      route==="performance"?["overview","invits","assets","performance"]:
      route==="assets"?["assets","invits"]:
      route==="plazas"?["overview","plazas"]:["overview","quality"];
    const loaded=await Promise.all(needed.map(get));
    if(token!==VIEW_TOKEN)return;
    const content=Object.fromEntries(needed.map((k,i)=>[k,loaded[i]]));
    const overview = content.overview || await get("overview");
    const meta = overview.manifest;
    reportYears = [...new Set(overview.national.map(row => row.month.slice(0, 4)))].reverse();
    if(token!==VIEW_TOKEN)return;
    document.getElementById("coverageRange").textContent=meta.start+" → "+meta.end;
    // The browser independently recomputes freshness against today's IST calendar,
    // even when a broken scheduler stopped publishing new heartbeat JSON.
    const freshness = await heartbeat;
    if(token!==VIEW_TOKEN)return;
    renderFreshness(freshness);
    if(route==="overview")renderOverview(content.overview,content.invits);
    if(route==="alerts")renderAlerts(content, overview);
    if(route==="benchmark")renderBenchmark(content.invits,content.performance,content.overview);
    if(route==="vehicles")renderVehicles(content.vehicles,content.invits,content.assets);
    if(route==="geography")renderGeography(content.geography,content.overview);
    if(route==="invits")renderInvits(content.overview,content.invits);
    if(route==="performance")renderPerformance(content.overview,content.invits,content.assets,content.performance);
    if(route==="assets")renderAssets(content.assets,content.invits);
    if(route==="plazas")renderPlazas(content.overview,content.plazas);
    if(route==="quality")renderQuality(content.overview,content.quality);
    ROOT.setAttribute("aria-busy","false");
  }catch(error){
    if(token!==VIEW_TOKEN)return;
    ROOT.setAttribute("aria-busy","false");
    ROOT.innerHTML=head("DATA AVAILABILITY","Dashboard data could not be loaded",
      "The validated monthly data feed is temporarily unavailable.")+
      '<div class="notice">'+escapeHTML(error.message)+'</div><button type="button" class="btn" id="reloadDashboard">Try again</button>';
    document.getElementById("reloadDashboard").onclick = () => {
      cache.clear();
      checkRevision().then(navigate,navigate);
    };
  }
}
async function refreshDashboard() {
  if (document.hidden) return;
  try {
    if (await checkRevision()) await navigate();
  } catch {
    // Keep the current checked revision visible during a temporary feed outage.
  }
}
window.addEventListener("hashchange",navigate);
document.addEventListener("visibilitychange",refreshDashboard);
setInterval(refreshDashboard,120000);
navigate();
