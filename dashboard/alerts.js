"use strict";

function makePanelReader(plazaData) {
  const byMonth = new Map();
  const names = new Map(plazaData.plazas.map(plaza => [plaza.id, plaza.name]));
  const cache = new Map();
  for (const row of plazaData.records) {
    if (row.attribution !== "full_month_toll_rights" || !row.assetId || !row.invitId ||
        row.collectionCr == null || row.transactions == null) continue;
    if (!byMonth.has(row.month)) byMonth.set(row.month, new Map());
    byMonth.get(row.month).set(row.id, row);
  }

  return alert => {
    if (alert.entityType !== "asset" && alert.entityType !== "invit") return [];
    const key = [alert.month, alert.period, alert.entityType, alert.id].join("/");
    if (cache.has(key)) return cache.get(key);
    const current = byMonth.get(alert.month);
    const baseline = byMonth.get(alert.baselineMonth);
    const field = alert.entityType === "invit" ? "invitId" : "assetId";
    const matches = [];
    for (const row of current?.values() || []) {
      if (row[field] !== alert.id) continue;
      const prior = baseline?.get(row.id);
      if (prior?.assetId !== row.assetId || prior?.invitId !== row.invitId) continue;
      matches.push({
        id: row.id, name: names.get(row.id) || row.id, assetId: row.assetId, invitId: row.invitId,
        currentCr: row.collectionCr, baselineCr: prior.collectionCr
      });
    }
    function paise(amount) {
      const [integer, decimal = ""] = String(amount).split(".");
      const digits = integer.replace(/^-/, "") + decimal.padEnd(9,"0").slice(0,9);
      return (integer.startsWith("-") ? -1n : 1n) * BigInt(digits);
    }
    const reconciled = matches.length === alert.comparisonPlazas &&
      matches.reduce((sum, row) => sum + paise(row.currentCr), 0n) === paise(alert.currentCr) &&
      matches.reduce((sum, row) => sum + paise(row.baselineCr), 0n) === paise(alert.baselineCr);
    const panel = reconciled ? matches.sort((a, b) => a.name.localeCompare(b.name)) : [];
    cache.set(key, panel);
    return panel;
  };
}

const ALERT_TYPES = [
  ["", "All entities"], ["plaza", "Physical plazas"], ["asset", "Road assets"],
  ["invit", "InvIT portfolios"], ["source", "Provisional source identities"], ["national", "Reported network"]
];
const ALERT_PERIODS = [["yoy", "Year on year"], ["mom", "Month on month"], ["both", "Both comparisons"]];
const ALERT_DIRECTIONS = [["", "Increases and declines"], ["up", "Increases"], ["down", "Declines"]];
const panelKey = row => [row.month, row.period, row.entityType, row.id].join("/");
const signed = (raw, precision) => Number(raw) > 0 ? "+" + number(raw, precision) : number(raw, precision);
const alertSigned = value => value == null ? "—" : signed(value, 2) + "%";
const exactINR = raw => "₹" + number(Number(raw) * 10000000, 2);
const exactDelta = raw => (Number(raw) < 0 ? "−" : "+") + exactINR(Math.abs(Number(raw)));
const croresDelta = raw => (Number(raw) < 0 ? "−" : "+") + cr(Math.abs(Number(raw)));
const periodName = period => period === "yoy" ? "YoY" : "MoM";

function selectField(id, label, options, current) {
  return '<div class="field"><label for="'+id+'">'+label+'</label><select class="select" id="'+id+'">'+
    options.map(([value, name]) => '<option value="'+escapeHTML(value)+'"'+selected(value, current)+'>'+
      escapeHTML(name)+'</option>').join("")+'</select></div>';
}

function isOverThreshold(value, cutoff) {
  const [whole, fraction = ""] = String(value).replace(/^-/, "").split(".");
  return Number(whole) > cutoff || (Number(whole) === cutoff && /[1-9]/.test(fraction));
}

