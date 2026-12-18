# OpenWrt TPAC

Standalone Python TP-LINK Access Controller.

Based on [janlay/tpac](https://github.com/janlay/tpac).

## Project Goal

Port TPAC to OpenWrt as a standalone access controller,
without Home Assistant dependencies.

Planned components:

- tpacd: Standalone Python CAPWAP/DTLS controller
- luci-app-tpac: OpenWrt LuCI management interface

## Current Status

Early development.

Implemented:

- Standalone Python entry point
- Controller initialization
- Certificate initialization
- UDP 5246 binding
- Existing CAPWAP/DTLS implementation retained

Not yet verified:

- CAPWAP Discovery
- DTLS handshake
- AP adoption
- SSID/VLAN configuration
- OpenWrt runtime compatibility

## Development

Requires Python 3 and cryptography.

```bash
python3 -m tpacd \
    --interface ifname \
    --state-dir ./data \
    --debug
#Replace ifname with the network interface connected to the AP network.
