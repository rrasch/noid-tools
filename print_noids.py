#!/usr/bin/python3.6
"""
print_noids.py

Print all NOIDs stored inside a Noid BerkeleyDB database.

Compatible with:
  - Python 3.6
  - Rocky Linux / RHEL 8
  - bsddb3 (python36-bsddb3 package)

Usage:
    ./print_noids.py mydb
    ./print_noids.py mydb --max 20
"""

import argparse
import logging
import os
import sys

from bsddb3 import db  # system Berkeley DB

# Prevent BrokenPipeError when piping to less/head/etc
import signal

signal.signal(signal.SIGPIPE, signal.SIG_DFL)

BASE_DIR = "/usr/local/noid/noid-dbs"
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Color (optional)
# ---------------------------------------------------------------------------


def enable_colors():
    global RESET, BOLD, KEY, VALUE, ERROR
    RESET = "\033[0m"
    BOLD = "\033[1m"
    KEY = "\033[32m"  # green
    VALUE = "\033[36m"  # cyan
    ERROR = "\033[31m"  # red


# ---------------------------------------------------------------------------
# Read NOIDs
# ---------------------------------------------------------------------------


def fetch_noids(envdir, max_results=None):
    """
    Read all NOIDs from noid.bdb.
    Returns list of (key, value) tuples.
    """

    dbfile = os.path.join(envdir, "noid.bdb")
    if not os.path.isfile(dbfile):
        raise RuntimeError(f"No such DB file: {dbfile}")

    # Initialize environment
    env = db.DBEnv()
    env.open(envdir, db.DB_INIT_LOCK | db.DB_INIT_MPOOL | db.DB_INIT_TXN)

    # Open database read-only
    handle = db.DB(env)
    handle.open("noid.bdb", None, db.DB_BTREE, db.DB_RDONLY)

    cursor = handle.cursor()
    rec = cursor.first()

    results = []
    while rec:
        key, val = rec
        key_s = key.decode()
        val_s = val.decode() if isinstance(val, bytes) else str(val)

        if key_s != "0":  # skip internal state record
            results.append((key_s, val_s))

        if max_results and len(results) >= max_results:
            break

        rec = cursor.next()

    cursor.close()
    handle.close()
    env.close()

    return sorted(results, key=lambda x: x[0])


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description="Print NOIDs stored in a Noid BerkeleyDB database."
    )

    parser.add_argument(
        "dbname", help="Database name under /usr/local/noid/noid-dbs/"
    )
    parser.add_argument(
        "--max",
        type=int,
        default=None,
        help="Maximum number of NOIDs to print (default: unlimited)",
    )
    parser.add_argument(
        "--color",
        choices=["yes", "no", "auto"],
        default="auto",
        help="Enable/disable color output",
    )
    parser.add_argument(
        "--debug", action="store_true", help="Enable debug logging"
    )

    args = parser.parse_args()

    # Logging
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="[%(levelname)s] %(message)s",
    )

    # Colors
    global RESET, BOLD, KEY, VALUE, ERROR
    RESET = BOLD = KEY = VALUE = ERROR = ""
    if args.color == "yes" or (args.color == "auto" and sys.stdout.isatty()):
        enable_colors()

    # Build paths
    envdir = os.path.join(BASE_DIR, args.dbname, "NOID")
    dbfile = os.path.join(envdir, "noid.bdb")

    if not os.path.isdir(envdir):
        logger.error(f"{ERROR}No such environment directory:{RESET} {envdir}")
        sys.exit(1)

    if not os.path.isfile(dbfile):
        logger.error(f"{ERROR}Missing noid.bdb:{RESET} {dbfile}")
        sys.exit(1)

    # Read NOIDs
    try:
        noids = fetch_noids(envdir, max_results=args.max)
    except Exception as e:
        logger.error(f"{ERROR}Error reading NOIDs:{RESET} {e}")
        sys.exit(1)

    if not noids:
        print("No NOIDs found.")
        return

    # Print NOIDs
    for key, val in noids:
        print(f"{KEY}{key}{RESET}  {VALUE}{val}{RESET}")

    print(f"\nPrinted {len(noids)} NOIDs.")


if __name__ == "__main__":
    main()
