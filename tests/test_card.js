/* Behavioral card tests with a small DOM surface; no browser packages required.
 * These exercise input/service behavior, not visual layout or HA rendering.
 */
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {resolve} = require("node:path");
const {test} = require("node:test");
const vm = require("node:vm");

class Element {
  constructor(tag = "element") {
    this.tagName = tag;
    this.children = [];
    this.listeners = new Map();
    this.textContent = "";
    this.value = "";
    this.isConnected = true;
  }
  attachShadow() { this.shadowRoot = new Element("shadow-root"); }
  append(child) { child.parentNode = this; this.children.push(child); }
  replaceChildren() { this.children = []; this.activeElement = null; }
  setAttribute(name, value) { this[name] = value; }
  addEventListener(name, callback) {
    const callbacks = this.listeners.get(name) || [];
    callbacks.push(callback);
    this.listeners.set(name, callbacks);
  }
  dispatch(name) { for (const callback of this.listeners.get(name) || []) callback({target:this}); }
  focus() {
    let root = this;
    while (root.parentNode) root = root.parentNode;
    root.activeElement = this;
  }
  checkValidity() { return true; }
  showModal() { this.open=true; }
  close() { this.open=false; }
  remove() { if(this.parentNode)this.parentNode.children=this.parentNode.children.filter(n=>n!==this); }
}

function descendants(node) { return node.children.flatMap(child => [child, ...descendants(child)]); }

function createCard(overrides = {}) {
  const registry = new Map();
  const context = vm.createContext({
    HTMLElement: Element,
    document: {createElement: tag => new Element(tag),createElementNS: (namespace,tag) => new Element(tag)},
    customElements: {get:key => registry.get(key), define:(key,value) => registry.set(key,value)},
    window: {confirm:() => true},
    Intl, Date,
  });
  vm.runInContext(readFileSync(resolve(__dirname,"../www/hottub-manager-card.js"),"utf8"),context);
  const Card = registry.get("hottub-manager-card");
  const card = new Card();
  const plan = {
    entry_id:"example", normal_target:38.5, timezone:"Europe/London",
    session_revision:1, schedule_revision:1, paused:false,
    days:[], week:[], telemetry:{}, active_session:null, next_session:null,
    ...overrides,
  };
  const requests = [];
  card.setConfig({});
  card.plan = plan;
  card._hass = {callWS:async request => {
    requests.push(request);
    return {response:request.service === "planner_snapshot" ? plan : {revision:2}};
  }};
  card.render();
  return {card, plan, requests};
}

function button(card, label) {
  return descendants(card.shadowRoot).find(node => node.tagName === "button" && node.textContent === label);
}

function inputs(card) {
  const nodes = descendants(card.shadowRoot).filter(node => node.tagName === "input");
  const numbers = nodes.filter(node => node.type === "number");
  return {target:numbers[0], minutes:numbers[1], start:nodes.find(node => node.type === "datetime-local")};
}

function enter(input, value) { input.value = value; input.dispatch("input"); }

test("refresh preserves unsaved booking values and keyboard focus", async () => {
  const {card} = createCard();
  enter(inputs(card).target,"39");
  enter(inputs(card).minutes,"45");
  enter(inputs(card).start,"2030-06-12T19:00");
  inputs(card).start.focus();
  await card.refresh();
  assert.equal(inputs(card).target.value,"39");
  assert.equal(inputs(card).minutes.value,"45");
  assert.equal(inputs(card).start.value,"2030-06-12T19:00");
  assert.equal(card.shadowRoot.activeElement,inputs(card).start);
});

test("blank edits remain blank across a refresh instead of silently restoring defaults", async () => {
  const {card} = createCard();
  enter(inputs(card).target,"");
  enter(inputs(card).minutes,"");
  await card.refresh();
  assert.equal(inputs(card).target.value,"");
  assert.equal(inputs(card).minutes.value,"");
});

test("use now submits the edited values after a background refresh", async () => {
  const {card, requests} = createCard();
  enter(inputs(card).target,"39");
  enter(inputs(card).minutes,"45");
  await card.refresh();
  button(card,"Use now").dispatch("click");
  const command = requests.find(request => request.service === "session_command");
  assert.equal(command.service_data.command,"use_now");
  assert.equal(command.service_data.target,39);
  assert.equal(command.service_data.minutes,45);
  assert.equal(command.service_data.revision,1);
});

test("idle controls cannot end, extend or boost a future session", () => {
  const {card} = createCard({next_session:{id:"future"}});
  for (const label of ["End session","Extend +15","Boost"]) assert.equal(button(card,label).disabled,true,label);
  assert.equal(button(card,"Skip next").disabled,false);
  assert.equal(button(card,"Use now").disabled,false);
});

