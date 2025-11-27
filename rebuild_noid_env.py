#!/usr/bin/python3.6
"""
rebuild_noid_env.py

Python 3.6 version for Rocky Linux 8 using system Berkeley DB (bsddb3).

Rebuilds one or more Noid BerkeleyDB environments safely and deterministically.

Features:
  - Strict Btree version checking via `db_stat`
  - Prevents db_stat from running inside environment directory
  - Deletes only BDB region files (__db.*, log.*, lock)
  - Environment rebuild using DB_INIT_LOCK | DB_INIT_TXN | DB_INIT_MPOOL
  - Dry-run support
  - Color logging
  - Optional Apache (httpd) restart with automatic sudo
  - Fetches previously minted NOIDs using db_handle, returning (key, value) tuples
"""

import argparse
import logging
import os
import shutil
import subprocess
import sys
from datetime import datetime

from bsddb3 import db  # Rocky 8 system Berkeley DB module

BASE_DIR = "/usr/local/noid/noid-dbs"
logger = logging.getLogger(__name__)


# =============================================================================
# Exceptions
# =============================================================================


class BTreeCheckError(Exception):
    """Raised when db_stat fails or DB is not a valid Btree."""


# =============================================================================
# Color handling
# =============================================================================


def colors_enabled(mode):
    if mode == "yes":
        return True
    if mode == "no":
        return False
    return sys.stdout.isatty()


class Color:
    RESET = BOLD = ""
    DEBUG = INFO = WARNING = ERROR = DRYRUN = CMD = ""

    @classmethod
    def enable(cls):
        cls.RESET = "\033[0m"
        cls.BOLD = "\033[1m"
        cls.DEBUG = "\033[90m"
        cls.INFO = "\033[32m"
        cls.WARNING = "\033[33m"
        cls.ERROR = "\033[31m"
        cls.DRYRUN = "\033[35m"
        cls.CMD = "\033[34m"


class ColorFormatter(logging.Formatter):
    def format(self, record):
        color = ""
        reset = Color.RESET

        if record.levelno == logging.DEBUG:
            color = Color.DEBUG
        elif record.levelno == logging.INFO:
            color = Color.INFO
        elif record.levelno == logging.WARNING:
            color = Color.WARNING
        elif record.levelno == logging.ERROR:
            color = Color.ERROR

        record.msg = f"{color}{record.msg}{reset}"
        return super(ColorFormatter, self).format(record)


def setup_logging(quiet=False, debug=False, color_mode="auto"):
    if debug:
        level = logging.DEBUG
    elif quiet:
        level = logging.ERROR
    else:
        level = logging.INFO

    if colors_enabled(color_mode):
        Color.enable()

    handler = logging.StreamHandler()
    handler.setFormatter(ColorFormatter("[%(levelname)s] %(message)s"))
    logger.setLevel(level)
    logger.addHandler(handler)


# =============================================================================
# Helper functions
# =============================================================================


def run_cmd(cmd_list, dry_run=False):
    pretty = " ".join(cmd_list)
    logger.debug(f"{Color.CMD}[CMD]{Color.RESET} {pretty}")

    if dry_run:
        logger.info(
            f"{Color.DRYRUN}[DRYRUN]{Color.RESET} Not executing: {pretty}"
        )
        return 0

    return subprocess.call(cmd_list)


def delete_env_files(envdir, dry_run=False):
    """
    Delete ONLY Berkeley DB region files:
        __db.*
        log.*
        lock
    """
    for fname in os.listdir(envdir):
        delete = (
            fname.startswith("__db.")
            or fname.startswith("log.")
            or fname == "lock"
        )

        if delete:
            full = os.path.join(envdir, fname)
            if dry_run:
                logger.info(
                    f"{Color.DRYRUN}[DRYRUN]{Color.RESET} Would delete {full}"
                )
            else:
                logger.info(f"Deleting {full}")
                try:
                    os.unlink(full)
                except Exception as e:
                    logger.warning(f"Failed to delete {full}: {e}")


