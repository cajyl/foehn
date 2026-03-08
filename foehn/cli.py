"""CLI entry points for cbsend and cbreceive."""

from __future__ import annotations

import argparse
import logging
import sys


def send_main() -> None:
    parser = argparse.ArgumentParser(
        prog="cbsend",
        description="Send a file through Google Drive as an encrypted pipeline.",
    )
    parser.add_argument("file", help="Path to the file to send")
    parser.add_argument(
        "--passphrase", "-p", required=True, help="Encryption passphrase"
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=64,
        help="Chunk size in MB (default: 64)",
    )
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    from .sender import send_file

    try:
        transfer_id = send_file(
            args.file,
            args.passphrase,
            chunk_size=args.chunk_size * 1024 * 1024,
        )
        print(f"\nTransfer ID: {transfer_id}")
        print("Share this ID and the passphrase with the receiver.")
    except Exception as exc:
        logging.error("Send failed: %s", exc)
        sys.exit(1)


def receive_main() -> None:
    parser = argparse.ArgumentParser(
        prog="cbreceive",
        description="Receive a file transferred via Foehn.",
    )
    parser.add_argument("transfer_id", help="Transfer ID from the sender")
    parser.add_argument(
        "--passphrase", "-p", required=True, help="Decryption passphrase"
    )
    parser.add_argument(
        "--output", "-o", default=".", help="Output directory (default: .)"
    )
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    from .receiver import receive_file

    try:
        path = receive_file(args.transfer_id, args.passphrase, args.output)
        print(f"\nFile received: {path}")
    except Exception as exc:
        logging.error("Receive failed: %s", exc)
        sys.exit(1)
