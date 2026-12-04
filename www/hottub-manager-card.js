/* Hot Tub Manager advisory Lovelace card. No physical thermostat calls. */
class HotTubManagerCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.plan=null; this.busy=false; this.error=""; this.lastFetch=0;
  }
  setConfig(config) {
    if (!config.entry_id) throw new Error("entry_id is required");
    this.config={...config}; this.generation=(this.generation||0)+1;
    this.plan=null; this.busy=false; this.editing=false; this.lastFetch=0; this.render();
    if(this.isConnected && this._hass) this.refresh();
  }
  set hass(value) {
    this._hass=value;
    if(this.isConnected && this.config && !this.busy && !this.editing && Date.now()-this.lastFetch>30000) this.refresh();
  }
  connectedCallback() { if(this._hass && this.config) this.refresh(); }
  disconnectedCallback() { this.generation=(this.generation||0)+1; this.busy=false; }
  getCardSize(){return 8;}
  async request(service,data) {
    const response=await this._hass.callWS({type:"call_service",domain:"hottub_manager",service,
      service_data:{entry_id:this.config.entry_id,...data},return_response:true});
    if(!response || !response.response) throw new Error("No service response");
    return response.response;
  }
  async refresh() {
    if(this.busy || !this.config || !this._hass) return;
    this.busy=true; this.lastFetch=Date.now();
    const generation=this.generation;
    try {
      const result=await this.request("planner_snapshot",{});
      if(generation!==this.generation) return;
      this.plan=result; this.error="";
    } catch(e) { if(generation===this.generation) this.error=String(e.message||e); }
    finally { if(generation===this.generation){this.busy=false;this.render();} }
  }
  async command(command,args={}) {
    if(this.busy || !this.plan) return;
    this.busy=true; const generation=this.generation; this.render();
    try {
      await this.request("session_command",{command,revision:this.plan.session_revision,...args});
      if(generation!==this.generation) return;
      this.error="";
    } catch(e) { if(generation===this.generation) this.error=String(e.message||e); }
    finally {
      if(generation===this.generation) {
        this.busy=false;
        const previous=this.error;
        await this.refresh();
        if(previous && generation===this.generation){this.error=previous;this.render();}
      }
    }
  }
  node(tag,text,parent,cls) {
    const e=document.createElement(tag);
    if(text!==null && text!==undefined)e.textContent=String(text);
    if(cls)e.className=cls;
    if(parent)parent.append(e);
    return e;
  }
  button(label,parent,fn,disabled=false) {
    const b=this.node("button",label,parent);
    b.disabled=this.busy||disabled; b.addEventListener("click",fn);return b;
  }
  async saveSlot(scope,day,index,patch,revision){
    if(this.busy)return;
    this.busy=true;
    const generation=this.generation;
    try {
      await this.request("schedule_edit",{scope,day,index,patch,revision});
      this.error="";
    } catch(e){this.error=String(e.message||e);}
    finally {
      if(generation===this.generation){
        this.editing=false;this.busy=false;
        const previous=this.error;await this.refresh();
        if(previous){this.error=previous;this.render();}
      }
    }
  }
  editSlot(slot,day,scope){
    if(this.busy||this.editing)return;
    this.editing=true;
    const revision=this.plan.schedule_revision;
    const dialog=this.node("dialog",null,this.shadowRoot);
    this.node("h3",scope==="week"?"Edit usual week":"Edit this date",dialog);
    const field=(label,type,value)=>{
      const l=this.node("label",label,dialog,"field");
      const i=this.node("input",null,l);i.type=type;
      if(type==="checkbox")i.checked=value;else i.value=value;
      return i;
    };
    const enabled=field("Enabled","checkbox",slot.enabled);
    const start=field("Start","time",slot.start);
    const end=field("End","time",slot.end);
    const overnight=field("Ends next day","checkbox",slot.end_day_offset===1);
    const target=field("Temperature °C","number",slot.target);
    target.min=28;target.max=40;target.step=.5;target.required=true;
    const l=this.node("label","Usage profile",dialog,"field");
    const profile=this.node("select",null,l);
    for(const [v,name] of [["auto","Automatic"],["half_open_no_jets","Half open, no jets"],["open_no_jets","Fully open"],["open_with_jets","Fully open with jets"]]){
      const o=this.node("option",name,profile);o.value=v;
    }
    profile.value=slot.profile;
    const error=this.node("p","",dialog,"error");
    const actions=this.node("div",null,dialog,"actions");
    const close=()=>{dialog.close();dialog.remove();this.editing=false;};
    this.button("Save",actions,()=>{
      if(!start.value||!end.value||!target.checkValidity()){error.textContent="Check time and temperature";return;}
      const patch={enabled:enabled.checked,start:start.value,end:end.value,target:Number(target.value),end_day_offset:overnight.checked?1:0,profile:profile.value};
      close();this.saveSlot(scope,day,slot.index,patch,revision);
    });
    if(scope==="date"&&slot.overridden)this.button("Restore usual slot",actions,()=>{close();this.saveSlot(scope,day,slot.index,null,revision);});
    this.button("Cancel",actions,close);
    dialog.addEventListener("cancel",e=>{e.preventDefault();close();});
    dialog.showModal();
  }
  render(){
    if(!this.config)return;
    const r=this.shadowRoot; r.replaceChildren();
    const style=this.node("style",null,r);
    style.textContent="ha-card{padding:16px;display:block} h2,h3{margin:0 0 12px} .muted{color:var(--secondary-text-color)} .actions{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0} button,input{font:inherit;border:1px solid var(--divider-color);border-radius:8px;padding:8px;background:var(--card-background-color);color:var(--primary-text-color)} button:disabled{opacity:.45} button{cursor:pointer} table{width:100%;border-collapse:collapse} th,td{text-align:left;padding:9px 4px;border-bottom:1px solid var(--divider-color);vertical-align:top} .error{color:var(--error-color)} .field{display:flex;align-items:center;gap:8px;margin:8px 0} input{min-width:0;max-width:100%;box-sizing:border-box} .slot{white-space:normal} small{display:block} .telemetry{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;margin:12px 0}.metric{padding:9px;border:1px solid var(--divider-color);border-radius:8px}.metric strong{display:block;margin-top:4px;overflow-wrap:anywhere}";
    const card=this.node("ha-card",null,r);
    this.node("h2",this.config.title||"Hot Tub Manager",card);
    this.node("div","Observation mode — no physical control",card,"muted");
    if(this.error)this.node("p",this.error,card,"error").setAttribute("role","alert");
    if(!this.plan){this.button(this.busy?"Loading…":"Load planner",card,()=>this.refresh());return;}
    const p=this.plan;
    const t=p.telemetry||{};
    const fmt=(v,unit="")=>typeof v==="number"&&Number.isFinite(v)?v.toFixed(1)+unit:"Unavailable";
    const stamp=v=>{
      if(!v)return "Unavailable";
      const d=new Date(v);
      if(!Number.isFinite(d.getTime()))return "Unavailable";
      return new Intl.DateTimeFormat(undefined,{timeZone:p.timezone,weekday:"short",hour:"2-digit",minute:"2-digit"}).format(d);
    };
    const money=v=>typeof v==="number"&&Number.isFinite(v)&&t.currency?
      new Intl.NumberFormat(undefined,{style:"currency",currency:t.currency}).format(v):"Unavailable";
    const rate=v=>typeof v==="number"&&Number.isFinite(v)&&t.currency?
      (t.currency==="GBP"?(100*v).toFixed(2)+"p/kWh":v.toFixed(4)+" "+t.currency+"/kWh"):"Unavailable";
    const fresh=t.available&&t.observed_at&&Date.now()-Date.parse(t.observed_at)<120000;
    const summary=this.node("div",null,card,"telemetry");
    const metric=(label,value)=>{const b=this.node("div",null,summary,"metric");this.node("small",label,b,"muted");this.node("strong",fresh?value:"Unavailable",b);};
    metric("Water",fmt(t.water," °C"));
    metric("Current setpoint",fmt(t.requested," °C"));
    metric("Next target",fmt(t.next_target," °C"));
    metric("Outside",fmt(t.outside," °C"));
    metric("Next session",stamp(t.next_session));
    metric("Predicted ready",stamp(t.estimated_ready));
    metric("Economical heat start",stamp(t.forecast_heat_start));
    metric("Forecast heating cost",money(t.forecast_cost));
    metric("Overnight rate",rate(t.cheap_rate));
    metric("Standard rate",rate(t.standard_rate));
    metric("Activity",t.activity||"Unknown");
    metric("Lid",t.lid||"Unknown");
    if(!fresh)this.node("p","Telemetry unavailable or older than two minutes.",card,"muted");
    else {
      this.node("small","Updated "+stamp(t.observed_at),card,"muted");
      this.node("p","Planning: "+(t.tariff_status||"Unknown")+" · "+(t.reason||"No forecast"),card);
      this.node("small","Power Down: "+(t.power_down||"Unknown")+" · Outage: "+(t.outage||"Unknown"),card);
      this.node("small","Advisory target: "+fmt(t.policy_target," °C")+" · "+(t.policy_reason||"Unknown"),card);
      this.node("small","Usage: "+(t.usage_advice||"Unknown")+" · "+(t.observed_minutes??"—")+" minutes",card);
      if(t.lid_warning==="check_lid")this.node("p","Check hot tub lid — left open after use",card,"error");
      this.node("small","Last 30 days: "+(t.usage_count??"—")+" observed sessions · "+(t.usage_total_minutes??"—")+" minutes",card);
      this.node("small","Spa communication: "+(t.spa_status||"Unknown")+" · packet age "+fmt(t.spa_packet_age,"s"),card);
      this.node("small","Physical setpoint: "+fmt(t.spa_physical_target," °C")+" · HA agreement: "+(t.spa_target_agreement||"Unknown"),card);
      this.node("small","Calibration: "+(t.cooling_count??"—")+" cooling / "+(t.heating_count??"—")+" heating episodes",card,"muted");
    }
    this.node("p",p.paused?"Schedule paused":"Schedule enabled",card);
    const controls=this.node("div",null,card,"actions");
    for(const [label,cmd] of [["Extend +15","extend"],["End session","end"],["Skip next","skip_next"],["Boost","boost"],[p.paused?"Resume":"Pause",p.paused?"resume":"pause"]]){
      this.button(label,controls,()=>{
        if((cmd==="end"||cmd==="skip_next")&&!window.confirm(label+"?"))return;
        this.command(cmd);
      },p.paused && !["resume","end","skip_next"].includes(cmd));
    }
    this.button("Refresh",controls,()=>this.refresh());
    const form=this.node("div",null,card);
    const targetLabel=this.node("label","Target °C ",form,"field");
    const target=this.node("input",null,targetLabel);
    target.type="number";target.min=28;target.max=40;target.step=.5;target.value=String(p.normal_target);
    const durationLabel=this.node("label","Minutes ",form,"field");
    const duration=this.node("input",null,durationLabel);
    duration.type="number";duration.min=5;duration.max=360;duration.step=5;duration.value="30";
    const timeLabel=this.node("label","Ready by (browser local time) ",form,"field");
    const time=this.node("input",null,timeLabel);time.type="datetime-local";
    const actions=this.node("div",null,form,"actions");
    const args=()=>{if(!target.checkValidity()||!duration.checkValidity()||!target.value||!duration.value)throw new Error("Check target and duration");return {target:Number(target.value),minutes:Number(duration.value)};};
    const attempt=fn=>{try{fn();}catch(e){this.error=e.message;this.render();}};
    this.button("Use now",actions,()=>attempt(()=>this.command("use_now",args())),p.paused);
    this.button("Ready by",actions,()=>attempt(()=>{
      const d=new Date(time.value);
      if(!time.value||!Number.isFinite(d.getTime())||d.getTime()<=Date.now())throw new Error("Choose a future date and time");
      this.command("ready_by",{...args(),start:d.toISOString()});
    }),p.paused);
    this.node("h3","Next seven days",card);
    this.node("small","Schedule timezone: "+p.timezone,card,"muted");
    const table=this.node("table",null,card);
    const head=this.node("tr",null,this.node("thead",null,table));
    for(const h of ["Date","Morning","Evening"])this.node("th",h,head);
    const body=this.node("tbody",null,table);
    for(const day of p.days){
      const tr=this.node("tr",null,body);this.node("th",day.date,tr);
      for(const slot of day.slots){
        const cell=this.node("td",null,tr,"slot");
        this.node("div",slot.cancelled?"Cancelled":!slot.enabled?"Off":slot.start+" – "+slot.end,cell);
        if(slot.enabled&&!slot.cancelled)this.node("small",slot.target+" °C"+(slot.overridden?" · Date override":""),cell,"muted");
        if(slot.effective_end)this.node("small","Ends "+slot.effective_end.slice(11,16),cell,"muted");
        this.button("Edit date",cell,()=>this.editSlot(slot,day.date,"date"));
      }
      for(const extra of day.extra){
        const row=this.node("tr",null,body);this.node("td","Extra",row);
        const cell=this.node("td",extra.start.slice(11,16)+" – "+extra.end.slice(11,16)+" · "+extra.target+" °C",row);cell.colSpan=2;
      }
    }
    const details=this.node("details",null,card);
    this.node("summary","Edit usual repeating week",details);
    const names=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
    for(const slot of p.week){
      const row=this.node("div",null,details,"field");
      this.node("span",names[slot.day]+" "+(slot.index?"PM":"AM")+" · "+(slot.enabled?slot.start+" · "+slot.target+" °C":"Off"),row);
      this.button("Edit",row,()=>this.editSlot(slot,slot.day,"week"));
    }
  }
}
if(!customElements.get("hottub-manager-card"))customElements.define("hottub-manager-card",HotTubManagerCard);
window.customCards=window.customCards||[];
if(!window.customCards.some(c=>c.type==="hottub-manager-card"))window.customCards.push({type:"hottub-manager-card",name:"Hot Tub Manager",description:"Read-only heating and session planning preview"});
