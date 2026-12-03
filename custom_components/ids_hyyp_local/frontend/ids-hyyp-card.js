/*
 * IDS Hyyp Local - dashboard card.
 * Bundled with the ids_hyyp_local integration and loaded automatically.
 *
 *   type: custom:ids-hyyp-card
 *   entry_id: <optional, if you have more than one panel>
 *   title: <optional>
 *   debug: true|false   # show the Debug tab (admins only; default true)
 */
const CARD_VERSION = "0.2.4";

const STATE_META = {
  disarmed: { label: "Disarmed", icon: "mdi:shield-off-outline", color: "var(--ids-green)" },
  armed_away: { label: "Armed away", icon: "mdi:shield-lock", color: "var(--ids-red)" },
  armed_home: { label: "Armed stay", icon: "mdi:shield-home", color: "var(--ids-amber)" },
};

const EVENT_LABELS = {
  zone_bypassed: "Zone bypassed",
  zone_unbypassed: "Zone unbypassed",
  disarmed: "Disarmed",
  armed_stay: "Armed stay",
  armed_away: "Armed away",
  exit_delay: "Exit delay",
};

const DIR_LABELS = {
  "mod>": "module → HA",
  "<ha": "HA → module",
  "cloud>": "cloud → module",
  "^cloud": "module → cloud",
  sys: "system",
};

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function ago(ts) {
  if (!ts) return "never";
  const s = Math.max(0, Math.round(Date.now() / 1000 - ts));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

function clock(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

class IdsHyypCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "panel";
    this._state = null;
    this._log = [];
    this._logFilter = "all";
    this._logPaused = false;
    this._busy = null;
    this._error = null;
    this._unsub = null;
    this._unsubDebug = null;
    this._tick = null;
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._config = { debug: true, ...(config || {}) };
    if (this._config.default_tab && !this._tabSet) {
      this._tab = this._config.default_tab;
      this._tabSet = true;
    }
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._subscribe();
  }

  connectedCallback() {
    if (this._hass && !this._unsub) this._subscribe();
    this._tick = setInterval(() => this._tab === "debug" || this._tab === "panel" ? this._renderStatusOnly() : null, 5000);
  }

  disconnectedCallback() {
    this._teardown();
    clearInterval(this._tick);
  }

  getCardSize() {
    return 6;
  }

  get _isAdmin() {
    return !!this._hass?.user?.is_admin;
  }

  get _debugAllowed() {
    return this._config?.debug !== false && this._isAdmin;
  }

  async _subscribe() {
    if (!this._hass || this._unsub) return;
    try {
      this._unsub = await this._hass.connection.subscribeMessage(
        (msg) => {
          this._state = msg;
          this._error = null;
          const grid = this.shadowRoot.getElementById("dgrid");
          if (this._tab === "debug" && grid) {
            grid.innerHTML = this._gridHtml(msg);
            this._renderStatusOnly();
          } else this._render();
        },
        { type: "ids_hyyp_local/subscribe", ...(this._config?.entry_id ? { entry_id: this._config.entry_id } : {}) }
      );
    } catch (err) {
      this._error = err?.message || "Could not reach the IDS Hyyp Local integration.";
      this._render();
    }
  }

  async _subscribeDebug() {
    if (!this._hass || this._unsubDebug || this._debugSubscribing || !this._debugAllowed) return;
    this._debugSubscribing = true;
    try {
      this._unsubDebug = await this._hass.connection.subscribeMessage(
        (msg) => {
          if (msg.initial) this._log = msg.log || [];
          else if (!this._logPaused) this._log.push(...(msg.log || []));
          if (this._log.length > 500) this._log.splice(0, this._log.length - 500);
          if (this._tab === "debug") this._renderLog();
        },
        { type: "ids_hyyp_local/debug", ...(this._config?.entry_id ? { entry_id: this._config.entry_id } : {}) }
      );
    } catch (err) {
      this._log.push({ t: Date.now() / 1000, dir: "sys", topic: null, payload: `debug stream failed: ${err?.message}` });
    } finally {
      this._debugSubscribing = false;
    }
  }

  _teardown() {
    [this._unsub, this._unsubDebug].forEach((u) => {
      try {
        u && u();
      } catch (e) {
        /* ignore */
      }
    });
    this._unsub = null;
    this._unsubDebug = null;
  }

  async _command(action, extra = {}) {
    const key = `${action}:${extra.zone ?? extra.profile ?? extra.stay_profile ?? ""}`;
    this._busy = key;
    this._render();
    try {
      await this._hass.callWS({
        type: "ids_hyyp_local/command",
        action,
        ...extra,
        ...(this._config?.entry_id ? { entry_id: this._config.entry_id } : {}),
      });
    } catch (err) {
      this._toast(err?.message || "Command failed");
    } finally {
      setTimeout(() => {
        if (this._busy === key) {
          this._busy = null;
          this._render();
        }
      }, 800);
    }
  }

  async _probe(category, key) {
    try {
      await this._hass.callWS({
        type: "ids_hyyp_local/raw_report",
        category,
        key,
        ...(this._config?.entry_id ? { entry_id: this._config.entry_id } : {}),
      });
    } catch (err) {
      this._toast(err?.message || "Probe failed");
    }
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }

  // ------------------------------------------------------------------ render

  _render() {
    if (!this._config) return;
    const s = this._state;
    const title = this._config.title || "Alarm";
    const tabs = [
      ["panel", "Panel", "mdi:shield-home-outline"],
      ["zones", "Zones", "mdi:door-sliding"],
      ["events", "Events", "mdi:history"],
    ];
    if (this._debugAllowed) tabs.push(["debug", "Debug", "mdi:bug-outline"]);
    if (!tabs.some(([k]) => k === this._tab)) this._tab = this._hass ? "panel" : this._tab;
    if (this._tab === "debug" && this._hass) this._subscribeDebug();

    let body;
    if (this._error) body = `<div class="empty">${esc(this._error)}</div>`;
    else if (!s) body = `<div class="empty">Connecting…</div>`;
    else if (this._tab === "zones") body = this._zonesHtml(s);
    else if (this._tab === "events") body = this._eventsHtml(s);
    else if (this._tab === "debug") body = this._debugHtml(s);
    else body = this._panelHtml(s);

    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        <div class="head">
          <div class="title">${esc(title)}</div>
          <div class="pills">${s ? this._pillsHtml(s) : ""}</div>
        </div>
        <div class="tabs">
          ${tabs
            .map(
              ([k, label, icon]) =>
                `<button class="tab ${this._tab === k ? "on" : ""}" data-tab="${k}"><ha-icon icon="${icon}"></ha-icon><span>${label}</span></button>`
            )
            .join("")}
        </div>
        <div class="body">${body}</div>
      </ha-card>`;
    this._bind();
    if (this._tab === "debug") this._renderLog();
  }

  _renderStatusOnly() {
    // Refresh relative times without losing input focus in the debug probe.
    const pills = this.shadowRoot.querySelector(".pills");
    if (pills && this._state) pills.innerHTML = this._pillsHtml(this._state);
    const seen = this.shadowRoot.querySelector("[data-lastseen]");
    if (seen && this._state) seen.textContent = ago(this._state.last_seen);
  }

  _pillsHtml(s) {
    const pill = (ok, label, title) =>
      `<span class="pill ${ok ? "ok" : "bad"}" title="${esc(title)}"><span class="dot"></span>${esc(label)}</span>`;
    let html = pill(s.module_online, s.module_online ? "Module online" : "Module offline", `Last seen ${ago(s.last_seen)}`);
    if (s.bridge?.enabled) html += pill(s.bridge.connected, s.bridge.connected ? "App bridge" : "Bridge down", s.bridge.status || "");
    return html;
  }

  _panelHtml(s) {
    const meta = STATE_META[s.armed_state] || STATE_META.disarmed;
    const zones = s.zones || [];
    const open = zones.filter((z) => z.open && !z.bypassed);
    const bypassed = zones.filter((z) => z.bypassed);
    const busy = (k) => (this._busy === k ? "busy" : "");
    const stays = s.stay_profiles?.length ? s.stay_profiles : [{ number: 1, name: "Stay", zones: [] }];

    const summary = open.length
      ? `<span class="warn">${open.length} open: ${open.map((z) => esc(z.name)).join(", ")}</span>`
      : `<span class="good">All zones closed</span>`;

    return `
      <div class="hero" style="--state:${meta.color}">
        <div class="ring"><ha-icon icon="${meta.icon}"></ha-icon></div>
        <div class="state">${meta.label}</div>
        <div class="sub">${summary}${bypassed.length ? ` · <span class="muted">${bypassed.length} bypassed</span>` : ""}</div>
      </div>
      <div class="actions">
        <button class="act away ${busy("arm_away:")}" data-cmd="arm_away"><ha-icon icon="mdi:shield-lock"></ha-icon><span>Away</span></button>
        <button class="act stay ${busy("arm_stay:" + stays[0].number)}" data-cmd="arm_stay" data-stay="${stays[0].number}"><ha-icon icon="mdi:shield-home"></ha-icon><span>Stay</span></button>
        <button class="act disarm ${busy("disarm:")}" data-cmd="disarm"><ha-icon icon="mdi:shield-off"></ha-icon><span>Disarm</span></button>
      </div>
      ${
        stays.length > 1
          ? `<div class="section">Stay profiles</div><div class="chips">${stays
              .map(
                (p) =>
                  `<button class="chip ${busy("arm_stay:" + p.number)}" data-cmd="arm_stay" data-stay="${p.number}" title="${esc(
                    this._zoneNames(s, p.zones)
                  )}"><ha-icon icon="mdi:home-outline"></ha-icon>${esc(p.name)}</button>`
              )
              .join("")}</div>`
          : ""
      }
      ${
        s.profiles?.length
          ? `<div class="section">Arming profiles</div><div class="chips">${s.profiles
              .map(
                (p) =>
                  `<button class="chip profile ${busy("profile:" + p.id)}" data-cmd="profile" data-profile="${esc(p.id)}" title="${esc(
                    (p.mode === "stay" ? "Stay " + p.stay_profile : "Away") +
                      (p.bypass?.length ? " · bypass " + this._zoneNames(s, p.bypass) : "")
                  )}"><ha-icon icon="mdi:shield-star-outline"></ha-icon>${esc(p.name)}</button>`
              )
              .join("")}</div>`
          : ""
      }`;
  }

  _zoneNames(s, nums) {
    const byNum = Object.fromEntries((s.zones || []).map((z) => [z.zone, z.name]));
    return (nums || []).map((n) => byNum[n] || `Zone ${n}`).join(", ");
  }

  _zonesHtml(s) {
    const zones = s.zones || [];
    if (!zones.length) return `<div class="empty">No zones yet. Waiting for the panel to report.</div>`;
    return `<div class="zones">${zones
      .map((z) => {
        const cls = z.bypassed ? "byp" : z.open ? "open" : "closed";
        const status = z.bypassed ? "Bypassed" : z.open ? "Open" : "Closed";
        const k = (z.bypassed ? "unbypass:" : "bypass:") + z.zone;
        return `
          <div class="zone ${cls}">
            <div class="zdot"></div>
            <div class="zname"><div>${esc(z.name)}</div><div class="muted small">Zone ${z.zone} · ${status}</div></div>
            <button class="zbtn ${z.bypassed ? "on" : ""} ${this._busy === k ? "busy" : ""}" data-cmd="${
          z.bypassed ? "unbypass" : "bypass"
        }" data-zone="${z.zone}">${z.bypassed ? "Unbypass" : "Bypass"}</button>
          </div>`;
      })
      .join("")}</div>`;
  }

  _eventsHtml(s) {
    const events = s.events || [];
    if (!events.length) return `<div class="empty">No events since Home Assistant started.</div>`;
    const zoneName = (n) => (s.zones || []).find((z) => z.zone === n)?.name || `Zone ${n}`;
    return `<div class="events">${events
      .map((e) => {
        const label = EVENT_LABELS[e.name] || `Event ${e.event_num}`;
        const detail = e.name === "zone_bypassed" || e.name === "zone_unbypassed" ? zoneName(e.data) : e.data != null ? `data ${e.data}` : "";
        return `<div class="ev"><div class="evt">${clock(e.received || e.event_ts)}</div><div class="evn">${esc(label)}</div><div class="muted small">${esc(
          detail
        )}${e.partition ? ` · P${e.partition}` : ""}</div></div>`;
      })
      .join("")}</div>`;
  }

  _debugHtml(s) {
    return `<div class="grid" id="dgrid">${this._gridHtml(s)}</div>${this._debugToolsHtml()}`;
  }

  _gridHtml(s) {
    const row = (k, v) => `<div class="k">${esc(k)}</div><div class="v">${v}</div>`;
    const yes = (b) => (b ? `<span class="good">yes</span>` : `<span class="warn">no</span>`);
    return `
        ${row("Broker connection", yes(s.connected))}
        ${row("Module online", yes(s.module_online))}
        ${row("Last seen", `<span data-lastseen>${ago(s.last_seen)}</span>`)}
        ${row("Messages rx / tx", `${s.stats?.rx ?? 0} / ${s.stats?.tx ?? 0}`)}
        ${row("Armed state", esc(s.armed_state))}
        ${row("Site state (raw)", esc(JSON.stringify(s.site_state)))}
        ${row("Zones in partitions", esc(JSON.stringify(s.zones_in_partitions)))}
        ${row(
          "Cloud bridge",
          s.bridge?.enabled ? `${yes(s.bridge.connected)} <span class="muted">${esc(s.bridge.status)} · ${esc(s.bridge.host)}${s.bridge.ip && s.bridge.ip !== s.bridge.host ? " → " + esc(s.bridge.ip) : ""}</span>` : `<span class="muted">disabled</span>`
        )}
        ${row("Module session seed", `<span class="muted">${esc(s.seed_status || "")}</span>`)}
        ${s.bridge?.enabled ? row("Bridge up / down", `${s.stats?.bridge_up ?? 0} / ${s.stats?.bridge_down ?? 0}`) : ""}`;
  }

  _debugToolsHtml() {
    return `
      <div class="probe">
        <select id="pcat"><option>state</option><option>settings</option></select>
        <input id="pkey" placeholder="key, e.g. zones, site" value="${esc(this._probeKey || "")}" />
        <button class="small-btn" data-probe>Send rep</button>
        <button class="small-btn" data-cmd="refresh">Refresh all</button>
        <button class="small-btn" data-cmd="seed" title="Re-create the module's command subscription on your broker (briefly reconnects the module)">Seed session</button>
      </div>
      <div class="logbar">
        <select id="lfilter">
          ${["all", "mod>", "<ha", "cloud>", "^cloud", "sys"]
            .map((f) => `<option value="${f}" ${this._logFilter === f ? "selected" : ""}>${f === "all" ? "all traffic" : DIR_LABELS[f]}</option>`)
            .join("")}
        </select>
        <button class="small-btn" data-pause>${this._logPaused ? "Resume" : "Pause"}</button>
        <button class="small-btn" data-clear>Clear</button>
        <button class="small-btn" data-copy>Copy</button>
        <span class="muted small">codes masked as ****</span>
      </div>
      <div class="log" id="log"></div>`;
  }

  _renderLog() {
    const el = this.shadowRoot.getElementById("log");
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 30;
    const rows = this._log.filter((l) => this._logFilter === "all" || l.dir === this._logFilter);
    el.innerHTML = rows
      .slice(-300)
      .map(
        (l) =>
          `<div class="ll d${esc(l.dir).replace(/[^a-z]/g, "")}"><span class="lt">${clock(l.t)}</span><span class="ld">${esc(
            l.dir
          )}</span>${l.topic ? `<span class="ltp">${esc(l.topic)}</span>` : ""}<span class="lp">${esc(l.payload)}</span></div>`
      )
      .join("") || `<div class="muted small">No traffic yet.</div>`;
    if (atBottom) el.scrollTop = el.scrollHeight;
  }

  _bind() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-tab]").forEach((b) =>
      b.addEventListener("click", () => {
        this._tab = b.dataset.tab;
        if (this._tab === "debug") this._subscribeDebug();
        this._render();
      })
    );
    root.querySelectorAll("[data-cmd]").forEach((b) =>
      b.addEventListener("click", () => {
        const extra = {};
        if (b.dataset.zone) extra.zone = Number(b.dataset.zone);
        if (b.dataset.stay) extra.stay_profile = Number(b.dataset.stay);
        if (b.dataset.profile) extra.profile = b.dataset.profile;
        this._command(b.dataset.cmd, extra);
      })
    );
    const probe = root.querySelector("[data-probe]");
    if (probe)
      probe.addEventListener("click", () => {
        const key = root.getElementById("pkey").value.trim();
        this._probeKey = key;
        if (key) this._probe(root.getElementById("pcat").value, key);
      });
    const filter = root.getElementById("lfilter");
    if (filter)
      filter.addEventListener("change", () => {
        this._logFilter = filter.value;
        this._renderLog();
      });
    const pause = root.querySelector("[data-pause]");
    if (pause)
      pause.addEventListener("click", () => {
        this._logPaused = !this._logPaused;
        pause.textContent = this._logPaused ? "Resume" : "Pause";
      });
    const clear = root.querySelector("[data-clear]");
    if (clear)
      clear.addEventListener("click", () => {
        this._log = [];
        this._renderLog();
      });
    const copy = root.querySelector("[data-copy]");
    if (copy)
      copy.addEventListener("click", async () => {
        const text = this._log.map((l) => `${clock(l.t)} ${l.dir} ${l.topic || ""} ${l.payload}`).join("\n");
        try {
          await navigator.clipboard.writeText(text);
          this._toast("Log copied");
        } catch (e) {
          this._toast("Copy failed (clipboard needs HTTPS)");
        }
      });
  }
}

