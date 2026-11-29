/* State-level source geography. State markers are NOT toll-plaza GPS positions. */
"use strict";
let mapInstance=null;
let mapMarkers=[];
function mapCleanup(){
  if(mapInstance){mapInstance.remove();mapInstance=null;}
  mapMarkers=[];
}
function renderGeography(geo,overview){
  mapCleanup();
  const months=overview.national.map(x=>x.month).reverse();
  if(!months.includes(STATE.geoMonth))STATE.geoMonth=months[0];
  if(!["collection","transactions","plazas"].includes(STATE.geoMetric))STATE.geoMetric="collection";
  const monthRows=geo.records.filter(r=>r.month===STATE.geoMonth);
  const stateNames=[...new Set(geo.records.map(x=>x.state))].sort();
  if(!stateNames.includes(STATE.geoState))STATE.geoState=monthRows.slice().sort((a,b)=>Number(b.collectionKnownCr||0)-Number(a.collectionKnownCr||0))[0]?.state||"";
  const metricFields={collection:"collectionKnownCr",transactions:"transactionsKnown",plazas:"plazas"};
  const key=metricFields[STATE.geoMetric];
  const matched=monthRows.reduce((sum,r)=>sum+Number(r.collectionKnownCr||0),0);
  const national=overview.national.find(x=>x.month===STATE.geoMonth);
  const nationalKnown=national?Number(national.collectionKnownCr||0):0;
  const amountMissing=monthRows.reduce((sum,r)=>sum+r.missingAmountRows,0);
  ROOT.innerHTML=head("GEOGRAPHIC COVERAGE","Toll collections by state",
    "State/UT collection concentration based on accepted NHAI toll-plaza identities—not estimated coordinates for individual plazas.",
    badge("State-level attribution only","ok"))+
    '<div class="note warning"><strong>Map interpretation:</strong> every circle represents the known subtotal for an entire state or UT, positioned at an approximate geographic reference anchor. It is <strong>not</strong> the toll plaza’s actual GPS location. National source rows without corroborated NHAI identity cannot be assigned to a state and are excluded from state totals.</div>'+
    '<section class="panel"><div class="panel-head"><div><h2 class="panel-title">State-based collection geography</h2><p class="panel-desc">Select a state on the map or in the directory to view its observed monthly history and linked toll plazas.</p></div>'+btnExport("geoExport","Export state totals ↓")+'</div>'+
    '<div class="controlrow"><div class="field medium"><label for="geoMonth">REPORTING MONTH</label><select id="geoMonth" class="select">'+months.map(m=>
    '<option value="'+m+'"'+selected(m,STATE.geoMonth)+'>'+escapeHTML(month(m))+'</option>').join("")+'</select></div>'+
    '<div class="field medium"><label for="geoMetric">MAP MARKER SIZE</label><select id="geoMetric" class="select">'+
    [["collection","Known collections · ₹ cr"],["transactions","FASTag transactions"],["plazas","Matched plaza count"]].map(x=>
    '<option value="'+x[0]+'"'+selected(x[0],STATE.geoMetric)+'>'+x[1]+'</option>').join("")+'</select></div>'+
    '<div class="field wide"><label for="geoState">SELECT STATE / UT</label><select id="geoState" class="select">'+stateNames.map(x=>
    '<option value="'+escapeHTML(x)+'"'+selected(x,STATE.geoState)+'>'+escapeHTML(x)+'</option>').join("")+'</select></div></div>'+
    '<div class="metric-grid">'+metricCard("STATE-LINKED KNOWN ETC",cr(matched),
        "Accepted, nonduplicate NHAI identities only","accent")+
      metricCard("REPORTED NATIONAL ETC",cr(national?.collectionKnownCr),
        "All original source plazas; changing universe","blue")+
      metricCard("STATE-LINKED AMOUNT SHARE",nationalKnown>0?number(matched/nationalKnown*100,1)+"%":"—",
        "Of national known source subtotal; not full coverage","gold")+
      metricCard("MISSING STATE AMOUNTS",number(amountMissing),
        "Accepted rows with unknown collection value","grey")+'</div>'+
    '<div class="geo-grid"><div class="panel geo-map-panel"><div class="panel-head"><div><h2 class="panel-title">India · state reference map</h2><p class="panel-desc">Approximate state anchors sized by selected metric, not physical plaza positions.</p></div></div><div id="geoMap" class="geo-map" aria-label="Interactive map of source-matched state collection totals"><div class="chart-empty">Preparing geographical map…</div></div>'+
      '<div class="map-source">Background map © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a>. Circles: approximate state/UT reference anchors. No individual toll plaza GPS coordinates are inferred.</div>'+
    '</div>'+
    '<div class="panel geo-table-panel"><div class="panel-head"><div><h2 class="panel-title">States & UTs · source observations</h2><p class="panel-desc">Known ETC subtotals in ₹ crore, ranked for the reporting month.</p></div></div>'+
      '<div class="geo-state-list" id="geoList"></div></div></div>'+
    '<section class="panel" id="geoDetail"><div class="panel-head"><div><h2 class="panel-title" id="geoStateHeading">State history</h2></div></div><div class="mini-stat-grid" id="geoSelectedMetrics"></div><div id="geoTrend" class="chart"></div><p class="detail-note" id="geoScope"></p><div class="geo-actions" id="geoActions"></div></section>'+
    '</section>';
  let list=monthRows.slice().sort((a,b)=>Number(b.collectionKnownCr||0)-Number(a.collectionKnownCr||0));
  const max=Math.max(1,...list.map(r=>Number(r[key]||0)));
  document.getElementById("geoList").innerHTML=list.map((r,i)=>{
    const value=STATE.geoMetric==="collection"?cr(r.collectionKnownCr):number(r[key]);
    return '<button type="button" class="geo-state-item '+(r.state===STATE.geoState?"selected":"")+'" data-state="'+escapeHTML(r.state)+'">'+
      '<span class="geo-index">'+(i+1)+'</span><span class="geo-state-name">'+escapeHTML(r.state)+
      '<small>'+number(r.plazas)+" linked plazas"+(r.missingAmountRows?" · "+number(r.missingAmountRows)+" missing amounts":"")+'</small></span>'+
      '<span class="geo-state-value">'+escapeHTML(value)+'</span></button>';
  }).join("");

  function selectState(name){
    STATE.geoState=name;
    document.querySelectorAll(".geo-state-item").forEach(b=>b.classList.toggle("selected",b.dataset.state===name));
    const row=monthRows.find(x=>x.state===name);
    document.getElementById("geoStateHeading").textContent=name+" · source-qualified history";
    document.getElementById("geoSelectedMetrics").innerHTML=
      detailValue("Latest matched plazas",number(row?.plazas))+
      detailValue("Known ETC collections",cr(row?.collectionKnownCr))+
      detailValue("Incomplete source rows",number(row?.missingAmountRows));
    const history=geo.records.filter(r=>r.state===name).sort((a,b)=>a.month.localeCompare(b.month));
    document.getElementById("geoTrend").innerHTML=svgChart(history,"collectionKnownCr",{
      label:name+" collection history",money:true,incompleteKey:"collectionCompleteCr"
    });
    document.getElementById("geoScope").textContent=
      "Geographic history covers accepted, non-duplicate physical toll-plaza identities only; missing collection amounts remain unknown. Physical source collections are not automatically attributable to an InvIT.";
    const jump="#plazas?state="+encodeURIComponent(name);
    document.getElementById("geoActions").innerHTML='<a class="btn primary" href="'+escapeHTML(jump)+'">Explore linked toll plazas in '+escapeHTML(name)+' →</a>';
    for(const marker of mapMarkers){if(marker.options.stateName===name)marker.setStyle({color:"#ecb44f",fillColor:"#edc46a",weight:3});
      else marker.setStyle({color:"#078b82",fillColor:"#19b7a6",weight:2});}
  }
  document.querySelectorAll("[data-state]").forEach(b=>b.onclick=()=>selectState(b.dataset.state));
  selectState(STATE.geoState);
  document.getElementById("geoMonth").onchange=e=>{STATE.geoMonth=e.target.value;renderGeography(geo,overview)};
  document.getElementById("geoMetric").onchange=e=>{STATE.geoMetric=e.target.value;renderGeography(geo,overview)};
  document.getElementById("geoState").onchange=e=>{selectState(e.target.value)};
  document.getElementById("geoExport").onclick=()=>downloadCsv(
    "india-state-toll-"+STATE.geoMonth+".csv",list,
    ["month","state","plazas","rows","transactionsKnown","collectionKnownCr","collectionCompleteCr",
    "missingAmountRows","missingTransactionRows","anchorLat","anchorLng"]);

  const holder=document.getElementById("geoMap");
  if(!window.L){
    holder.innerHTML='<div class="chart-empty">Interactive map tiles could not load. The state-level collection directory and historical figures remain available.</div>';
    return;
  }
  try{
    holder.replaceChildren();
    mapInstance=window.L.map(holder,{scrollWheelZoom:false,zoomControl:true,minZoom:3,maxZoom:10});
    mapInstance.setView([22.8,80.5],5);
    window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{
      maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
    }).addTo(mapInstance);
    for(const row of list){
      if(typeof row.anchorLat!=="number"||typeof row.anchorLng!=="number")continue;
      const val=Number(row[key]||0);
      const radius=5+Math.sqrt(Math.max(0,val)/max)*24;
      const marker=window.L.circleMarker([row.anchorLat,row.anchorLng],{
        radius,weight:2,color:"#078b82",fillColor:"#19b7a6",fillOpacity:.45,stateName:row.state
      });
      marker.addTo(mapInstance);
      marker.bindTooltip(escapeHTML(row.state)+" · "+escapeHTML(STATE.geoMetric==="collection"?cr(row.collectionKnownCr):number(val))+
        (row.missingAmountRows? " · incomplete amounts":""),{direction:"top"});
      marker.on("click",()=>selectState(row.state));
      mapMarkers.push(marker);
    }
    // Highlight active state, with the same selection used by the table.
    selectState(STATE.geoState);
    // Library initializes on a route whose dimensions may have just changed.
    setTimeout(()=>{if(mapInstance)mapInstance.invalidateSize()},90);
  }catch(error){
    mapCleanup();
    holder.innerHTML='<div class="chart-empty">The map could not load. Please use the complete state directory at right. '+escapeHTML(error.message)+'</div>';
  }
}
