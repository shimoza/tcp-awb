"""The sanitised copies of an intake into input/ of the project's folder of the lab bucket (the owner's yes of
2026-12-09, docs/bucket-layout.md "input/").

`intake.run` calls `put_copies` after every intake that names its project, whatever the route: `awb import CODE` and
its timer `awb import --auto`, `awb bucket pull` and the take of the key service (`awb inbox take`). A session never
runs the intake, so it cannot skip the copy. Only the file ids of the copies the intake wrote go to the key service;
it reads each copy from the outbox itself (awb/tcp/keys_exchange.py `put_input_copy`), so no original and no held
file can go up. Inside the key service the put runs in its own process (`direct`); the owner's processes ask it on
the admin socket (op `lab_input_put`). A copy that cannot go up is counted and never undoes the intake.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import socket
from pathlib import Path

from awb.intake.engine import FILE_ID_RE

_DIRECT = contextvars.ContextVar("awb_input_copy_direct", default=None)


@contextlib.contextmanager
def direct(put):
    """Inside the key service: `put(project, customer, fid) -> answer` puts the copies of the intakes run in this
    context, without the admin socket."""
    token = _DIRECT.set(put)
    try:
        yield
    finally:
        _DIRECT.reset(token)


ADMIN_SOCKET_ENV = "AWB_KEYS_ADMIN"
"""The admin socket of the key service when it is set (awb/tcp/keys.py, awb/bucket.py hold the same name)."""
TIMEOUT = 60
ANSWER_MAX = 64 * 1024


def _socket_put(p):
    """The put through the admin socket of the key service of `p` (AWB_KEYS_ADMIN when it is set): the owner's
    processes. None for the work user, who never reaches the admin socket. One JSON line out, one back, as
    `bucket.KeyServiceClient` asks; written here so that the intake, which every unit imports, reaches no client
    module of the bucket (awb/deploy.py restarts what a module reaches)."""
    from awb import config, jsonlimit

    if config.is_work_user():
        return None
    env = os.environ.get(ADMIN_SOCKET_ENV)
    path = Path(env) if env else Path(p.vault) / "keys-admin.sock"

    def put(project: str, customer: str, fid: str) -> dict:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(TIMEOUT)
            s.connect(str(path))
            s.sendall(json.dumps({"op": "lab_input_put", "project": project, "customer": customer,
                                  "fid": fid}).encode("utf-8") + b"\n")
            buf = b""
            while b"\n" not in buf and len(buf) <= ANSWER_MAX:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk
        answer = jsonlimit.loads(buf.partition(b"\n")[0].decode("utf-8"))
        if not isinstance(answer, dict):
            raise ValueError("no answer of the key service")
        return answer

    return put


def put_copies(p, project: str | None, customer: str, outputs) -> dict:
    """Put the copies `outputs` of an intake of `project` (outbox files `F-XXXX.md`; the intake report is none) into
    input/. Returns the counts {"put", "archived", "failed"}; empty without a project or a copy."""
    fids = [Path(o).stem for o in outputs or () if Path(o).suffix == ".md" and FILE_ID_RE.fullmatch(Path(o).stem)]
    if not project or not fids:
        return {}
    counts = {"put": 0, "archived": 0, "failed": 0}
    put = _DIRECT.get() or _socket_put(p)
    if put is None:
        counts["failed"] = len(fids)
        return counts
    for n, fid in enumerate(fids):
        try:
            answer = put(project, customer, fid)
        except Exception:               # noqa: BLE001  the copy never undoes the intake
            # the key service is not there or locked: the other copies would fail the same way
            counts["failed"] += len(fids) - n
            break
        if isinstance(answer, dict) and answer.get("ok") and answer.get("state") == "put":
            counts["put"] += 1
            counts["archived"] += len(answer.get("archived") or ())
        else:
            counts["failed"] += 1
    return counts


def counts_text(counts: dict) -> str:
    """`2 put, 1 earlier copy moved to _archive/, 0 failed` for the import's summary line."""
    text = "%d put" % counts.get("put", 0)
    if counts.get("archived"):
        text += ", %d earlier cop%s moved to _archive/" % (counts["archived"], "y" if counts["archived"] == 1 else "ies")
    return text + ", %d failed" % counts.get("failed", 0)