test("active and future availability are independent", () => {
  const {card} = createCard({active_session:{id:"current"}});
  for (const label of ["End session","Extend +15","Boost"]) assert.equal(button(card,label).disabled,false,label);
  assert.equal(button(card,"Skip next").disabled,true);
  assert.equal(button(card,"Use now").disabled,true);
});

test("paused controls permit cancelling but do not offer new heat requests", () => {
  const {card} = createCard({paused:true,active_session:{id:"current"},next_session:{id:"future"}});
  for (const label of ["Use now","Ready by","Extend +15","Boost"]) assert.equal(button(card,label).disabled,true,label);
  for (const label of ["End session","Skip next","Resume"]) assert.equal(button(card,label).disabled,false,label);
});

test("a new card configuration resets drafts for the newly selected manager", () => {
  const {card, plan} = createCard();
  enter(inputs(card).target,"40");
  card.isConnected = false;
  card.setConfig({entry_id:"another-example"});
  card.plan = {...plan, entry_id:"another-example", normal_target:37.5};
  card.render();
  assert.equal(inputs(card).target.value,"37.5");
});

test("dated slot tick edits only enabled and preserves disabled slot details", () => {
  const slot={index:0,enabled:false,start:"06:00",end:"06:30",target:38.5};
  const {card,requests}=createCard({days:[{date:"2030-06-12",slots:[slot],extra:[]}]});
  const tick=descendants(card.shadowRoot).find(n=>n.type==="checkbox");
  assert.equal(tick.checked,false);
  assert.ok(descendants(card.shadowRoot).some(n=>n.textContent==="06:00 – 06:30"));
  assert.ok(descendants(card.shadowRoot).some(n=>n.textContent==="38.5 °C · Off"));
  tick.checked=true;tick.dispatch("change");
  const req=requests.find(r=>r.service==="schedule_edit");
  assert.equal(req.service_data.scope,"date");
  assert.equal(req.service_data.day,"2030-06-12");
  assert.equal(req.service_data.patch.enabled,true);
  assert.equal(Object.keys(req.service_data.patch).length,1);
});

test("an active session exposes infeasible comfort with otherwise valid telemetry", () => {
  const {card}=createCard({active_session:{id:"current"},telemetry:{
    available:true,observed_at:new Date().toISOString(),tariff_status:"active_session",
    forecast_method:"thermostat",forecast_maintenance:"infeasible",heating:false,
  }});
  const nodes=descendants(card.shadowRoot);
  assert.ok(nodes.some(n=>n.textContent==="No feasible session comfort forecast under the current thermostat and grid policy."));
  assert.ok(nodes.some(n=>n.textContent==="Not heating"));
});

test("thermostat chart shows interval heat amount without inventing late switch times", () => {
  const row={start:"2030-06-12T12:00:00Z",end:"2030-06-12T12:15:00Z",temperature:38,
    price:.3,heating_minutes:5,allowed:true};
  const {card}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    water:37.5,forecast_method:"thermostat",forecast_timeline:[row]}});
  const heat=descendants(card.shadowRoot).find(n=>n.tagName==="rect"&&n.fill==="#ef9a35");
  assert.equal(Number(heat.x),38);
  assert.equal(Number(heat.width),312);
  assert.ok(descendants(card.shadowRoot).some(n=>n.textContent.includes("not exact switch times")));
});

test("commissioning diagnostics are read-only and show separate blockers", () => {
  const {card,requests}=createCard({controller:{state:"disarmed",diagnostics:{
    all_checks_clear:false,physical_commands_enabled:false,
    checks:{writers:["automation.writer: enabled or running"],physical:[],lid:["Lid not confirmed closed"]}
  }}});
  const nodes=descendants(card.shadowRoot);
  assert.ok(nodes.some(n=>n.textContent==="Controller commissioning (read-only)"));
  assert.ok(nodes.some(n=>n.textContent.includes("physical commands disabled")));
  assert.ok(nodes.some(n=>n.textContent.includes("automation.writer: enabled or running")));
  assert.ok(nodes.some(n=>n.textContent==="Physical thermostat: Clear"));
  assert.equal(requests.length,0);
});

