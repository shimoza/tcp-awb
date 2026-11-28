"""The job scripts of awb winlab that both sides need: the session (awb/winlabsession.py) writes the status and the
stop script of a job and the path of its log, the lab broker (awb/tcp/winbroker.py) compares what a session sends after
the end of the window with the same text. One module both import at the top, so a change of a script restarts the
broker with the deploy (C-27 of the review of 2026-11-28). Standard library only."""
from __future__ import annotations

import json
import re

TASK_PATH = "\\awb-winlab\\"
_SEG = r"[^\\/:*?\"<>|%$`'~\x00-\x1f]+"
WINPATH_RE = re.compile(r"^[A-Za-z]:\\(?:%s\\)*%s$" % (_SEG, _SEG))
WINPATH_MAX = 240


def _ps(value: str) -> str:
    """A single-quoted PowerShell string."""
    return "'%s'" % value.replace("'", "''")


def _header(op: str, **args) -> str:
    """The first line of every script: a comment the logs and the fake of the tests read."""
    return "# awb-winlab " + json.dumps(dict(args, op=op), sort_keys=True, ensure_ascii=True)


def _job_dir(job: str) -> str:
    return "Join-Path $env:ProgramData %s" % _ps("awb-winlab\\jobs\\" + job)


def _task(job: str) -> str:
    return "-TaskName %s -TaskPath %s" % (_ps("awb-winlab-job-" + job), _ps(TASK_PATH))


def job_status_script(job: str) -> str:
    """Prints state=running, state=ended with exit=N, state=lost (no task runs and no exit code) or state=unknown."""
    return "\n".join([
        _header("job-status", job=job),
        "$awbDir = %s" % _job_dir(job),
        "$awbExit = Join-Path $awbDir 'exit.txt'",
        "$awbTask = Get-ScheduledTask %s -ErrorAction SilentlyContinue" % _task(job),
        "if (Test-Path -LiteralPath $awbExit) {",
        "    'state=ended'",
        "    'exit=' + (Get-Content -LiteralPath $awbExit -Raw).Trim()",
        "    if ($awbTask) { Unregister-ScheduledTask %s -Confirm:$false }" % _task(job),
        "} elseif ($awbTask -and ('Running', 'Queued') -contains [string]$awbTask.State) {",
        "    'state=running'",
        "} elseif ($awbTask -or (Test-Path -LiteralPath $awbDir)) {",
        "    'state=lost'",
        "} else {",
        "    'state=unknown'",
        "}",
    ]) + "\n"


def job_stop_script(job: str) -> str:
    """Stops the task, writes exit.txt `stopped` unless the job ended before, removes the task; prints the state."""
    return "\n".join([
        _header("job-stop", job=job),
        "$awbDir = %s" % _job_dir(job),
        "$awbExit = Join-Path $awbDir 'exit.txt'",
        "$awbTask = Get-ScheduledTask %s -ErrorAction SilentlyContinue" % _task(job),
        "if ($awbTask) { Stop-ScheduledTask %s }" % _task(job),
        "if ((Test-Path -LiteralPath $awbDir) -and -not (Test-Path -LiteralPath $awbExit)) {",
        "    Set-Content -LiteralPath $awbExit -Value 'stopped' -Encoding ascii",
        "}",
        "if ($awbTask) { Unregister-ScheduledTask %s -Confirm:$false }" % _task(job),
        "if (Test-Path -LiteralPath $awbExit) {",
        "    $awbCode = (Get-Content -LiteralPath $awbExit -Raw).Trim()",
        "    if ($awbCode -eq 'stopped') { 'state=stopped' } else { 'state=ended'; 'exit=' + $awbCode }",
        "} else {",
        "    'state=unknown'",
        "}",
    ]) + "\n"


def _job_winlog(path, job: str) -> bool:
    if not isinstance(path, str) or not WINPATH_RE.fullmatch(path):
        return False
    return (path.lower().endswith("\\awb-winlab\\jobs\\%s\\log.txt" % job)
            and len(path) <= WINPATH_MAX
            and all(part.strip(". ") and part == part.rstrip(". ") for part in path[3:].split("\\")))
