"""The project requests of the readers (owner side, 2026-12-09).

    sudo awb web requests list [--all]
    sudo awb web requests create ID [--kind query|project] [--tag TAG]...
    sudo awb web requests decline ID [--reason TEXT]

A reader of the main host cannot create a project (creation and the customers live on the owner host, T9 step 2):
the portal's "Request a project" stores a request in the gateway's state folder (`gateway.ProjectRequests`,
/var/lib/awb-web/project-requests.json). The owner page lists the open ones with Create and Decline; these commands
do the same from the terminal. `create` spawns the project without a customer as the work user, the way
`awb start` does (a project for a customer is created on the owner page, where the customer is chosen), and marks
the request `created tcp-xxxx`: the code joins the project list of the requesting login, which the gateway reads
on every request. `decline` marks it declined; a reason goes through the name and secret check first, since the
reader sees it. `list` shows the open requests (`--all` every one). AWB_WEB_REQUESTS points the commands at
another file, which needs no sudo (the tests use it). `list` ends with the forgotten passwords: who asked on the
sign-in page for a new one, with the command that sets it (`sudo awb web user reset LOGIN`).
"""
from __future__ import annotations

import os
from pathlib import Path

from awb.tcp.web.gateway import (FORGOT_NAME, REQUEST_KINDS, REQUEST_REASON_MAX, REQUESTS_NAME, PasswordRequests,
                                 ProjectRequests, RequestRefused, request_text)

REQUESTS = Path("/var/lib/awb-web") / REQUESTS_NAME


class Refused(Exception):
    """The command is refused; the text names the reason."""


def requests_path(environ: dict) -> Path:
    return Path(environ.get("AWB_WEB_REQUESTS") or REQUESTS)


def _line(row: dict) -> str:
    state = row.get("state", "?")
    if state == "created":
        state = "created " + row.get("code", "?")
    text = " ".join(str(row.get("goal", "")).split())
    notes = " ".join(str(row.get("notes", "")).split())
    return "%s  %s  %s  %s  %s: %s%s%s" % (
        row["id"], row.get("created", "?"), row["login"], row.get("kind", "?"), state, text,
        " | notes: " + notes if notes else "", " | reason: " + row["reason"] if row.get("reason") else "")


def password_lines(path: Path, environ: dict) -> list[str]:
    """The forgotten passwords next to the requests file, one line each with the command that ends it."""
    from types import SimpleNamespace

    from awb.tcp.web import users

    where = users.users_path(environ)
    try:
        known = users.load(where)["users"]
        auth = SimpleNamespace(accounts=lambda: (True, known), users_path=where)
        rows = PasswordRequests(path.with_name(FORGOT_NAME)).open(auth)
    except (OSError, ValueError, users.Refused):
        return ["the forgotten passwords could not be read"]
    return ["forgotten password: %s asked %s%s. Make sure it is the person, then: sudo awb web user reset %s" % (
        r["login"], r["last"], " (%d times)" % r["count"] if r["count"] > 1 else "", r["login"]) for r in rows]


def _spawn(kind: str, goal: str, tags: list[str]) -> str:
    """The new project's code: awb spawn as the work user through sudo -n, the way awb start spawns (its
    spawn_step, not imported here: awb.start would pull the import chain into the units that import this file)."""
    import shlex
    import subprocess

    from awb import config, projects

    argv = ["spawn", kind, "--goal", goal]
    for tag in tags:
        argv += ["--tag", tag]
    p = config.paths()
    try:
        before = {r.code for r in projects.load(p)}
        done = subprocess.run(projects.work_shell(subprocess.run) + ["awb " + shlex.join(argv)])
        if done.returncode != 0:
            raise Refused("awb spawn refused (exit %s): nothing was spawned" % done.returncode)
        new = [r.code for r in projects.load(p) if r.code not in before]
    except projects.ProjectError as err:
        raise Refused(str(err)) from None
    if len(new) != 1:
        raise Refused("the spawn ran but no one new project is in the register")
    return new[0]


def _check(texts: list[str]) -> str | None:
    """'name' or 'secret' when the one text screen refuses a text, None when it passes."""
    from awb import config
    from awb.tcp.web import create_api

    return create_api.text_check(config.paths(), texts)["found"]


def main(a, environ: dict, geteuid=os.geteuid, say=print, spawn=None, check=None) -> int:
    spawn, check = spawn or _spawn, check or _check
    path = requests_path(environ)
    if path == REQUESTS and geteuid() != 0:
        raise Refused("run it with sudo: sudo awb web requests %s" % a.action)
    store = ProjectRequests(path)
    try:
        if a.action == "list":
            rows = [r for r in reversed(store.rows()) if a.all or r.get("state") == "open"]
            if not rows:
                say("no %srequests" % ("" if a.all else "open "))
            for row in rows:
                say(_line(row))
            for line in password_lines(path, environ):
                say(line)
            return 0
        if not a.id:
            raise Refused("give the request id: awb web requests %s R-xxxxxx" % a.action)
        row = store.get(a.id)
        if row.get("state") != "open":
            raise Refused("%s is decided already: %s" % (a.id, row.get("state")))
        if a.action == "decline":
            reason = request_text(a.reason, REQUEST_REASON_MAX, "reason", lines=False)
            if reason:
                found = check([reason])
                if found:
                    raise Refused("the reason holds %s; write it without" % (
                        "a password, key or token" if found == "secret" else "a name or protected value"))
            store.decide(a.id, "declined", reason=reason)
            say("declined %s; %s sees it in the portal" % (a.id, row["login"]))
            return 0
        kind = a.kind or row.get("kind") or "project"
        if kind not in REQUEST_KINDS:
            raise Refused("the kind is query or project")
        store.begin(a.id)
        try:
            code = spawn(kind, row["goal"], list(a.tag or []))
            store.decide(a.id, "created", code=code)
        finally:
            store.end(a.id)
        say("created %s from %s; %s may open it now" % (code, a.id, row["login"]))
        return 0
    except RequestRefused as err:
        raise Refused(err.message.rstrip(".")) from None