test("restored thermostat history is labelled without adopting ownership or sending commands",()=>{
  const {card,requests}=createCard({controller:{state:"disarmed",
    last_acknowledged_command:{operation:"old",target:38.5,source:"original"},automatic_demand:null}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Last confirmed thermostat command: 38.5 °C (history; current target and ownership must be checked)"));
  assert.ok(!texts.some(t=>t.startsWith("Last confirmed managed target:")));
  assert.equal(requests.length,0);
});

test("retained managed demand explains review and uncertainty without authorizing cleanup",()=>{
  for(const state of ["review_required","uncertain"]){
    const {card,requests}=createCard({controller:{state:"recovery_required",automatic_demand:{
      state,last_acknowledged_target:35.5,review_required:true,cleanup_authorized:false}}});
    const texts=descendants(card.shadowRoot).map(n=>n.textContent);
    assert.ok(texts.includes("Last confirmed managed target: 35.5 °C"));
    assert.ok(texts.some(t=>state==="uncertain"?t.includes("command outcome is uncertain"):t.includes("Control stopped with a previous heating target recorded")));
    assert.equal(requests.length,0);
  }
});

test("refresh wait and external takeover have distinct read-only explanations",()=>{
  const waiting=createCard({controller:{state:"disarmed",automatic_demand:{state:"owned",
    last_acknowledged_target:38.5,observation_deferred:true}}});
  assert.ok(descendants(waiting.card.shadowRoot).some(n=>n.textContent.includes("Waiting for the current planning update")));
  const changed=createCard({controller:{state:"disarmed",automatic_demand:{state:"external_override",
    last_acknowledged_target:38.5,external_target:37,observation_deferred:false}}});
  assert.ok(descendants(changed.card.shadowRoot).some(n=>n.textContent.includes("37.0 °C. Automatic ownership was released.")));
  assert.equal(waiting.requests.length+changed.requests.length,0);
});

test("standby release progress explains the stop without adding a control action",()=>{
  for(const [reason,explanation] of [
    ["program_unavailable","The heating plan is unavailable."],
    ["authorization_changed","Permission to continue heating changed."],
    ["automatic_source_unverified","Current spa observations could not be verified."],
  ]){
    const {card,requests}=createCard({controller:{state:"disarmed",automatic_demand:{
      state:"review_required",last_acknowledged_target:38.5,review_required:true,
      release_reason:reason,release_status:"checking",release_in_progress:true}}});
    const nodes=descendants(card.shadowRoot),texts=nodes.map(n=>n.textContent);
    assert.ok(texts.includes("Release reason: "+explanation));
    assert.ok(texts.includes("Standby release in progress: one time-limited attempt to return the managed target to 28.0 °C."));
    assert.ok(!nodes.some(n=>n.tagName==="button"&&/release|standby/i.test(n.textContent)));
    assert.ok(!texts.some(t=>t.startsWith("Standby release was confirmed")));
    assert.equal(requests.length,0);
  }
});

test("acknowledged standby release is distinct from thermostat history and remains disarmed",()=>{
  const {card,requests}=createCard({controller:{state:"disarmed",
    last_acknowledged_command:{operation:"release",target:28,source:"private-source"},
    automatic_demand:{state:"standby",last_acknowledged_target:28,review_required:false,
      release_reason:"program_unavailable",release_status:"acknowledged",release_in_progress:false}}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Last confirmed thermostat command: 28.0 °C (history; current target and ownership must be checked)"));
  assert.ok(texts.includes("Standby release was confirmed at 28.0 °C. Automatic control remains disarmed."));
  assert.ok(!texts.some(t=>t.includes("private-source")));
  assert.equal(requests.length,0);
});

test("refused standby release requests review without claiming a successful setback",()=>{
  for(const status of ["authorization_changed","pre_transmission_rejected","physical_target_changed","read_failed"]){
    const {card,requests}=createCard({controller:{state:"disarmed",automatic_demand:{
      state:"review_required",last_acknowledged_target:38.5,review_required:true,
      release_reason:"program_unavailable",release_status:status,release_in_progress:false}}});
    const texts=descendants(card.shadowRoot).map(n=>n.textContent);
    assert.ok(texts.includes("Standby release was withheld. Check the current thermostat before resuming."));
    assert.ok(!texts.some(t=>t.startsWith("Standby release was confirmed")));
    assert.equal(requests.length,0);
  }
});

test("uncertain release and cancellation after possible transmission keep the recovery warning",()=>{
  for(const [status,state] of [["unacknowledged","review_required"],["write_uncertain","uncertain"],["cancelled","uncertain"]]){
    const {card,requests}=createCard({controller:{state:"recovery_required",automatic_demand:{
      state,last_acknowledged_target:38.5,review_required:true,
      release_status:status,release_in_progress:false}}});
    const texts=descendants(card.shadowRoot).map(n=>n.textContent);
    assert.ok(texts.includes("Standby release outcome is uncertain. Review the current thermostat and pending operation before resuming."));
    assert.ok(!texts.some(t=>t.startsWith("Standby release was confirmed")||t.startsWith("Standby release was withheld")));
    assert.equal(requests.length,0);
  }
});

test("cancelled and failed standby releases do not offer automatic recovery",()=>{
  for(const [status,message] of [
    ["cancelled","Standby release was cancelled. Check the current thermostat before resuming."],
    ["failed","Standby release was not confirmed. Check the current thermostat before resuming."],
  ]){
    const {card,requests}=createCard({controller:{state:"disarmed",automatic_demand:{
      state:"review_required",last_acknowledged_target:38.5,review_required:true,
      release_status:status,release_in_progress:false}}});
    assert.ok(descendants(card.shadowRoot).some(n=>n.textContent===message));
    assert.equal(requests.length,0);
  }
});

test("a release success label requires the acknowledged standby target and state",()=>{
  for(const [target,state] of [[38.5,"standby"],[28,"review_required"],[28,"external_override"],["28","standby"]]){
    const {card}=createCard({controller:{state:"disarmed",automatic_demand:{
      state,last_acknowledged_target:target,release_status:"acknowledged",release_in_progress:false}}});
    const texts=descendants(card.shadowRoot).map(n=>n.textContent);
    assert.ok(!texts.some(t=>t.startsWith("Standby release was confirmed")));
    assert.ok(texts.includes("Standby release was not confirmed. Check the current thermostat before resuming."));
  }
});

test("unknown or hostile release fields are never interpreted as HTML or displayed as technical identifiers",()=>{
  for(const hostile of ["<img src=x onerror=alert(1)>","__proto__","toString"]){
    const {card,requests}=createCard({controller:{state:"disarmed",automatic_demand:{
      state:"review_required",last_acknowledged_target:38.5,
      release_reason:hostile,release_status:hostile,release_in_progress:false}}});
    const nodes=descendants(card.shadowRoot),texts=nodes.map(n=>n.textContent);
    assert.ok(texts.includes("Release reason: Control prerequisites changed."));
    assert.ok(texts.includes("Standby release was not confirmed. Check the current thermostat before resuming."));
    assert.ok(!texts.some(t=>t.includes(hostile)));
    assert.ok(!nodes.some(n=>n.tagName==="img"||n.innerHTML||n.onerror));
    assert.equal(requests.length,0);
  }
});

test("connection health separates TCP status, counters and current outage", () => {
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    spa_connection:{status:"available",client_version:"3.4.1.dev1",tcp_open:true,status_connected:false,
      attempts:4,tcp_failures:2,status_losses:1,status_age_seconds:null,outage_seconds:42,
      last_tcp_error_type:"OSError",last_disconnect_reason:"read_timeout"}}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Spa Client: 3.4.1.dev1 · TCP open · awaiting status"));
  assert.ok(texts.includes("Connection attempts: 4 · TCP failures: 2 · status losses: 1 (since Spa Client loaded)"));
  assert.ok(texts.includes("Status age: Unavailable · current outage: 42.0s"));
  assert.ok(texts.includes("Last TCP error: OSError · last interruption: Read timed out"));
  assert.equal(requests.length,0);
});

test("older and stale diagnostics do not claim a healthy connection", () => {
  const {card,plan}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    spa_connection:{status:"unsupported"}}});
  let texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Connection diagnostics are not provided by this Spa Client build."));
  assert.ok(!texts.some(text=>text.includes("TCP open")||text.includes("status losses: 0")));
  plan.telemetry={available:true,observed_at:"2000-01-01T00:00:00Z",
    spa_connection:{status:"available",tcp_open:true,status_connected:true,attempts:1,
      tcp_failures:0,status_losses:0,status_age_seconds:0,outage_seconds:null}};
  card.render();
  texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Telemetry unavailable or older than two minutes."));
  assert.ok(!texts.some(text=>text.includes("TCP open")));
});


