"""Optional smoke test: real mock server and a forcibly killed crawler process.

Run from the repository root: python -m part2.tests.live_smoke
Uses an isolated temporary database and a temporary server on an available port.
"""

from contextlib import closing
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from part2.config import PART2_DIR
from part2.crawler.api_client import APIClient, RequestFailed
from part2.crawler.checkpoint import Checkpoint
from part2.database import initialize_database


def main():
    root = PART2_DIR.parent
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        db = folder / "live.db"
        with (folder / "server.log").open("w") as server_log, (folder / "worker.log").open("w") as worker_log:
            server = subprocess.Popen(
                [sys.executable, str(root / "Quick_Shelf" / "quickshelf_mock.py"), "--port", str(port)],
                stdout=server_log, stderr=server_log, creationflags=flags,
            )
            worker = None
            try:
                client = APIClient(base_url=f"http://127.0.0.1:{port}", max_attempts=1)
                for _ in range(100):
                    try:
                        client.get_health()
                        break
                    except RequestFailed:
                        if server.poll() is not None:
                            raise RuntimeError("Mock server exited")
                        time.sleep(0.05)
                else:
                    raise RuntimeError("Mock server did not start")
                stores, keywords = client.get_stores(), client.get_keywords()
                engine = initialize_database(db)
                try:
                    run_id = Checkpoint(engine).create_run(
                        client.base_url, "2026-11-05", "2026-11-06",
                        stores[:1], keywords[:1], {},
                    )
                finally:
                    engine.dispose()
                args = [sys.executable, "-m", "part2.main", "crawl", "--database", str(db),
                        "--base-url", client.base_url, "--resume", str(run_id)]
                worker = subprocess.Popen(args, cwd=root, stdout=worker_log,
                                          stderr=worker_log, creationflags=flags)
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    with closing(sqlite3.connect(db)) as conn:
                        saved = conn.execute(
                            "SELECT result_id, job_id, position, product_id FROM search_results ORDER BY result_id"
                        ).fetchall()
                    if saved:
                        worker.kill()
                        worker.wait(timeout=10)
                        break
                    if worker.poll() is not None:
                        raise RuntimeError("Crawler exited before kill checkpoint")
                    time.sleep(0.01)
                else:
                    raise RuntimeError("No accepted page within test deadline")
                completed = subprocess.run(args, cwd=root, capture_output=True,
                                           text=True, timeout=90, creationflags=flags)
                if completed.returncode:
                    raise RuntimeError(completed.stderr)
                with closing(sqlite3.connect(db)) as conn:
                    after = conn.execute(
                        "SELECT result_id, job_id, position, product_id FROM search_results ORDER BY result_id"
                    ).fetchall()
                    assert after[:len(saved)] == saved, "Saved observations changed"
                    assert conn.execute("SELECT count(*) FROM crawl_runs").fetchone()[0] == 1
                    assert conn.execute("SELECT count(*) FROM search_jobs WHERE status='completed'").fetchone()[0] == 2
                    assert conn.execute("SELECT count(*) FROM (SELECT job_id, position FROM search_results GROUP BY job_id, position HAVING count(*) > 1)").fetchone()[0] == 0
                    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
                print(json.dumps({"live_kill_restart": "passed", "rows_before_kill": len(saved),
                                  "rows_after_resume": len(after), "summary": json.loads(completed.stdout)}))
            finally:
                if worker is not None and worker.poll() is None:
                    worker.kill()
                    worker.wait(timeout=10)
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    main()
