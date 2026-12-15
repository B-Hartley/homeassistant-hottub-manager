/* Hot Tub Manager advisory Lovelace card. No physical thermostat calls. */
const HOTTUB_MANAGER_CARD_VERSION = "0.1.0-dev.63";
class HotTubManagerCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.plan=null; this.busy=false; this.error=""; this.lastFetch=0; this.openSections=new Set();
    this.bookingDraft={}; this.draftInputs={};
  }
  setConfig(config) {
    this.config={...config}; this.generation=(this.generation||0)+1;
    this.plan=null; this.busy=false; this.editing=false; this.lastFetch=0;
    this.bookingDraft={}; this.draftInputs={}; this.render();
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
      service_data:{...((this.config.entry_id||this.plan?.entry_id)?{entry_id:this.config.entry_id||this.plan.entry_id}:{}),...data},return_response:true});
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
  async maintenanceCommand(command,kind){
    const maintenance=this.plan?.maintenance;
    if(this.busy||maintenance?.status!=="available"||!Number.isInteger(maintenance.revision))return;
    if(command==="record"&&!maintenance.logging_enabled)return;
    const label={chlorine:"Chlorine added",filter:"Filter changed",water:"Water changed"}[kind];
    if(!window.confirm(command==="import_legacy"?"Copy existing maintenance dates into the local log?":label+" — confirm this task has actually been completed?"))return;
    this.busy=true;const generation=this.generation;this.render();
    try{
      await this.request("maintenance_command",{command,revision:maintenance.revision,confirm:true,...(kind?{kind}:{})});
      if(generation===this.generation)this.error="";
    }catch(e){if(generation===this.generation)this.error=String(e.message||e);}
    finally{
      if(generation===this.generation){
        this.busy=false;
        const previous=this.error;await this.refresh();
        if(previous&&generation===this.generation){this.error=previous;this.render();}
      }
    }
  }
  renderMaintenance(card,plan){
    const m=plan.maintenance;
    if(!m)return;
    const section=this.disclosure(card,"maintenance","Maintenance records");
    if(m.status!=="available"){
      this.node("p","Maintenance records unavailable.",section,"muted");return;
    }
    const labels={chlorine:"Chlorine added",filter:"Filter changed",water:"Water changed"};
    const origins={legacy:"Existing helper",session:"Existing session acknowledgement",manager:"Local record"};
    for(const kind of ["chlorine","filter","water"]){
      const record=m.records?.[kind]||{};
      const row=this.node("div",null,section,"metric");
      this.node("strong",labels[kind],row);
      const date=record.last?new Date(record.last):null;
      const last=date&&Number.isFinite(date.getTime())?new Intl.DateTimeFormat(undefined,{timeZone:plan.timezone,year:"numeric",month:"short",day:"numeric"}).format(date):"Unknown";
      const days=typeof record.days==="number"&&Number.isFinite(record.days)?record.days.toFixed(1)+" days ago":"";
      this.node("small",last+(days?" · "+days:""),row);
      if(record.source)this.node("small",origins[record.source]||"Unknown source",row,"muted");
      this.node("small",record.status==="unknown"?"Last record unknown":record.status==="due"?"Reminder due":record.interval_days?"Reminder not due":"No reminder interval configured",row,record.status==="due"?"error":"muted");
      if(m.logging_enabled)this.button("Record "+labels[kind].toLowerCase(),row,()=>this.maintenanceCommand("record",kind));
    }
    if(m.pending_import)this.button("Import existing records",section,()=>this.maintenanceCommand("import_legacy"));
    this.node("small",m.logging_enabled?"Records only — does not press old helpers or control equipment.":"Read-only comparison; enable local logging after migrating legacy reminders.",section,"muted");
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
    target.min=this.plan.minimum_target??35.5;target.max=40;target.step=.5;target.required=true;
    const error=this.node("p","",dialog,"error");
    const actions=this.node("div",null,dialog,"actions");
    const close=()=>{dialog.close();dialog.remove();this.editing=false;};
    this.button("Save",actions,()=>{
      if(!start.value||!end.value||!target.checkValidity()){error.textContent="Check time and temperature";return;}
      const patch={enabled:enabled.checked,start:start.value,end:end.value,target:Number(target.value),end_day_offset:overnight.checked?1:0};
      close();this.saveSlot(scope,day,slot.index,patch,revision);
    });
    if(scope==="date"&&slot.overridden)this.button("Restore usual slot",actions,()=>{close();this.saveSlot(scope,day,slot.index,null,revision);});
    this.button("Cancel",actions,close);
    dialog.addEventListener("cancel",e=>{e.preventDefault();close();});
    dialog.showModal();
  }
  editNextSession(next){
    if(this.busy||this.editing||this.plan.paused||next.movable!==true)return;
    this.editing=true;
    const revision=this.plan.session_revision,schedule_revision=this.plan.schedule_revision;
    const dialog=this.node("dialog",null,this.shadowRoot);
    this.node("h3","Change next session",dialog);
    this.node("small","Only this session changes. The weekly timetable, temperature and duration stay the same.",dialog,"muted");
    const label=this.node("label","Ready by ("+this.plan.timezone+")",dialog,"field");
    const start=this.node("input",null,label);
    start.type="datetime-local";start.value=next.start.slice(0,16);start.required=true;
    const error=this.node("p","",dialog,"error");
    const actions=this.node("div",null,dialog,"actions");
    const close=()=>{dialog.close();dialog.remove();this.editing=false;};
    this.button("Save time",actions,()=>{
      if(!start.value||!start.checkValidity()){error.textContent="Choose a future date and time";return;}
      const args={booking_id:next.id,revision,schedule_revision,local_start:start.value};
      close();this.command("move_next",args);
    });
    this.button("Cancel",actions,close);
    dialog.addEventListener("cancel",e=>{e.preventDefault();close();});
    dialog.showModal();
  }
  editBooking(extra){
    if(this.busy||this.editing||this.plan.paused||extra.editable!==true)return;
    this.editing=true;
    const revision=this.plan.session_revision,schedule_revision=this.plan.schedule_revision;
    const dialog=this.node("dialog",null,this.shadowRoot);
    this.node("h3","Edit one-off booking",dialog);
    const field=(label,type,value)=>{
      const l=this.node("label",label,dialog,"field");
      const i=this.node("input",null,l);i.type=type;i.value=String(value);i.required=true;return i;
    };
    const start=field("Ready by ("+this.plan.timezone+")","datetime-local",extra.start.slice(0,16));
    const duration=field("Minutes","number",extra.duration_minutes);
    duration.min=5;duration.max=360;duration.step=1;
    const target=field("Temperature °C","number",extra.target);
    target.min=this.plan.minimum_target??35.5;target.max=40;target.step=.5;
    const error=this.node("p","",dialog,"error");
    const actions=this.node("div",null,dialog,"actions");
    const close=()=>{dialog.close();dialog.remove();this.editing=false;};
    this.button("Save booking",actions,()=>{
      if(!start.value||!duration.value||!target.value||!start.checkValidity()||!duration.checkValidity()||!target.checkValidity()){
        error.textContent="Check date, duration and temperature";return;
      }
      const args={booking_id:extra.id,revision,schedule_revision,local_start:start.value,minutes:Number(duration.value),target:Number(target.value)};
      close();this.command("edit_booking",args);
    });
    this.button("Cancel edit",actions,close);
    dialog.addEventListener("cancel",e=>{e.preventDefault();close();});
    dialog.showModal();
  }
  renderExtra(parent,extra,later=false){
    const p=this.plan;
    const label=(later?extra.start.slice(0,10)+" · ":"")+extra.start.slice(11,16)+" – "+extra.end.slice(11,16)+" · "+extra.target+" °C";
    this.node("div",label+(extra.cancelled?" · Cancelled":""),parent);
    const args={booking_id:extra.id,schedule_revision:p.schedule_revision,revision:p.session_revision};
    if(extra.editable===true)this.button("Edit booking",parent,()=>this.editBooking(extra),p.paused);
    if(extra.cancellable===true)this.button("Cancel booking",parent,()=>{
      if(window.confirm("Cancel this future booking?"))this.command("cancel_booking",args);
    });
    if(extra.can_restore===true)this.button("Restore booking",parent,()=>this.command("restore_booking",args),p.paused);
  }
  drawForecast(card,t,stamp,rate){
    const rows=t.forecast_timeline||[];
    if(!rows.length)return;
    const start=Date.parse(rows[0].start),end=Date.parse(rows[rows.length-1].end);
    const baseline=t.forecast_basis==="estimated_cooling_lower"?t.estimated_water_low:t.forecast_basis==="unavailable"?null:t.water;
    if(!Number.isFinite(start)||!Number.isFinite(end)||end<=start||!Number.isFinite(baseline))return;
    if(rows.some(r=>!Number.isFinite(Date.parse(r.start))||!Number.isFinite(Date.parse(r.end))||!Number.isFinite(r.temperature)))return;
    this.node("h3","Predicted temperature and heating",card);
    const thermostat=t.forecast_method==="thermostat";
    this.node("small","Modelled plan through session ends within the next 24 hours; not actual heating.",card,"muted");
    if(t.forecast_basis==="estimated_cooling_lower")this.node("small","Starts from the lower provisional cooling allowance, not a measured temperature. Advisory only.",card,"muted");
    if(t.forecast_method==="ideal_duty")this.node("small","Ideal heater-duty estimate; thermostat switching is not yet established.",card,"muted");
    if(thermostat)this.node("small","Thermostat response model; orange shading shows heating amount per interval, not exact switch times.",card,"muted");
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 360 180");svg.setAttribute("width","100%");svg.setAttribute("role","img");
    svg.setAttribute("aria-label","Predicted temperature, heating intervals and electricity prices");
    card.append(svg);
    const add=(tag,attrs,label)=>{const n=document.createElementNS(svg.namespaceURI,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(label)n.textContent=label;svg.append(n);return n;};
    const x=v=>38+312*(v-start)/(end-start);
    const low=Math.floor(Math.min(baseline,...rows.map(r=>r.temperature),38)-.5);
    const high=Math.max(40,Math.ceil(baseline));
    const y=v=>120-100*(v-low)/(high-low);
    for(let i=0;i<=4;i++){const v=low+(high-low)*i/4;add("line",{x1:38,y1:y(v),x2:350,y2:y(v),stroke:"var(--divider-color)"});add("text",{x:2,y:y(v)+4,fill:"var(--secondary-text-color)","font-size":10},v.toFixed(1)+"°");}
    const maxPrice=Math.max(.0001,...rows.map(r=>r.price));
    let line=x(start)+","+y(baseline);
    for(const r of rows){
      const a=Date.parse(r.start),b=Date.parse(r.end);
      const heat=Math.min(b-a,Math.max(0,r.heating_minutes*60000));
      if(heat>0)add("rect",{x:x(thermostat?a:b-heat),y:20,width:Math.max(.5,x(b)-x(thermostat?a:b-heat)),height:100,fill:"#ef9a35",opacity:thermostat?.1+.3*heat/(b-a):.22});
      const bar=add("rect",{x:x(a),y:151-23*r.price/maxPrice,width:Math.max(.4,x(b)-x(a)),height:23*r.price/maxPrice,fill:"var(--secondary-text-color)",opacity:.6});
      const tooltip=document.createElementNS(svg.namespaceURI,"title");tooltip.textContent=stamp(r.start)+" · "+rate(r.price)+(r.projected?" (projected)":"")+" · "+r.heating_minutes+" min heat";bar.append(tooltip);
      line+=" "+x(b)+","+y(r.temperature);
      if(Number.isFinite(r.required_end))add("circle",{cx:x(b),cy:y(r.required_end),r:3,fill:"var(--success-color,#43a047)"});
    }
    add("polyline",{points:line,fill:"none",stroke:"var(--primary-color,#03a9f4)","stroke-width":2.5,"stroke-linejoin":"round"});
    add("text",{x:38,y:166,fill:"var(--secondary-text-color)","font-size":10},stamp(rows[0].start));
    add("text",{x:350,y:166,fill:"var(--secondary-text-color)","font-size":10,"text-anchor":"end"},stamp(rows[rows.length-1].end));
    this.node("small","Blue: temperature · Orange: planned heating · Grey: tariff · Green: booking target",card,"muted");
  }
  disclosure(card,key,label){
    const d=this.node("details",null,card,"disclosure");
    d.open=this.openSections.has(key);
    this.node("summary",label,d);
    d.addEventListener("toggle",()=>{if(!d.isConnected)return;if(d.open)this.openSections.add(key);else this.openSections.delete(key);});
    return d;
  }
  render(){
    if(!this.config)return;
    const r=this.shadowRoot;
    const focusedDraft=Object.keys(this.draftInputs).find(key=>this.draftInputs[key]===r.activeElement);
    r.replaceChildren(); this.draftInputs={};
    const style=this.node("style",null,r);
    style.textContent="ha-card{padding:16px;display:block} h2,h3{margin:0 0 12px} .muted{color:var(--secondary-text-color)} .actions{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0} button,input{font:inherit;border:1px solid var(--divider-color);border-radius:8px;padding:8px;background:var(--card-background-color);color:var(--primary-text-color)} button:disabled{opacity:.45} button{cursor:pointer} table{width:100%;border-collapse:collapse} th,td{text-align:left;padding:9px 4px;border-bottom:1px solid var(--divider-color);vertical-align:top} .error{color:var(--error-color)} .field{display:flex;align-items:center;gap:8px;margin:8px 0} input{min-width:0;max-width:100%;box-sizing:border-box} .slot{white-space:normal} small{display:block} .telemetry{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;margin:12px 0}.metric{padding:9px;border:1px solid var(--divider-color);border-radius:8px}.metric strong{display:block;margin-top:4px;overflow-wrap:anywhere}";
    style.textContent+=" ha-card{padding:12px} .telemetry{grid-template-columns:repeat(2,minmax(0,1fr));gap:5px;margin:8px 0} .metric{padding:6px 8px}.metric strong{font-size:1rem}.disclosure{margin:10px 0;border-top:1px solid var(--divider-color);padding-top:8px}.disclosure summary{cursor:pointer;font-weight:600}.actions{gap:5px;margin:8px 0}button{padding:6px 9px} th,td{padding:6px 3px} .field{flex-wrap:wrap} @media(min-width:600px){.telemetry{grid-template-columns:repeat(4,minmax(0,1fr))}}";
    const card=this.node("ha-card",null,r);
    this.node("h2",this.config.title||"Hot Tub Manager",card);
    const activeControl=this.plan?.controller?.physical_commands_enabled===true;
    const retained=this.plan?.controller?.automatic_controller?.armed===true;
    this.node("div",activeControl?"Automatic acceptance — each command requires current evidence":retained?"Automatic enabled — temporarily waiting":"Observation mode — no automatic physical control",card,"muted");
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
    let summary=this.node("div",null,card,"telemetry");
    const metric=(label,value)=>{const b=this.node("div",null,summary,"metric");this.node("small",label,b,"muted");this.node("strong",fresh?value:"Unavailable",b);};
    metric("Reported water",fmt(t.water," °C"));
    if(Number.isFinite(t.estimated_water))metric("Estimated water",fmt(t.estimated_water," °C"));
    metric("Current setpoint",fmt(t.requested," °C"));
    metric("Next target",fmt(t.next_target," °C"));
    if(!p.next_session?.start)metric("Next session",stamp(t.next_session));

    metric("Predicted ready",stamp(t.estimated_ready));
    metric("Heating status",t.heating===true?"Heating":t.heating===false?"Not heating":"Unknown");
    const next=p.next_session;
    if(next&&typeof next.start==="string"&&typeof next.end==="string"){
      const nextBox=this.node("div",null,card,"metric");
      this.node("small","Next hot tub · "+(next.rescheduled===true?"one-off time change":"scheduled"),nextBox,"muted");
      this.node("strong",stamp(next.start)+" – "+next.end.slice(11,16)+" · "+fmt(next.target," °C"),nextBox);
      this.button("Change next session",nextBox,()=>this.editNextSession(next),p.paused||next.movable!==true);
    }
    const hold=p.controller?.automatic_demand;
    if(hold?.manual_hold===true&&p.controller?.automatic_controller?.armed===true){
      const remaining=Number.isFinite(hold.manual_hold_remaining_seconds)?Math.ceil(hold.manual_hold_remaining_seconds/60):null;
      this.node("p","Manual adjustment: "+fmt(hold.external_target," °C")+" · "+(remaining===null?"30-minute hold":remaining>0?remaining+" min until automatic plan resumes":"Waiting for a safe current plan"),card,"muted");
    }
    if(this.config.compact===true){
      this.node("small",p.paused?"Weekly schedule paused":"Weekly schedule enabled",card,"muted");
      const actions=this.node("div",null,card,"actions");
      const active=p.active_session;
      this.button("Use now",actions,()=>this.command("use_now",{target:p.normal_target,minutes:30}),p.paused||Boolean(active));
      if(active)this.button("End session",actions,()=>{
        if(window.confirm("End session?"))this.command("end",{booking_id:active.id,revision:p.session_revision,schedule_revision:p.schedule_revision});
      });
      if(this.config.planner_path){
        const link=this.node("a","Weekly planner and settings",card);
        link.href=this.config.planner_path;
      }
      return;
    }
    const versions=this.node("div",null,card);
    this.node("small","Integration: "+(t.integration_version||"Unknown")+" · Dashboard JS: "+HOTTUB_MANAGER_CARD_VERSION,versions,"muted");
    this.node("small",!t.expected_card_version?"Integration version not reported":t.expected_card_version===HOTTUB_MANAGER_CARD_VERSION?"Versions match":"Dashboard version mismatch — expected "+t.expected_card_version,versions);
    const diagnostics=this.disclosure(card,"diagnostics","Tariffs, activity and diagnostics");
    summary=this.node("div",null,diagnostics,"telemetry");
    metric("Outside",fmt(t.outside," °C"));
    metric("Economical heat start",stamp(t.forecast_heat_start));
    metric("Forecast heating cost",money(t.forecast_cost));
    metric("Tariff source",t.rate_source==="native_repeating_projected"?"Octopus (tomorrow projected)":t.rate_source==="native"?"Octopus":t.rate_source==="not_configured"?"Configured rates":t.rate_source||"Configured rates");
    metric("Overnight rate",rate(t.cheap_rate));
    metric("Standard rate",rate(t.standard_rate));
    metric("Activity",t.activity==="probable_occupied"?"Probable usage":t.activity==="finish_unconfirmed"?"Closure unconfirmed":t.activity||"Unknown");
    metric("Lid",t.lid||"Unknown");
    if(!fresh)this.node("p","Telemetry unavailable or older than two minutes.",card,"muted");
    else {
      this.node("small","Updated "+stamp(t.observed_at),diagnostics,"muted");
      this.drawForecast(card,t,stamp,rate);
      this.node("p","Planning: "+(t.tariff_status||"Unknown")+" · "+(t.reason||"No forecast"),card);
      if(t.cooling_estimate_status==="estimated"&&Number.isFinite(t.estimated_water)&&Number.isFinite(t.estimated_water_low)&&Number.isFinite(t.estimated_water_high)){
        this.node("p","Estimated water "+fmt(t.estimated_water," °C")+" · provisional planning range "+fmt(t.estimated_water_low," °C")+" to "+fmt(t.estimated_water_high," °C")+" (not measured).",card,"muted");
        this.node("small","Circulation-associated anchor "+Math.round(t.estimated_water_age/60)+" min before last update · "+(t.cooling_estimate_source==="packet_circulation"?"physical circulation packet":"mapped circulation entity"),card,"muted");
      }
      if(t.cooling_last_reset_reason){
        const describe=value=>value.replaceAll("_"," ");
        this.node("small","Cooling evidence last reset: "+describe(t.cooling_last_reset_reason),diagnostics,"muted");
        if(Number.isFinite(t.cooling_anchor_loss_count)){
          const last=t.cooling_last_anchor_loss_reason?" · last loss: "+describe(t.cooling_last_anchor_loss_reason):"";
          this.node("small","Cooling anchors lost since load: "+t.cooling_anchor_loss_count+last,diagnostics,"muted");
        }
      }
      if(t.forecast_basis==="estimated_cooling_lower")this.node("p","Forecast uses the lower cooling estimate for planning only; it does not authorize heating.",card,"muted");
      if(t.spa_water_report_may_be_held===true){
        this.node("p","The spa's numeric water report could be a held reading or unsettled; wait for circulation to verify it.",card,"muted");
      }
      if(t.spa_thermal_status==="packet_water_unknown"){
        this.node("p",t.forecast_basis==="estimated_cooling_lower"?"Spa connected, but the current packet reports no water temperature. Only an estimated forecast is available.":"Spa connected, but the current packet reports no water temperature. Water-dependent forecasts are withheld.",card,"muted");
        if(Number.isFinite(t.spa_last_reported_water)&&Number.isFinite(t.spa_last_reported_water_age)&&t.spa_last_reported_water_age>=0){
          this.node("small","Last packet reporting water: "+fmt(t.spa_last_reported_water," °C")+" · "+Math.round(t.spa_last_reported_water_age/60)+" min before last update (not current temperature)",card,"muted");
        }
      }else if(t.spa_thermal_status==="packet_heating_unknown"){
        this.node("p","Spa connected, but current heater state is unknown. Thermostat evidence is incomplete.",card,"muted");
      }
      if(t.forecast_maintenance==="infeasible")this.node("p","No feasible session comfort forecast under the current thermostat and grid policy.",card,"error");
      this.node("small","Power Down: "+(t.power_down||"Unknown")+" · Outage: "+(t.outage||"Unknown"),diagnostics);
      this.node("small","Event feed: "+(t.event_feed_status||"Unknown")+" · "+(t.confirmed_event_count??"—")+" joined or confirmed events",diagnostics);
      this.node("small","Advisory target: "+fmt(t.policy_target," °C")+" · "+(t.policy_reason||"Unknown"),diagnostics);
      this.node("small","Shadow setpoint (never sent): "+fmt(t.shadow_target," °C")+" · "+(t.shadow_comparison||"Unknown"),diagnostics);
      this.node("small","Native schedule preview: "+fmt(t.native_schedule_target," °C")+" · "+(t.native_schedule_reason||"Unknown"),diagnostics);
      this.node("small","Selected control strategy: "+(t.control_strategy||"optimized")+" · native program "+(t.native_program_status||"unavailable"),diagnostics,"muted");
      this.node("small","Native timing: "+(t.native_schedule_basis||"Unknown")+(t.native_schedule_committed===true?" · full booked target committed":""),diagnostics,"muted");
      if(t.native_overnight_finish)this.node("small","Native preheat aims to finish before the verified overnight tariff ends (not a readiness guarantee).",diagnostics,"muted");
      if(t.evening_comparison_status==="advisory"){
        const unit=t.currency?" "+t.currency:"";
        this.node("small","Evening-only heating comparison (advisory; no automatic change)",diagnostics);
        this.node("small","Late heating: "+fmt(t.evening_no_overnight_cost,unit)+" · "+fmt(t.evening_no_overnight_kwh," kWh"),diagnostics,"muted");
        this.node("small","Lowest modelled cost: "+fmt(t.evening_best_cost,unit)+" · "+fmt(t.evening_best_kwh," kWh")+" · overnight cutoff "+(Number.isFinite(t.evening_cutoff)?fmt(t.evening_cutoff," °C"):"no extra heat"),diagnostics,"muted");
        this.node("small","Modelled saving: "+fmt(t.evening_saving,unit)+" · booked temperature overnight "+fmt(t.evening_booked_cost,unit)+" · 40 °C overnight "+fmt(t.evening_max_cost,unit),diagnostics,"muted");
        this.node("small","Constant ambient and closed lid assumed; "+(t.evening_tariff_projected===true?"includes projected rates.":"uses known rate intervals."),diagnostics,"muted");
      }
      if(t.session_readiness_status&&t.session_readiness_status!=="not_assessed"){
        const start=new Date(t.session_readiness_start);
        const label=t.session_readiness_start&&!Number.isNaN(start.getTime())?start.toLocaleString():"Unknown booking time";
        this.node("small","Last assessed booking: "+label+" · target "+fmt(t.session_readiness_target," °C"),diagnostics);
        if(["sample_at_or_before_start","sample_after_start"].includes(t.session_readiness_status)&&Number.isFinite(t.session_readiness_water)&&Number.isFinite(t.session_readiness_offset_seconds)){
          const delta=t.session_readiness_offset_seconds;
          const offset=delta===0?"at start":fmt(Math.abs(delta)/60," min")+(delta<0?" before start":" after start");
          this.node("small","Qualified water report: "+fmt(t.session_readiness_water," °C")+" · "+offset+" · shortfall "+fmt(t.session_readiness_shortfall," °C"),diagnostics,"muted");
          this.node("small","Observed water report, not a guarantee of exact start-time temperature or controller performance.",diagnostics,"muted");
        }else{
          this.node("small","No qualified water report within the booking-start window. Readiness unverified.",diagnostics,"muted");
        }
        if(Number.isFinite(t.session_readiness_prior_water)&&Number.isFinite(t.session_readiness_prior_offset_seconds)){
          this.node("small","Earlier qualified report: "+fmt(t.session_readiness_prior_water," °C")+" · "+fmt(Math.abs(t.session_readiness_prior_offset_seconds)/60," min")+" before start (context only).",diagnostics,"muted");
        }
      }
      if(t.measurement_preheat_status&&t.measurement_booking_status){
        const labels={no_booking:"No booking",window_closed:"Window closed",paused:"Paused",preview_pending:"Preview window pending",candidate_only:"Candidate only (not enabled)",preheat_committed:"Preheat already committed",qualified_report_available:"Qualified report available",provisional_estimate_available:"Provisional estimate available",timing_unavailable:"Timing unavailable",grid_unverified_or_blocked:"Grid blocked or unverified",physical_unverified:"Physical evidence unverified",circulation_in_progress:"Already circulating",heating_in_progress:"Already heating",idle_unverified:"Idle state unverified",occupancy_or_lid_unverified:"Occupancy or lid unverified"};
        for(const [prefix,label] of [["measurement_preheat","Preheat measurement"],["measurement_booking","Booking measurement"]]){
          const at=new Date(t[prefix+"_at"]),deadline=new Date(t[prefix+"_deadline"]);
          const range=t[prefix+"_at"]&&t[prefix+"_deadline"]&&!Number.isNaN(at.getTime())&&!Number.isNaN(deadline.getTime())
            ?" · "+at.toLocaleTimeString()+"–"+deadline.toLocaleTimeString():"";
          this.node("small",label+" preview: "+(labels[t[prefix+"_status"]]||"Unverified")+range,diagnostics,"muted");
        }
        this.node("small","Measurement opportunities are advisory only; no automatic request or heating delay.",diagnostics,"muted");
      }
      if(t.measurement_observation_status&&t.measurement_observation_status!=="not_tested"){
        const result={observing:"Observing (up to two minutes)",qualified_report_observed:"Qualified water report observed",circulation_only:"Circulation observed, no qualified water report",no_circulation_observed:"No circulation observed in the window",observation_interrupted:"Observation interrupted; outcome unverified"};
        const stamp=new Date(t.measurement_observation_at);
        const label=t.measurement_observation_at&&!Number.isNaN(stamp.getTime())?stamp.toLocaleString():"Unknown time";
        this.node("small","Last measurement experiment: "+(result[t.measurement_observation_status]||"Unverified")+" · "+label+" · target "+fmt(t.measurement_observation_target," °C"),diagnostics,"muted");
        if(Number.isFinite(t.measurement_observation_flow_seconds))
          this.node("small","First observed circulation "+fmt(t.measurement_observation_flow_seconds," s")+" after readback",diagnostics,"muted");
        if(Number.isFinite(t.measurement_observation_flow_span_seconds))
          this.node("small","Longest observed circulation span "+fmt(t.measurement_observation_flow_span_seconds," s")+" (55 s needed for trial qualification)",diagnostics,"muted");
        if(Number.isFinite(t.measurement_observation_water)&&Number.isFinite(t.measurement_observation_sample_seconds))
          this.node("small","Qualified report "+fmt(t.measurement_observation_water," °C")+" · "+fmt(t.measurement_observation_sample_seconds," s")+" after readback",diagnostics,"muted");
        if(t.measurement_observation_heating_seen===true)this.node("small","Heating was also observed.",diagnostics,"muted");
        this.node("small","A coincident normal circulation cycle is possible; not proof the command caused the reading.",diagnostics,"muted");
      }
      this.node("small","Legacy calculated target: "+fmt(t.legacy_target," °C")+" · "+(t.legacy_target_status||"not configured"),diagnostics);
      if(Number.isFinite(t.native_legacy_difference))this.node("small","Native minus rounded legacy target: "+fmt(t.native_legacy_difference," °C"),diagnostics);
      if(Number.isFinite(t.native_legacy_compared_minutes))this.node("small","Legacy comparison (up to 24h): "+t.native_legacy_compared_minutes+" min · mean absolute difference "+fmt(t.native_legacy_mean_difference," °C"),diagnostics,"muted");
      this.node("small","Commissioning: "+(t.commissioning_status||"Unknown")+" · "+(t.commissioning_blockers||"—"),diagnostics);
      this.node("small","Shadow audit (up to 24h): "+(t.shadow_match_minutes??0)+" min match / "+(t.shadow_change_minutes??0)+" min different / "+(t.shadow_withheld_minutes??0)+" min withheld",diagnostics);
      this.node("small","Mean absolute setpoint difference: "+fmt(t.shadow_mean_difference," °C")+" · main reason: "+(t.shadow_top_reason||"—"),diagnostics,"muted");
      this.node("small","Shadow reason: "+(t.shadow_reason||"Unknown"),diagnostics,"muted");
      this.node("small","Target program: "+(t.target_program_status||"Unavailable")+" (not authorization)",diagnostics,"muted");
      this.node("small","Usage: "+(t.usage_advice||"Unknown")+" · "+(t.observed_minutes??"—")+" minutes",diagnostics);
      if(t.usage_confidence) this.node("small","Usage evidence: "+t.usage_confidence+" · raw lid "+(t.raw_lid||"unknown")+(t.usage_support?" · "+t.usage_support:""),diagnostics);
      if(t.lid_warning==="check_lid")this.node("p","Check hot tub lid — left open after use",card,"error");
      this.node("small","Last 30 days: "+(t.usage_count??"—")+" observed sessions · "+(t.usage_total_minutes??"—")+" minutes",diagnostics);
      this.node("small","Spa communication: "+(t.spa_status||"Unknown")+" · packet age "+fmt(t.spa_packet_age,"s"),diagnostics);
      this.node("small","Physical setpoint: "+fmt(t.spa_physical_target," °C")+" · HA agreement: "+(t.spa_target_agreement||"Unknown"),diagnostics);
      this.node("small","Thermal source: "+(t.spa_thermal_source||"Unknown")+" · native mode: "+(t.spa_native_mode||"Unknown"),diagnostics);
      this.node("small","Cooling estimate: "+(t.cooling_estimate_status||"Not reported")+" · comparison count "+(t.cooling_estimate_checks??0)+" · mean absolute error "+fmt(t.cooling_estimate_mae," °C"),diagnostics,"muted");
      const lightLabel=value=>value===true?"On":value===false?"Off":"Unknown";
      this.node("small","Physical spa light channels: 1 "+lightLabel(t.spa_physical_light1)+" / 2 "+lightLabel(t.spa_physical_light2),diagnostics,"muted");
      const light=p.lighting_evidence;
      if(light){
        const statuses={not_mapped:"Not mapped",source_unverified:"Source not verified",packet_unavailable:"Packet unavailable",entity_unavailable:"Entity unavailable",sample_match:"Sample agrees with entity",sample_mismatch:"Sample differs from entity"};
        this.node("small","Mapped spa light: "+(statuses[light.status]||"Unknown")+" · channel "+(light.channel??"—")+" · physical "+lightLabel(light.physical)+" / HA "+lightLabel(light.reported)+" (observation only)",diagnostics,"muted");
      }
      const lighting=p.lighting_commissioning;
      if(lighting){
        this.node("small","Lighting commissioning: "+(lighting.state||"Unknown")+" · "+(lighting.enabled===true?"Test option enabled":"Test option disabled")+" (no automatic lighting)",diagnostics,"muted");
        for(const blocker of lighting.blockers||[])this.node("small","Lighting: "+blocker,diagnostics,"muted");
        if(lighting.pending_event)this.node("small","Unresolved light test — inspect and review before reloading; no automatic cleanup.",diagnostics,"error");
      }
      if(t.spa_water_sampling){
        const sampling={flow_sample:"Numeric water during settled flow",post_flow_report:"Changed water report shortly after settled flow",flow_settling:"Waiting for settled flow",idle_report_unverified:"Idle water report unverified",flow_unverified:"Flow unverified",flow_water_unknown:"Water unknown during flow",water_unknown:"Water unknown",circulation_not_reported:"Packet circulation not reported",inconsistent_packet:"Inconsistent packet",unavailable:"Unavailable"};
        this.node("small","Water sampling: "+(sampling[t.spa_water_sampling]||"Unknown")+" · last flow-associated sample age "+fmt(t.spa_last_flow_sample_age,"s"),diagnostics,"muted");
      }
      if(Number.isFinite(t.spa_passive_polls))this.node("small","Passive packet observations since manager startup: "+t.spa_passive_polls+" (local cache; no additional spa network traffic)",diagnostics,"muted");
      if(Number.isFinite(t.validation_cooling_endpoint_count))this.node("small","Cooling validation: "+t.validation_cooling_endpoint_count+" completed windows spanning unmeasured idle water (actual flow-associated endpoints).",diagnostics,"muted");
      const thermalEvidence={packet_numeric:"Numeric packet fields (not proof of a new probe sample)",packet_water_unknown:"Water temperature unknown",packet_heating_unknown:"Heater state unknown",legacy_entity:"Legacy entity evidence only",unavailable:"Unavailable"};
      this.node("small","Thermal evidence: "+(thermalEvidence[t.spa_thermal_status]||"Not reported"),diagnostics,"muted");
      if(t.validation_source==="packet")this.node("small","Legacy validation retained: "+(t.legacy_validation_cooling_count??0)+" cooling / "+(t.legacy_validation_heating_count??0)+" heating windows",diagnostics,"muted");
      if(t.hysteresis_source==="packet")this.node("small","Legacy switching retained: "+(t.legacy_hysteresis_start_count??0)+" starts / "+(t.legacy_hysteresis_stop_count??0)+" stops",diagnostics,"muted");
      const connection=t.spa_connection;
      if(connection?.status==="available"){
        this.node("small","Spa Client: "+(connection.client_version||"version not reported")+" · "+(connection.tcp_open?"TCP open":"TCP closed")+" · "+(connection.status_connected?"status received":"awaiting status"),diagnostics);
        this.node("small","Connection attempts: "+connection.attempts+" · TCP failures: "+connection.tcp_failures+" · status losses: "+connection.status_losses+" (since Spa Client loaded)",diagnostics,"muted");
        this.node("small","Status age: "+fmt(connection.status_age_seconds,"s")+" · current outage: "+(connection.outage_seconds===null&&connection.status_connected?"none reported":fmt(connection.outage_seconds,"s")),diagnostics);
        const reasons={connect_error:"Connection failed",read_timeout:"Read timed out",read_eof:"Connection closed by peer",read_error:"Read failed",write_error:"Write failed",write_timeout:"Write timed out",request_timeout:"Request timed out",validation_timeout:"Initial status timed out",status_timeout:"Physical status heartbeat timed out"};
        this.node("small","Last TCP error: "+(connection.last_tcp_error_type||"none reported")+" · last interruption: "+(reasons[connection.last_disconnect_reason]||"none reported"),diagnostics,"muted");
      }else{
        const messages={unsupported:"Connection diagnostics are not provided by this Spa Client build.",error:"Connection diagnostics could not be read.",invalid:"Connection diagnostics were not valid."};
        this.node("small",messages[connection?.status]||"Connection diagnostics unavailable for the configured spa.",diagnostics,"muted");
      }
      this.node("small","Calibration: "+(t.cooling_count??"—")+" qualified cooling / "+(t.heating_count??"—")+" qualified heating · "+(t.stored_calibration_count??"—")+" stored · "+(t.calibration_profile||"unknown"),diagnostics,"muted");
      this.node("small","Thermal validation: "+(t.validation_status||"Unknown"),diagnostics);
      this.node("small","Live model validation (30 min): cooling "+(t.validation_cooling_count??0)+" / heating "+(t.validation_heating_count??0)+" · mean absolute error "+fmt(t.validation_cooling_mae,"°C")+" / "+fmt(t.validation_heating_mae,"°C"),diagnostics,"muted");
      this.node("small","Prediction bias (actual − predicted): cooling "+fmt(t.validation_cooling_bias,"°C")+" / heating "+fmt(t.validation_heating_bias,"°C"),diagnostics,"muted");
      this.node("small","Thermostat learning: "+(t.hysteresis_status||"Unknown")+" · "+(t.hysteresis_start_count??"—")+" starts / "+(t.hysteresis_stop_count??"—")+" stops",diagnostics);
      this.node("small","Observed target minus water: start "+fmt(t.hysteresis_start_offset," °C")+" · stop "+fmt(t.hysteresis_stop_offset," °C"),diagnostics,"muted");
      if(Number.isFinite(t.switch_candidate_start_count)&&Number.isFinite(t.switch_candidate_stop_count)){
        this.node("small","Additional physical switching candidates (not used for control): "+t.switch_candidate_start_count+" starts / "+t.switch_candidate_stop_count+" stops",diagnostics,"muted");
        this.node("small","Candidate target minus water: start "+fmt(t.switch_candidate_start_offset," °C")+" / stop "+fmt(t.switch_candidate_stop_offset," °C")+" · median sample lag "+fmt(t.switch_candidate_start_lag," s")+" / "+fmt(t.switch_candidate_stop_lag," s")+" · maximum observation span "+fmt(t.switch_candidate_start_span," s")+" / "+fmt(t.switch_candidate_stop_span," s"),diagnostics,"muted");
      }
      this.node("small","Forecast protection: "+(t.forecast_blocking_reason||"Unknown"),diagnostics);
    }
    const controller=p.controller;
    if(controller){
      const section=this.disclosure(card,"controller","Controller commissioning (read-only)");
      this.node("small","Controller: "+(controller.state||"Unknown")+" · "+(controller.physical_commands_enabled===true?"automatic acceptance active (each write requires current evidence)":"automatic physical commands disabled"),section);
      const automatic=controller.automatic_controller;
      if(automatic){
        this.node("small","Automatic acceptance: "+(automatic.armed===true?"enabled; schedule retained":automatic.enabled===true?"opt-in enabled; explicit start required":"opt-in disabled"),section,"muted");
        this.node("small","Same-runtime supervised test: "+(automatic.supervised_pass_available===true?"pass recorded":"pass required"),section,"muted");
        if(automatic.running===true)this.node("small","Scheduler running · "+(automatic.last_cycle||"starting"),section,"muted");
        if(automatic.last_outcome)this.node("small","Last automatic outcome: "+automatic.last_outcome,section,"muted");
      }
      this.node("small","Supervised testing: "+(controller.supervised_test_enabled===true?"enabled, explicit action only":"disabled"),section,"muted");
      const acknowledged=controller.last_acknowledged_command;
      if(acknowledged&&Number.isFinite(acknowledged.target)){
        this.node("small","Last confirmed thermostat command: "+fmt(acknowledged.target," °C")+" (history; current target and ownership must be checked)",section,"muted");
      }
      const demand=controller.automatic_demand;
      if(demand&&Number.isFinite(demand.last_acknowledged_target)){
        this.node("small","Last confirmed managed target: "+fmt(demand.last_acknowledged_target," °C"),section,"muted");
        if(demand.state==="uncertain"){
          this.node("small","A command outcome is uncertain. Review the current thermostat and pending operation before resuming.",section,"error");
        }else if(demand.review_required===true){
          this.node("small","Control stopped with a previous heating target recorded. Check the current thermostat before resuming.",section,"error");
        }else if(demand.manual_hold===true&&automatic?.armed===true){
          this.node("small","Manual adjustment to "+fmt(demand.external_target," °C")+". Automatic schedule remains enabled; the current plan resumes after a 30-minute hold when checks pass.",section,"muted");
        }else if(demand.state==="external_override"){
          this.node("small",automatic?.armed===true?"Current target matches the plan without a new command acknowledgement.":"A different thermostat target was observed: "+fmt(demand.external_target," °C")+". Automatic ownership was released.",section,"muted");
        }
        if(demand.observation_deferred===true)this.node("small","Waiting for the current planning update; no command is being sent.",section,"muted");
      }
      if(demand&&(demand.release_in_progress===true||typeof demand.release_status==="string"&&demand.release_status)){
        const reasons=new Map([
          ["program_unavailable","The heating plan is unavailable."],
          ["authorization_changed","Permission to continue heating changed."],
          ["automatic_source_unverified","Current spa observations could not be verified."],
        ]);
        if(demand.release_reason)this.node("small","Release reason: "+(reasons.get(demand.release_reason)||"Control prerequisites changed."),section,"muted");
        const uncertain=demand.state==="uncertain"||["unacknowledged","write_uncertain","journal_uncertain","journal_unavailable","unresolved_operation","fault_latched"].includes(demand.release_status);
        let message,style="error";
        if(uncertain){
          message="Standby release outcome is uncertain. Review the current thermostat and pending operation before resuming.";
        }else if(demand.release_in_progress===true||demand.release_status==="checking"){
          message="Standby release in progress: one time-limited attempt to return the managed target to 28.0 °C.";
          style="muted";
        }else if(demand.release_status==="acknowledged"&&demand.last_acknowledged_target===28&&demand.state==="standby"){
          if(controller.state==="automatic_grid_paused"&&automatic?.armed===true&&automatic?.running===true){
            message="Standby release was confirmed at 28.0 °C. Planned Power Down pause; the current schedule will be rechecked when clearance returns.";
          }else if(automatic?.armed===true&&automatic?.running===true){
            message="Standby release was confirmed at 28.0 °C. Automatic schedule remains armed.";
          }else{
            message="Standby release was confirmed at 28.0 °C. Automatic control remains disarmed.";
          }
          style="muted";
        }else if(["authorization_changed","pre_transmission_rejected","physical_target_changed","physical_thermal_unverified","invalid_or_unavailable","read_failed","observation_or_inhibited"].includes(demand.release_status)){
          message="Standby release was withheld. Check the current thermostat before resuming.";
        }else if(demand.release_status==="cancelled"){
          message="Standby release was cancelled. Check the current thermostat before resuming.";
        }else{
          message="Standby release was not confirmed. Check the current thermostat before resuming.";
        }
        this.node("small",message,section,style);
      }
      const checks=controller.diagnostics?.checks;
      if(checks&&typeof checks==="object"){
        const names={administrator:"Administrator",writers:"Competing controllers",grid:"Grid and Power Down",occupancy:"Occupancy and jets",lid:"Lid",physical:"Physical thermostat",controller:"Controller"};
        for(const [key,issues] of Object.entries(checks)){
          if(!Array.isArray(issues))continue;
          this.node("small",(names[key]||key)+": "+(issues.length?issues.join("; "):"Clear"),section,issues.length?"error":"muted");
        }
      }
      const inventory=controller.diagnostics?.writer_inventory;
      if(inventory&&Array.isArray(inventory.writers)){
        this.node("small","Writer inventory: "+(inventory.reviewed===true&&inventory.valid===true?"reviewed":"review required")+" · "+inventory.writers.length+" listed",section,"muted");
        for(const writer of inventory.writers){
          const status=writer.state==="off"?(writer.kind==="automation"?"Disabled":"Idle"):writer.state==="on"?(writer.kind==="automation"?"Enabled":"Running"):"Unavailable";
          this.node("small",writer.entity+" · "+status+" · active runs "+(Number.isInteger(writer.current)?writer.current:"unknown"),section,writer.clear===true?"muted":"error");
        }
      }
      const preview=controller.diagnostics?.test_preview;
      if(preview){
        this.node("small",preview.candidate_available===true&&Number.isFinite(preview.target)&&Number.isFinite(preview.before)?"Possible supervised test: "+fmt(preview.before," °C")+" to "+fmt(preview.target," °C")+" (not authorized)":preview.candidate_reason==="at_standby"?"At 28 °C standby. Wait for a normal heating session to raise the setpoint before the downward test.":"No eligible downward half-degree test setpoint",section,"muted");
        this.node("small","Test prerequisites: "+(preview.evidence_clear===true?"evidence currently clear":"blocked")+" · "+(preview.enabled===true?"option enabled":"option disabled"),section,"muted");
      }
      const local=controller.diagnostics?.local_test_preview;
      if(local?.supported===true){
        this.node("small","Local commissioning: "+(local.checks_clear_if_witnessed===true?"remaining evidence clear if witnessed in person":"additional checks blocked")+" · "+(local.candidate_available===true?"downward candidate available":"no downward candidate")+" · "+(local.enabled===true?"option enabled":"option disabled"),section,"muted");
        for(const [key,issues] of Object.entries(local.blockers||{})){
          if(Array.isArray(issues)&&issues.length)this.node("small","Local test "+key+": "+issues.join("; "),section,"error");
        }
        this.node("small","Only while beside the empty tub with the lid closed: use supervised_test prepare_local and execute_local, confirming each action. This preview is not permission to heat.",section,"muted");
      }
      const probe=controller.diagnostics?.measurement_probe_preview;
      if(probe?.supported===true){
        this.node("small","Same-target measurement experiment: "+(probe.candidate_available===true?fmt(probe.target," °C")+" unchanged target available":"requires idle Ready spa")+" · "+(probe.enabled===true&&probe.checks_clear_if_witnessed===true?"local checks available":"not ready for local test"),section,"muted");
        this.node("small","Only a locally witnessed prepare_probe / execute_probe experiment. An unchanged setpoint is not proof of circulation or a fresh temperature.",section,"muted");
      }
      this.node("small","Diagnostic checks do not grant permission to control the spa.",section,"muted");
    }
    const telegram=p.telegram_planner;
    if(telegram)this.node("small","Telegram planner: "+(telegram.status==="listening"?"Listening for /htm (planning only)":telegram.status==="disabled"?"Disabled":telegram.status||"Unavailable"),diagnostics,"muted");
    this.renderMaintenance(card,p);
    this.node("p",p.paused?"Schedule paused":"Schedule enabled",card);
    const controls=this.node("div",null,card,"actions");
    const active=p.active_session;
    const upcoming=p.next_session;
    for(const [label,cmd] of [["Extend +15","extend"],["End session","end"],["Skip next","skip_next"],["Boost","boost"],[p.paused?"Resume":"Pause",p.paused?"resume":"pause"]]){
      this.button(label,controls,()=>{
        if((cmd==="end"||cmd==="skip_next")&&!window.confirm(label+"?"))return;
        const selected=cmd==="skip_next"?upcoming:["extend","end","boost"].includes(cmd)?active:null;
        const named=["extend","end","boost","skip_next"].includes(cmd);
        if(named&&(!selected||typeof selected.id!=="string"||!selected.id))return;
        this.command(cmd,named?{booking_id:selected.id,schedule_revision:p.schedule_revision,revision:p.session_revision}:{});
      },(p.paused && !["resume","end","skip_next"].includes(cmd))
        || (["extend","end","boost"].includes(cmd) && !active)
        || (cmd==="skip_next" && !upcoming));
    }
    this.button("Refresh",controls,()=>this.refresh());
    const form=this.disclosure(card,"extra-booking","Extra booking or different temperature");
    const targetLabel=this.node("label","Target °C ",form,"field");
    const target=this.node("input",null,targetLabel);
    target.type="number";target.min=p.minimum_target??35.5;target.max=40;target.step=.5;target.value=this.bookingDraft.target??String(p.normal_target);
    target.addEventListener("input",()=>{this.bookingDraft.target=target.value;});
    const durationLabel=this.node("label","Minutes ",form,"field");
    const duration=this.node("input",null,durationLabel);
    duration.type="number";duration.min=5;duration.max=360;duration.step=5;duration.value=this.bookingDraft.minutes??"30";
    duration.addEventListener("input",()=>{this.bookingDraft.minutes=duration.value;});
    const timeLabel=this.node("label","Ready by ("+p.timezone+") ",form,"field");
    const time=this.node("input",null,timeLabel);time.type="datetime-local";time.value=this.bookingDraft.start??"";
    time.addEventListener("input",()=>{this.bookingDraft.start=time.value;});
    this.draftInputs={target,minutes:duration,start:time};
    const actions=this.node("div",null,form,"actions");
    const args=()=>{if(!target.checkValidity()||!duration.checkValidity()||!target.value||!duration.value)throw new Error("Check target and duration");return {target:Number(target.value),minutes:Number(duration.value)};};
    const attempt=fn=>{try{fn();}catch(e){this.error=e.message;this.render();}};
    this.button("Use now",actions,()=>attempt(()=>this.command("use_now",args())),p.paused||Boolean(active));
    this.button("Ready by",actions,()=>attempt(()=>{
      if(!time.value||!time.checkValidity())throw new Error("Choose a future date and time in "+p.timezone);
      this.command("ready_by",{...args(),local_start:time.value,schedule_revision:p.schedule_revision});
    }),p.paused);
    const calendar=this.disclosure(card,"calendar","Next seven days");
    this.node("small","Schedule timezone: "+p.timezone,calendar,"muted");
    const table=this.node("table",null,calendar);
    const head=this.node("tr",null,this.node("thead",null,table));
    for(const h of ["Date","Morning","Evening"])this.node("th",h,head);
    const body=this.node("tbody",null,table);
    for(const day of p.days){
      const tr=this.node("tr",null,body);this.node("th",new Intl.DateTimeFormat(undefined,{timeZone:"UTC",weekday:"short",day:"numeric",month:"short"}).format(new Date(day.date+"T12:00:00Z")),tr);
      for(const slot of day.slots){
        const cell=this.node("td",null,tr,"slot");
        const tick=this.node("input",null,cell);tick.type="checkbox";tick.checked=slot.enabled&&!slot.cancelled;tick.disabled=this.busy||slot.cancelled||slot.rescheduled===true;tick.setAttribute("aria-label",day.date+" "+(slot.index?"evening":"morning")+" enabled");
        tick.addEventListener("change",()=>this.saveSlot("date",day.date,slot.index,{enabled:tick.checked},p.schedule_revision));
        this.node("div",slot.rescheduled===true&&slot.effective_start&&slot.effective_end?"Moved to "+stamp(slot.effective_start)+" – "+slot.effective_end.slice(11,16):slot.start+" – "+slot.end,cell);
        this.node("small",slot.target+" °C"+(slot.cancelled?" · Cancelled":slot.rescheduled?" · One-off time change":!slot.enabled?" · Off":slot.overridden?" · Date override":""),cell,"muted");
        if(slot.effective_end&&!slot.rescheduled)this.node("small","Ends "+slot.effective_end.slice(11,16),cell,"muted");
        this.button("Edit date",cell,()=>this.editSlot(slot,day.date,"date"),slot.rescheduled===true);
        if(slot.can_restore===true)this.button("Restore booking",cell,()=>this.command("restore_booking",{booking_id:slot.id,schedule_revision:p.schedule_revision,revision:p.session_revision}),p.paused);
      }
      for(const extra of day.extra){
        const row=this.node("tr",null,body);this.node("td","Extra",row);
        const cell=this.node("td",null,row);cell.colSpan=2;this.renderExtra(cell,extra);
      }
    }
    if(p.later_bookings?.length){
      const later=this.disclosure(card,"later","Later one-off bookings");
      for(const extra of p.later_bookings)this.renderExtra(this.node("div",null,later,"metric"),extra,true);
    }
    const details=this.disclosure(card,"week","Edit usual repeating week");
    const names=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
    for(const slot of p.week){
      const row=this.node("div",null,details,"field");
      this.node("span",names[slot.day]+" "+(slot.index?"PM":"AM")+" · "+(slot.enabled?slot.start+" · "+slot.target+" °C":"Off"),row);
      this.button("Edit",row,()=>this.editSlot(slot,slot.day,"week"));
    }
    if(focusedDraft)this.draftInputs[focusedDraft]?.focus({preventScroll:true});
  }
}
if(!customElements.get("hottub-manager-card"))customElements.define("hottub-manager-card",HotTubManagerCard);
window.customCards=window.customCards||[];
if(!window.customCards.some(c=>c.type==="hottub-manager-card"))window.customCards.push({type:"hottub-manager-card",name:"Hot Tub Manager",description:"Read-only heating and session planning preview"});
