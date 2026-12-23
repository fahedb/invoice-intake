"""Run the whole project on this computer: a private PostgreSQL in .dev/ and the API on port 8000.

    uv run python scripts/demo.py            stored answers for the sample files, no API key needed
    uv run python scripts/demo.py --claude   real extraction, needs Claude API credentials
"""

import os
import secrets
import socket
import subprocess
import sys
from pathlib import Path

import pgserver
import uvicorn

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / ".dev"
DATA = DEV / "postgres"
POSTGRES = Path(pgserver.__file__).parent / "pginstall" / "bin"  # the programs that pgserver ships


def postgres(program: str, *args: str) -> int:
    # The database keeps running after pg_ctl returns, so it must not hold on to our output.
    return subprocess.run([str(POSTGRES / program), "-D", str(DATA), *args], check=False,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


def start_database() -> str:
    if not (DATA / "PG_VERSION").exists() and postgres("initdb", "-U", "postgres", "-A", "trust", "-E", "UTF8"):
        raise SystemExit("The database could not be created.")
    # A forced close can leave the old database running but unusable. Its records stay.
    if (DATA / "postmaster.pid").exists():
        postgres("pg_ctl", "stop", "-m", "fast", "-w", "-t", "30")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    # The log stays outside the data folder: inside it, Windows blocks recovery after a crash.
    if postgres("pg_ctl", "start", "-w", "-t", "90", "-l", str(DEV / "postgres.log"),
                "-o", f"-h 127.0.0.1 -p {port}"):
        raise SystemExit(f"The database did not start. See {DEV / 'postgres.log'}")
    return f"postgresql://postgres@127.0.0.1:{port}/postgres"


def main() -> None:
    sys.path.insert(0, str(ROOT))
    DEV.mkdir(exist_ok=True)
    key_file = DEV / "api-key.txt"
    if not key_file.exists():
        key_file.write_text(secrets.token_urlsafe(24), encoding="utf-8")
    os.environ["DATABASE_URL"] = start_database()
    os.environ["INTAKE_API_KEY"] = key_file.read_text(encoding="utf-8").strip()
    os.environ["EXTRACTOR"] = "claude" if "--claude" in sys.argv else "demo"
    print("Review page: http://127.0.0.1:8000   (the access key is in .dev/api-key.txt)", flush=True)
    try:
        uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
    finally:
        postgres("pg_ctl", "stop", "-m", "fast", "-w", "-t", "30")


if __name__ == "__main__":
    main()
