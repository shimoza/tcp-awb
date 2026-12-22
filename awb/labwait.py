"""`awb lab console NAME --until TEXT`: wait for a line on the serial console of a server of the open lab run.

The UX review of 2026-12-21 (fix 6) counted 64 hand-made sleeps in three days of project sessions; many were waits
for a guest to finish its first boot or a script ("sleep 90, read the console, sleep again"). This command reads the
console output of one server through the open run (POST ecs /v2.1/{project_id}/servers/{id}/action with
os-getConsoleOutput, the call a script sends itself) every --every seconds until a line holds TEXT, and prints one
line when the output grows. The run log gets one block when the wait ends, not one per read. Run it as a background
command for a long wait.

Exit 0: a line holds the text. 1: a line holds the --fail text. 3: the timeout passed. 2: usage, refused or no
answer.
"""
from __future__ import annotations

import re
import sys
import time

from awb import labclient

EVERY_DEFAULT, EVERY_MIN = 20.0, 5.0
TIMEOUT_DEFAULT, TIMEOUT_MAX = 900.0, 3600.0
LINES_DEFAULT, LINES_MAX = 400, 2000
EXIT_REACHED, EXIT_FAILED, EXIT_USAGE, EXIT_TIMEOUT = 0, 1, 2, 3
LINE_CUT = 160
_ID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class WaitError(Exception):
    pass


def shown(line: str) -> str:
    """One console line as it is printed and logged: every secret masked as a lab log takes it, cut to one line."""
    from awb import lablog

    return lablog.mask(labclient._safe_text(line.strip()))[:LINE_CUT].strip()


def find(text: str, word: str) -> str | None:
    """The last line of `text` that holds `word`, else None."""
    return next((line for line in reversed(text.splitlines()) if word in line), None)


def wait(read, until: str, fail: str | None, timeout: float, every: float, out=print, clock=time.monotonic,
         sleep=time.sleep) -> int:
    """Poll `read()` -> the console text until a line holds `until`; one line per change of the output."""
    start = clock()
    last = None
    while True:
        text = read()
        lines = [line for line in text.splitlines() if line.strip()]
        took = int(clock() - start)
        hit = find(text, until)
        bad = find(text, fail) if fail else None
        seen = (len(lines), lines[-1] if lines else "")
        if seen != last and hit is None and bad is None:
            out("%4ds  %d lines, last: %s" % (took, len(lines), shown(lines[-1]) if lines else "(none yet)"))
            last = seen
        if bad is not None:
            out("%4ds  %s" % (took, shown(bad)))
            out("awb lab console: the failure text showed after %d s" % took)
            return EXIT_FAILED
        if hit is not None:
            out("%4ds  %s" % (took, shown(hit)))
            out("awb lab console: reached after %d s" % took)
            return EXIT_REACHED
        if clock() - start + every > timeout:
            out("awb lab console: not reached in %d s (%d lines, last: %s); run it again or raise --timeout"
                % (int(timeout), len(lines), shown(lines[-1]) if lines else "(none yet)"))
            return EXIT_TIMEOUT
        sleep(every)


def _call(root, req: dict) -> tuple[int, object]:
    answer = labclient._request(dict(req), root)
    if not answer.get("ok"):
        raise WaitError(labclient._service_error(answer))
    return int(answer.get("status") or 0), answer.get("data")


def server_id(root, base: dict, name: str) -> str:
    """The id of the server `name` names: an id as it is, else the one server of the project with exactly that
    name (GET ecs /v1/{project_id}/cloudservers/detail, whose name filter also matches longer names)."""
    if _ID_RE.match(name):
        return name
    if not _NAME_RE.match(name):
        raise WaitError("a server is named by its id or by its name (letters, digits, dot, dash, underscore)")
    status, data = _call(root, dict(base, method="GET", path="/v1/{project_id}/cloudservers/detail",
                                    query={"name": name}, body=None))
    rows = data.get("servers") if isinstance(data, dict) and isinstance(data.get("servers"), list) else None
    if status != 200 or rows is None:
        raise WaitError("the servers could not be listed: HTTP %d" % status)
    ids = [str(s.get("id")) for s in rows if isinstance(s, dict) and s.get("name") == name
           and _ID_RE.match(str(s.get("id") or ""))]
    if len(ids) != 1:
        raise WaitError("%s on this tenant: give the id of the server" % (
            "no server has this name" if not ids else "%d servers have this name" % len(ids)))
    return ids[0]


def main(argv: list[str]) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb lab console",
                    description="Wait for a line on the serial console of a server of the open lab run instead of "
                                "a sleep loop. Exit 0 reached, 1 the --fail text, 3 timeout, 2 refused.")
    ap.add_argument("name", metavar="NAME", help="the name or the id of the server")
    ap.add_argument("--until", required=True, metavar="TEXT", help="the text a console line must hold")
    ap.add_argument("--fail", default=None, metavar="TEXT", help="stop with exit 1 when a line holds this")
    ap.add_argument("--tenant", default=None, help="default: the tenant of the one open run of this folder")
    ap.add_argument("--region", default=None)
    ap.add_argument("--lines", type=int, default=LINES_DEFAULT,
                    help="how many of the last console lines each read takes (default %d, at most %d)"
                         % (LINES_DEFAULT, LINES_MAX))
    ap.add_argument("--timeout", type=float, default=TIMEOUT_DEFAULT,
                    help="seconds, at most %d (default %d)" % (TIMEOUT_MAX, TIMEOUT_DEFAULT))
    ap.add_argument("--every", type=float, default=EVERY_DEFAULT,
                    help="seconds between reads, at least %d (default %d)" % (EVERY_MIN, EVERY_DEFAULT))
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE
    try:
        if not args.until.strip() or (args.fail is not None and not args.fail.strip()):
            raise WaitError("--until and --fail take a text that is not empty")
        timeout = min(max(float(args.timeout), 10.0), TIMEOUT_MAX)
        every = max(float(args.every), EVERY_MIN)
        length = min(max(int(args.lines), 10), LINES_MAX)
        root = labclient._root()
        tenant, run = labclient._pick(root, labclient._tenant_name(args.tenant), None)
        base = {"op": "lab_call", "tenant": tenant, "run": run, "project": labclient._code(root), "service": "ecs",
                "region": args.region, "headers": {}, "query": {}}
        sid = server_id(root, base, args.name)
        req = dict(base, method="POST", path="/v2.1/{project_id}/servers/%s/action" % sid,
                   body={"os-getConsoleOutput": {"length": length}})

        def read() -> str:
            status, data = _call(root, req)
            if status == 404:
                raise WaitError("the server is gone (HTTP 404)")
            output = data.get("output") if isinstance(data, dict) else None
            return output if 200 <= status < 300 and isinstance(output, str) else ""

        lines: list[str] = []

        def out(line):
            lines.append(line)
            labclient._print(line, flush=True)
        code = wait(read, args.until, args.fail, timeout, every, out=out)
        try:
            labclient.log(root, run, ["## %s wait console of %s for a line" % (labclient._stamp(), sid)] + lines[-2:])
        except (labclient.LabClientError, OSError):
            pass                # the wait is over and said so; a run log that cannot be written changes nothing
        return code
    except (WaitError, labclient.LabClientError, ValueError) as err:
        labclient._print("awb lab console: %s" % err, file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
