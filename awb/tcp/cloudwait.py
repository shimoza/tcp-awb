"""`awb cloud wait`: wait for one state of a cloud resource instead of a hand-made sleep loop.

The UX review of 2026-12-18 (presentations/ux-review-2026-12-18/REPORT.md, finding 1) counted 509 hand-made sleeps in
two weeks of project sessions: a session polled a status by itself, often until the 10-minute limit of its tool, and
lost the turn. This command polls one GET through the key service (role read, the same call as `awb cloud call GET`)
until a field holds one of the wanted values, until the resource is gone (404) or until a failure value shows, and
prints one line each time the value changes. Run it as a background command for a long wait.

With `--ready N` (or `all`) it counts what is ready in a Kubernetes answer instead of reading one field: the pods
or nodes of a list whose condition Ready is True, the ready replicas of a Deployment, StatefulSet or ReplicaSet, the
ready pods of a DaemonSet, the succeeded pods of a Job, the Active nodes of a CCE cluster. With `--cluster ID` the
GET goes to the Kubernetes API of a cluster of the open lab run (header X-Cluster-ID, through the run as every call
of its scripts): the UX review of 2026-12-21 (fix 6) counted 64 hand-made sleeps, most of them waits for pods
inside a cluster of the run, which a read of one resource field could not express.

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


READY_PHASES = frozenset({"Active", "Available"})
"""status.phase of an object that carries no Ready condition and is ready: a node of the CCE API (Active), a
PersistentVolume (Available)."""


def wanted_ready(spec) -> int | None:
    """--ready N as a count (at least 1), `all` as None."""
    text = str(spec).strip().lower()
    if text == "all":
        return None
    if not re.fullmatch(r"[0-9]{1,5}", text) or int(text) < 1:
        raise WaitError("--ready takes a count of at least 1 or the word all, for example --ready 3")
    return int(text)


def _number(value) -> int:
    return value if type(value) is int and value >= 0 else 0


def _one_ready(obj) -> tuple[int, int]:
    """(ready, wanted) of one Kubernetes object."""
    if not isinstance(obj, dict):
        return 0, 1
    spec = obj.get("spec") if isinstance(obj.get("spec"), dict) else {}
    status = obj.get("status") if isinstance(obj.get("status"), dict) else {}
    if "desiredNumberScheduled" in status or "numberReady" in status:
        return _number(status.get("numberReady")), _number(status.get("desiredNumberScheduled"))        # DaemonSet
    if "completions" in spec or "succeeded" in status:
        return _number(status.get("succeeded")), _number(spec.get("completions", 1))                    # Job
    if "replicas" in spec or "readyReplicas" in status:
        wanted = spec.get("replicas", status.get("replicas", 1))
        return _number(status.get("readyReplicas")), _number(wanted)       # Deployment, StatefulSet, ReplicaSet
    conditions = [c for c in status.get("conditions") or [] if isinstance(c, dict) and c.get("type") == "Ready"] \
        if isinstance(status.get("conditions"), list) else []
    if conditions:
        return (1 if str(conditions[0].get("status")) == "True" else 0), 1                             # Pod, Node
    return (1 if status.get("phase") in READY_PHASES else 0), 1


def ready_count(data) -> tuple[int, int]:
    """(ready, wanted) of a Kubernetes answer: the sum over the items of a list, or the one object."""
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        pairs = [_one_ready(item) for item in data["items"]]
        return sum(r for r, _w in pairs), sum(w for _r, w in pairs)
    return _one_ready(data)


def judge_ready(status: int, data, want: int | None, fail: tuple[str, set[str]] | None) -> tuple[str | None, str]:
    """`judge` for --ready: reached when `want` are ready, or with `all` (None) when everything wanted is ready and
    there is at least one."""
    if not 200 <= status < 300:
        return None, "HTTP %d" % status
    if fail and shown(pick(data, fail[0])) in fail[1]:
        return "failed", "%s=%s" % (fail[0], shown(pick(data, fail[0])))
    ready, total = ready_count(data)
    seen = "ready %d of %d" % (ready, total)
    if (want is None and total > 0 and ready >= total) or (want is not None and ready >= want):
        return "reached", seen
    return None, seen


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


NO_READY = object()


def wait(ask, until, gone: bool, fail, timeout: float, every: float, out=print, clock=time.monotonic,
         sleep=time.sleep, ready=NO_READY) -> int:
    """Poll `ask()` -> (status, data) until the condition holds; one line per change of what is seen. `ready` is
    the count of --ready (None for `all`); without it `until` or `gone` decides."""
    start = clock()
    last = None
    while True:
        status, data = ask()
        verdict, seen = judge(status, data, until, gone, fail) if ready is NO_READY else \
            judge_ready(status, data, ready, fail)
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


_CLUSTER_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
CLUSTER_HEADER = "X-Cluster-ID"


def _run_ask(args, cluster: str):
    """(ask, done) for --cluster: each read is a GET of the open lab run of this folder's project on the tenant,
    sent as the calls of its scripts are (op lab_call), with the cluster in its header. The run log gets one block
    when the wait ends (`done`), not one per read."""
    from awb import labclient
    from awb.tcp import cloud

    root = labclient._root()
    tenant, run = labclient._pick(root, labclient._tenant_name(args.tenant), None)
    headers = dict(cloud._header_pairs(args.header) if args.header else {})
    headers[CLUSTER_HEADER] = cluster
    req = {"op": "lab_call", "tenant": tenant, "run": run, "project": labclient._code(root), "method": "GET",
           "service": args.service, "path": args.path, "query": cloud._pairs(args.query), "body": None,
           "region": args.region, "headers": headers}

    def ask():
        answer = labclient._request(dict(req), root)
        if not answer.get("ok"):
            raise WaitError(labclient._service_error(answer))
        return int(answer.get("status") or 0), answer.get("data")

    def done(lines: list[str]) -> None:
        labclient.log(root, run, ["## %s wait GET %s %s (cluster %s)" % (labclient._stamp(), args.service, args.path,
                                                                        cluster)] + lines[-2:])
    return ask, done


def main(args) -> int:
    """The `awb cloud wait` subcommand: args carries service, path, tenant, region, query, header, project, scope,
    until, gone, ready, cluster, fail, timeout and every."""
    from awb import labclient, tenantname
    from awb.tcp import cloud, keys as _keys

    done = None
    try:
        given = [bool(args.until), bool(args.gone), getattr(args, "ready", None) is not None]
        if sum(given) != 1:
            raise WaitError("give one of --until FIELD=VALUE, --gone or --ready N")
        until = condition(args.until) if args.until else None
        ready = wanted_ready(args.ready) if given[2] else NO_READY
        fail = condition(args.fail) if args.fail else None
        timeout = min(max(float(args.timeout), 10.0), TIMEOUT_MAX)
        every = max(float(args.every), EVERY_MIN)
        cluster = getattr(args, "cluster", None)
        if cluster is not None and not _CLUSTER_RE.match(cluster):
            raise WaitError("--cluster takes the id of a CCE cluster of the open lab run (a UUID)")
        if cluster is not None:
            ask, done = _run_ask(args, cluster)
    except labclient.LabClientError as err:
        print("awb cloud wait: %s" % err, file=sys.stderr)
        return EXIT_USAGE
    except (WaitError, cloud.CloudError, tenantname.OldNameRefused, ValueError) as err:
        print("awb cloud wait: %s" % err, file=sys.stderr)
        return EXIT_USAGE
    if done is not None:
        lines: list[str] = []

        def out(line):
            lines.append(line)
            print(line, flush=True)
        try:
            code = wait(ask, until, bool(args.gone), fail, timeout, every, out=out, ready=ready)
        except (WaitError, labclient.LabClientError) as err:
            print("awb cloud wait: %s" % err, file=sys.stderr)
            return EXIT_USAGE
        try:
            done(lines)
        except (labclient.LabClientError, OSError):
            pass                # the wait is over and said so; a run log that cannot be written changes nothing
        return code
    try:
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
        return wait(ask, until, bool(args.gone), fail, timeout, every, out=lambda line: print(line, flush=True),
                    ready=ready)
    except (WaitError, _keys.KeysError) as err:
        print("awb cloud wait: %s" % err, file=sys.stderr)
        return EXIT_USAGE