def check_btree_version(dbfile):
    logger.info("Checking Btree version...")

    envdir = os.path.dirname(dbfile)
    if os.path.abspath(os.getcwd()) == os.path.abspath(envdir):
        raise BTreeCheckError(
            f"Refusing to run db_stat inside environment directory: {envdir}"
        )

    try:
        out = subprocess.check_output(
            ["db_stat", "-d", dbfile],
            stderr=subprocess.STDOUT,
            universal_newlines=True,
        )
    except subprocess.CalledProcessError as e:
        raise BTreeCheckError(f"db_stat failed for {dbfile}:\n{e.output}")

    if "Btree version number" not in out:
        raise BTreeCheckError(f"Could not determine Btree version for {dbfile}")

    if "Btree version number" in out and "9" not in out:
        raise BTreeCheckError(f"{dbfile} is not Btree version 9")

    logger.info("Btree version is 9 (OK).")


# =============================================================================
# Fetch NOIDs (key, value tuples)
# =============================================================================


def fetch_existing_noids_from_db(db_handle, max_results=10):
    """
    Iterate over entries in an already-open DB handle (read-only) and return
    up to max_results (key, value) tuples for minted NOIDs.

    Skips the internal state key '0'.

    Args:
        db_handle: bsddb3 DB handle opened read-only
        max_results (int): Max number of NOIDs to return (default: 10)
    """

    cursor = db_handle.cursor()
    rec = cursor.first()

    noids = []
    while rec and len(noids) < max_results:
        key, val = rec
        key_s = key.decode()
        val_s = val.decode() if isinstance(val, bytes) else str(val)

        if key_s != "0":  # skip NOID state record
            noids.append((key_s, val_s))

        rec = cursor.next()

    cursor.close()
    return sorted(noids, key=lambda x: x[0])


# =============================================================================
# Environment recreation
# =============================================================================


def recreate_env(dbname, envdir, dry_run=False, max_noids=10):
    cwd_before = os.getcwd()
    os.chdir(BASE_DIR)

    logger.info(f"Changed to BASE_DIR: {BASE_DIR}")

    env_home_rel = f"{dbname}/NOID/"
    logger.info(f"Environment Home (relative): {env_home_rel}")

    dbfile = os.path.join(envdir, "noid.bdb")
    safekeep = os.path.join(envdir, "noid.bdb.safekeep")

    # Step 1: move aside
    if dry_run:
        logger.info(
            f"{Color.DRYRUN}[DRYRUN]{Color.RESET} Would move {dbfile} →"
            f" {safekeep}"
        )
    else:
        shutil.move(dbfile, safekeep)

    # Step 2: create environment
    if not dry_run:
        env = db.DBEnv()
        flags = (
            db.DB_CREATE | db.DB_INIT_LOCK | db.DB_INIT_TXN | db.DB_INIT_MPOOL
        )
        env.open(env_home_rel, flags | db.DB_CREATE)

    # Step 3: restore + read NOIDs
    if dry_run:
        logger.info(
            f"{Color.DRYRUN}[DRYRUN]{Color.RESET} Would restore {safekeep} →"
            f" {dbfile}"
        )
        os.chdir(cwd_before)
        return

    shutil.move(safekeep, dbfile)

    # Open DB read-only using same environment
    db_handle = db.DB(env)
    db_handle.open("noid.bdb", None, db.DB_BTREE, db.DB_RDONLY)

    # Fetch existing NOIDs (limit = max_noids)
    noids = fetch_existing_noids_from_db(db_handle, max_results=max_noids)
    logger.info(
        f"Found {len(noids)} previously minted NOIDs "
        f"(showing up to {max_noids})."
    )

    if logger.isEnabledFor(logging.DEBUG):
        for key, val in noids:
            logger.debug(f"NOID: {key}   VALUE: {val}")

    db_handle.close()
    env.close()

    os.chdir(cwd_before)
    logger.info("Environment successfully recreated.")


