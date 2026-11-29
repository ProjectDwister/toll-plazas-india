/* Source heartbeat UI: interpret the current IST date even if automation stops. */
"use strict";
function monthBeforeIST(date){
  const local=new Date(date.getTime()+330*60000);
  const yr=local.getUTCFullYear(),mon=local.getUTCMonth()+1;
  return String(yr-(mon===1)).padStart(4,"0")+"-"+String((mon+10)%12+1).padStart(2,"0");
}
function dateInIST(date){
  const local=new Date(date.getTime()+330*60000);
  return {day:local.getUTCDate(),month:local.getUTCMonth()+1};
}
function dateAgeDays(a,b){
  const a1=new Date(a).getTime(),b1=b.getTime();
  return Number.isFinite(a1)?Math.max(0,Math.floor((b1-a1)/86400000)):null;
}
function displayInstant(value){
  const date=new Date(value);
  if(!Number.isFinite(date.getTime()))return "unknown";
  return date.toLocaleDateString("en-IN",{day:"numeric",month:"short",year:"numeric",timeZone:"Asia/Kolkata"});
}
function freshnessRisk(data,asOf=new Date()){
  if(!data)return {level:"warning",title:"Source freshness unavailable",message:"The latest source check cannot be verified. Open the import workflow to inspect the status."};
  const expected=monthBeforeIST(asOf);
  const current=data.latestImportedMonth;
  const age=dateAgeDays(data.checkedAt,asOf);
  const local=dateInIST(asOf);
  const checkedPart="Last source check: "+displayInstant(data.checkedAt)+".";
  const oldCheck=age===null||age>9;
  if(oldCheck){
    return {level:"warning",title:"Automated source check is overdue",
      message:"No confirmed report-availability check within the last "+(age===null?"several":String(age))+
      " days. Latest imported month: "+(current?month(current):"unknown")+". "+checkedPart};
  }
  if(data.status==="import_failed"){
    return {level:"warning",title:"IHMCL import needs attention",
      message:"The last import reported an error. Previously validated months remain available. "+checkedPart};
  }
  if(!current||current<expected){
    const overdue=local.day>=15 || (current&&((Number(expected.slice(0,4))-Number(current.slice(0,4)))*12+
      Number(expected.slice(5))-Number(current.slice(5)))>=2);
    return {level:overdue?"warning":"pending",
      title:overdue?"Latest IHMCL report overdue":"Awaiting the next published IHMCL report",
      message:"Latest imported: "+(current?month(current):"unknown")+
        " · Expected reporting month: "+month(expected)+". "+checkedPart+
        (overdue?" Scheduled retries continue every few days.":" This is normal until the official source publishes its next monthly report.")};
  }
  if(data.status==="overdue"||data.status==="no_valid_reports"){
    return {level:"warning",title:"Source-data coverage needs attention",
      message:"The last source validation reported incomplete coverage. "+checkedPart};
  }
  return {level:"ok",title:"Source data current through "+month(current),
    message:"Latest source inventory checked "+displayInstant(data.checkedAt)+
    " · "+number(data.importedMonthCount)+" validated reporting months. Next automated retries run on the configured schedule."};
}
function renderFreshness(data){
  const host=document.getElementById("freshnessBanner");
  if(!host)return;
  const check=freshnessRisk(data);
  host.hidden=false;
  host.className="freshness-banner "+check.level;
  host.innerHTML='<div class="freshness-message">'+
    '<span class="freshness-indicator" aria-hidden="true"></span>'+
    '<div><strong>'+escapeHTML(check.title)+'</strong><p>'+escapeHTML(check.message)+'</p></div></div>'+
    '<a href="https://github.com/ProjectDwister/toll-plazas-india/actions/workflows/main.yml" '+
    'target="_blank" rel="noopener noreferrer" class="freshness-link">Source-check runs ↗</a>';
}
