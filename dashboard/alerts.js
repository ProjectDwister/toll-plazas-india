/* Toll Collection Alerts — source-qualified >10% exception monitor. */
"use strict";

function alertColour(change){return Number(change)<0?"down":"up"}
function alertSigned(value){
  if(value===null||value===undefined)return "—";
  const x=Number(value);return (x>0?"+":"")+number(x,1)+"%";
}
function moneyDifference(crAmount){
  if(crAmount===null||crAmount===undefined)return "—";
  const n=Number(crAmount);return (n>0?"+":"")+(n<0?"−":"")+("₹"+number(Math.abs(n),2)+" cr");
}
function alertContext(r){
  if(r.entityType==="national")return "Reported network · changing coverage";
  if(r.entityType==="source")return "Provisional IHMCL name / PIU / RO · physical ID not verified";
  if(r.entityType==="plaza")return r.qualification==="verified_same_owner_rights"?
      "Verified owner · same physical plaza":"Accepted physical plaza · owner unverified";
  if(r.qualification==="complete_same_plaza_panel")return "Complete matched panel · "+number(r.comparisonPlazas)+" plazas";
  return "Partial common-plaza subset · "+number(r.comparisonPlazas)+" plazas";
}
function alertEntityLink(r){
  if(r.entityType==="national")return "#overview";
  if(r.entityType==="source")return "#quality?search="+encodeURIComponent(r.name);
  const route=r.entityType==="plaza"?"plazas":r.entityType==="asset"?"assets":"invits";
  return "#"+route+"?id="+encodeURIComponent(r.id);
}
function renderAlerts(data){
  const months=data.availableMonths.slice().reverse();
  if(!months.includes(STATE.alertMonth))STATE.alertMonth=months[0];
  if(!["yoy","mom","both"].includes(STATE.alertPeriod))STATE.alertPeriod="yoy";
  if(!["all","plaza","source","asset","invit","national"].includes(STATE.alertEntity))STATE.alertEntity="all";
  if(!["all","up","down"].includes(STATE.alertDirection))STATE.alertDirection="all";
  if(!["all","verified"].includes(STATE.alertConfidence))STATE.alertConfidence="all";
  if(!["absAmount","percent","name"].includes(STATE.alertSort))STATE.alertSort="absAmount";
  if(!STATE.alertMinChange)STATE.alertMinChange="10";
  if(!STATE.alertSearch)STATE.alertSearch="";
  const flags=data.alerts.filter(r=>r.month===STATE.alertMonth);
  const options=[["all","All entities"],["plaza","Verified physical plazas"],["source","IHMCL source-only (provisional)"],["asset","Road assets"],["invit","InvIT portfolios"],["national","National"]];
  ROOT.innerHTML=head("EXCEPTION MONITOR","Toll Collection Alerts",
    "Automatic exception detection for reported toll collections. Changes greater than ±10% are flagged; unresolved IHMCL source names remain visibly provisional.",
    badge("STRICTLY > ±10%","warn"))+
    '<div class="metric-grid">'+
      metricCard("LATEST MONTH · YoY",number(flags.filter(x=>x.period==="yoy").length),"Up and down flags · all scopes","gold")+
      metricCard("LATEST MONTH · MoM",number(flags.filter(x=>x.period==="mom").length),"Seasonality-sensitive · all scopes","blue")+
      metricCard("UPWARD FLAGS",number(flags.filter(x=>x.period==="yoy"&&x.direction==="up").length),"Latest year-on-year deviations","accent")+
      metricCard("DOWNWARD FLAGS",number(flags.filter(x=>x.period==="yoy"&&x.direction==="down").length),"Latest year-on-year declines","grey")+
      '</div>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">Collection fluctuation screener</h2><p class="panel-desc">Year-on-year is the default because toll collections can vary with holidays, month length and seasonality. Both comparison types remain available.</p></div>'+btnExport("alertDownload","Export filtered alerts ↓")+'</div>'+
    '<div class="controlrow filters-long"><div class="field medium"><label for="alertMonth">REPORTING MONTH</label><select class="select" id="alertMonth">'+months.map(m=>'<option value="'+m+'"'+selected(m,STATE.alertMonth)+'>'+escapeHTML(month(m))+'</option>').join("")+'</select></div>'+
    '<div class="field"><label for="alertPeriod">COMPARE WITH</label><select class="select" id="alertPeriod">'+
      [["yoy","Same month last year"],["mom","Previous month"],["both","Both comparisons"]].map(x=>'<option value="'+x[0]+'"'+selected(x[0],STATE.alertPeriod)+'>'+x[1]+'</option>').join("")+'</select></div>'+
    '<div class="field"><label for="alertEntity">VIEW</label><select class="select" id="alertEntity">'+options.map(x=>'<option value="'+x[0]+'"'+selected(x[0],STATE.alertEntity)+'>'+x[1]+'</option>').join("")+'</select></div>'+
    '<div class="field"><label for="alertDirection">DIRECTION</label><select class="select" id="alertDirection">'+
      [["all","Rises + falls"],["down","Declines only"],["up","Increases only"]].map(x=>'<option value="'+x[0]+'"'+selected(x[0],STATE.alertDirection)+'>'+x[1]+'</option>').join("")+'</select></div>'+
    '<div class="field"><label for="alertMinimum">MINIMUM DEVIATION</label><select class="select" id="alertMinimum">'+
      [["10","> 10%"],["15","> 15%"],["20","> 20%"],["30","> 30%"],["50","> 50%"]].map(x=>'<option value="'+x[0]+'"'+selected(x[0],STATE.alertMinChange)+'>'+x[1]+'</option>').join("")+'</select></div>'+
    '<div class="field"><label for="alertConfidence">SOURCE QUALITY</label><select class="select" id="alertConfidence"><option value="all"'+selected("all",STATE.alertConfidence)+'>All signals incl provisional</option><option value="verified"'+selected("verified",STATE.alertConfidence)+'>Verified / complete only</option></select></div>'+
    '<div class="field wide"><label for="alertSearch">SEARCH PLAZA / ASSET / STATE</label><input class="input" id="alertSearch" type="search" placeholder="Name, state or identifier" value="'+escapeHTML(STATE.alertSearch)+'"></div>'+
    '<div class="field"><label for="alertSort">SORT</label><select class="select" id="alertSort">'+
       [["absAmount","Largest ₹ impact"],["percent","Largest % deviation"],["name","Name A–Z"]].map(x=>'<option value="'+x[0]+'"'+selected(x[0],STATE.alertSort)+'>'+x[1]+'</option>').join("")+'</select></div></div>'+
    '<div class="alert-info-grid" id="alertContext"></div><div class="foot-label" id="alertResult"></div>'+
    '<div id="alertTable"></div><div id="alertPager" class="alert-pager"></div></section>'+
    '<div class="columns equal"><section class="panel"><h2 class="panel-title">What qualifies as an alert?</h2>'+
      '<p class="muted">The percentage change is calculated against an actual positive source collection in the earlier period. A source record with a missing value cannot trigger a false increase or a false decrease.</p>'+
      '<div class="alert-guidelines">'+
        '<div><span class="alert-guideline-dot up"></span><strong>Increase</strong><p>Current collections are more than 10% above the relevant baseline.</p></div>'+
        '<div><span class="alert-guideline-dot down"></span><strong>Decrease</strong><p>Current collections are more than 10% below the relevant baseline.</p></div>'+
        '<div><span class="alert-guideline-dot unknown"></span><strong>Not comparable</strong><p>Missing amounts, a zero baseline or unverifiable identity are not treated as a zero reading.</p></div></div></section>'+
      '<section class="panel"><h2 class="panel-title">Investigation checklist</h2>'+
      '<p class="muted">A fluctuation is a signal, not evidence of a diversion. Verify timing and external factors before assigning a cause.</p>'+
      '<ol class="alert-checklist"><li>Compare YoY and MoM for the same plaza.</li><li>Check transaction volume and vehicle-class mix.</li><li>Check toll tariff revisions, annual passes, traffic restrictions and closures.</li><li>Review nearby route changes and ownership/toll-right transfers.</li><li>Verify the original IHMCL source PDF before using the amount for investment decisions.</li></ol></section></div>';

  let displayed=[];
  let pagesShown=1;
  const pageSize=60;
  function draw(){
    let list=data.alerts.filter(r=>r.month===STATE.alertMonth&&
      (STATE.alertPeriod==="both"||r.period===STATE.alertPeriod)&&
      (STATE.alertEntity==="all"||r.entityType===STATE.alertEntity)&&
      (STATE.alertDirection==="all"||r.direction===STATE.alertDirection)&&
      Math.abs(Number(r.changePct))>Number(STATE.alertMinChange)&&
      (STATE.alertConfidence!=="verified"||
        r.qualification==="verified_same_owner_rights"||
        r.qualification==="complete_same_plaza_panel"||
        r.qualification==="complete_reported_network_not_like_for_like")&&
      (!STATE.alertSearch||[r.name,r.state,r.id,r.assetId,r.invitId].join(" ").toLowerCase().includes(STATE.alertSearch.toLowerCase().trim())));
    const ordering={
      absAmount:(a,b)=>Math.abs(Number(b.changeCr))-Math.abs(Number(a.changeCr)),
      percent:(a,b)=>Math.abs(Number(b.changePct))-Math.abs(Number(a.changePct)),
      name:(a,b)=>a.name.localeCompare(b.name)
    };
    list.sort(ordering[STATE.alertSort]);
    displayed=list;
    const up=list.filter(x=>x.direction==="up").length,down=list.length-up;
    const verified=list.filter(x=>x.qualification==="verified_same_owner_rights"||
      x.qualification==="complete_same_plaza_panel"||x.qualification==="complete_reported_network_not_like_for_like").length;
    document.getElementById("alertContext").innerHTML=
      '<div><strong>'+escapeHTML(number(list.length))+'</strong><span>Filtered flags</span></div>'+
      '<div><strong class="growth-rate up">'+escapeHTML(number(up))+'</strong><span>Increases</span></div>'+
      '<div><strong class="growth-rate down">'+escapeHTML(number(down))+'</strong><span>Declines</span></div>'+
      '<div><strong>'+escapeHTML(number(verified))+'</strong><span>Verified / complete signals</span></div>';
    document.getElementById("alertResult").textContent=
      number(list.length)+" exceptions in "+month(STATE.alertMonth)+
      ". Threshold is strictly greater than "+STATE.alertMinChange+"%. "+
      (STATE.alertPeriod==="mom"?"MoM can reflect seasonality and month length.": "Year-on-year is preferred for recurring traffic. ") +
      "Incomplete ownership and partial matched panels remain visibly qualified.";
    const first=list.slice(0,pagesShown*pageSize);
    document.getElementById("alertTable").innerHTML=table(
      ["ENTITY","COMPARISON","CURRENT","PRIOR","CHANGE","Δ COLLECTION","VERIFICATION","OPEN"],
      first.map(r=>rowCells([
        '<div class="alert-name"><span class="name">'+escapeHTML(r.name)+'</span><span class="alert-meta">'+escapeHTML(r.entityType.toUpperCase())+
          (r.state&&r.state!=="UNKNOWN"?" · "+escapeHTML(r.state):"")+'</span></div>',
        '<div>'+escapeHTML(r.period.toUpperCase())+'</div><span class="alert-meta">'+escapeHTML(month(r.baselineMonth))+'</span>',
        escapeHTML(cr(r.currentCr)),escapeHTML(cr(r.baselineCr)),
        '<span class="growth-rate '+alertColour(r.changePct)+'">'+escapeHTML(alertSigned(r.changePct))+'</span>',
        '<span class="growth-rate '+alertColour(r.changePct)+'">'+escapeHTML(moneyDifference(r.changeCr))+'</span>',
        '<span class="alert-verification '+(r.qualification==="physical_plaza_only"||r.qualification==="partial_same_plaza_panel"||r.entityType==="source"?"partial":"")+'">'+escapeHTML(alertContext(r))+'</span>',
        '<a class="inline-link" href="'+escapeHTML(alertEntityLink(r))+'">Investigate →</a>'
      ])));
    const btn=document.getElementById("alertPager");
    btn.innerHTML=list.length>first.length?'<button type="button" class="btn" id="showMoreAlerts">Show next '+number(Math.min(pageSize,list.length-first.length))+' alerts</button>'+
      '<span class="foot-label">Showing '+number(first.length)+' of '+number(list.length)+'</span>':
      '<span class="foot-label">Showing '+number(first.length)+' of '+number(list.length)+'</span>';
    const more=document.getElementById("showMoreAlerts");
    if(more)more.onclick=()=>{pagesShown++;draw()};
  }
  function change(key){
    return e=>{STATE[key]=e.target.value;pagesShown=1;draw()};
  }
  for(const [element,key] of [["alertMonth","alertMonth"],["alertPeriod","alertPeriod"],
    ["alertEntity","alertEntity"],["alertDirection","alertDirection"],["alertMinimum","alertMinChange"],
    ["alertConfidence","alertConfidence"],["alertSort","alertSort"],["alertSearch","alertSearch"]]){
    document.getElementById(element)[element==="alertSearch"?"oninput":"onchange"]=change(key);
  }
  document.getElementById("alertDownload").onclick=()=>downloadCsv(
    "toll-alerts-"+STATE.alertMonth+"-"+STATE.alertPeriod+".csv",displayed,
    ["month","baselineMonth","period","entityType","id","name","state","direction","changePct",
    "currentCr","baselineCr","changeCr","absChangeCr","qualification","comparisonPlazas",
    "matchedPanelComplete","panelCoverageCurrentPct","invitId","assetId","sourcePiu","sourceRo"]);
  draw();
}
