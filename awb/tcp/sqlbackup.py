"""The SQL Server backup script of the recipe `sql-backup-obs` (dev ask 2026-11-28-tcp-j5sy-1): the user_data of a
small Linux ECS of a lab run that runs SQL Server 2022 in a container, fills a test database, backs it up with
BACKUP TO URL into the shared bucket `awb-sqlserver-lab` on OBS (the S3 interface), under a prefix of the project
code, and checks the backup with RESTORE VERIFYONLY.

SQL Server reads the key from a CREATE CREDENTIAL (SECRET = 'AK:SK', no field for a security token), so a key has to
reach the server. It is never the lab key of the tenant (S1 of REVIEW-SQLBACKUP-F5; the owner's word of 2026-11-28):
it is the key of the IAM user `awb-sqlserver` (role `sqlserver` in the key store, made by `awb tenant sqlserver`),
a user in no group with no IAM policy, which the bucket policy of `awb-sqlserver-lab` lets put, get, list and delete
objects of that bucket and nothing else. This text is a fixed template of the repository and holds only the two
references `{{secret:obs-ak}}` and `{{secret:obs-sk}}`. The run names the script and its parameters
(`server.user_data_script`, {"name": "sqlbackup", "params": {"bucket", "region", "key", "size_mb"}}), every
parameter is checked by its pattern here, the key service renders the text itself with `from_params`, checks that
the bucket is exactly BUCKET and the object key starts with the project code (awb/tcp/keys.py script_text), fills
the references with the sqlserver key and sends the result as base64 user_data that never comes back. No text of a
project is ever filled.

On the server the SQL with the key goes to sqlcmd on standard input, never on a command line or into a file; the
password of the sa login is drawn on the server and never leaves it. At the end the script drops the credential,
removes the container and the files of cloud-init that hold the user data (user-data.txt, the scripts, obj.pkl),
and puts `<key>.result.json` into the bucket last: result `verified` or `failed`, the reason, the sizes and the
durations. Every text it writes there has the key replaced by `[secret]`. What this cleanup cannot reach: the
metadata service of the platform answers the user data as long as the server lives, the blocks of the deleted files
stay on the disk until the server is deleted, and a script that is killed cleans nothing. So the key service guards
the server while it lives (keys.Service.keyed_refusal, S1 of REVIEW-SQLBACKUP-F5) and the recipe deletes the server
and its disk in its teardown.
Standard library only, on our side and on the server's (python3 of the image).
"""
from __future__ import annotations

import base64
import json
import re

BUCKET = "awb-sqlserver-lab"
"""The one bucket of the SQL Server tests on the lab tenant (eu-de, private, objects expire after 14 days); several
projects share it, each under the prefix of its code."""
FILL_ROLE = "sqlserver"
"""The role of the key store whose key the key service fills into this script (awb/tenant/ALIAS/sqlserver/ak|sk)."""
PARAMS = ("bucket", "region", "key", "size_mb")
"""The parameters a server create names for the script (`user_data_script` of awb/tcp/keys.py), all of them given."""

MAX_MB = 10240
"""The largest test database in MB: 10 GB keeps the run inside its time budget."""
IMAGE = "mcr.microsoft.com/mssql/server:2022-CU28-ubuntu-22.04"
IMAGE_ID = "sha256:548ecf4a83632020d95dfc744bac431f91e31458c2a785b61275941abae7c2bf"
IMAGE_IDS = (IMAGE_ID,
             "sha256:4525e3efac9f3e241cb003bb2ff2a82818b502f37e12049d788b1a9fa7e13b7f",
             "sha256:e10cd49443c94dbdcb7a050987db22ff4d8c87052ac53768abe1ed848d3fcef6")