test("maintenance comparison preserves source and does not write on render", () => {
  const {card,requests}=createCard({maintenance:{status:"available",revision:4,logging_enabled:false,pending_import:true,records:{
    chlorine:{status:"due",last:"2026-12-01T10:00:00Z",days:4,source:"legacy",interval_days:3},
    filter:{status:"unknown",last:null,days:null,source:null,interval_days:null}
  }}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Maintenance records"));
  assert.ok(texts.includes("Existing helper"));
  assert.ok(texts.includes("Reminder due"));
  assert.ok(texts.includes("Last record unknown"));
  assert.equal(button(card,"Record chlorine added"),undefined);
  assert.equal(requests.length,0);
  button(card,"Import existing records").dispatch("click");
  const req=requests.find(x=>x.service==="maintenance_command");
  assert.equal(req.service_data.command,"import_legacy");
  assert.equal(req.service_data.revision,4);
  assert.equal(req.service_data.confirm,true);
  assert.equal(req.service_data.kind,undefined);
});

test("enabled maintenance acknowledgement sends a revision-bound record only",()=>{
  const {card,requests}=createCard({maintenance:{status:"available",revision:9,logging_enabled:true,pending_import:false,records:{}}});
  button(card,"Record filter changed").dispatch("click");
  const req=requests.find(x=>x.service==="maintenance_command");
  assert.equal(req.service_data.command,"record");
  assert.equal(req.service_data.kind,"filter");
  assert.equal(req.service_data.revision,9);
  assert.equal(req.service_data.confirm,true);
  assert.equal(requests.some(x=>x.service==="session_command"),false);
});

test("unavailable maintenance cannot offer mutation",()=>{
  const {card,requests}=createCard({maintenance:{status:"unavailable",logging_enabled:true,pending_import:true}});
  assert.equal(button(card,"Record water changed"),undefined);
  assert.equal(button(card,"Import existing records"),undefined);
  assert.ok(descendants(card.shadowRoot).some(n=>n.textContent==="Maintenance records unavailable."));
  assert.equal(requests.length,0);
});

test("missing packet temperature is explicit and last report is not presented as current",()=>{
  const {card,plan,requests}=createCard({telemetry:{
    available:true,observed_at:new Date().toISOString(),water:null,
    spa_thermal_status:"packet_water_unknown",spa_last_reported_water:37.5,
    spa_last_reported_water_age:120,tariff_status:"packet_water_unknown"
  }});
  let texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Spa connected, but the current packet reports no water temperature. Water-dependent forecasts are withheld."));
  assert.ok(texts.includes("Last packet reporting water: 37.5 °C · 2 min before last update (not current temperature)"));
  assert.ok(texts.includes("Thermal evidence: Water temperature unknown"));
  assert.ok(texts.includes("Unavailable"));
  assert.equal(requests.length,0);
  plan.telemetry={...plan.telemetry,observed_at:"2000-01-01T00:00:00Z"};
  card.render();
  texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(!texts.some(t=>t.startsWith("Last packet reporting water:")));
});

test("estimated forecast is explicitly provisional and uses the lower estimate without inventing reported water",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    water:null,spa_thermal_status:"packet_water_unknown",cooling_estimate_status:"estimated",
    cooling_estimate_source:"packet_circulation",estimated_water:36.8,estimated_water_low:36.1,
    estimated_water_high:37.5,estimated_water_age:3600,forecast_basis:"estimated_cooling_lower",
    forecast_method:"ideal_duty",forecast_timeline:[
      {start:"2030-06-12T12:00:00Z",end:"2030-06-12T12:15:00Z",temperature:36.5,price:.3,heating_minutes:5,allowed:true}]}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Reported water"));
  assert.ok(texts.includes("Unavailable"));
  assert.ok(texts.includes("Estimated water"));
  assert.ok(texts.some(t=>t.includes("not measured")));
  assert.ok(texts.includes("Forecast uses the lower cooling estimate for planning only; it does not authorize heating."));
  assert.ok(texts.includes("Predicted temperature and heating"));
  assert.ok(!texts.some(t=>t.includes("Water-dependent forecasts are withheld.")));
  assert.equal(requests.length,0);
});

