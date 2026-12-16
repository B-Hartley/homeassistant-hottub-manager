// Exercise the example's actual button-card template without changing any bookings.
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {test} = require("node:test");
const {resolve} = require("node:path");
const {setImmediate: tick} = require("node:timers/promises");
const source = readFileSync(resolve(__dirname,"../docs/next-session.yaml"), "utf8");
const render = new Function("hass","document","html",source.split("[[[")[1].split("]]]")[0]);

function node(tag) {
  return {
    tag, style:{}, childNodes:[], focus(){}, setAttribute(){}, reportValidity(){return true;},
    append(...children){this.childNodes.push(...children);},
    replaceChildren(...children){this.childNodes = children;},
    all(){return [this, ...this.childNodes.flatMap(n=>n.all())];},
    find(text){return this.all().find(n=>n.textContent===text || n.tag===text);}
  };
}
async function setup(plan) {
  const calls = [];
  const host = {};
  const hass = {async callWS({domain,service,service_data}) {
    assert.equal(domain,"hottub_manager");
    if(service==="planner_snapshot")return {response:structuredClone(plan)};
    calls.push([service,service_data]);
    return {response:{revision:4}};
  }};
  const draw = () => render.call(host,hass,{createElement:node},()=>{});
  draw();
  await tick();
  return {box:host.nextTubBooking, calls, draw};
}
function fixture() {
  const next = {id:"once:test",start:"2027-07-12T08:00:00+01:00",target:38.5};
  return {entry_id:"test",timezone:"Europe/London",next_session:next,session_revision:2,
    schedule_revision:1,days:[{date:"2027-07-12",slots:[],extra:[{...next,editable:true,duration_minutes:30}]}],
    later_bookings:[]};
}

test("one-off preserves duration, target and local wall time through refresh", async()=>{
  const {box,calls,draw} = await setup(fixture());
  box.find("Change time").onclick();
  assert.equal(box.find("input").value,"08:00");
  box.find("input").value="09:10";
  draw();
  await tick();
  await box.find("Save").onclick();
  assert.deepEqual(calls,[["session_command",{entry_id:"test",command:"edit_booking",booking_id:"once:test",
    revision:2,schedule_revision:1,local_start:"2027-07-12T09:10",minutes:30,target:38.5}]]);
});
test("weekly slot moves once and keeps the duration past midnight",async()=>{
  const p=fixture();
  p.next_session.id="weekly";
  p.days[0].slots.push({id:"weekly",index:1,start:"08:00",end:"08:30",end_day_offset:0,enabled:true});
  const {box,calls}=await setup(p);
  box.find("Change time").onclick();
  box.find("input").value="23:50";
  await box.find("Save").onclick();
  assert.deepEqual(calls,[["schedule_edit",{entry_id:"test",scope:"date",day:"2027-07-12",
    index:1,revision:1,patch:{start:"23:50",end:"00:20",end_day_offset:1}}]]);
});
test("cancel, stale revisions and an empty schedule never write",async()=>{
  const p=fixture();
  const {box,calls,draw}=await setup(p);
  box.find("Change time").onclick();
  await box.find("Cancel").onclick();
  box.find("Change time").onclick();
  box.find("input").value="09:30";
  p.session_revision++;
  await box.find("Save").onclick();
  assert.ok(box.find("The plan changed. Cancel and check the latest session."));
  await box.find("Cancel").onclick();
  p.next_session=null;
  draw();
  await tick();
  assert.ok(box.find("No upcoming session"));
  assert.deepEqual(calls,[]);
});