const STYLE = `
  :host {
    --ids-green: var(--success-color, #43a047);
    --ids-red: var(--error-color, #db4437);
    --ids-amber: var(--warning-color, #ffa600);
    --ids-muted: var(--secondary-text-color);
    --ids-line: var(--divider-color, rgba(127,127,127,.2));
  }
  ha-card { overflow: hidden; }
  .head { display:flex; align-items:center; justify-content:space-between; padding:16px 16px 8px; gap:8px; flex-wrap:wrap; }
  .title { font-size:1.25rem; font-weight:500; }
  .pills { display:flex; gap:6px; flex-wrap:wrap; }
  .pill { display:inline-flex; align-items:center; gap:6px; font-size:.75rem; padding:3px 10px; border-radius:999px; background:var(--secondary-background-color); }
  .pill .dot { width:8px; height:8px; border-radius:50%; }
  .pill.ok .dot { background:var(--ids-green); } .pill.bad .dot { background:var(--ids-red); }
  .tabs { display:flex; border-bottom:1px solid var(--ids-line); padding:0 8px; }
  .tab { flex:1; display:flex; flex-direction:column; align-items:center; gap:2px; padding:8px 4px; background:none; border:none; color:var(--ids-muted); cursor:pointer; font:inherit; font-size:.75rem; border-bottom:2px solid transparent; }
  .tab.on { color:var(--primary-color); border-bottom-color:var(--primary-color); }
  .tab ha-icon { --mdc-icon-size:20px; }
  .body { padding:16px; }
  .empty { color:var(--ids-muted); text-align:center; padding:24px 8px; }
  .muted { color:var(--ids-muted); } .small { font-size:.75rem; }
  .good { color:var(--ids-green); } .warn { color:var(--ids-amber); }
  .hero { display:flex; flex-direction:column; align-items:center; gap:6px; padding:8px 0 16px; }
  .ring { width:112px; height:112px; border-radius:50%; display:grid; place-items:center; border:6px solid var(--state); color:var(--state); box-shadow:0 0 0 8px color-mix(in srgb, var(--state) 15%, transparent); transition:all .3s; }
  .ring ha-icon { --mdc-icon-size:52px; }
  .state { font-size:1.4rem; font-weight:500; margin-top:8px; }
  .sub { font-size:.85rem; text-align:center; }
  .actions { display:grid; grid-template-columns:repeat(3,1fr); gap:10px; }
  .act { display:flex; flex-direction:column; align-items:center; gap:4px; padding:14px 6px; border-radius:14px; border:1px solid var(--ids-line); background:var(--secondary-background-color); color:var(--primary-text-color); cursor:pointer; font:inherit; transition:transform .1s, opacity .2s; }
  .act:active { transform:scale(.97); }
  .act ha-icon { --mdc-icon-size:28px; }
  .act.away ha-icon { color:var(--ids-red); } .act.stay ha-icon { color:var(--ids-amber); } .act.disarm ha-icon { color:var(--ids-green); }
  .busy { opacity:.5; pointer-events:none; }
  .section { margin:18px 0 8px; font-size:.8rem; text-transform:uppercase; letter-spacing:.06em; color:var(--ids-muted); }
  .chips { display:flex; flex-wrap:wrap; gap:8px; }
  .chip { display:inline-flex; align-items:center; gap:6px; padding:8px 14px; border-radius:999px; border:1px solid var(--ids-line); background:none; color:var(--primary-text-color); cursor:pointer; font:inherit; font-size:.85rem; }
  .chip ha-icon { --mdc-icon-size:18px; color:var(--ids-amber); }
  .chip.profile ha-icon { color:var(--primary-color); }
  .zones { display:flex; flex-direction:column; }
  .zone { display:flex; align-items:center; gap:12px; padding:10px 0; border-bottom:1px solid var(--ids-line); }
  .zone:last-child { border-bottom:none; }
  .zdot { width:12px; height:12px; border-radius:50%; flex:none; }
  .zone.closed .zdot { background:var(--ids-green); }
  .zone.open .zdot { background:var(--ids-amber); box-shadow:0 0 0 4px color-mix(in srgb, var(--ids-amber) 25%, transparent); }
  .zone.byp .zdot { background:var(--ids-muted); }
  .zname { flex:1; min-width:0; }
  .zbtn { padding:6px 12px; border-radius:8px; border:1px solid var(--ids-line); background:none; color:var(--primary-text-color); cursor:pointer; font:inherit; font-size:.8rem; }
  .zbtn.on { background:var(--secondary-background-color); color:var(--ids-amber); }
  .events { display:flex; flex-direction:column; }
  .ev { display:grid; grid-template-columns:72px 1fr; grid-template-rows:auto auto; column-gap:10px; padding:8px 0; border-bottom:1px solid var(--ids-line); }
  .ev .evt { grid-row:span 2; color:var(--ids-muted); font-variant-numeric:tabular-nums; font-size:.8rem; padding-top:2px; }
  .grid { display:grid; grid-template-columns:auto 1fr; gap:6px 12px; font-size:.85rem; margin-bottom:12px; }
  .grid .k { color:var(--ids-muted); } .grid .v { word-break:break-all; }
  .probe, .logbar { display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin-bottom:8px; }
  .probe input { flex:1; min-width:120px; }
  input, select { font:inherit; font-size:.85rem; padding:6px 8px; border-radius:6px; border:1px solid var(--ids-line); background:var(--card-background-color); color:var(--primary-text-color); }
  .small-btn { font:inherit; font-size:.8rem; padding:6px 10px; border-radius:6px; border:1px solid var(--ids-line); background:var(--secondary-background-color); color:var(--primary-text-color); cursor:pointer; }
  .log { height:320px; overflow:auto; font-family:var(--code-font-family, monospace); font-size:.72rem; line-height:1.45; background:var(--secondary-background-color); border-radius:8px; padding:8px; }
  .ll { white-space:pre-wrap; word-break:break-all; padding:2px 0; border-bottom:1px dashed var(--ids-line); }
  .ll span { margin-right:8px; }
  .lt { color:var(--ids-muted); } .ld { font-weight:600; } .ltp { color:var(--primary-color); }
  .ll.dmod .ld { color:var(--ids-green); } .ll.dha .ld { color:var(--primary-color); }
  .ll.dcloud .ld { color:var(--ids-amber); } .ll.dsys .ld { color:var(--ids-muted); }
`;