test("possibly held idle water is labelled without hiding reported water",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    water:37.5,spa_water_report_may_be_held:true,forecast_basis:"estimated_cooling_lower"}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Reported water"));
  assert.ok(texts.some(t=>t.includes("could be a held reading")));
  assert.equal(requests.length,0);
});

test("flow-associated temperature evidence is labeled separately from the cooling model",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    water:37.5,spa_water_sampling:"idle_report_unverified",spa_last_flow_sample_age:120,
    spa_water_report_may_be_held:true}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.includes("Water sampling: Idle water report unverified")));
  assert.ok(texts.some(t=>t.includes("could be a held reading")));
  assert.equal(requests.length,0);
});

test("commissioning preflight displays writer state and possible test without any writes",()=>{
  const {card,requests}=createCard({controller:{state:"disarmed",diagnostics:{
    writer_inventory:{reviewed:true,valid:true,writers:[
      {entity:"automation.writer",kind:"automation",state:"on",current:0,clear:false},
      {entity:"script.writer",kind:"script",state:"off",current:0,clear:true}]},
    test_preview:{before:36,target:35.5,candidate_available:true,evidence_clear:false,enabled:false,authorization:false}
  }}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Writer inventory: reviewed · 2 listed"));
  assert.ok(texts.includes("automation.writer · Enabled · active runs 0"));
  assert.ok(texts.includes("script.writer · Idle · active runs 0"));
  assert.ok(texts.includes("Possible supervised test: 36.0 °C to 35.5 °C (not authorized)"));
  assert.ok(texts.includes("Test prerequisites: blocked · option disabled"));
  assert.equal(requests.length,0);
});

test("additional natural switching candidates are explicitly not used for control",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    switch_candidate_start_count:2,switch_candidate_stop_count:3,
    switch_candidate_start_offset:.5,switch_candidate_stop_offset:-.5,
    switch_candidate_start_lag:30,switch_candidate_stop_lag:0,
    switch_candidate_start_span:60,switch_candidate_stop_span:30}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Additional physical switching candidates (not used for control): 2 starts / 3 stops"));
  assert.ok(texts.some(t=>t.includes("median sample lag 30.0 s / 0.0 s")));
  assert.equal(requests.length,0);
});

