# OpenWrt TPAC

Standalone Python TP-LINK Access Controller for OpenWrt, based on [janlay/tpac](https://github.com/janlay/tpac).

> **Development status: v0.2.0-dev (not a stable release).** The standalone daemon and read-only web UI have been tested on Fedora. OpenWrt deployment and real AP control have **not** yet been verified.

## Goal

Run TPAC as an independent TP-LINK AP controller on OpenWrt, without Home Assistant or its APIs. The long-term goal is a `tpacd` service managed by `procd`, plus a native `luci-app-tpac` interface. The current browser UI is a standalone adaptation of the upstream panel, **not** a LuCI application.

## Verified progress

- Standalone Python entry point (`tpacd/__main__.py`) initializes the controller without Home Assistant.
- The controller starts and binds CAPWAP UDP **5246** on Fedora.
- Controller certificate initialization completes during startup.
- Local read-only HTTP API at `127.0.0.1:8081/api/state` returns controller data.
- Original `tpac-panel.js` renders in a standalone browser page through `tpac-adapter.js`.
- The UI displays real profiles from `ProfileStore`, including SSID, band, VLAN, hidden and enabled fields.
- Front-end forms and buttons can be opened/interacted with; **write actions are not connected**.

### Latest observed API state

At the time of testing, the controller returned **0 devices**, **0 discovery requests**, and three stored profiles:

| Profile | Networks | Notes |
| --- | --- | --- |
| `default` | `TPAC_2.4G` (2.4 GHz), `TPAC_Guest_2.4G` (2.4 GHz), `TPAC` (5 GHz) | Guest VLAN 4084; all disabled |
| `guest` | `TPAC_Guest` (5 GHz) | Disabled |
| `iot` | `TPAC_IoT` (2.4 GHz) | Hidden and disabled |

These are observed local configuration values, not evidence of successful configuration delivery to an AP.

## Not yet verified or implemented

- CAPWAP Discovery from a real TP-LINK AP
- DTLS handshake, AP adoption, session maintenance and configuration delivery
- AP client tracking and roaming in standalone mode
- Profile create/edit/duplicate/delete/import/export persistence through the web UI
- Firmware update and destructive AP actions through the web UI
- OpenWrt 25.12 runtime dependencies, package build, `procd` service and LuCI integration
- Authentication/authorization for remote web management

## Project layout

```text
standalone/
├── tpacd/
│   ├── __main__.py       # Standalone daemon entry point
│   ├── api.py            # Local read-only HTTP API + static files
│   ├── controller.py     # Upstream controller logic
│   └── ...               # CAPWAP/DTLS and related modules
└── web/
    ├── index.html
    ├── tpac-panel.js     # Original panel, adapted via shim
    └── tpac-adapter.js   # Read-only HA state compatibility layer
```

## Run locally (Fedora development)

Requires Python 3, `cryptography`, and a network interface with a reachable IPv4 address. From the repository root:

```bash
cd standalone
python3 -m venv .venv
./.venv/bin/python -m pip install cryptography
./.venv/bin/python -m tpacd \
  --interface wlp4s0 \
  --state-dir ./data \
  --debug
```

Replace `wlp4s0` with the actual interface. Ensure UDP 5246 is not already in use by another controller. The default HTTP listener is loopback-only.

Open [http://127.0.0.1:8081/](http://127.0.0.1:8081/) on the same machine. The UI and API share the same origin; a separate `python -m http.server` is not required.

Read the live state:

```bash
curl -sS http://127.0.0.1:8081/api/state | python3 -m json.tool
```

Expected top-level fields: `devices`, `profiles`, `left_at`, `stats`, `health`.

**Security:** The API currently has no authentication and may expose network configuration metadata. Keep `--api-host` at its default `127.0.0.1`; do not expose it to LAN/WAN or put it behind a public reverse proxy. Do not commit `standalone/data/`, certificates, private keys or Wi-Fi passwords.

## Next steps

1. Implement validated local ProfileStore write operations and test persistence without connecting real APs.
2. Integrate AP/client state and event updates into the standalone panel.
3. Verify CAPWAP Discovery, DTLS and adoption with a test AP.
4. Package Python dependencies and daemon lifecycle for OpenWrt 25.12, then implement LuCI.

## Development history

- `3e2bb3e` Initial standalone TPAC controller
- `3ec9524` Revise README for OpenWrt TPAC integration
- `605972f` Standalone TPAC web UI with read-only API

## License and attribution

Derived from [janlay/tpac](https://github.com/janlay/tpac). Retain upstream copyright notices and the GPL-3.0 license; see `LICENSE` and `standalone/LICENSE`.