/* Sidebar panel ("IDS Alarm"): the card full-page, admin only. */
class IdsHyypPanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    this._ensure();
    this._card.hass = hass;
    if (this._menu) this._menu.hass = hass;
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  set panel(panel) {
    this._panel = panel;
  }

  _ensure() {
    if (this._card) return;
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display:block; height:100%; background:var(--primary-background-color); overflow:auto; }
        .bar { display:flex; align-items:center; gap:8px; height:56px; padding:0 12px; background:var(--app-header-background-color, var(--primary-color)); color:var(--app-header-text-color, #fff); font-size:20px; }
        .wrap { max-width:760px; margin:16px auto; padding:0 12px 24px; }
      </style>
      <div class="bar"><span id="menu"></span><span>IDS Alarm</span></div>
      <div class="wrap"></div>`;
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    root.getElementById("menu").appendChild(this._menu);
    this._card = document.createElement("ids-hyyp-card");
    this._card.setConfig({ title: "Alarm", debug: true, ...(this._panel?.config || {}) });
    root.querySelector(".wrap").appendChild(this._card);
  }
}

if (!customElements.get("ids-hyyp-panel")) customElements.define("ids-hyyp-panel", IdsHyypPanel);

if (!customElements.get("ids-hyyp-card")) {
  customElements.define("ids-hyyp-card", IdsHyypCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "ids-hyyp-card",
    name: "IDS Hyyp Local",
    description: "Arm, disarm, zones, profiles and a debug view for an IDS X-series panel.",
    preview: false,
  });
  console.info(`%c IDS-HYYP-CARD %c v${CARD_VERSION} `, "background:#1565c0;color:#fff", "");
}
