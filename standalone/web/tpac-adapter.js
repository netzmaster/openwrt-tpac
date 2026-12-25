/* Standalone adapter for the original HA tpac-panel.js. No HA runtime needed. */
(() => {
  "use strict";
  const panel = document.querySelector("tpac-panel");
  const status = document.getElementById("connection-status");
  if (!panel) throw new Error("tpac-panel element not found");

  const PROFILE_ROUTES = {
    set_profile: "/api/profiles/set",
    duplicate_profile: "/api/profiles/duplicate",
    delete_profile: "/api/profiles/delete",
    import_profiles: "/api/profiles/import",
    export_profiles: "/api/profiles/export",
  };

  async function postJson(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    if (!response.ok) {
      throw new Error(payload?.error || `HTTP ${response.status}`);
    }
    return payload;
  }

  async function callService(domain, service, data) {
    if (domain === "tpac" && PROFILE_ROUTES[service]) {
      const result = await postJson(PROFILE_ROUTES[service], data);
      if (service !== "export_profiles") await refresh();
      return result;
    }
    throw new Error(`操作 ${domain}.${service} 尚未接入 tpacd，未执行任何修改。`);
  }

  async function callWS(message) {
    if (
      message?.type === "call_service" &&
      message.domain === "tpac" &&
      message.service === "export_profiles"
    ) {
      const response = await postJson(PROFILE_ROUTES.export_profiles, message.service_data || {});
      return { response };
    }
    throw new Error(`WS 调用 ${message?.type || "unknown"} 尚未接入 tpacd，未执行任何修改。`);
  }

  const hass = {
    states: {},
    callService,
    callWS,
    navigate: () => {},
    connection: { subscribeEvents: async () => () => {} },
  };
  let last = "";
  let busy = false;

  function entity(id, state, attributes) {
    return { entity_id: id, state: String(state ?? "unknown"), attributes };
  }
  function makeStates(data) {
    const states = {};
    const profiles = Array.isArray(data.profiles) ? data.profiles : [];
    const devices = Array.isArray(data.devices) ? data.devices : [];
    const stats = data.stats || {};
    const version = data.health?.version || "unknown";
    states["sensor.tpac_version"] = entity("sensor.tpac_version", version, { profiles });
    states["sensor.tpac_frames_received"] = entity("sensor.tpac_frames_received", stats.packets ?? 0, {});
    states["sensor.tpac_observed_neighbour_addresses"] = entity("sensor.tpac_observed_neighbour_addresses", (stats.sources || []).length, {});
    // Client registry is not connected yet; do not pretend a count of zero is verified.
    states["sensor.tpac_new_wi_fi_clients"] = entity("sensor.tpac_new_wi_fi_clients", "—", {});
    devices.forEach((d, index) => {
      const id = `sensor.tpac_ap_${index + 1}`;
      const identity = d.identity || d.source_mac || d.base_mac || d.source_ip || `unknown-${index}`;
      states[id] = entity(id, d.connected ? "online" : "offline", {
        ...d,
        identity,
        protocol: d.protocol || "capwap",
        friendly_name: d.friendly_name || d.name || d.model || identity,
        stations: Array.isArray(d.stations) ? d.stations : [],
      });
    });
    return states;
  }

  async function refresh() {
    if (busy || document.hidden) return;
    busy = true;
    try {
      const response = await fetch("/api/state", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      const serialized = JSON.stringify(data);
      if (serialized !== last) {
        last = serialized;
        hass.states = makeStates(data);
        // Do not destroy text inputs while the user is editing a profile.
        const editing = panel._ui && (panel._ui.newProfileOpen || panel._ui.editing || panel._ui.duplicating);
        if (!editing) panel.hass = hass;
      }
      status.textContent = "已连接 tpacd（Profile 可写）";
    } catch (err) {
      status.textContent = `连接失败：${err.message}`;
    } finally { busy = false; }
  }
  panel.hass = hass;
  refresh();
  setInterval(refresh, 2000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
})();