function alertQualification(row) {
  return {
    verified_same_owner_rights: "Verified same-owner plaza",
    physical_plaza_only: "Verified plaza · ownership unconfirmed",
    unverified_ihmcl_reported_identity: "Provisional IHMCL identity",
    complete_same_plaza_panel: "Complete matched panel",
    partial_same_plaza_panel: "Partial matched panel",
    complete_reported_network_not_like_for_like: "Reported network · varying coverage"
  }[row.qualification] || row.qualification;
}

function entityLink(type, id, label) {
  const routes = {plaza:"plazas", asset:"assets", invit:"invits"};
  return '<a class="inline-link" href="#'+routes[type]+'?id='+encodeURIComponent(id)+'">'+escapeHTML(label)+'</a>';
}

function renderAlerts(content, overview) {
  const ledger = content.alerts;
  const readPanel = makePanelReader(content.plazas);
  const newest = ledger.asOfMonth;
  if (newest !== overview.manifest.end) throw Error("Monthly datasets are updating. Please retry.");
  const months = ledger.availableMonths;
  const monthlyCounts = new Map(months.map(month => [month, {
    month, yoy:{up:0,down:0}, mom:{up:0,down:0}
  }]));
  for (const alert of ledger.alerts) {
    monthlyCounts.get(alert.month)[alert.period][alert.direction]++;
  }
  const timeline = [...monthlyCounts.values()];
  if (!months.includes(STATE.alertMonth)) STATE.alertMonth = "";
  const assets = new Map(content.assets.assets.map(x => [x.id, x.name]));
  const trusts = new Map(content.invits.trusts.map(x => [x.id, x.name]));
  const reports = new Map(overview.national.map(x => [x.month, x.pdf]));
  const labels = new Map(ALERT_TYPES);
  let selectedMonth = STATE.alertMonth || newest;
  let rows = [];
  let displayed = [];
  let visible = 30;
  let lastTrigger;

  function owners(row) {
    return [...new Set([row.invitId, ...readPanel(row).map(p => p.invitId)].filter(Boolean))];
  }

  ROOT.innerHTML = '<section class="monitor-hero"><div><p class="monitor-overline">INDIA TOLL INTELLIGENCE</p>'+
    '<h1>Collection alerts</h1><p>Find unusual changes in monthly FASTag collections across toll plazas, road assets and InvITs.</p></div>'+
    '<div class="monitor-threshold"><strong>&gt;10%</strong><span>Increase or decline</span></div></section>'+
    '<div class="monitor-toolbar">'+
      selectField("alertMonth", "Report month", [["","Latest · "+month(newest)],...months.slice().reverse().map(m => [m, month(m)])], STATE.alertMonth)+
      selectField("alertPeriod", "Compare", ALERT_PERIODS, STATE.alertPeriod)+
      '<span class="monitor-note">Year-on-year comparisons help account for recurring seasonal patterns.</span></div>'+
    '<div class="monitor-summary" id="alertSummary"></div>'+
    '<section class="panel monitor-trend"><div class="panel-head"><div><h2 class="panel-title">Alerts by report month</h2>'+
      '<p class="panel-desc">Select a month to see its increases and declines.</p></div>'+
      '<div class="monitor-legend"><span class="rise">Increases</span><span class="fall">Declines</span></div></div>'+
      '<div class="monitor-trend-scroll"><div id="alertTrend" class="monitor-trend-bars" aria-label="Monthly alert counts"></div></div></section>'+
    '<section class="panel monitor-results"><div class="panel-head"><div><h2 class="panel-title">Investigate fluctuations</h2>'+
      '<p class="panel-desc" id="alertResult" role="status"></p></div>'+
      '<button type="button" class="btn" id="alertDownload">Export CSV</button></div>'+
    '<div class="monitor-filters">'+
      '<div class="field monitor-search"><label for="alertSearch">Find a plaza, asset or InvIT</label><input class="input" id="alertSearch" type="search" placeholder="Name, state or ID" value="'+escapeHTML(STATE.alertSearch)+'"></div>'+
      selectField("alertEntity","Entity",ALERT_TYPES,STATE.alertEntity === "all" ? "" : STATE.alertEntity)+
      selectField("alertDirection","Direction",ALERT_DIRECTIONS,STATE.alertDirection === "all" ? "" : STATE.alertDirection)+
      selectField("alertInvit","InvIT",[["","All InvITs"],...trusts],STATE.alertInvit)+
      selectField("alertAsset","Road asset",[["","All assets"],...assets],STATE.alertAsset)+
      selectField("alertMinimum","Minimum change",["10","15","20","30","50"].map(v => [v,"> "+v+"%"]),STATE.alertMinChange)+
      selectField("alertConfidence","Evidence",[["all","All evidence levels"],["verified","Verified physical / matched"],["provisional","Provisional source only"]],STATE.alertConfidence)+
      selectField("alertSort","Sort",[["absAmount","Largest ₹ change"],["percent","Largest % change"],["name","Name A–Z"]],STATE.alertSort)+
    '</div><div id="alertTable"></div><div id="alertPager" class="alert-pager"></div></section>'+
    '<p class="monitor-note">A flag identifies a collection change. Confirm the IHMCL source and local conditions before attributing it to a diversion.</p>'+
    '<dialog id="alertDialog" class="monitor-dialog" aria-labelledby="alertDetailTitle"></dialog>';

  const node = id => document.getElementById(id);
  const dialog = node("alertDialog");

  function updateUrl() {
    const params = new URLSearchParams();
    if (STATE.alertMonth) params.set("month", STATE.alertMonth);
    if (STATE.alertPeriod !== "yoy") params.set("compare", STATE.alertPeriod);
    if (STATE.alertDetail) params.set("detail", STATE.alertDetail);
    history.replaceState(null, "", "#alerts"+(params.size ? "?"+params : ""));
  }

  function counts(row) {
    if (STATE.alertPeriod !== "both") return row[STATE.alertPeriod];
    return {up:row.yoy.up+row.mom.up, down:row.yoy.down+row.mom.down};
  }

  function drawTrend() {
    const row = monthlyCounts.get(selectedMonth);
    const current = counts(row);
    const comparison = ALERT_PERIODS.find(([id]) => id === STATE.alertPeriod)[1];
    node("alertSummary").innerHTML =
      metricCard("Report month",month(selectedMonth),comparison,"blue")+
      metricCard("Flagged comparisons",number(current.up+current.down),"All entity and evidence levels","gold")+
      metricCard("Increases",number(current.up),"Above the comparison month","accent")+
      metricCard("Declines",number(current.down),"Below the comparison month","decline");
    const end = Math.max(months.indexOf(selectedMonth)+1, 12);
    const chartMonths = timeline.slice(Math.max(0,end-12), end);
    const points = chartMonths.map(report => ({month:report.month,...counts(report)}));
    const max = Math.max(1,...points.flatMap(p => [p.up,p.down]));
    node("alertTrend").innerHTML = points.map(p => {
      const description = month(p.month)+", "+number(p.up)+" increases, "+number(p.down)+" declines";
      return '<button type="button" data-month="'+p.month+'" aria-label="'+escapeHTML(description)+'" title="'+escapeHTML(description)+
        '" aria-pressed="'+(p.month === selectedMonth)+'" class="month-bar">'+
        '<span class="bar-pos"><i style="height:'+100*p.up/max+'%"></i></span>'+
        '<span class="bar-neg"><i style="height:'+100*p.down/max+'%"></i></span>'+
        '<span class="bar-month">'+escapeHTML(month(p.month).split(" ")[0])+'</span></button>';
    }).join("");
    node("alertTrend").querySelectorAll("[data-month]").forEach(button => {
      button.onclick = () => {
        pickMonth(button.dataset.month);
        node("alertTrend").querySelector('[data-month="'+button.dataset.month+'"]')?.focus();
      };
    });
  }

  function nameList(row, links = false) {
    const assetIds = [...new Set([row.assetId, ...readPanel(row).map(p => p.assetId)].filter(Boolean))];
    const trustIds = owners(row);
    const format = (ids, lookup, type) => ids.map(id => links ? entityLink(type,id,lookup.get(id) || id) : lookup.get(id) || id);
    return {assets:format(assetIds, assets, "asset"), trusts:format(trustIds, trusts, "invit"), assetIds, trustIds};
  }

  function drawRows() {
    const query = STATE.alertSearch.trim().toLowerCase();
    const ordering = {
      absAmount:(a,b) => Number(b.absChangeCr)-Number(a.absChangeCr),
      percent:(a,b) => Math.abs(Number(b.changePct))-Math.abs(Number(a.changePct)),
      name:(a,b) => a.name.localeCompare(b.name)
    };
    displayed = rows.filter(row => {
      if (STATE.alertPeriod !== "both" && STATE.alertPeriod !== row.period) return false;
      if (STATE.alertEntity && STATE.alertEntity !== "all" && STATE.alertEntity !== row.entityType) return false;
      if (STATE.alertDirection && STATE.alertDirection !== "all" && STATE.alertDirection !== row.direction) return false;
      if (!isOverThreshold(row.changePct, Number(STATE.alertMinChange))) return false;
      if (STATE.alertConfidence === "verified" && row.entityType === "source") return false;
      if (STATE.alertConfidence === "provisional" && row.entityType !== "source") return false;
      const context = nameList(row);
      return (!STATE.alertAsset || context.assetIds.includes(STATE.alertAsset)) &&
        (!STATE.alertInvit || context.trustIds.includes(STATE.alertInvit)) &&
        (!query || [row.name,row.state,row.id,...context.assets,...context.trusts,...context.assetIds,...context.trustIds]
          .join(" ").toLowerCase().includes(query));
    }).sort(ordering[STATE.alertSort]);
    node("alertResult").textContent = number(displayed.length)+" results · "+month(selectedMonth);
    node("alertDownload").disabled = !displayed.length;
    node("alertTable").innerHTML = displayed.length ? table(
      ["Entity and mapping","Comparison","Current","Baseline","Change","Collection change"],
      displayed.slice(0,visible).map((row, index) => {
        const context = nameList(row);
        const mapping = [...context.assets.filter(a => a !== row.name),...context.trusts.filter(t => t !== row.name)];
        return rowCells([
          '<button class="action monitor-row-name" type="button" data-alert-index="'+index+'">'+escapeHTML(row.name)+'</button>'+
            '<span class="alert-meta">'+escapeHTML([labels.get(row.entityType),row.state !== "UNKNOWN" ? row.state : "",...mapping].filter(Boolean).join(" · "))+'</span>'+
            '<span class="alert-meta">'+escapeHTML(alertQualification(row))+'</span>',
          '<strong>'+escapeHTML(periodName(row.period))+'</strong><span class="alert-meta">'+escapeHTML(month(row.baselineMonth))+'</span>',
          escapeHTML(cr(row.currentCr)),escapeHTML(cr(row.baselineCr)),
          '<strong class="monitor-direction '+row.direction+'">'+escapeHTML(alertSigned(row.changePct))+'</strong>',
          '<strong class="growth-rate '+row.direction+'">'+escapeHTML(croresDelta(row.changeCr))+'</strong>'
        ]);
      })
    ) : '<p class="monitor-empty">No alerts match these filters.</p>';
    node("alertTable").querySelectorAll("[data-alert-index]").forEach(button => {
      button.onclick = () => { lastTrigger = button; openDetail(displayed[Number(button.dataset.alertIndex)]); };
    });
    node("alertPager").innerHTML = visible < displayed.length ?
      '<button type="button" class="btn" id="alertMore">Show more</button><span class="foot-label">Showing '+number(visible)+' of '+number(displayed.length)+'</span>' : "";
    if (node("alertMore")) node("alertMore").onclick = () => {
      const next = visible;
      visible += 30;
      drawRows();
      node("alertTable").querySelector('[data-alert-index="'+next+'"]')?.focus();
    };
  }

  function openDetail(row) {
    STATE.alertDetail = panelKey(row);
    updateUrl();
    const context = nameList(row, true);
    const members = readPanel(row);
    const primary = row.entityType === "national" ? '<a class="inline-link" href="#overview">National collection history</a>' :
      row.entityType === "source" ? '<a class="inline-link" href="#quality?search='+encodeURIComponent(row.name)+'">Source identity review</a>' :
      entityLink(row.entityType,row.id,"Open "+labels.get(row.entityType).toLowerCase()+" history");
    dialog.innerHTML = '<div class="monitor-detail"><div class="panel-head"><div>'+
      '<p class="monitor-overline">'+escapeHTML(labels.get(row.entityType))+' · '+escapeHTML(month(row.month))+' · '+periodName(row.period)+'</p>'+
      '<h2 id="alertDetailTitle">'+escapeHTML(row.name)+'</h2>'+
      '<p class="panel-desc">'+escapeHTML([row.state,row.sourcePiu,row.sourceRo,alertQualification(row)].filter(Boolean).join(" · "))+'</p></div>'+
      '<form method="dialog"><button class="btn" type="submit">Close</button></form></div>'+
      '<div class="monitor-detail-values">'+
        detailValue(month(row.month),exactINR(row.currentCr))+
        detailValue(month(row.baselineMonth),exactINR(row.baselineCr))+
        detailValue(alertSigned(row.changePct)+" collection change",exactDelta(row.changeCr))+'</div>'+
      '<dl class="monitor-mapping"><dt>Road asset</dt><dd>'+(context.assets.join(", ") || "—")+'</dd>'+
      '<dt>InvIT</dt><dd>'+(context.trusts.join(", ") || "—")+'</dd></dl>'+
      (members.length ? '<h3>Matched plazas · '+number(members.length)+'</h3>'+
        table(["Plaza","Current collection","Baseline collection"],members.map(member => rowCells([
          entityLink("plaza",member.id,member.name),escapeHTML(exactINR(member.currentCr)),escapeHTML(exactINR(member.baselineCr))
        ]))) : row.comparisonPlazas && ["asset","invit"].includes(row.entityType) ?
          '<p class="monitor-note">The underlying plaza breakdown could not be reconciled for this comparison.</p>' : "")+
      '<div class="monitor-detail-links">'+primary+
        '<span>Current source '+sourcePdf(reports.get(row.month))+'</span>'+
        '<span>Baseline source '+sourcePdf(reports.get(row.baselineMonth))+'</span></div></div>';
    if (!dialog.open) dialog.showModal();
  }

  dialog.onclose = () => {
    STATE.alertDetail = "";
    updateUrl();
    lastTrigger?.focus();
  };

  function loadMonth() {
    drawTrend();
    rows = ledger.alerts.filter(row => row.month === selectedMonth);
    drawRows();
    const detail = STATE.alertDetail && rows.find(row => panelKey(row) === STATE.alertDetail);
    if (detail) openDetail(detail);
  }

  function pickMonth(value) {
    STATE.alertMonth = value;
    STATE.alertDetail = "";
    node("alertMonth").value = value;
    selectedMonth = value || newest;
    visible = 30;
    updateUrl();
    loadMonth();
  }

  node("alertMonth").onchange = event => pickMonth(event.target.value);
  node("alertPeriod").onchange = event => {
    STATE.alertPeriod = event.target.value;
    visible = 30;
    updateUrl();
    drawTrend();
    drawRows();
  };
  for (const [id,key] of [["alertSearch","alertSearch"],["alertEntity","alertEntity"],["alertDirection","alertDirection"],
    ["alertInvit","alertInvit"],["alertAsset","alertAsset"],["alertMinimum","alertMinChange"],
    ["alertConfidence","alertConfidence"],["alertSort","alertSort"]]) {
    node(id)[id === "alertSearch" ? "oninput" : "onchange"] = event => {
      STATE[key] = event.target.value;
      visible = 30;
      drawRows();
    };
  }
  node("alertDownload").onclick = () => downloadCsv(
    "toll-alerts-"+selectedMonth+"-"+STATE.alertPeriod+".csv",
    displayed.map(row => {
      const names = nameList(row);
      return {...row, assetNames:names.assets.join(" / "), invitNames:names.trusts.join(" / ")};
    }),
    ["month","baselineMonth","period","entityType","name","id","state","assetNames","invitNames",
      "direction","changePct","currentCr","baselineCr","changeCr","qualification","comparisonPlazas"]
  );
  loadMonth();
}