"""What `docker image inspect --format {{.Id}}` may answer for that one image (dev ask 2026-11-29-tcp-j5sy-1): its
config digest (the classic image store), the digest of its OCI manifest (the containerd image store reports the
manifest, 4525e3...) or of its Docker v2 manifest; both manifests of the tag name the config IMAGE_ID (read from the
registry API on 2026-11-29)."""
"""S6 of REVIEW-SQLBACKUP-F5: the image is pinned. mcr answers the manifest of the tag but not the manifest by its
digest (404, checked against the registry API on 2026-11-28, dev ask 2026-11-28-tcp-j5sy-2), so `TAG@DIGEST` cannot
be pulled: the script pulls the tag and runs it only when the image id (the SHA-256 of its config, read from the
registry and checked on 2026-11-28) is IMAGE_ID."""
RESULT_SUFFIX = ".result.json"
WAIT_MINUTES = 15
"""How long the script waits for the SQL Server of the container to answer."""

_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{2,62}\Z")
_REGION_RE = re.compile(r"^eu-(de|nl)\Z")
_KEY_RE = re.compile(r"^(?!.*\.\.)(?!.*//)[A-Za-z0-9][A-Za-z0-9_./-]{0,118}\.bak\Z")
_SIZE_RE = re.compile(r"^[1-9][0-9]{0,4}\Z")


class BackupError(ValueError):
    """A value the backup script cannot be made from; the message names the value, never a key."""


def config_of(bucket: str, region: str, key: str, size_mb: str) -> dict:
    """The values the script runs on, checked."""
    if not isinstance(bucket, str) or not _BUCKET_RE.match(bucket):
        raise BackupError("the bucket name is not one the backup script takes")
    if not isinstance(region, str) or not _REGION_RE.match(region):
        raise BackupError("the region is not one the backup script takes")
    if not isinstance(key, str) or not _KEY_RE.match(key):
        raise BackupError("the object key is 1 to 120 letters, digits and _./- ending in .bak, no .. and no //")
    if not isinstance(size_mb, str) or not _SIZE_RE.match(size_mb) or not 1 <= int(size_mb) <= MAX_MB:
        raise BackupError("the database size is a whole number of MB from 1 to %d" % MAX_MB)
    return {"bucket": bucket, "region": region, "key": key, "size_mb": int(size_mb), "image": IMAGE,
            "image_id": IMAGE_ID, "image_ids": list(IMAGE_IDS),
            "result": key + RESULT_SUFFIX, "wait_minutes": WAIT_MINUTES,
            "endpoint": "obs.%s.otc.t-systems.com" % region}


def params_of(env: dict) -> dict:
    """The parameters of the script for the values of a lab run: the bucket is BUCKET, the object key is the
    project code, a slash and the recipe parameter `key`; `region` and `size_mb` are the recipe parameters."""
    for k in ("project", "region", "key", "size_mb"):
        if not env.get(k):
            raise BackupError("no value for %s" % k)
    return {"bucket": BUCKET, "region": str(env["region"]), "key": "%s/%s" % (env["project"], env["key"]),
            "size_mb": str(env["size_mb"])}


def from_params(params) -> str:
    """The script as plain text for the parameters of `server.user_data_script`: bucket, region, key and size_mb,
    each a text its pattern takes; no other parameter."""
    if (not isinstance(params, dict) or set(params) != set(PARAMS)
            or not all(isinstance(v, str) for v in params.values())):
        raise BackupError("the parameters are bucket, region, key and size_mb, each a text")
    return render(params["bucket"], params["region"], params["key"], params["size_mb"])


def render(bucket: str, region: str, key: str, size_mb: str) -> str:
    """The script as text: a python3 script that cloud-init runs at the first boot of the server."""
    cfg = config_of(bucket, region, key, size_mb)
    return SCRIPT.replace("@@CONFIG@@", json.dumps(json.dumps(cfg, sort_keys=True)))


def userdata_b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


