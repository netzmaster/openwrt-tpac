"""Standalone TPAC daemon entry point."""

import argparse
import logging
import signal
from pathlib import Path

from .certificate import ensure_certificate
from .const import AC_NAME, AC_FIRMWARE
from .controller import Controller


def main():
    parser = argparse.ArgumentParser(
        description="Standalone TP-LINK Access Controller"
    )

    parser.add_argument(
        "--interface",
        default="br-lan",
        help="Network interface connected to access points",
    )

    parser.add_argument(
        "--port",
        type=int,
        default=5246,
        help="CAPWAP UDP port",
    )

    parser.add_argument(
        "--state-dir",
        default="./data",
        help="Persistent state directory",
    )

    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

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

    def shutdown(signum, frame):
        logging.info("Stopping TPAC controller")
        controller.stop()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    logging.info(
        "Starting TPAC on interface %s, UDP %d",
        args.interface,
        args.port,
    )

    try:
        controller.serve_forever()
    finally:
        controller.stop()


if __name__ == "__main__":
    main()
