"""`awb cloud wait`: wait for one state of a cloud resource instead of a hand-made sleep loop.

The UX review of 2026-12-18 (presentations/ux-review-2026-12-18/REPORT.md, finding 1) counted 509 hand-made sleeps in
two weeks of project sessions: a session polled a status by itself, often until the 10-minute limit of its tool, and
lost the turn. This command polls one GET through the key service (role read, the same call as `awb cloud call GET`)
until a field holds one of the wanted values, until the resource is gone (404) or until a failure value shows, and
prints one line each time the value changes. Run it as a background command for a long wait.

Exit 0: the state is reached. 1: a --fail value showed. 3: the timeout passed. 2: usage, refused or no answer.
"""
from __future__ import annotations

import re
import sys
import time

EVERY_DEFAULT = 20.0
EVERY_MIN = 5.0
TIMEOUT_DEFAULT = 900.0
TIMEOUT_MAX = 3600.0
EXIT_REACHED, EXIT_FAILED, EXIT_USAGE, EXIT_TIMEOUT = 0, 1, 2, 3
_FIELD_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}(?:\.[A-Za-z0-9_-]{1,64}|\[\d{1,3}\]){0,8}$")


class WaitError(Exception):
    pass


def condition(spec: str) -> tuple[str, set[str]]:
    """FIELD=V1,V2 into (field, {values}); the field is a dotted path, an index as [0]."""
    field, sep, values = spec.partition("=")
    field = field.strip()
    wanted = {v.strip() for v in values.split(",") if v.strip()}
    if not sep or not _FIELD_RE.match(field) or not wanted:
        raise WaitError("a condition reads FIELD=VALUE[,VALUE], for example server.status=ACTIVE or "
                        "status.phase=Available")
    return field, wanted


def pick(data, field: str):
    """The value at a dotted path (server.status, items[0].status.phase); None when absent."""
    cur = data
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", field):
        if part.startswith("["):
            i = int(part[1:-1])
            cur = cur[i] if isinstance(cur, list) and i < len(cur) else None
        else:
            cur = cur.get(part) if isinstance(cur, dict) else None
        if cur is None:
            return None
    return cur


def shown(value) -> str:
    return "(absent)" if value is None else str(value)[:80]


def judge(status: int, data, until: tuple[str, set[str]] | None, gone: bool,
          fail: tuple[str, set[str]] | None) -> tuple[str | None, str]:
    """(verdict, what is seen) of one answer: verdict "reached", "failed" or None (go on)."""
    if gone:
        if status == 404:
            return "reached", "HTTP 404 (gone)"
        if fail and 200 <= status < 300 and shown(pick(data, fail[0])) in fail[1]:
            return "failed", "%s=%s" % (fail[0], shown(pick(data, fail[0])))
        return None, "HTTP %d%s" % (status, "" if not until else " %s=%s" % (until[0], shown(pick(data, until[0]))))
    if not 200 <= status < 300:
        return None, "HTTP %d" % status
    seen = "%s=%s" % (until[0], shown(pick(data, until[0])))
    if fail and shown(pick(data, fail[0])) in fail[1]:
        return "failed", "%s=%s" % (fail[0], shown(pick(data, fail[0])))
    if shown(pick(data, until[0])) in until[1]:
        return "reached", seen
    return None, seen


def wait(ask, until, gone: bool, fail, timeout: float, every: float, out=print, clock=time.monotonic,
         sleep=time.sleep) -> int:
    """Poll `ask()` -> (status, data) until the condition holds; one line per change of what is seen."""
    start = clock()
    last = None
    while True:
        status, data = ask()
        verdict, seen = judge(status, data, until, gone, fail)
        took = int(clock() - start)
        if seen != last or verdict:
            out("%4ds  %s" % (took, seen))
            last = seen
        if verdict == "reached":
            out("awb cloud wait: reached after %d s" % took)
            return EXIT_REACHED
        if verdict == "failed":
            out("awb cloud wait: the failure value showed after %d s" % took)
            return EXIT_FAILED
        if clock() - start + every > timeout:
            out("awb cloud wait: not reached in %d s (last: %s); run it again or raise --timeout" % (int(timeout), seen))
            return EXIT_TIMEOUT
        sleep(every)


def main(args) -> int:
    """The `awb cloud wait` subcommand: args carries service, path, tenant, region, query, header, project, scope,
    until, gone, fail, timeout and every."""
    from awb import tenantname
    from awb.tcp import cloud, keys as _keys

    try:
        if bool(args.until) == bool(args.gone):
            raise WaitError("give one of --until FIELD=VALUE or --gone")
        until = condition(args.until) if args.until else None
        fail = condition(args.fail) if args.fail else None
        timeout = min(max(float(args.timeout), 10.0), TIMEOUT_MAX)
        every = max(float(args.every), EVERY_MIN)
        tenant = tenantname.canonical(args.tenant)
        req = {"op": "call", "tenant": tenant, "role": "read", "method": "GET", "service": args.service,
               "path": args.path, "region": args.region, "query": cloud._pairs(args.query), "body": None,
               "project": cloud._project_code(args.project)}
        if args.scope:
            req["scope"] = args.scope
        if args.header:
            req["headers"] = cloud._header_pairs(args.header)
    except (WaitError, cloud.CloudError, tenantname.OldNameRefused, ValueError) as err:
        print("awb cloud wait: %s" % err, file=sys.stderr)
        return EXIT_USAGE

    def ask():
        answer = _keys.request(_keys.call_socket(), req)
        if not answer.get("ok"):
            raise WaitError(str(answer.get("refusal") or answer.get("error") or "refused"))
        return int(answer.get("status") or 0), answer.get("data")

    try:
        return wait(ask, until, bool(args.gone), fail, timeout, every, out=lambda line: print(line, flush=True))
    except (WaitError, _keys.KeysError) as err:
        print("awb cloud wait: %s" % err, file=sys.stderr)
        return EXIT_USAGE