SCRIPT = r'''#!/usr/bin/env python3
# awb SQL Server backup test: BACKUP TO URL into a lab bucket and RESTORE VERIFYONLY. The two references below are
# filled with the key of the tenant by the key service before the server is made.
import base64
import datetime
import email.utils
import glob
import hashlib
import hmac
import http.client
import json
import os
import secrets
import shutil
import subprocess
import time

CFG = json.loads(@@CONFIG@@)
LOG = "/var/log/awb-sql-backup.log"
NAME = "awb-mssql"
AK = "{{secret:obs-ak}}"
SK = "{{secret:obs-sk}}"


def _loose(value):
    """The key as a pattern that also takes another case and a line break or spaces between its characters."""
    import re
    return re.compile(r"\s*".join(re.escape(ch) for ch in value), re.IGNORECASE)


def scrub(text):
    """Any text that leaves the script: the key replaced, also in another case, broken over lines or in base64, at
    most 400 characters (S9 of REVIEW-SQLBACKUP-F5)."""
    text = str(text or "")
    for value in ("%s:%s" % (AK, SK), SK, AK):
        if not value or "{{" in value:
            continue
        for form in (value, base64.b64encode(value.encode()).decode().rstrip("=")):
            text = _loose(form).sub("[secret]", text)
    return text[:400]


def say(text):
    line = "AWB-SQL-BACKUP %s" % scrub(text)
    for path in ("/dev/console", LOG):
        try:
            with open(path, "a") as f:
                f.write(line + "\n")
        except OSError:
            pass


def run(argv, timeout=600, stdin=None, env=None):
    try:
        r = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, **(env or {})))
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, type(exc).__name__


def q(value):
    """A T-SQL string literal."""
    return "'%s'" % str(value).replace("'", "''")


def url():
    return "s3://%s/%s/%s" % (CFG["endpoint"], CFG["bucket"], CFG["key"])


def options(kind):
    return "%s = %s" % (kind, q(json.dumps({"s3": {"region": CFG["region"]}})))


def fill_sql():
    """The test database of size_mb MB: one row of 8000 bytes per page, 128 pages a MB."""
    return "\n".join([
        "SET NOCOUNT ON;",
        "IF DB_ID('awbtest') IS NULL CREATE DATABASE awbtest;",
        "GO",
        "USE awbtest;",
        "IF OBJECT_ID('dbo.fill') IS NULL CREATE TABLE dbo.fill (id int IDENTITY PRIMARY KEY, pad char(8000));",
        "DECLARE @left int = %d;" % (CFG["size_mb"] * 128),
        "WHILE @left > 0",
        "BEGIN",
        "  INSERT INTO dbo.fill (pad) SELECT TOP (CASE WHEN @left < 12800 THEN @left ELSE 12800 END) "
        "REPLICATE(CONVERT(char(36), NEWID()), 222) FROM sys.all_objects a CROSS JOIN sys.all_objects b;",
        "  SET @left = @left - 12800;",
        "END;",
        "GO",
    ]) + "\n"


def backup_sql(ak, sk):
    """The credential, the backup and the check. Sent on standard input only: it holds the key."""
    return "\n".join([
        "SET NOCOUNT ON;",
        "IF EXISTS (SELECT 1 FROM sys.credentials WHERE name = %s) DROP CREDENTIAL [%s];"
        % (q("s3://%s/%s" % (CFG["endpoint"], CFG["bucket"])), "s3://%s/%s" % (CFG["endpoint"], CFG["bucket"])),
        "CREATE CREDENTIAL [s3://%s/%s] WITH IDENTITY = 'S3 Access Key', SECRET = %s;"
        % (CFG["endpoint"], CFG["bucket"], q("%s:%s" % (ak, sk))),
        "GO",
        "BACKUP DATABASE awbtest TO URL = %s WITH FORMAT, INIT, COMPRESSION, MAXTRANSFERSIZE = 20971520, %s;"
        % (q(url()), options("BACKUP_OPTIONS")),
        "GO",
        "RESTORE VERIFYONLY FROM URL = %s WITH %s;" % (q(url()), options("RESTORE_OPTIONS")),
        "GO",
    ]) + "\n"


def drop_sql():
    return ("IF EXISTS (SELECT 1 FROM sys.credentials WHERE name = %s) DROP CREDENTIAL [s3://%s/%s];\nGO\n"
            % (q("s3://%s/%s" % (CFG["endpoint"], CFG["bucket"])), CFG["endpoint"], CFG["bucket"]))


def sqlcmd(text, password, timeout):
    """sqlcmd in the container; the SQL on standard input, the password in the environment, never in argv."""
    return run(["docker", "exec", "-i", "-e", "SQLCMDPASSWORD", NAME, "/opt/mssql-tools18/bin/sqlcmd", "-S",
                "localhost", "-U", "sa", "-C", "-b", "-i", "/dev/stdin"], timeout, stdin=text,
               env={"SQLCMDPASSWORD": password})


def put(key, data):
    """PUT one small object, signed the V2 way of OBS. Returns the HTTP status."""
    host = "%s.obs.%s.otc.t-systems.com" % (CFG["bucket"], CFG["region"])
    last = 0
    for attempt in range(4):
        date = email.utils.formatdate(usegmt=True)
        ctype = "application/json"
        text = "PUT\n\n%s\n%s\n/%s/%s" % (ctype, date, CFG["bucket"], key)
        sig = base64.b64encode(hmac.new(SK.encode(), text.encode(), hashlib.sha1).digest()).decode()
        conn = http.client.HTTPSConnection(host, timeout=120)
        try:
            conn.putrequest("PUT", "/" + key)
            conn.putheader("Host", host)
            conn.putheader("Date", date)
            conn.putheader("Content-Type", ctype)
            conn.putheader("Content-Length", str(len(data)))
            conn.putheader("Authorization", "OBS %s:%s" % (AK, sig))
            conn.endheaders()
            conn.send(data)
            r = conn.getresponse()
            r.read()
            last = r.status
            if 200 <= last < 300:
                return last
        except Exception:
            last = 0
        finally:
            conn.close()
        time.sleep(5 * (attempt + 1))
    return last


def size_of(key):
    """The size of an object of the bucket, read back with a GET of its first byte (Content-Range): the proof that
    the backup is there, signed the V2 way of OBS. None when it cannot be read."""
    host = "%s.obs.%s.otc.t-systems.com" % (CFG["bucket"], CFG["region"])
    date = email.utils.formatdate(usegmt=True)
    text = "GET\n\n\n%s\n/%s/%s" % (date, CFG["bucket"], key)
    sig = base64.b64encode(hmac.new(SK.encode(), text.encode(), hashlib.sha1).digest()).decode()
    conn = http.client.HTTPSConnection(host, timeout=120)
    try:
        conn.request("GET", "/" + key, headers={"Host": host, "Date": date, "Range": "bytes=0-0",
                                                "Authorization": "OBS %s:%s" % (AK, sig)})
        r = conn.getresponse()
        r.read()
        total = (r.getheader("Content-Range") or "").rpartition("/")[2]
        return int(total) if r.status in (200, 206) and total.isdigit() else None
    except Exception:
        return None
    finally:
        conn.close()


def password():
    """The sa password, drawn here: letters, digits and a sign, as the SQL Server rule wants."""
    return "Aa1!" + secrets.token_urlsafe(24).replace("-", "x").replace("_", "y")


DETAIL = {}
"""The output of the step that failed (its last 400 characters, scrubbed): a keyed server shows no console, so the
result says what the command printed (dev ask 2026-11-28-tcp-j5sy-2)."""


def failed(step, code, out):
    DETAIL["step"], DETAIL["exit"], DETAIL["output"] = step, code, scrub(str(out or "")[-400:])


APT = ["apt-get", "-o", "DPkg::Lock::Timeout=600", "-o", "Acquire::Retries=3"]
# At the first boot unattended-upgrades or apt-daily may hold the package lock: apt-get waits up to ten minutes for
# it instead of failing at once (dev ask 2026-11-28-tcp-j5sy-3). Never `cloud-init status --wait` here: cloud-init
# runs this script, so the wait would wait for itself and never end.


def docker_up(pw):
    if not shutil.which("docker"):
        quiet = {"DEBIAN_FRONTEND": "noninteractive"}
        code, out = run(APT + ["update"], 1500, env=quiet)
        if code != 0:
            failed("apt-get update", code, out)
        code, out = run(APT + ["install", "-y", "docker.io"], 2400, env=quiet)
        if code != 0:
            failed("apt-get install docker.io", code, out)
    code, out = run(["systemctl", "start", "docker"], 300)
    if code != 0 and not shutil.which("docker"):
        DETAIL.setdefault("step", "systemctl start docker")
        return "docker could not be installed (no package source reachable?)"
    code, out = run(["docker", "pull", CFG["image"]], 1800)
    if code != 0:
        failed("docker pull", code, out)
        return "the image %s could not be pulled (see detail)" % CFG["image"]
    code, out = run(["docker", "image", "inspect", "--format", "{{.Id}}", CFG["image"]], 120)
    if code != 0 or out.strip() not in CFG["image_ids"]:
        failed("docker image inspect", code, out)
        return "the image %s is not the pinned one %s (see detail)" % (CFG["image"], CFG["image_id"][:19])
    code, out = run(["docker", "run", "-d", "--name", NAME, "-e", "ACCEPT_EULA=Y", "-e", "MSSQL_SA_PASSWORD",
                     out.strip()], 300, env={"MSSQL_SA_PASSWORD": pw})
    if code != 0:
        failed("docker run", code, out)
        return "the container did not start (see detail)"
    end = time.time() + CFG["wait_minutes"] * 60
    while time.time() < end:
        if sqlcmd("SELECT 1;\nGO\n", pw, 60)[0] == 0:
            return ""
        time.sleep(10)
    return "SQL Server did not answer in %d minutes" % CFG["wait_minutes"]


def forget_user_data():
    """cloud-init's copies of the user data hold the filled key: removed at the end (the metadata service keeps its
    own until the server is deleted)."""
    for pattern in ("/var/lib/cloud/instance/user-data.txt*", "/var/lib/cloud/instances/*/user-data.txt*",
                    "/var/lib/cloud/instance/scripts/*", "/var/lib/cloud/instances/*/scripts/*",
                    "/var/lib/cloud/instance/obj.pkl", "/var/lib/cloud/instances/*/obj.pkl"):
        for path in glob.glob(pattern):
            try:
                os.unlink(path)
            except OSError:
                pass


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    result = {"result": "failed", "reason": "", "started": now(), "size_mb": CFG["size_mb"], "key": CFG["key"],
              "image": CFG["image"]}
    pw = password()
    up = False
    try:
        why = docker_up(pw)
        up = not why or why.startswith("SQL Server")
        if why:
            result["reason"] = why
            raise SystemExit
        t0 = time.time()
        code, out = sqlcmd(fill_sql(), pw, 3600)
        result["fill_seconds"] = int(time.time() - t0)
        if code != 0:
            result["reason"], result["sql"] = "the test database could not be filled", scrub(out)
            raise SystemExit
        t0 = time.time()
        code, out = sqlcmd(backup_sql(AK, SK), pw, 5400)
        result["backup_and_verify_seconds"] = int(time.time() - t0)
        result["sql"] = scrub(out)
        if code != 0:
            result["reason"] = "BACKUP TO URL or RESTORE VERIFYONLY failed (see sql)"
            raise SystemExit
        result["backup_bytes"] = size_of(CFG["key"])
        result["result"], result["reason"] = "verified", ""
    except SystemExit:
        pass
    except Exception as exc:
        result["reason"] = "error: %s" % type(exc).__name__
    finally:
        if up:
            if sqlcmd(drop_sql(), pw, 120)[0] != 0:
                result["credential"] = "not dropped (the container goes)"
            run(["docker", "rm", "-f", "-v", NAME], 300)
        forget_user_data()
        if DETAIL:
            result["detail"] = dict(DETAIL)
        result["ended"] = now()
        body = json.dumps({k: scrub(v) if isinstance(v, str) else
                           {a: scrub(b) if isinstance(b, str) else b for a, b in v.items()} if isinstance(v, dict)
                           else v for k, v in result.items()}, sort_keys=True, indent=1)
        try:
            put(CFG["result"], body.encode("utf-8"))
        except Exception:
            pass
        say("%s %s" % (result["result"], result["reason"]))


main()
'''