test("Ready By submits home-local time without browser timezone conversion",()=>{
  const {card,requests}=createCard();
  enter(inputs(card).start,"2030-06-12T19:00");
  button(card,"Ready by").dispatch("click");
  const data=requests.find(r=>r.service==="session_command").service_data;
  assert.equal(data.local_start,"2030-06-12T19:00");
  assert.equal(data.schedule_revision,1);
  assert.equal(data.start,undefined);
  assert.ok(descendants(card.shadowRoot).some(n=>n.textContent==="Ready by (Europe/London) "));
});
test("later one-off edit captures booking identity and both revisions",()=>{
  const extra={id:"once:later",start:"2030-06-12T19:00:00+01:00",end:"2030-06-12T19:30:00+01:00",target:38.5,duration_minutes:30,editable:true,cancellable:true};
  const {card,requests}=createCard({later_bookings:[extra]});
  button(card,"Edit booking").dispatch("click");
  const dialog=descendants(card.shadowRoot).find(n=>n.tagName==="dialog");
  assert.ok(dialog.open);
  const fields=descendants(dialog).filter(n=>n.tagName==="input");
  assert.equal(fields[0].value,"2030-06-12T19:00");
  fields[0].value="2030-06-12T20:00";fields[1].value="45";fields[2].value="39";
  button(card,"Save booking").dispatch("click");
  const data=requests.find(r=>r.service==="session_command").service_data;
  assert.equal(data.command,"edit_booking");
  assert.equal(data.booking_id,extra.id);
  assert.equal(data.local_start,"2030-06-12T20:00");
  assert.equal(data.minutes,45);
  assert.equal(data.target,39);
  assert.equal(data.revision,1);
  assert.equal(data.schedule_revision,1);
});
test("restore future skip sends exact identity rather than next booking",()=>{
  const slot={id:"2030-06-12:2:0",index:0,enabled:true,start:"06:00",end:"06:30",target:38.5,cancelled:true,can_restore:true};
  const {card,requests}=createCard({days:[{date:"2030-06-12",slots:[slot],extra:[]}]});
  button(card,"Restore booking").dispatch("click");
  const data=requests.find(r=>r.service==="session_command").service_data;
  assert.equal(data.command,"restore_booking");
  assert.equal(data.booking_id,slot.id);
  assert.equal(data.revision,1);
  assert.equal(data.schedule_revision,1);
});
test("cancel later one-off retains its identity",()=>{
  const extra={id:"once:later",start:"2030-06-12T19:00:00+01:00",end:"2030-06-12T19:30:00+01:00",target:38.5,cancellable:true};
  const {card,requests}=createCard({later_bookings:[extra]});
  button(card,"Cancel booking").dispatch("click");
  const data=requests.find(r=>r.service==="session_command").service_data;
  assert.equal(data.command,"cancel_booking");
  assert.equal(data.booking_id,extra.id);
});

test("current and next session actions send the exact displayed identity and both revisions",()=>{
  for(const [label,cmd,id] of [["End session","end","active"],["Extend +15","extend","active"],
    ["Boost","boost","active"],["Skip next","skip_next","upcoming"]]){
    const {card,requests}=createCard({active_session:{id:"active"},next_session:{id:"upcoming"},
      session_revision:7,schedule_revision:9});
    button(card,label).dispatch("click");
    const data=requests.find(r=>r.service==="session_command").service_data;
    assert.equal(data.command,cmd);
    assert.equal(data.booking_id,id);
    assert.equal(data.revision,7);
    assert.equal(data.schedule_revision,9);
  }
});

test("physical light observation labels unknown and never implies ownership",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    spa_physical_light1:false,spa_physical_light2:null},
    lighting_evidence:{status:"sample_mismatch",channel:1,physical:false,reported:true,authorization:false}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Physical spa light channels: 1 Off / 2 Unknown"));
  assert.ok(texts.includes("Mapped spa light: Sample differs from entity · channel 1 · physical Off / HA On (observation only)"));
  assert.equal(requests.length,0);
});

