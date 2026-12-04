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
    this.plan=null; this.lastFetch=0; this.render();
    if(this.isConnected && this._hass) this.refresh();
  }
  set hass(value) {
    this._hass=value;
    if(this.isConnected && this.config && !this.busy && Date.now()-this.lastFetch>30000) this.refresh();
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
  render(){
    if(!this.config)return;
    const r=this.shadowRoot; r.replaceChildren();
    const style=this.node("style",null,r);
    style.textContent="ha-card{padding:16px;display:block} h2,h3{margin:0 0 12px} .muted{color:var(--secondary-text-color)} .actions{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0} button,input{font:inherit;border:1px solid var(--divider-color);border-radius:8px;padding:8px;background:var(--card-background-color);color:var(--primary-text-color)} button:disabled{opacity:.45} button{cursor:pointer} table{width:100%;border-collapse:collapse} th,td{text-align:left;padding:9px 4px;border-bottom:1px solid var(--divider-color);vertical-align:top} .error{color:var(--error-color)} .field{display:flex;align-items:center;gap:8px;margin:8px 0} input{min-width:0;max-width:100%;box-sizing:border-box} .slot{white-space:normal} small{display:block}";
    const card=this.node("ha-card",null,r);
    this.node("h2",this.config.title||"Hot Tub Manager",card);
    this.node("div","Observation mode — no physical control",card,"muted");
    if(this.error)this.node("p",this.error,card,"error").setAttribute("role","alert");
    if(!this.plan){this.button(this.busy?"Loading…":"Load planner",card,()=>this.refresh());return;}
    const p=this.plan;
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
      }
      for(const extra of day.extra){
        const row=this.node("tr",null,body);this.node("td","Extra",row);
        const cell=this.node("td",extra.start.slice(11,16)+" – "+extra.end.slice(11,16)+" · "+extra.target+" °C",row);cell.colSpan=2;
      }
    }
    this.node("small","Recurring schedule editing is currently available in integration Configure.",card,"muted");
  }
}
if(!customElements.get("hottub-manager-card"))customElements.define("hottub-manager-card",HotTubManagerCard);
window.customCards=window.customCards||[];
if(!window.customCards.some(c=>c.type==="hottub-manager-card"))window.customCards.push({type:"hottub-manager-card",name:"Hot Tub Manager",description:"Read-only heating and session planning preview"});
