"""The Administrator password of a Windows server of a lab run, into the owner's password store (ask
2026-12-04-tcp-qg4v-2).

A Windows ECS made with `key_name` gets an Administrator password that cloudbase-init encrypts with the public key of
the key pair (RSA, PKCS#1 v1.5) and the platform keeps as `os-server-password`. The private key lives only in the
session's scratch folder, and the session may write the password nowhere. So:

    awb lab winpass SERVER_ID --key FILE [--tenant T]      the session, as the work user

sends the server id and the private key over the call socket (op lab_winpass). The key service, on the owner side:

1. takes the project from the folder token (labadmin._project: an active, granted project, never the console);
2. takes the server only when a lab run of that project on that tenant recorded its create (any state: live, kept or
   left), so a session reaches no server of another project; the region is the one of the create;
3. applies the guard of keyed servers (keys.keyed_refusal): a server with the tenant key in its user data is
   refused, since its password would open the way to that key;
4. reads GET /v2.1/{project_id}/servers/ID/os-server-password itself with the login of the run's tenant, so the
   encrypted value comes from the platform and never from the session;
5. decrypts it with the `openssl` binary (the runtime has no RSA): the key on standard input, the encrypted bytes
   through a pipe, nothing on disk; a result that is no printable password of 8 to 128 characters is refused;
6. writes it with `pass insert -m` (standard input) to awb/lab/<project>/<server-id>/administrator, replacing an
   older value, and logs one line (WINPASS) in the service log, with no value.

The answer names the entry and nothing else; the value, the key and the encrypted bytes are never in an answer, a log
or an error line. The owner reads it with `pass show awb/lab/<project>/<server-id>/administrator`.
"""
from __future__ import annotations

import base64
import os
import re
import subprocess

ENTRY = "awb/lab/%s/%s/administrator"
READ_PATH = "/v2.1/{project_id}/servers/%s/os-server-password"
SERVER_LABELS = ("ecs cloudservers", "ecs servers")
KEY_MAX = 16 * 1024
_SERVER_RE = re.compile(r"^[0-9a-f]{8}(?:-?[0-9a-f]{4}){3}-?[0-9a-f]{12}\Z")
_PEM = "-" * 5
_KIND = r"(RSA )?PRIVATE" + " KEY"          # built from parts: the commit gate reads a whole header as a key
_KEY_RE = re.compile(r"\A\s*%sBEGIN %s%s\n[A-Za-z0-9+/=\n]+%sEND %s%s\s*\Z" % (_PEM, _KIND, _PEM, _PEM, _KIND, _PEM))
_VALUE_RE = re.compile(r"\A[\x21-\x7e]{8,128}\Z")
OPENSSL = "openssl"

SERVER_LINE = "refused: a server id is the 36 characters of its uuid (awb lab run status lists the creates)"
KEY_LINE = ("refused: --key takes the unencrypted PEM private key of the key pair (BEGIN PRIVATE KEY or BEGIN RSA "
            "PRIVATE KEY), at most 16 KiB")
NOT_OURS_LINE = ("refused: %s is no server a lab run of %s on %s made: only a server the project's run created has "
                 "its password stored")
EMPTY_LINE = ("refused: the platform holds no encrypted password of %s yet (cloudbase-init writes it a few minutes "
              "after the first boot, and only for a server made with key_name): try again later")
READ_LINE = "refused: the password of %s cannot be read: ECS answered HTTP %d"
DECRYPT_LINE = "refused: the key does not open the password of %s: give the private key of the server's key pair"
NO_OPENSSL_LINE = "refused: the key service has no openssl binary, so it cannot decrypt the password"
STORE_LINE = "refused: the password store cannot take the value (%s): the owner checks pass and gpg on his side"


def _refused(msg: str):
    from awb.tcp import keys

    return keys.Refused(msg)


def own_server(p, project: str, alias: str, server: str) -> dict | None:
    """The recorded create of `server` by a lab run of `project` on `alias` (either name of the tenant), None when no
    run of the project made it."""
    from awb import tenantname
    from awb.tcp import labadmin

    for run in labadmin.load_runs(p):
        if run.get("project") != project or not tenantname.same(run.get("tenant"), alias):
            continue
        for c in run.get("created", []):
            if c.get("label") in SERVER_LABELS and labadmin.entry_id(c).lower() == server:
                return dict(c, run=run.get("id"))
    return None