# =============================================================================
# Health check
# =============================================================================


def health_check(dbfile, dry_run=False):
    envdir = os.path.dirname(dbfile)

    if os.path.abspath(os.getcwd()) == os.path.abspath(envdir):
        logger.warning("Skipping db_stat inside environment directory.")
        return

    logger.info("Running db_stat -d")
    run_cmd(["db_stat", "-d", dbfile], dry_run)

    logger.info("Running db_stat -h -m")
    run_cmd(["db_stat", "-h", envdir, "-m"], dry_run)


# =============================================================================
# Main
# =============================================================================


def process_single_db(dbname, dry_run, max_noids):
    logger.info(f"{Color.BOLD}=== Processing DB: {dbname} ==={Color.RESET}")

    envdir = os.path.join(BASE_DIR, dbname, "NOID")
    dbfile = os.path.join(envdir, "noid.bdb")

    if not os.path.isdir(envdir):
        logger.error(f"Environment directory missing: {envdir}")
        return

    if not os.path.isfile(dbfile):
        logger.error(f"noid.bdb missing: {dbfile}")
        return

    try:
        check_btree_version(dbfile)
    except BTreeCheckError as exc:
        logger.error(f"Version check failed: {exc}")
        return

    timestamp = datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    backup = f"{dbfile}.bak.{timestamp}"

    if dry_run:
        logger.info(
            f"{Color.DRYRUN}[DRYRUN]{Color.RESET} Would back up {dbfile} →"
            f" {backup}"
        )
    else:
        shutil.copyfile(dbfile, backup)
        logger.info(f"Backup created: {backup}")

    logger.info("Deleting stale Berkeley DB region files...")
    delete_env_files(envdir, dry_run)

    logger.info("Recreating environment...")
    recreate_env(dbname, envdir, dry_run, max_noids)

    if not dry_run:
        logger.info("Performing health check...")
        health_check(dbfile, dry_run)

    logger.info(f"{Color.BOLD}=== Finished DB: {dbname} ==={Color.RESET}")


def main():
    parser = argparse.ArgumentParser(
        description="Rebuild one or more Noid BerkeleyDB environments safely."
    )

    parser.add_argument(
        "dbnames", nargs="+", help="Noid DB names under BASE_DIR"
    )

    verbosity = parser.add_mutually_exclusive_group()
    verbosity.add_argument(
        "--quiet", action="store_true", help="Only print errors"
    )
    verbosity.add_argument(
        "--debug", action="store_true", help="Enable debug output"
    )

    parser.add_argument(
        "--color",
        choices=["auto", "yes", "no"],
        default="auto",
        help="Color output",
    )

    parser.add_argument(
        "--dry-run", action="store_true", help="Simulate actions"
    )

    parser.add_argument(
        "--max-noids",
        type=int,
        default=10,
        help="Maximum number of NOIDs to display (default: 10)",
    )

    parser.add_argument(
        "--restart-apache",
        action="store_true",
        help="Restart Apache httpd service when done",
    )

    args = parser.parse_args()
    setup_logging(args.quiet, args.debug, args.color)

    for dbname in args.dbnames:
        process_single_db(dbname, args.dry_run, args.max_noids)

    logger.info("All requested DBs processed.")

    # Optional httpd restart
    if args.restart_apache:
        sudo_prefix = "" if os.geteuid() == 0 else "sudo "
        if args.dry_run:
            logger.info(
                f"{Color.DRYRUN}[DRYRUN]{Color.RESET} Would restart Apache: "
                f"{sudo_prefix}systemctl restart httpd"
            )
        else:
            cmd = ["systemctl", "restart", "httpd"]
            if os.geteuid() != 0:
                cmd.insert(0, "sudo")
            logger.info("Restarting Apache (httpd)...")
            run_cmd(cmd, False)


if __name__ == "__main__":
    main()