test("automatic acceptance status is read-only and distinguishes opt-in from arming",()=>{
  const disarmed=createCard({controller:{state:"disarmed",physical_commands_enabled:false,
    automatic_controller:{enabled:true,running:false,supervised_pass_available:false}}});
  const texts=descendants(disarmed.card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Automatic acceptance: opt-in enabled; explicit start required"));
  assert.ok(texts.includes("Same-runtime supervised test: pass required"));
  assert.ok(texts.some(t=>t.includes("physical commands disabled")));
  const armed=createCard({controller:{state:"automatic_armed",physical_commands_enabled:true,
    automatic_controller:{enabled:true,running:true,supervised_pass_available:true,last_cycle:"already_set"}}});
  const active=descendants(armed.card.shadowRoot).map(n=>n.textContent);
  assert.ok(active.some(t=>t.includes("each write requires current evidence")));
  assert.ok(active.includes("Scheduler running · already_set"));
  assert.equal(disarmed.requests.length+armed.requests.length,0);
});

test("standby commissioning preview never suggests raising the temperature for a test",()=>{
  const {card,requests}=createCard({controller:{state:"disarmed",diagnostics:{
    test_preview:{candidate_available:false,candidate_reason:"at_standby",enabled:true}}}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.includes("Wait for a normal heating session")));
  assert.equal(requests.length,0);
});

test("native and legacy preview are read only and show signed difference",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    native_schedule_target:34,native_schedule_reason:"planned_preheat",legacy_target:33.9,
    legacy_target_status:"reported",native_legacy_difference:0,native_legacy_compared_minutes:60,
    native_legacy_mean_difference:.3}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.startsWith("Native schedule preview: 34")));
  assert.ok(texts.some(t=>t.startsWith("Legacy calculated target: 33.9")));
  assert.ok(texts.some(t=>t.startsWith("Native minus rounded legacy target: 0")));
  assert.equal(requests.length,0);
});

test("confirmed Power Down pause is distinct from disarm",()=>{
  const {card,requests}=createCard({controller:{state:"automatic_grid_paused",physical_commands_enabled:true,
    automatic_controller:{enabled:true,armed:true,running:true,last_cycle:"grid_paused"},
    automatic_demand:{state:"standby",last_acknowledged_target:28,review_required:false,
      release_reason:"authorization_changed",release_status:"acknowledged",release_in_progress:false}}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Standby release was confirmed at 28.0 °C. Planned Power Down pause; the current schedule will be rechecked when clearance returns."));
  assert.ok(!texts.some(t=>t.includes("Automatic control remains disarmed")));
  assert.equal(requests.length,0);
});

test("overnight completion aim is advisory and requires telemetry",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    native_overnight_finish:"2026-12-14T05:30:00+00:00"}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Native preheat aims to finish before the verified overnight tariff ends (not a readiness guarantee)."));
  assert.equal(requests.length,0);
});

test("evening comparison distinguishes extra overnight heat from current native control",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    currency:"GBP",evening_comparison_status:"advisory",evening_cutoff:40,
    evening_no_overnight_cost:2.66,evening_best_cost:1.42,evening_no_overnight_kwh:7.42,
    evening_best_kwh:8.04,evening_saving:1.24,evening_tariff_projected:true}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.includes("Evening-only heating comparison (advisory; no automatic change)"));
  assert.ok(texts.some(t=>t.includes("overnight cutoff 40")));
  assert.ok(texts.some(t=>t.includes("includes projected rates")));
  assert.equal(requests.length,0);
});

test("local commissioning preview distinguishes witnessed readiness from authority",()=>{
  const {card,requests}=createCard({controller:{state:"disarmed",diagnostics:{
    local_test_preview:{supported:true,checks_clear_if_witnessed:true,candidate_available:true,enabled:false,authorization:false}}}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.includes("remaining evidence clear if witnessed in person")));
  assert.ok(texts.some(t=>t.includes("prepare_local and execute_local")));
  assert.equal(requests.length,0);
});

test("booking readiness distinguishes a later qualified report from readiness at start",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    session_readiness_status:"sample_after_start",session_readiness_start:"2026-12-14T06:00:00+00:00",
    session_readiness_water:38,session_readiness_target:38.5,
    session_readiness_offset_seconds:60,session_readiness_shortfall:.5}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.includes("Qualified water report: 38")&&t.includes("after start")));
  assert.ok(texts.some(t=>t.includes("not a guarantee of exact start-time temperature")));
  assert.equal(requests.length,0);
});

test("earlier booking temperature is context and does not imply readiness",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    session_readiness_status:"no_qualified_sample",session_readiness_start:"2026-12-14T06:00:00+00:00",
    session_readiness_target:38.5,session_readiness_prior_water:38,
    session_readiness_prior_offset_seconds:-1260}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.includes("Readiness unverified")));
  assert.ok(texts.some(t=>t.includes("Earlier qualified report: 38")&&t.includes("context only")));
  assert.equal(requests.length,0);
});

test("measurement experiment preview never claims measurement or authority",()=>{
  const {card,requests}=createCard({controller:{state:"disarmed",diagnostics:{
    measurement_probe_preview:{supported:true,candidate_available:true,target:28,
      enabled:true,checks_clear_if_witnessed:true,authorization:false}}}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.includes("28")&&t.includes("unchanged target available")));
  assert.ok(texts.some(t=>t.includes("not proof of circulation")));
  assert.equal(requests.length,0);
});

