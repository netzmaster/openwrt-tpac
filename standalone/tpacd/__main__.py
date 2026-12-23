"""Standalone TPAC daemon entry point."""

import argparse
import logging
import signal
from pathlib import Path

from .api import start_api
from .certificate import ensure_certificate
from .const import AC_NAME, AC_FIRMWARE
from .controller import Controller


def main():
    parser = argparse.ArgumentParser(
        description="Standalone TP-LINK Access Controller"
    )
    parser.add_argument(
        "--interface", default="br-lan",
        help="Network interface connected to access points",
    )
    parser.add_argument(
        "--port", type=int, default=5246,
        help="CAPWAP UDP port",
    )
    parser.add_argument(
        "--state-dir", default="./data",
        help="Persistent state directory",
    )
    parser.add_argument(
        "--api-host", default="127.0.0.1",
        help="Local HTTP API bind address (default: loopback only)",
    )
    parser.add_argument(
        "--api-port", type=int, default=8081,
        help="Local HTTP API port",
    )
    parser.add_argument(
        "--debug", action="store_true",
        help="Enable debug logging",
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 1 <= args.api_port <= 65535:
        parser.error("ports must be between 1 and 65535")

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    log = logging.getLogger("tpac.main")

    state_dir = Path(args.state_dir).resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    certificate, key = ensure_certificate(state_dir)

    controller = Controller(
        ac_name=AC_NAME,
        ac_firmware=AC_FIRMWARE,
        certificate=certificate,
        key=key,
        interface=args.interface,
        port=args.port,
        state_dir=state_dir,
    )

    api_server = None

    def shutdown(signum, frame):
        log.info("Received signal %s; stopping TPAC", signum)
        controller.stop()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    try:
        api_server = start_api(controller, host=args.api_host, port=args.api_port)
        log.info("Starting TPAC on interface %s, UDP %d", args.interface, args.port)
        controller.serve_forever()
    finally:
        if api_server is not None:
            api_server.shutdown()
            api_server.server_close()
        controller.stop()
        log.info("TPAC stopped")


if __name__ == "__main__":
    main()
