
import os
import sys
from pathlib import Path

def get_daemon_password():
    try:
        entries = Path("/proc/1/environ").read_bytes().split(b"\0")
    except OSError:
        return None

    for entry in entries:
        if entry.startswith(b"SEWA_DB_PASSWORD="):
            password = entry.split(b"=", 1)[1].decode()
            return password or None

    return None



def main():
    password = get_daemon_password()

    if not password:
        print("ERROR: Database password unavailable to cron", file=sys.stderr)
        return 1

    env = os.environ.copy()
    env["SEWA_DB_PASSWORD"] = password

    if "--check-db" in sys.argv:
        os.execve(
            sys.executable,
            [sys.executable, "/app/scripts/cron_db_check.py"],
            env,
        )

    os.execve(
        sys.executable,
        [sys.executable, "/app/scripts/deemed_approval.py"],
        env,
    )


if __name__ == "__main__":
    sys.exit(main())