# OpenWrt TPAC

Standalone Python TP-LINK Access Controller for OpenWrt, based on [janlay/tpac](https://github.com/janlay/tpac).

> **Development status: v0.2.0-dev (not a stable release).** The standalone daemon, validated local profile persistence API, and web UI have been tested on Fedora (including automated unit/HTTP tests). OpenWrt deployment and real AP control have **not** yet been verified.

## Goal

Run TPAC as an independent TP-LINK AP controller on OpenWrt, without Home Assistant or its APIs. The long-term goal is a `tpacd` service managed by `procd`, plus a native `luci-app-tpac` interface. The current browser UI is a standalone adaptation of the upstream panel, **not** a LuCI application.

## Verified progress

- Standalone Python entry point (`tpacd/__main__.py`) initializes the controller without Home Assistant.
- The controller starts and binds CAPWAP UDP **5246** on Fedora.
- Controller certificate initialization completes during startup.
- Local HTTP API at `127.0.0.1:8081` serves `/api/state` and validated profile write endpoints (`/api/profiles/set`, `/api/profiles/duplicate`, `/api/profiles/delete`, `/api/profiles/export`, `/api/profiles/import`).
- Original `tpac-panel.js` renders in a standalone browser page through `tpac-adapter.js`.
- The UI displays real profiles from `ProfileStore`, including SSID, band, VLAN, hidden and enabled fields.
- Profile create/edit/duplicate/delete/import/export operations are connected to validated local atomic persistence (`0o600`), preserving existing passwords and `enabled` flags when omitted on edit.
- Automated `unittest` suite (`standalone/tests/test_profiles.py`) verifies `ProfileStore` validation, persistence, restart behavior after deleting seeded profiles, import atomicity, and HTTP API security checks (cross-origin rejection, body size limit, invalid JSON).
- AP control actions (adopt, forget, reboot, factory reset, country, firmware update) are **not** connected yet.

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
- AP control actions (adopt, forget, reboot, factory reset, assign profiles, set country) and firmware update through the web UI
- OpenWrt 25.12 runtime dependencies, package build, `procd` service and LuCI integration
- Authentication/authorization for remote web management

## Project layout

```text
standalone/
├── tpacd/
│   ├── __main__.py       # Standalone daemon entry point
│   ├── api.py            # Local HTTP API + static files
│   ├── controller.py     # Upstream controller logic
│   └── ...               # CAPWAP/DTLS and related modules
├── tests/
│   └── test_profiles.py  # ProfileStore and HTTP API unit/integration tests
└── web/
    ├── index.html
    ├── tpac-panel.js     # Original panel, adapted via shim
    └── tpac-adapter.js   # HA state and profile service compatibility layer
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

Run automated tests (no real AP or UDP 5246 socket required):

```bash
./standalone/.venv/bin/python -m unittest discover -s standalone/tests -v
```

**Security:** The API currently has no authentication and may expose network configuration metadata (and `/api/profiles/export` returns cleartext Wi-Fi passwords). Keep `--api-host` at its default `127.0.0.1`; do not expose it to LAN/WAN or put it behind a public reverse proxy. The API rejects cross-origin `POST` requests with an unexpected `Origin` header, but that does not replace authentication. Do not commit `standalone/data/`, certificates, private keys or Wi-Fi passwords.

## Next steps

1. Integrate AP/client state and event updates into the standalone API and panel.
2. Verify CAPWAP Discovery, DTLS and adoption with a test AP.
3. Package Python dependencies and daemon lifecycle for OpenWrt 25.12, then implement LuCI.

## Development history

- `3e2bb3e` Initial standalone TPAC controller
- `3ec9524` Revise README for OpenWrt TPAC integration
- `605972f` Standalone TPAC web UI with read-only API
- `58484a1` Update README with standalone controller progress
- Validated local `ProfileStore` write API, atomic persistence, web adapter integration, and automated tests

## License and attribution

Derived from [janlay/tpac](https://github.com/janlay/tpac). Retain upstream copyright notices and the GPL-3.0 license; see `LICENSE` and `standalone/LICENSE`.