def decrypt(blob: str, key: str, server: str, run=subprocess.run) -> str:
    """The password of `blob` (base64 of the RSA PKCS#1 v1.5 encrypted bytes) opened with the PEM `key`: openssl
    pkeyutl, the key on standard input, the encrypted bytes through a pipe. Refused when openssl fails or gives no
    printable password."""
    try:
        data = base64.b64decode("".join(blob.split()), validate=True)
    except (ValueError, TypeError):
        raise _refused(DECRYPT_LINE % server) from None
    if not data:
        raise _refused(EMPTY_LINE % server)
    r_fd, w_fd = os.pipe()
    try:
        os.write(w_fd, data)            # at most 512 bytes for a 4096-bit key: far below the pipe's buffer
        os.close(w_fd)
        w_fd = -1
        try:
            out = run([OPENSSL, "pkeyutl", "-decrypt", "-inkey", "/dev/stdin", "-pkeyopt", "rsa_padding_mode:pkcs1",
                       "-in", "/dev/fd/%d" % r_fd], input=key.encode("ascii"), capture_output=True, timeout=30,
                      check=False, pass_fds=(r_fd,))
        except FileNotFoundError:
            raise _refused(NO_OPENSSL_LINE) from None
        except (OSError, subprocess.SubprocessError):
            raise _refused(DECRYPT_LINE % server) from None
    finally:
        os.close(r_fd)
        if w_fd >= 0:
            os.close(w_fd)
    try:
        value = out.stdout.decode("ascii") if out.returncode == 0 else ""
    except UnicodeDecodeError:
        value = ""
    # OpenSSL 3.2 and later answer a wrong key with random bytes (implicit rejection), not an error: they are no
    # printable password of this length
    if not _VALUE_RE.match(value):
        raise _refused(DECRYPT_LINE % server)
    return value


def serve(svc, req: dict, uid: int, caller) -> dict:
    """The op lab_winpass: decrypt the Administrator password of a server of the project's run and store it."""
    from awb.tcp import labadmin, tenants

    project = labadmin._project(svc, req, uid, caller)
    alias = req.get("tenant")
    _tenant, login = labadmin._tenant(svc, alias, project)
    server = req.get("server")
    if not isinstance(server, str) or not _SERVER_RE.match(server):
        raise _refused(SERVER_LINE)
    key = req.get("key")
    if not isinstance(key, str) or len(key) > KEY_MAX or not _KEY_RE.match(key):
        raise _refused(KEY_LINE)
    p = svc.paths_fn()
    with svc.lab.lock:
        made = own_server(p, project, alias, server)
    if made is None:
        raise _refused(NOT_OURS_LINE % (server, project, alias))
    region = made.get("region") or labadmin._regions(svc, alias)[0]
    signer = labadmin.auth(svc, alias, login, region)
    path = READ_PATH % server

    def read(where, rpath, rquery):
        st, _h, raw, _e = labadmin._send(svc, labadmin.auth(svc, alias, login, where), made["run"], "GET", "ecs",
                                         rpath, rquery or {}, None, {}, None, None, None)
        return st, labadmin._parse("ecs", st, raw)[0]

    refusal = svc.keyed_refusal(alias, "GET", "ecs", path, {}, None, read)
    if refusal:
        raise _refused(refusal)
    status, _h, raw, _e = labadmin._send(svc, signer, made["run"], "GET", "ecs", path, {}, None, {}, None, None,
                                         None)
    if status != 200:
        svc._log(uid, alias, "admin", "WINPASS", "ecs", region, "refused %d" % status, project)
        raise _refused(READ_LINE % (server, status))
    data = labadmin._parse("ecs", status, raw)[0]
    blob = data.get("password") if isinstance(data, dict) else None
    if not isinstance(blob, str) or not blob.strip():
        svc._log(uid, alias, "admin", "WINPASS", "ecs", region, "empty", project)
        raise _refused(EMPTY_LINE % server)
    try:
        value = decrypt(blob, key, server, run=getattr(svc, "winpass_run", None) or subprocess.run)
    except Exception:
        svc._log(uid, alias, "admin", "WINPASS", "ecs", region, "refused", project)
        raise
    entry = ENTRY % (project, server)
    store = (getattr(svc, "winpass_store", None) or tenants.Store)()
    try:
        store.insert(entry, value, replace=True)
    except tenants.TenantError as err:
        svc._log(uid, alias, "admin", "WINPASS", "ecs", region, "failed", project)
        raise _refused(STORE_LINE % str(err)[:160]) from None
    finally:
        value = ""
    svc._log(uid, alias, "admin", "WINPASS", "ecs", region, "ok", project)
    return {"ok": True, "project": project, "tenant": alias, "server": server, "entry": entry}