test("measurement observation reports timing without claiming causation",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    measurement_observation_status:"qualified_report_observed",measurement_observation_at:"2026-12-14T06:00:00+00:00",
    measurement_observation_target:28,measurement_observation_flow_seconds:5,
    measurement_observation_flow_span_seconds:55,
    measurement_observation_water:38,measurement_observation_sample_seconds:60}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.includes("First observed circulation 5")&&t.includes("after readback")));
  assert.ok(texts.some(t=>t.includes("Qualified report 38")&&t.includes("60")));
  assert.ok(texts.some(t=>t.includes("Longest observed circulation span 55")));
  assert.ok(texts.some(t=>t.includes("not proof the command caused the reading")));
  assert.equal(requests.length,0);
});

test("measurement opportunity displays an advisory window without issuing requests",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    measurement_preheat_status:"preheat_committed",
    measurement_booking_status:"candidate_only",measurement_booking_at:"2026-12-14T18:57:00+00:00",
    measurement_booking_deadline:"2026-12-14T18:58:00+00:00"}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.includes("Preheat measurement preview: Preheat already committed")));
  assert.ok(texts.some(t=>t.includes("Booking measurement preview: Candidate only")));
  assert.ok(texts.some(t=>t.includes("no automatic request or heating delay")));
  assert.equal(requests.length,0);
});

test("cooling anchor diagnostics distinguish reset from actual lost anchor",()=>{
  const {card,requests}=createCard({telemetry:{available:true,observed_at:new Date().toISOString(),
    cooling_last_reset_reason:"lid_not_confirmed_closed",
    cooling_last_anchor_loss_reason:"physical_packet_unavailable",
    cooling_anchor_loss_count:1}});
  const texts=descendants(card.shadowRoot).map(n=>n.textContent);
  assert.ok(texts.some(t=>t.includes("Cooling evidence last reset: lid not confirmed closed")));
  assert.ok(texts.some(t=>t.includes("Cooling anchors lost since load: 1")&&t.includes("physical packet unavailable")));
  assert.equal(requests.length,0);
});

 test("manual hold retains the schedule without claiming write permission",()=>{
   const {card,requests}=createCard({controller:{state:"automatic_manual_hold",physical_commands_enabled:false,
     automatic_controller:{enabled:true,armed:true,running:true,last_cycle:"manual_hold"},
     automatic_demand:{state:"external_override",last_acknowledged_target:28,external_target:26.5,manual_hold:true}}});
   const texts=descendants(card.shadowRoot).map(n=>n.textContent);
   assert.ok(texts.some(t=>t.includes("Manual adjustment to 26.5 °C")));
   assert.ok(texts.some(t=>t.includes("schedule remains enabled")));
   assert.ok(!texts.some(t=>t.includes("Automatic ownership was released")));
   assert.equal(requests.length,0);
 });

test("change next session prefills actual time and sends only the exact occurrence and revisions",()=>{
  const next={id:"2030-06-12:2:0",start:"2030-06-12T06:00:00+01:00",end:"2030-06-12T06:30:00+01:00",target:38.5,movable:true};
  const {card,requests}=createCard({next_session:next,session_revision:7,schedule_revision:9});
  button(card,"Change next session").dispatch("click");
  const dialog=descendants(card.shadowRoot).find(n=>n.tagName==="dialog");
  assert.ok(dialog.open);
  const time=descendants(dialog).find(n=>n.type==="datetime-local");
  assert.equal(time.value,"2030-06-12T06:00");
  time.value="2030-06-12T07:15";
  button(card,"Save time").dispatch("click");
  const data=requests.find(r=>r.service==="session_command").service_data;
  assert.equal(data.command,"move_next");
  assert.equal(data.booking_id,next.id);
  assert.equal(data.local_start,"2030-06-12T07:15");
  assert.equal(data.revision,7);
  assert.equal(data.schedule_revision,9);
  assert.equal(data.target,undefined);
  assert.equal(data.minutes,undefined);
});

test("compact daily card offers next session and use now without detailed planning controls",()=>{
  const next={id:"2030-06-12:2:0",start:"2030-06-12T06:00:00+01:00",end:"2030-06-12T06:30:00+01:00",target:38.5,movable:true};
  const {card,requests}=createCard({next_session:next});
  card.config={...card.config,compact:true,planner_path:"/hot-tub-manager/planner"};
  card.render();
  assert.ok(button(card,"Change next session"));
  assert.ok(button(card,"Use now"));
  assert.ok(!button(card,"Ready by"));
  assert.ok(!button(card,"Skip next"));
  const nodes=descendants(card.shadowRoot);
  assert.ok(nodes.some(n=>n.tagName==="a"&&n.href==="/hot-tub-manager/planner"));
  assert.ok(!nodes.some(n=>n.textContent==="Controller commissioning (read-only)"));
  button(card,"Use now").dispatch("click");
  const data=requests.find(r=>r.service==="session_command").service_data;
  assert.equal(data.command,"use_now");
  assert.equal(data.target,38.5);
  assert.equal(data.minutes,30);
});
