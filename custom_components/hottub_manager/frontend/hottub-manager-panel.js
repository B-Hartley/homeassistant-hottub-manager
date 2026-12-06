/* Bundled admin panel; independent of Lovelace resources and existing dashboards. */
import "./hottub-manager-card.js?v=0.1.0-dev.17";
class HotTubManagerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    const style=document.createElement("style");
    style.textContent=":host{display:block;height:100%;overflow:auto;background:var(--primary-background-color)} header{display:flex;align-items:center;gap:16px;padding:12px 16px;position:sticky;top:0;z-index:1;background:var(--app-header-background-color,var(--primary-background-color));color:var(--app-header-text-color,var(--primary-text-color))} h1{font-size:20px;font-weight:500;margin:0} main{max-width:1000px;margin:0 auto;padding:12px 12px 32px;box-sizing:border-box} ha-menu-button{flex:none}";
    const header=document.createElement("header");
    this.menu=document.createElement("ha-menu-button");
    this.menu.setAttribute("aria-label","Open navigation menu");
    header.append(this.menu);
    const title=document.createElement("h1");
    title.textContent="Hot Tub Manager";
    header.append(title);
    const main=document.createElement("main");
    this.card=document.createElement("hottub-manager-bundled-card");
    this.card.setConfig({});
    main.append(this.card);
    this.shadowRoot.append(style,header,main);
  }
  set hass(value) {
    this.menu.hass=value;
    this.card.hass=value;
  }
  set narrow(value) { this.menu.narrow=value; }
  set panel(value) {
    const entry=value?.config?.entry_id;
    if(entry!==this.entry) {
      this.entry=entry;
      this.card.setConfig(entry?{entry_id:entry}:{});
    }
  }
}
if(!customElements.get("hottub-manager-panel")) customElements.define("hottub-manager-panel",HotTubManagerPanel);
