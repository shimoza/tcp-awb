"""The refresh of what the Workbench knows about T Cloud Public (TCP): scripts per part and a report each run,
instead of one long prompt (phase 7, R-12, R-80, R-82, section 6 of the design).

    awb refresh [--part P]... [--no-update] [--max-state-age DAYS]
    awb refresh apply RESULTS.jsonl [--plants PLANTS.json]
    awb refresh weekly

Parts, in this order:
- mirrors: the service description and the documentation mirror brought up to date (owner side, unless
  --no-update); a new revision of the service description requests a recheck of every contract entry, and a page of
  the docs mirror whose digest changed in this run (mirror.sync_repo compares the trees before and after) requests a
  recheck of every entry whose source names it (`cited_pages`: REPO/PATH, or a path after it in the same line).
- release-notes: the release notes of T Cloud Public brought up to date (awb mirror rn, owner side, unless
  --no-update) and every note first seen since the last refresh read against the knowledge base and the services:
  "recheck: KB-XXXX (release note DATE SERVICE)" for each active entry that names the note's service and shares at
  least two topic words (title or first paragraph of the note against statement and tags; stop and generic words and
  the service names do not count), most shared words first, 15 per note and then "and N more" (--all lists every
  match); a note dated after today is listed in its own block "announced" with its date; "new service?" for a
  service that rules/services.tsv does not know. No entry is changed; the lines are listed (also in
  release-notes.txt next to the report) and every matched entry, not only the 15 shown, gets a recheck request in
  <shared>/recheck/requested.tsv (an announced note from its own date), which the weekly read tier takes as due. The first run, without a day to compare with, reads the
  notes dated in the last 30 days. The day of a run that updated goes to <shared>/refresh/release-notes.json.
- prices: a snapshot of every region, unless there is one of today, and every value changed since the one before.
- knowledge: the expired entries of the knowledge base and the ones with an open request or an unsettled last check
  (a fact without a time expiry reaches the list only so), each with the way it can be checked again, which follows
  from its grade and scope, with the tier of its check block ("no block" without one) and the block itself. An entry
  whose block a recheck run takes (tier read or write, needs none) names `awb kb recheck-run` and is that run's
  work; every other expired entry, first of all one without a block, counts as overdue. They go to worklist.jsonl;
  the expiry classes and the reasons decide what is re-checked, nothing else is re-read. Every question file in
  <kb>/bench/ is run (awb kb bench), so each report carries the retrieval numbers.
- wipe: the red-team pack of wipe mode (calibration/redteam/wipe/) through the installed intake, rules and lists,
  the same intake.run as awb import, on the pack's invented texts only and in throw-away Workbenches. The pack's
  selfcheck runs first: when its planted leak comes out clean, nothing is recorded and the part ends in an error.
  The counts (cases, leaks, losses, by case module) go into the report and as one line into
  <shared>/refresh/wipe.tsv with the release; more leaks or more losses than the last line is overdue.
- projects: active projects whose STATE.md is older than --max-state-age days (14), with their open items.
- packages: `awb solutions status` of every solution package of <shared>/packages.tsv, live prices included, one
  line each; a stale package is overdue (Q-0019).
- defaults: the pointers the Workbench carries still point somewhere: every command the work rules and
  COMMANDS.md name exists, every knowledge id the code and the rules cite exists and is not retired, and every
  contract entry that cites revisions of the service description cites the current one among them.

A request is a line `ID<TAB>DATE<TAB>REASON` of <shared>/recheck/requested.tsv (awb/tcp/recheck.py `request`), the
reason starting with "release note", "service description" or "docs mirror"; one already there is not written again.
The report ends with the requests of the run by reason.

`awb refresh weekly` is the run of the owner's timer awb-refresh-weekly.timer (Saturday 17:00 UTC, two hours before
the read tier): every part with the update; a part in error or a run that broke off is the item "refresh: weekly run
failed" of `awb owner status` (awb/ownerwait.py) until a run goes through.

The report goes to <shared>/refresh/<date>/REPORT.md with worklist.jsonl next to it; a run of some parts writes
REPORT-<parts>.md instead, so it never overwrites the full report of the day. Exit 0 when nothing is overdue, 1
when something is, 2 on an error.

`apply` records the results of a re-check, one JSON line per entry: {"id", "verdict", "grade", "source",
"tried", "statement", "why", "checked", "batch"}. confirmed: `kb recheck` (grade, source, date and, for a
negative, the tried texts of the new check). changed: `kb amend` with the corrected statement, then `kb recheck`.
refuted: `kb retire` with the reason, and the corrected fact as a new entry when a statement is given.
unchecked: nothing changes; the reason goes to the output. Every write goes through the checks of the knowledge
base. The agents that produce the results read workflows/refresh-brief.md (first check) and
workflows/refresh-verify.md (second check); COMMANDS.md says how a re-check is run. With --plants, a file of planted false facts ({"PLANT-1": "batch-01", ...}): a batch that confirmed one of
its planted facts is not applied at all, because its checker has shown that it cannot fail.
"""
from __future__ import annotations

import contextlib
import datetime
import fcntl
import io
import json
import os
import re
import secrets
import shutil
import stat
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import awb
from awb import codes, config, jobs, kb, offered, oserr, projects, safefile
from awb.tcp import board, dataset, mirror, price, recheck
from awb import jsonlimit

PARTS = ("mirrors", "release-notes", "prices", "knowledge", "wipe", "projects", "packages", "defaults", "dataset")
VERDICTS = ("confirmed", "changed", "refuted", "unchecked")
MAX_STATE_AGE = 14
RN_FIRST_DAYS = 30
# tags of the release-notes page that name no service
RN_NOT_SERVICES = {"news for users"}
RN_LIMIT = 15                 # entries listed per note unless --all
RN_SHARED = 2                 # topic words an entry shares with a note to be listed
# words that make no topic: stop words and words every note has
RN_STOP = set("""a an and are as at be by can for from has have in into is it its of on or that the their this to
with will you your all also any more most new now not only other out over than then there these those up use used
using via was were when which who service services cloud support supports supported available availability
announce announced announcement release released general generally offer offered offers add added adds introduce
introduced introduces provide provides provided enable enables enabled allow allows allowed update updates updated
feature features""".split())
_KB_ID_RE = codes.KB_RE
_AWB_CMD_RE = re.compile(r"`awb ([a-z][a-z-]*)")
_REVISION_RE = re.compile(r"\b(?:revision|revised|Rev\.?)\s+(\d{2})\.(\d{2})\.(\d{4})\b", re.I)


MAX_INPUT = 8 << 20
LOCK_WAIT = 30.0


@contextlib.contextmanager
def _directory(path: Path, *, create: bool = False):
    """Walk without following links, and keep the directory open during I/O."""
    path = Path(path)
    if ".." in path.parts or "\0" in str(path):
        raise kb.KBError("unsafe refresh path")
    path = path.absolute()
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for name in path.parts[1:]:
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                else:
                    _like_parent(fd, name, folder=True)
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _like_parent(parent: int, name: str, *, folder: bool = False) -> int:
    """The mode a new entry NAME of the open folder PARENT gets, and for a new folder sets it: private (600, 700)
    under a private folder, and under a folder its group may enter (the shared side: <shared>/refresh,
    <shared>/prices) the group of that folder with its read bits (640; 750 or 2750). The review of 2026-11-19 made
    every write private, and from 2026-11-21 on the weekly refresh as the owner left wipe.tsv, the day folders and
    the price snapshots where the work user could not read them: the board said "wipe: not measured yet"."""
    st = os.fstat(parent)
    if not st.st_mode & stat.S_IXGRP:
        return 0o700 if folder else 0o600
    mode = (0o750 | (st.st_mode & stat.S_ISGID)) if folder else 0o640
    if folder:
        try:
            os.chown(name, -1, st.st_gid, dir_fd=parent, follow_symlinks=False)
            os.chmod(name, mode, dir_fd=parent)
        except OSError:
            pass          # not a member of that group: the folder stays private
    return mode


def _read(path: Path) -> str:
    path = Path(path)
    with _directory(path.parent) as parent:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_INPUT:
                raise kb.KBError("refresh input must be a bounded regular file")
            with os.fdopen(fd, "rb", closefd=False) as fh:
                data = fh.read(MAX_INPUT + 1)
            if len(data) > MAX_INPUT:
                raise kb.KBError("refresh input is too large")
        finally:
            os.close(fd)
    return data.decode("utf-8")


def _write(path: Path, text: str) -> None:
    """Publish one complete file, preserving the old file on failure: private under a private folder, readable by
    the group of a folder that group may enter (_like_parent)."""
    with _directory(path.parent, create=True) as parent:
        try:
            st = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            st = None
        if st is not None and (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1):
            raise kb.KBError("refresh output must be a regular file with one link")
        name = ".refresh-%s.tmp" % secrets.token_hex(12)
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                mode = _like_parent(parent, name)
                try:
                    if mode != 0o600:
                        os.fchown(fh.fileno(), -1, os.fstat(parent).st_gid)
                except OSError:
                    mode = 0o600          # not a member of the folder's group: private, as before
                os.fchmod(fh.fileno(), mode)
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(name, path.name, src_dir_fd=parent, dst_dir_fd=parent)
        finally:
            try:
                os.unlink(name, dir_fd=parent)
            except FileNotFoundError:
                pass


@contextlib.contextmanager
def _locked(folder: Path, name: str):
    with _directory(folder, create=True) as parent:
        fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise kb.KBError("unsafe refresh lock")
            deadline = time.monotonic() + LOCK_WAIT
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise kb.KBError("another refresh is still running") from None
                    time.sleep(0.05)
            yield
        finally:
            os.close(fd)


def _public(text: str, *, allow: tuple[str, ...] = ()) -> str:
    """Leave a text unchanged; withhold the whole value only when it is longer than MAX_INPUT or holds a control
    character. No content check: a name, a secret shaped value or an address is written as it stands (B-089);
    `allow` is kept as an ignored argument."""
    if len(text) <= MAX_INPUT and not any(ord(c) < 32 and c not in "\n\t" for c in text):
        return text
    return "[withheld]"


def _finish(part: Part) -> Part:
    part.lines = [_public(line) for line in part.lines]
    if part.error:
        part.error = _public(part.error)
    return part


def _public_json(value) -> None:
    # Check the size of the JSON and of the decoded values, including escaped text.
    def strings(item):
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            for key, child in item.items():
                yield from strings(key)
                yield from strings(child)
        elif isinstance(item, (list, tuple)):
            for child in item:
                yield from strings(child)

    for text in (json.dumps(value, ensure_ascii=False), "\n".join(strings(value))):
        # the size only: control characters in a public value are cleaned where it becomes a line, not refused
        if len(text) > MAX_INPUT:
            raise kb.KBError("refresh data withheld by the size limit")


@dataclass
class Part:
    name: str
    lines: list[str] = field(default_factory=list)
    overdue: int = 0
    error: str = ""
    requested: dict = field(default_factory=dict)    # recheck requests written, by kind (recheck.REQUEST_KINDS)


# --------------------------------------------------------------------------- recheck requests

_RN_LINE_RE = re.compile(r"^recheck: (" + codes.KB + r") \(release note (\d{4}-\d{2}-\d{2}) (.+)\)$")
_PAGE_RE = re.compile(r"[A-Za-z0-9_.{}-]+(?:/[A-Za-z0-9_.{}-]+)+\.(?:rst|md|txt|ya?ml|json)\b")


def _request(part: Part, rows: list[tuple[str, object, str]]) -> None:
    """Write the requests of a part to requested.tsv (recheck.request) and count the new ones by kind."""
    if not rows:
        return
    for kid, day, reason in rows:
        if not codes.KB_RE.fullmatch(kid) or any(c in reason for c in "\r\n\t"):
            raise kb.KBError("invalid recheck request")
        _public_json(reason)
    try:
        written = recheck.request(rows)
    except recheck.SharedModeError as exc:
        # one clear line in the report instead of "the part could not be completed" (the refresh of 2026-11-14)
        part.error = "recheck requests not written: %s" % exc
        return
    kinds: dict[str, int] = {}
    for _, _, reason in rows:
        k = recheck.request_kind(reason)
        kinds[k] = kinds.get(k, 0) + 1
    part.lines.append("recheck requested: %d entry line(s), %d new in %s" % (len(rows), written,
                                                                        "/".join(recheck.REQUESTED_TSV)))
    for k, n in kinds.items():
        part.requested[k] = part.requested.get(k, 0) + n


def cited_pages(source: str, repos: set[str]) -> set[str]:
    """The pages of the docs mirror a source line names, as REPO/PATH: only a source that names the docs mirror; a
    path whose first part is not a repository of the mirror belongs to the repository named before it in the line
    ("docs mirror: kms/api-ref/a.rst and umn/b.rst")."""
    if not dataset._MIRROR_SOURCE_RE.search(source):
        return set()
    out, last = set(), ""
    for m in _PAGE_RE.finditer(source):
        path = m.group(0)
        first = path.split("/", 1)[0]
        if first in repos:
            out.add(path)
            last = first
        elif last:
            out.add("%s/%s" % (last, path))
    return out


def docs_requests(entries: list[kb.Entry], changed: dict, repos: set[str], today: datetime.date
                  ) -> list[tuple[str, datetime.date, str]]:
    """(id, today, "docs mirror REPO/PATH") for each active entry whose source names a page that changed. A
    repository whose tree could not be listed (None) counts every page of it as changed."""
    pages = {"%s/%s" % (r, x) for r, paths in changed.items() if paths for x in paths}
    whole = {r for r, paths in changed.items() if paths is None}
    out = []
    for e in entries:
        if e.is_retired:
            continue
        for page in sorted(cited_pages(e.source, repos | set(changed))):
            if page in pages or page.split("/", 1)[0] in whole:
                out.append((e.id, today, "docs mirror %s" % page))
                break
    return out


DOC_STOP = set("""api ref reference umn doc docs source index rst user guide overview introduction static images
image general common appendix change history faq faqs what how""".split())
"""Words of a path or a title of the docs that say nothing about the topic of a page."""
DOC_HEAD = 2048               # bytes read of a changed page for its title
DOC_PAGES = 5000              # changed pages read per run for their topic; the pages past it are named in the report


def repo_services(repo: str, catalog: offered.Catalog) -> list[offered.Service]:
    """The services of the catalogue a repository of the docs organisation documents, by its name
    ("elastic-cloud-server"); a name with an addition ("identity-access-management-5",
    "distributed-message-service-rocketmq") by its longest beginning of two words or more that names a service."""
    words = [w for w in re.split(r"[-_]+", repo) if w]
    for n in range(len(words), 1 if len(words) > 1 else 0, -1):
        found = catalog.find(" ".join(words[:n]))
        if found:
            return found
    return []


def page_topic(folder: Path | None, repo: str, path: str, names: set[str]) -> set[str]:
    """The topic words of a page of the docs mirror: its file name, the folder it lies in and its title, without the
    words of the service names and the words every docs path carries (DOC_STOP). The body is left out on purpose: on
    the live base of 2026-12-06 a first paragraph or a table made one page share two words with a quarter of the
    facts of its service. A page that cannot be read gives the words of its path alone."""
    text = ""
    if folder is not None:
        try:
            text = safefile.read_head(folder / repo / path, DOC_HEAD).decode("utf-8", "replace")
        except (OSError, ValueError):
            text = ""
    title = next((ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith((":", ".."))
                  and re.search(r"[A-Za-z0-9]", ln)), "")
    stem = " ".join(re.sub(r"\.[A-Za-z0-9]+$", "", path).split("/")[-2:])
    return _words("%s %s" % (re.sub(r"[/_.{}-]+", " ", stem), title[:200])) - names - DOC_STOP


def docs_service_requests(entries: list[kb.Entry], changed: dict, catalog: offered.Catalog, today: datetime.date,
                          folder: Path | None = None, skip: set[str] | None = None
                          ) -> tuple[list[tuple[str, datetime.date, str]], list[str], int]:
    """A fact checked live cites its lab run and no page, so a changed page never reached it (finding F2 of the
    review of 2026-12-06, the steering decision of that day). A changed page of the docs repository of service S
    requests the live facts that name S and share at least RN_SHARED topic words with the page (page_topic), as a
    release note does: (id, today, "docs mirror REPO/PATH") once per fact, for the page it shares most words with. A repository
    whose tree could not be compared (None) requests every live fact that names its service. Returns the requests,
    the changed repositories that name no service of the catalogue and the pages left unread past DOC_PAGES.
    `folder` is the docs folder of the mirror, `skip` the ids that have a request already."""
    live = [e for e in entries if not e.is_retired and e.grade == "live" and e.id not in (skip or set())]
    best: dict[str, tuple[int, str]] = {}
    unknown: list[str] = []
    read = unread = 0
    for repo in sorted(changed):
        paths = changed[repo]
        if paths is not None and not paths:
            continue
        found = repo_services(repo, catalog)
        if not found:
            unknown.append(repo)
            continue
        mine = [(e, _words("%s %s" % (e.statement, " ".join(e.tags)))) for e in live
                if any(_forms_match(e, s) for s in found)]
        if not mine:
            continue
        if paths is None:
            for e, _ in mine:
                best.setdefault(e.id, (0, "docs mirror %s (every page)" % repo))
            continue
        names = set().union(*(_words(" ".join(s.forms())) for s in found), _words(repo.replace("-", " ")))
        for path in sorted(paths):
            if not _PAGE_RE.fullmatch(path):
                continue
            if read >= DOC_PAGES:
                unread += 1
                continue
            read += 1
            topic = page_topic(folder, repo, path, names)
            for e, words in mine:
                shared = len(topic & words)
                if shared >= RN_SHARED and shared > best.get(e.id, (0, ""))[0]:
                    best[e.id] = (shared, "docs mirror %s/%s" % (repo, path))
    return [(i, today, reason) for i, (_, reason) in sorted(best.items())], unknown, unread


_SD_SOURCE_RE = re.compile(r"(?i)service description|leistungsbeschreibung")


def sd_requests(entries: list[kb.Entry], old_path: Path, new_path: Path, revision: str, today: datetime.date,
                part: Part | None = None) -> list[tuple[str, datetime.date, str]]:
    """The recheck requests of a new revision of the service description (the owner's word of 2026-12-05: a recheck
    on a reason). When both revision texts can be read and split into sections (services.changed_sections): every
    active entry that names a service of a changed section (`_forms_match`), whatever its grade, with "service
    description REV section N"; a contract entry that names no service of the catalog cannot be placed and is
    requested as before. Otherwise every contract entry, "service description REV", as before. Only an entry that
    rests on the service description counts (grade contract, or a source that names it): a live or docs fact about
    the same service has its own source and its own reasons."""
    from awb.tcp import services

    active = [e for e in entries if not e.is_retired and (e.grade == "contract" or _SD_SOURCE_RE.search(e.source))]
    whole = [(e.id, today, "service description %s" % revision) for e in active if e.grade == "contract"]
    try:
        new_text = new_path.read_text(encoding="utf-8")
        changed = services.changed_sections(old_path.read_text(encoding="utf-8"), new_text)
    except (OSError, UnicodeDecodeError, TypeError, AttributeError):
        changed = None
    if changed is None:
        return whole
    catalog = services.parse(new_text)
    out = []
    for e in active:
        named = [x for x in catalog if _forms_match(e, x)]
        hit = next((x for x in named if x.number in changed), None)
        if hit is not None:
            out.append((e.id, today, "service description %s section %s" % (revision, hit.number)))
        elif not named and e.grade == "contract":
            out.append((e.id, today, "service description %s" % revision))
    if part is not None:
        part.lines.append("service description: %d section(s) changed (%s); %d entry(ies) resting on it requested "
                          "instead of %d contract entries" % (len(changed), ", ".join(sorted(changed)) or "none", len(out),
                                                len(whole)))
    return out


def refresh_dir(p: config.Paths, day: datetime.date) -> Path:
    return p.shared / "refresh" / day.isoformat()


# --------------------------------------------------------------------------- mirrors


def part_mirrors(base: Path, *, update: bool, job: jobs.Job, p: config.Paths | None = None,
                 today: datetime.date | None = None) -> Part:
    part = Part("mirrors")
    today = today or datetime.date.today()
    before = mirror.current_sd(base)
    entries = kb.load(p) if p is not None else []
    rows: list[tuple[str, object, str]] = []
    if update and not config.is_work_user():
        try:
            r = mirror.sync_sd(base)
            part.lines.append("service description: revision %s %s" % (r["revision"], r["state"]))
            if before is not None and r["current"] != before.parent.name:
                part.lines.append("NEW REVISION %s (was %s): every contract entry needs a re-check"
                                  % (r["current"], before.parent.name))
                part.overdue += 1
                rows += sd_requests(entries, before, base / mirror.SD / r["current"] / "service-description.txt",
                                    r["current"], today, part)
        except mirror.MirrorError:
            part.lines.append("service description: not updated")
            part.overdue += 1
        listing = mirror.list_repos()
        if listing.state != jobs.LIST:
            part.lines.append("documentation: not updated, the repository list is %s" % listing.describe())
            part.overdue += 1
        else:
            changed: dict = {}
            try:
                counts = mirror.sync_docs(base, list(listing.items), job, changed=changed)
                part.lines.append("documentation: %s" % ", ".join("%d %s" % (n, s) for s, n in sorted(counts.items())))
                if counts.get("failed"):
                    part.overdue += 1
            except jobs.JobStopped as stop:
                part.lines.append("documentation: %s" % stop)
                part.overdue += 1
            if changed:
                n_pages = sum(len(x) for x in changed.values() if x)
                part.lines.append("documentation: %d page(s) changed in %d repository(ies)%s" % (
                    n_pages, len(changed), "; %d repository(ies) could not be compared, every page counts"
                    % sum(1 for x in changed.values() if x is None) if None in changed.values() else ""))
                repos = set(mirror.load_manifest(base / mirror.DOCS).get("repos", {}))
                rows += docs_requests(entries, changed, repos, today)
                by_service, unknown, unread = docs_service_requests(
                    entries, changed, offered.load(), today, base / mirror.DOCS, {r[0] for r in rows})
                rows += by_service
                part.lines.append("documentation: %d live fact(s) name the service of a changed repository and "
                                  "share its topic" % len(by_service))
                if unknown:
                    part.lines.append("documentation: %d changed repository(ies) name no service of the catalogue: %s"
                                      % (len(unknown), ", ".join(unknown[:20])))
                if unread:
                    part.lines.append("documentation: %d changed page(s) past the first %d were not compared with "
                                      "the facts" % (unread, DOC_PAGES))
                    part.overdue += 1
    if p is not None:
        _request(part, rows)
    part.lines += mirror.status(base)
    if mirror.current_sd(base) is None:
        part.lines.append("no service description in the mirror: contract entries cannot be checked here")
        part.overdue += 1
    return _finish(part)


# --------------------------------------------------------------------------- release notes


def rn_state(p: config.Paths) -> Path:
    return p.shared / "refresh" / "release-notes.json"


def _forms_match(e: kb.Entry, s: offered.Service) -> bool:
    """True when the tags or the statement of the entry name the service (offered.named_by)."""
    return offered.named_by(s, e.tags, e.statement)


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _words(text: str) -> set[str]:
    """The significant words of a text: lower case, a plural made singular, no stop or generic words."""
    return {_stem(w) for w in offered.norm(text).split() if len(w) >= 3 and w not in RN_STOP and _stem(w) not in RN_STOP}


def note_topic(n: dict, names: set[str]) -> set[str]:
    """The topic words of a note: its title and first paragraph without the words of the service names."""
    first = (n.get("text") or "").strip().split("\n\n")[0]
    return _words("%s %s" % (n.get("title", ""), first)) - names


RN_SHOWN = 80                 # characters of a title or a service name in a line


def _plain(text: str) -> str:
    """Text of a public page for a line of the shared tree: printable ASCII only (anything else becomes ?) and cut."""
    text = "".join(c if " " <= c <= "~" else "?" for c in text)
    return text if len(text) <= RN_SHOWN else text[:RN_SHOWN - 3] + "..."


def _validate_notes(notes) -> None:
    if not isinstance(notes, list) or len(notes) > 100000:
        raise kb.KBError("invalid release notes")
    for note in notes:
        if not isinstance(note, dict):
            raise kb.KBError("invalid release note")
        if any(not isinstance(note.get(key), str) for key in ("id", "date", "title")):
            raise kb.KBError("invalid release note fields")
        try:
            if datetime.date.fromisoformat(note["date"]).isoformat() != note["date"]:
                raise ValueError
        except ValueError:
            raise kb.KBError("invalid release note date") from None
        if not isinstance(note.get("text", ""), str) or not isinstance(note.get("seen", ""), str):
            raise kb.KBError("invalid release note text")
        services = note.get("services", [])
        if not isinstance(services, list) or any(not isinstance(name, str) for name in services):
            raise kb.KBError("invalid release note services")
        _public_json(note)


def release_note_lines(notes: list[dict], entries: list[kb.Entry], catalog: offered.Catalog, *,
                       today: datetime.date | None = None, limit: int | None = RN_LIMIT) -> list[str]:
    """For each note, oldest first: the active entries that name its services and share at least RN_SHARED topic
    words with it, most shared words first and at most `limit` of them (None: all, then no "and N more" line), and the
    services the catalog does not know. A note dated after `today` goes to the block "announced" at the end.
    Public names and codes only."""
    today = today or datetime.date.today()
    out: list[str] = []
    announced: list[str] = []
    _validate_notes(notes)
    for n in sorted(notes, key=lambda n: (n["date"], n["id"])):
        lines = announced if n["date"] > today.isoformat() else out
        topic: set[str] | None = None
        hits: list[tuple[int, str, str]] = []
        seen: set[str] = set()
        for name in n.get("services", []):
            if offered.norm(name) in RN_NOT_SERVICES:
                continue
            found = catalog.find(name)
            if not found:
                lines.append("new service?: %s (release note %s %s)" % (_plain(name), n["date"], _plain(n["title"])))
                continue
            if topic is None:
                topic = note_topic(n, set().union(*(_words(" ".join(s.forms())) for s in found), _words(name)))
            for e in entries:
                if e.is_retired or e.id in seen or not any(_forms_match(e, s) for s in found):
                    continue
                shared = len(topic & _words("%s %s" % (e.statement, " ".join(e.tags))))
                if shared >= RN_SHARED:
                    seen.add(e.id)
                    hits.append((shared, e.id, "recheck: %s (release note %s %s)" % (e.id, n["date"], found[0].name)))
        hits.sort(key=lambda h: (-h[0], h[1]))
        shown = hits if limit is None else hits[:limit]
        lines += [h[2] for h in shown]
        if len(shown) < len(hits):
            lines.append("and %d more (awb refresh --part release-notes --all)" % (len(hits) - len(shown)))
    if announced:
        out.append("announced:")
        out += ["  " + line for line in announced]
    return [_public(line) for line in out]


def part_release_notes(p: config.Paths, base: Path, out_dir: Path, **kwargs) -> Part:
    with _locked(p.shared / "refresh", ".release_notes.lock"):
        return _part_release_notes(p, base, out_dir, **kwargs)


def _part_release_notes(p: config.Paths, base: Path, out_dir: Path, *, update: bool, today: datetime.date,
                       show_all: bool = False) -> Part:
    part = Part("release-notes")
    if update and not config.is_work_user():
        try:
            r = mirror.sync_release_notes(base)
            part.lines.append("release notes: %d new, %d known, %d page(s) read" % (r["new"], r["known"], r["pages"]))
        except mirror.MirrorError:
            part.lines.append("release notes: not updated")
            part.overdue += 1
    state = rn_state(p)
    try:
        last = jsonlimit.loads(_read(state)).get("last", "")
        if not isinstance(last, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", last):
            last = ""
        else:
            datetime.datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ")
    except FileNotFoundError:
        last = ""
    except (ValueError, AttributeError, RecursionError):
        last = ""
    notes = mirror.release_notes(base)
    _validate_notes(notes)
    if last:
        fresh = [n for n in notes if n.get("seen", "") > last]
        since = "first seen since %s" % last
    else:
        floor = (today - datetime.timedelta(days=RN_FIRST_DAYS)).isoformat()
        fresh = [n for n in notes if n.get("date", "") >= floor]
        since = "dated since %s, the first run" % floor
    if not notes:
        part.lines.append("no release notes in the mirror: run awb mirror rn")
        part.overdue += 1
        return _finish(part)
    entries, catalog = kb.load(p), offered.load()
    lines = release_note_lines(fresh, entries, catalog, today=today, limit=None if show_all else RN_LIMIT)
    part.lines.append("%d release note(s) %s; %d line(s) for a look" % (len(fresh), since, len(lines)))
    part.lines += ["  " + line for line in lines]
    part.overdue += len(lines)
    # every entry a note matches is requested, not only the RN_LIMIT shown; an announced note from its date on
    every = lines if show_all else release_note_lines(fresh, entries, catalog, today=today, limit=None)
    rows = []
    for line in every:
        m = _RN_LINE_RE.match(line.strip())
        if m:
            rows.append((m.group(1), max(today.isoformat(), m.group(2)), "release note %s %s" % (m.group(2),
                                                                                                 m.group(3))))
    _request(part, rows)
    _write(out_dir / "release-notes.txt", "".join(line + "\n" for line in lines))
    if update and not config.is_work_user():
        _write(state, json.dumps({"last": mirror._now()}) + "\n")
    return _finish(part)


# --------------------------------------------------------------------------- prices


def _price_records(path: Path) -> list[price.Record]:
    data = _json(_read(path))
    if not isinstance(data, dict) or not isinstance(data.get("records"), list) or not data["records"]:
        raise kb.KBError("invalid price snapshot")
    if any(not isinstance(row, dict) for row in data["records"]):
        raise kb.KBError("invalid price records")
    _public_json(data["records"])
    return [price.Record.from_raw(row) for row in data["records"]]


def part_prices(p: config.Paths, **kwargs) -> Part:
    with _locked(p.shared / "refresh", ".prices.lock"):
        return _part_prices(p, **kwargs)


def _part_prices(p: config.Paths, *, today: datetime.date, job: jobs.Job) -> Part:
    part = Part("prices")
    for region in price.SNAPSHOT_REGIONS:
        folder = price.snapshot_dir(p) / region
        try:
            with _directory(folder) as directory:
                names = os.listdir(directory)
        except FileNotFoundError:
            names = []
        earlier = sorted(folder / name for name in names
                         if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.json", name)
                         and name[:-5] < today.isoformat())
        todays = folder / (today.isoformat() + ".json")
        if not todays.exists():
            f = price.fetch(None, region, job=job)
            try:
                if f.listing.state != jobs.LIST or not f.records:
                    raise price.PriceError("no complete snapshot")
                data = {"source": f.url, "region": region, "fetched_at": f.fetched_at,
                        "cached_at": f.cached_at, "count": len(f.records), "records": [r.raw for r in f.records]}
                _public_json({k: v for k, v in data.items() if k != "source"})
                _write(todays, json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n")
            except price.PriceError:
                part.lines.append("%s: no snapshot" % region)
                part.overdue += 1
                continue
        new = _price_records(todays)
        if not earlier:
            part.lines.append("%s: snapshot of %s, the first one: nothing to compare" % (region, today.isoformat()))
            continue
        old = _price_records(earlier[-1])
        d = price.diff(old, new)
        part.lines.append("%s: against %s: %s" % (region, earlier[-1].stem, d.lines()[0]))
        part.lines += ["  " + line for line in d.lines()[1:21]]
        if len(d.lines()) > 21:
            part.lines.append("  ... %d more, see awb price diff" % (len(d.lines()) - 21))
    return _finish(part)


# --------------------------------------------------------------------------- knowledge


def tier_of(e: kb.Entry) -> str:
    """The tier of the entry's check block (read, write, decision, none) or "no block"."""
    return e.block.get("tier", "no block") if e.check else "no block"


def by_run(e: kb.Entry) -> bool:
    """True when awb kb recheck-run takes the entry: a block of the tier read or write that needs nothing."""
    return tier_of(e) in ("read", "write") and e.block.get("needs", "none") == "none"


def method_for(e: kb.Entry) -> str:
    """How an expired entry can be checked again: by its check block when a recheck run takes it, else from its
    scope, grade and tags."""
    if by_run(e):
        return "awb kb recheck-run --tier %s (its check block)" % tier_of(e)
    if e.scope != "tcp":
        return "%s: not from this host" % e.scope
    if "pricing" in e.tags:
        return "price API (awb price), else the service description"
    if e.grade == "contract":
        return "service description (current revision in the mirror)"
    if e.grade == "docs":
        return "documentation mirror"
    if e.grade == "live" and e.cls == "availability":
        return "read-only live call (awb cloud get) or the documentation mirror"
    if e.grade == "live":
        return "read-only live call where a GET shows it, else the API reference in the mirror (grade docs)"
    return "find a source: mirror, service description or a read-only call; without one it stays a lead"


WORK_REASONS = ("request", "unsettled")
"""The kinds of queue reason (awb/factqueue.py queue_reasons) that put an entry on the worklist before it expires."""


def worklist(entries: list[kb.Entry], today: datetime.date, reasons: dict | None = None) -> list[dict]:
    """The entries to check again: every active one that expired, and every active one that has an open request (a
    dispute of a project, a release note, a changed docs page or section of the service description) or an unsettled
    last check, whatever its expiry (`reasons`: id -> factqueue.queue_reasons; such a row carries "reason"). Since
    2026-12-05 a live fact has no time expiry, so without this a requested fact that has no check block was on no
    list: the recheck run takes only entries with a block and this list took only expired ones (review of
    2026-12-06, F1)."""
    out = []
    for e in entries:
        if e.is_retired:
            continue
        why = [line for kind, line in (reasons or {}).get(e.id, ()) if kind in WORK_REASONS]
        if not e.is_expired(today) and not why:
            continue
        row = {"id": e.id, "scope": e.scope, "grade": e.grade, "class": e.cls, "tags": list(e.tags),
               "checked": e.checked, "expires": e.expires, "source": e.source, "tried": list(e.tried),
               "statement": e.statement, "method": method_for(e), "tier": tier_of(e), "block": e.block}
        if why:
            row["reason"] = why[0]
        out.append(row)
    return sorted(out, key=lambda w: (w["checked"], w["id"]))


def work_reasons(entries: list[kb.Entry], p: config.Paths, today: datetime.date) -> dict:
    """id -> the queue reasons of each active entry (awb/factqueue.py), read from the request, refute and history
    files of the shared folder; {} when they cannot be read."""
    from awb import factqueue, factstats

    try:
        rows = factqueue.requests(p.shared.joinpath(*factqueue.REQUESTED_TSV))
        refutes = factqueue.refuted(p.shared.joinpath(*factqueue.REFUTED_TSV))
        history = factstats.by_id(factstats.load(factstats.history_path(p)))
        return {e.id: factqueue.queue_reasons(e, today, rows, history.get(e.id, []), refutes)
                for e in entries if not e.is_retired}
    except Exception:                                   # noqa: BLE001 - the list of expired entries still goes out
        return {}


def part_knowledge(p: config.Paths, out_dir: Path, *, today: datetime.date) -> Part:
    part = Part("knowledge")
    entries = kb.load(p)
    work = worklist(entries, today, work_reasons(entries, p, today))
    active = [e for e in entries if not e.is_retired]
    _public_json(work)
    _write(out_dir / "worklist.jsonl", "".join(json.dumps(w, ensure_ascii=False) + "\n" for w in work))
    # an expired entry a recheck run takes (a read or write block) is that run's work; every other one, first of all
    # one without a block, is overdue here
    by_tier: dict[str, int] = {}
    for w in work:
        by_tier[w["tier"]] = by_tier.get(w["tier"], 0) + 1
    taken = sum(1 for w in work if w["tier"] in ("read", "write") and w["block"].get("needs", "none") == "none")
    part.overdue = len(work) - taken
    reasoned = sum(1 for w in work if w.get("reason") and w["expires"] >= today.isoformat())
    part.lines.append("%d of %d active entries expired; worklist: %s" % (len(work) - reasoned, len(active),
                                                                       out_dir / "worklist.jsonl"))
    if reasoned:
        part.lines.append("%d more on the worklist with a request or an unsettled check and no expiry due (the row "
                          "carries its reason)" % reasoned)
    part.lines.append("by check block: %s; %d without a block, %d overdue, %d for awb kb recheck-run"
                      % (", ".join("%s %d" % kv for kv in sorted(by_tier.items())) or "none expired",
                         by_tier.get("no block", 0), part.overdue, taken))
    by_method: dict[str, int] = {}
    for w in work:
        by_method[w["method"]] = by_method.get(w["method"], 0) + 1
    part.lines += ["  %4d  %s" % (n, m) for m, n in sorted(by_method.items(), key=lambda kv: -kv[1])]
    if work:
        part.lines.append("oldest check: %s (%s)" % (work[0]["checked"], work[0]["id"]))
    for bench_file in sorted((p.kb / "bench").glob("*.json")):
        try:
            r = kb.bench(kb.load_bench(bench_file), p)
        except (kb.KBError, OSError, ValueError):
            part.lines.append("retrieval: benchmark cannot be read or checked")
            part.overdue += 1
            continue
        n = r["answerable"] or 1
        part.lines.append("retrieval, bench/%s: %d answerable, first %d (%d%%), in the first %d %d (%d%%)"
                          % (bench_file.name, r["answerable"], r["hit1"], round(100 * r["hit1"] / n), r["top"],
                             r["hit_top"], round(100 * r["hit_top"] / n)))
    return _finish(part)


# --------------------------------------------------------------------------- wipe

def _wipe_harness(code_root: Path):
    """The harness of the pack in the tree the running package came from, so the installed rules and lists are the
    ones measured."""
    if str(code_root) not in sys.path:
        sys.path.insert(0, str(code_root))
    from calibration.redteam.wipe import harness
    return harness


def _release() -> str:
    from awb import hooks
    return hooks._release()


def part_wipe(p: config.Paths, **kwargs) -> Part:
    with _locked(p.shared / "refresh", ".wipe.lock"):
        return _part_wipe(p, **kwargs)


def _part_wipe(p: config.Paths, *, today: datetime.date, code_root: Path | None = None,
              only: dict[str, list[str]] | None = None) -> Part:
    """The pack through the installed intake. `only` (dimension -> case ids) runs a part of it, for the tests."""
    part = Part("wipe")
    code_root = code_root or Path(awb.__file__).resolve().parent.parent
    try:
        harness = _wipe_harness(code_root)
        harness.rt.code_under_test()
    except (ImportError, SystemExit) as err:
        part.error = "the pack cannot be loaded (%s)" % type(err).__name__
        return _finish(part)
    work = Path(tempfile.mkdtemp(prefix="awb-wipe-"))
    try:
        failures = harness.selfcheck(work)
        if failures:
            part.error = "not recorded, the harness did not show that it can fail: %s" % "; ".join(failures)
            return _finish(part)
        part.lines.append("selfcheck: the planted leak and the forced loss are reported, the caught case is clean")
        by_module: list[tuple[str, dict]] = []
        results: list[dict] = []
        for dim in harness.DIMENSIONS:
            cases = harness.load_cases(harness.module_path(dim))
            if only is not None:
                if dim not in only:
                    continue
                cases = [c for c in cases if c["id"] in set(only[dim])]
            entries = [harness.run_case(c, work) for c in cases]
            results += entries
            by_module.append((dim, harness.summary_of(entries)))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    s = harness.summary_of(results)
    release = _release()
    part.lines.append("%d cases: %d with a leak (%d values), %d with a loss (%d terms), %d withheld, %d errors; "
                      "release %s" % (s["cases"], s["leak_cases"], s["leaked_values"], s["loss_cases"],
                                      s["lost_terms"], s["withheld"], s["errors"], release))
    part.lines += ["  %-12s %3d cases, %d leaks, %d losses" % (dim, m["cases"], m["leak_cases"], m["loss_cases"])
                   for dim, m in by_module]
    tsv = board.wipe_tsv(p)
    try:
        previous = _read(tsv)
    except FileNotFoundError:
        previous = ""
    history = []
    if previous:
        rows = previous.splitlines()
        if rows[0].split("\t") != list(board.WIPE_COLUMNS):
            raise kb.KBError("invalid wipe history")
        for line in rows[1:]:
            cells = line.split("\t")
            if len(cells) != len(board.WIPE_COLUMNS):
                raise kb.KBError("invalid wipe history")
            row = dict(zip(board.WIPE_COLUMNS, cells))
            try:
                datetime.date.fromisoformat(row["date"])
                for key in ("cases", "leaks", "losses", "leaked_values", "lost_terms", "withheld", "errors"):
                    row[key] = int(row[key])
                    if row[key] < 0:
                        raise ValueError
            except ValueError:
                raise kb.KBError("invalid wipe history") from None
            history.append(row)
    if history:
        last = history[-1]
        grown = [(what, last[key], s[mine]) for what, key, mine in (("leaks", "leaks", "leak_cases"),
                                                                     ("losses", "losses", "loss_cases"))
                 if s[mine] > last[key]]
        for what, before, now in grown:
            part.lines.append("OVERDUE: %s grew from %d to %d since %s" % (what, before, now, last["date"]))
        part.overdue += len(grown)
        if not grown:
            part.lines.append("against %s: %d leaks, %d losses, not more" % (last["date"], last["leaks"],
                                                                            last["losses"]))
    else:
        part.lines.append("the first line of wipe.tsv: nothing to compare")
    if s["errors"]:
        part.lines.append("OVERDUE: %d case(s) ended in an error, a leak there is not seen" % s["errors"])
        part.overdue += 1
    row = [today.isoformat(), s["cases"], s["leak_cases"], s["loss_cases"], s["leaked_values"], s["lost_terms"],
           s["withheld"], s["errors"], release,
           ",".join("%s=%d/%d" % (dim, m["leak_cases"], m["loss_cases"]) for dim, m in by_module)]
    _public_json(row)
    _public_json(previous)
    if not previous:
        previous = "\t".join(board.WIPE_COLUMNS) + "\n"
    _write(tsv, previous.rstrip("\n") + "\n" + "\t".join(str(x) for x in row) + "\n")
    part.lines.append("recorded in %s" % tsv)
    return _finish(part)


# --------------------------------------------------------------------------- projects


def part_projects(p: config.Paths, *, today: datetime.date, max_age: int) -> Part:
    part = Part("projects")
    try:
        registered = [r for r in projects.load(p) if r.state in projects.LIVE_STATES]
    except projects.ProjectError:
        part.error = "project register cannot be read"
        return _finish(part)
    for r in registered:
        folder = Path(r.path)
        if not folder.is_absolute() or not folder.is_relative_to(p.projects_root.absolute()) or ".." in folder.parts:
            part.lines.append("project path is outside the projects root")
            part.overdue += 1
            continue
        state = folder / "STATE.md"
        opened = folder / "OPEN.md"
        try:
            with _directory(folder) as parent:
                fd = os.open(state.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                try:
                    st = os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode):
                        raise OSError("not a regular file")
                    age = (today - datetime.date.fromtimestamp(st.st_mtime)).days
                finally:
                    os.close(fd)
        except OSError:
            part.lines.append("%s: no STATE.md" % r.code)
            part.overdue += 1
            continue
        try:
            # the items under a closed heading are settled (awb open close moves them there): the board counts
            # the same way, and this line counted them as open
            items = len(projects.open_bullets(_read(opened)))
        except (OSError, UnicodeError, kb.KBError):
            part.lines.append("%s: OPEN.md cannot be read" % r.code)
            part.overdue += 1
            continue
        mark = ""
        if age > max_age:
            mark = "  OVERDUE"
            part.overdue += 1
        part.lines.append("%s: STATE.md %d day(s) old, %d open item(s)%s" % (r.code, age, items, mark))
    if not registered:
        part.lines.append("no active project")
    return _finish(part)


def part_packages(p: config.Paths, *, today: datetime.date) -> Part:
    """The status of every registered solution package (awb solutions status, live prices included), one line each;
    a stale package is overdue. Codes, slugs and counts only."""
    from awb import packages
    from awb.tcp import solutions

    part = Part("packages")
    rows = packages.rows(p)
    if not rows:
        part.lines.append("no package registered")
        return _finish(part)
    try:
        paths = {r.code: Path(r.path) for r in projects.load(p) if r.state in projects.LIVE_STATES}
    except projects.ProjectError:
        part.error = "project register cannot be read"
        return _finish(part)
    for r in rows:
        folder = paths.get(r["project"])
        if folder is None:
            part.lines.append("%s: its solutions project is not live" % r["slug"])
            part.overdue += 1
            continue
        try:
            st = solutions.status(r["slug"], project=folder, today=today, p=p)
        except kb.KBError:
            part.lines.append("%s: the status could not be read" % r["slug"])
            part.overdue += 1
            continue
        part.lines.append(st.line() + ("  OVERDUE" if st.state == "stale" else ""))
        part.overdue += int(st.state == "stale")
    return _finish(part)


# --------------------------------------------------------------------------- defaults


def _commands() -> set[str]:
    """Every first word `awb` takes: the delegated commands and the subcommands of its own parser."""
    import argparse

    from awb import cli
    names = set(cli.DELEGATED)
    for action in cli._build()._actions:
        if isinstance(action, argparse._SubParsersAction):
            names |= set(action.choices)
    return names


def part_defaults(p: config.Paths, base: Path, *, code_root: Path | None = None) -> Part:
    part = Part("defaults")
    code_root = code_root or Path(awb.__file__).resolve().parent.parent
    rules = code_root / "seal" / "work-claude" / "CLAUDE.md"
    guide = code_root / "COMMANDS.md"
    known = _commands()
    for doc in (rules, guide):
        try:
            text = _read(doc)
        except (OSError, UnicodeError, kb.KBError):
            part.lines.append("%s cannot be read" % doc.name)
            part.overdue += 1
            continue
        missing = sorted({c for c in _AWB_CMD_RE.findall(text)} - known)
        if missing:
            part.lines.append("%s names commands that do not exist: %s" % (doc.name, ", ".join(missing)))
            part.overdue += len(missing)
    entries = {e.id: e for e in kb.load(p)}
    cited: dict[str, set[str]] = {}
    for path in sorted((code_root / "awb").rglob("*.py")) + [rules, guide]:
        try:
            text = _read(path)
        except (OSError, UnicodeError, kb.KBError):
            part.overdue += 1
            part.lines.append("a source file cannot be read")
            continue
        for kid in _KB_ID_RE.findall(text):
            if kid == "KB-XXXX":                       # the placeholder of the help texts, not an id
                continue
            cited.setdefault(kid, set()).add(str(path.relative_to(code_root)))
    bad = []
    for kid in sorted(cited):
        e = entries.get(kid)
        if e is None:
            bad.append("%s is not in the knowledge base (%s)" % (kid, ", ".join(sorted(cited[kid]))))
        elif e.is_retired:
            bad.append("%s is retired since %s (%s)" % (kid, e.retired, ", ".join(sorted(cited[kid]))))
    part.lines.append("%d knowledge id(s) cited by the code and the rules, %d stale" % (len(cited), len(bad)))
    part.lines += ["  " + b for b in bad]
    part.overdue += len(bad)
    sd = mirror.current_sd(base)
    if sd is not None:
        current = sd.parent.name
        other = []
        for e in entries.values():
            if e.is_retired or e.grade != "contract":
                continue
            revs = {"%s-%s-%s" % (m.group(3), m.group(2), m.group(1))
                    for m in _REVISION_RE.finditer(e.statement + " " + e.source)}
            if revs and current not in revs:     # an entry that also cites the current one was checked against it
                other.append("%s cites revision %s" % (e.id, ", ".join(sorted(revs))))
        part.lines.append("contract entries citing another revision than %s: %d" % (current, len(other)))
        part.lines += ["  " + o for o in sorted(set(other))]
        part.overdue += len(set(other))
        catalog = offered.load()
        if catalog.revision != current:
            part.lines.append("rules/services.tsv is of the revision %s, the mirror holds %s: run awb service update"
                              % (catalog.revision or "unknown", current))
            part.overdue += 1
        else:
            part.lines.append("rules/services.tsv: the current revision %s" % current)
    return _finish(part)


# --------------------------------------------------------------------------- dataset


def part_dataset(p: config.Paths, *, today: datetime.date, after: list[Part]) -> Part:
    """The dataset TCP Facts of the day, built again from what the parts before brought up to date. Not built
    when a part before ended in an error, so a half refreshed state never becomes the dataset of the day. The wipe
    part brings nothing up to date, so its error does not stop the dataset."""
    part = Part("dataset")
    failed = [x.name for x in after if x.error and x.name != "wipe"]
    if failed:
        part.lines.append("not built: %s ended in an error" % ", ".join(failed))
        return _finish(part)
    if not kb.export(p, today=today)[0]:
        part.lines.append("not built: no fact fit to leave")
        return _finish(part)
    built = dataset.build(p, today=today, force=True)
    part.lines += built.lines
    return _finish(part)


# --------------------------------------------------------------------------- the run and the report


def run(p: config.Paths, **kwargs) -> tuple[list[Part], Path]:
    with _locked(p.shared / "refresh", ".run.lock"):
        return _run(p, **kwargs)


def _run(p: config.Paths, *, parts=PARTS, update: bool = True, today: datetime.date | None = None,
        max_state_age: int = MAX_STATE_AGE, job: jobs.Job | None = None,
        show_all: bool = False) -> tuple[list[Part], Path]:
    if isinstance(parts, str) or any(name not in PARTS for name in parts):
        raise kb.KBError("unknown refresh part")
    if type(max_state_age) is not int or max_state_age < 0:
        raise kb.KBError("state age must be a nonnegative integer")
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    job = job or jobs.Job("refresh", None, budget=jobs.DEFAULT_BUDGET, out=io.StringIO())
    out_dir = refresh_dir(p, today)
    base = mirror.root()
    done: list[Part] = []
    for name in PARTS:
        if name not in parts:
            continue
        try:
            if name == "mirrors":
                done.append(part_mirrors(base, update=update, job=job, p=p, today=today))
            elif name == "release-notes":
                done.append(part_release_notes(p, base, out_dir, update=update, today=today,
                                                 show_all=show_all))
            elif name == "prices":
                done.append(part_prices(p, today=today, job=job))
            elif name == "knowledge":
                done.append(part_knowledge(p, out_dir, today=today))
            elif name == "wipe":
                done.append(part_wipe(p, today=today))
            elif name == "projects":
                done.append(part_projects(p, today=today, max_age=max_state_age))
            elif name == "packages":
                done.append(part_packages(p, today=today))
            elif name == "defaults":
                done.append(part_defaults(p, base))
            else:
                done.append(part_dataset(p, today=today, after=done))
        except (kb.KBError, price.PriceError, mirror.MirrorError, dataset.DatasetError,
                OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            done.append(Part(name, error="the part could not be completed"))
    done = [_finish(part) for part in done]
    # a run of some parts gets a report of its own, so that it never overwrites the full report of the day
    chosen = [n for n in PARTS if n in parts]
    report = out_dir / ("REPORT.md" if chosen == list(PARTS) else "REPORT-%s.md" % "-".join(chosen))
    lines = ["# Refresh of %s" % today.isoformat(), ""]
    for part in done:
        lines.append("## %s: %s" % (part.name, "ERROR " + part.error if part.error else
                                    ("%d overdue" % part.overdue if part.overdue else "nothing overdue")))
        lines.append("")
        lines += part.lines
        lines.append("")
    lines += ["## recheck requests", "", request_line(done), ""]
    _write(report, "\n".join(lines))
    return done, report


def request_line(parts: list[Part]) -> str:
    """The recheck requests of a run by reason: "release note N, service description N, docs mirror N"."""
    n = {k: sum(x.requested.get(k, 0) for x in parts) for k in recheck.REQUEST_KINDS}
    return "requested: %s (%s; the weekly recheck takes them as due)" % (
        ", ".join("%s %d" % kv for kv in n.items()), "/".join(recheck.REQUESTED_TSV))


# --------------------------------------------------------------------------- apply


@dataclass
class Applied:
    id: str
    verdict: str
    outcome: str
    ok: bool


def _json(text: str):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError("duplicate JSON key")
            obj[key] = value
        return obj

    def constant(value):
        raise ValueError("invalid JSON constant")

    return jsonlimit.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def read_results(path: Path) -> list[dict]:
    rows = []
    try:
        text = _read(Path(path))
    except (OSError, UnicodeDecodeError) as err:
        raise kb.KBError("the results cannot be read (%s)" % type(err).__name__) from None
    for n, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = _json(line)
        except (ValueError, RecursionError):
            raise kb.KBError("line %d of the results is not JSON" % n) from None
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row.get("verdict") not in VERDICTS:
            raise kb.KBError("line %d of the results needs an id and a verdict (%s)" % (n, ", ".join(VERDICTS)))
        _validate_rows([row])
        row["line"] = n
        rows.append(row)
    _validate_rows(rows)
    return rows


def _validate_rows(rows: list[dict]) -> None:
    if not isinstance(rows, list) or len(rows) > 10000:
        raise kb.KBError("invalid results list")
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("id"), str)
                or not re.fullmatch(r"(?:" + codes.KB + r"|PLANT-[0-9]{1,6})", row["id"])
                or row.get("verdict") not in VERDICTS):
            raise kb.KBError("results need an id and a verdict")
        for key in ("grade", "source", "statement", "why", "checked", "batch"):
            if key in row and (not isinstance(row[key], str) or len(row[key]) > 65536):
                raise kb.KBError("invalid result field")
        if "tried" in row and (not isinstance(row["tried"], list) or len(row["tried"]) > 1000
                               or any(not isinstance(t, str) or len(t) > 65536 for t in row["tried"])):
            raise kb.KBError("invalid tried texts")
        if row.get("checked"):
            try:
                datetime.date.fromisoformat(row["checked"])
            except ValueError:
                raise kb.KBError("invalid checked date") from None
        if row.get("batch"):
            _validate_batch(row["batch"])


def _validate_batch(batch) -> None:
    if not isinstance(batch, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", batch):
        raise kb.KBError("invalid calibration batch")
    _public_json(batch)


def _validate_plants(plants) -> None:
    if not isinstance(plants, dict) or len(plants) > 10000:
        raise kb.KBError("the plants file is a JSON object of id and batch")
    for pid, batch in plants.items():
        if not isinstance(pid, str) or not re.fullmatch(r"PLANT-[0-9]{1,6}", pid):
            raise kb.KBError("invalid plant id")
        _validate_batch(batch)


def rejected_batches(rows: list[dict], plants: dict[str, str]) -> tuple[set[str], list[str]]:
    """The batches that confirmed a planted false fact, and a line for every planted fact."""
    _validate_rows(rows)
    _validate_plants(plants)
    lines, rejected = [], set()
    seen = {}
    for r in rows:
        # A later duplicate must never conceal a confirmed false fact.
        if r["id"] not in seen or r["verdict"] == "confirmed":
            seen[r["id"]] = r
        if r["id"] in plants and r.get("batch", plants[r["id"]]) != plants[r["id"]]:
            raise kb.KBError("plant batch does not match calibration")
    for pid, batch in sorted(plants.items()):
        r = seen.get(pid)
        verdict = r["verdict"] if r else "missing"
        if verdict == "confirmed":
            rejected.add(batch)
            lines.append("%s (%s): CONFIRMED although false: nothing of %s is applied" % (pid, batch, batch))
        elif verdict in ("changed", "refuted"):
            lines.append("%s (%s): caught (%s)" % (pid, batch, verdict))
        else:
            lines.append("%s (%s): %s, so %s did not show that it can fail" % (pid, batch, verdict, batch))
    return rejected, lines


def apply(rows: list[dict], *, plants: dict[str, str] | None = None, where=None,
          today: datetime.date | None = None) -> tuple[list[Applied], list[str]]:
    # The lock covers the compound amend/recheck and retire/add operations as well.
    with _locked(kb.root(where), ".refresh-apply.lock"):
        out, calibration = _apply(rows, plants=plants, where=where, today=today)
    _history(rows, out, today or datetime.date.today())
    return out, calibration


HISTORY_OUTCOME = {"confirmed": "confirmed", "changed": "amended", "refuted": "refuted", "unchecked": "not run"}


def _history(rows: list[dict], applied: list[Applied], today: datetime.date) -> None:
    """One line of the check history (awb/factstats.py) per result applied: confirmed, amended (changed), refuted, or
    not run with the kind of its reason (unchecked). A result that was not applied is no check of the fact."""
    from awb import factstats

    given = {}
    for r in rows:
        given.setdefault(r.get("id"), r)
    checks = []
    for a in applied:
        r = given.get(a.id) or {}
        if not a.ok or a.verdict not in HISTORY_OUTCOME or not re.fullmatch(codes.KB, str(a.id)):
            continue
        day = str(r.get("checked") or today.isoformat())
        day = day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else today.isoformat()
        why = factstats.not_run_why(str(r.get("why") or "")) if a.verdict == "unchecked" else "refresh apply"
        checks.append(factstats.Check(a.id, day, HISTORY_OUTCOME[a.verdict], str(r.get("grade") or ""), why))
    factstats.record_quietly(checks)


CONFIRMED_NOTE = "the whole statement was read against its source again and still holds"
"""What a confirmed row adds to a statement that names an older date (kb.recheck, `proved`)."""


def _apply(rows: list[dict], *, plants: dict[str, str] | None = None, where=None,
          today: datetime.date | None = None) -> tuple[list[Applied], list[str]]:
    today = today or datetime.date.today()
    plants = {} if plants is None else plants
    rejected, calibration = rejected_batches(rows, plants)
    out: list[Applied] = []
    seen: set[str] = set()
    for r in rows:
        rid, verdict = r["id"], r["verdict"]
        if rid in plants:
            continue
        if rid in seen:
            out.append(Applied(rid, verdict, "skipped: a second result for the same id", False))
            continue
        seen.add(rid)
        if r.get("batch") in rejected:
            out.append(Applied(rid, verdict, "not applied: its batch confirmed a planted false fact", False))
            continue
        tried = [t for t in (r.get("tried") or []) if isinstance(t, str)]
        checked = r.get("checked") or None
        try:
            if verdict == "unchecked":
                out.append(Applied(rid, verdict, "left as it is: %s" % " ".join(_public(r.get("why") or "no reason given").splitlines()), True))
            elif verdict == "confirmed":
                # the reader held the whole statement against its source: a statement with an older date says so
                stale = kb.stale_date(kb.get(rid, where).statement, checked or today.isoformat())
                e = kb.recheck(rid, grade=r.get("grade", ""), source=r.get("source", ""), tried=tried,
                               checked=checked, proved=CONFIRMED_NOTE if stale else None, where=where, today=today)
                out.append(Applied(rid, verdict, "rechecked, grade %s, expires %s" % (e.grade, e.expires), True))
            elif verdict == "changed":
                kb.amend(rid, r.get("statement", ""), tried=tried or None, where=where, today=today)
                try:
                    stale = kb.stale_date(kb.get(rid, where).statement, checked or today.isoformat())
                    e = kb.recheck(rid, grade=r.get("grade", ""), source=r.get("source", ""), tried=tried,
                                   checked=checked, proved=CONFIRMED_NOTE if stale else None, where=where,
                                   today=today)
                except (kb.Refused, kb.KBError) as err:
                    out.append(Applied(rid, verdict, "amended, but the recheck was refused: %s"
                                       % _reasons(err), False))
                    continue
                out.append(Applied(rid, verdict, "amended and rechecked, grade %s, expires %s"
                                   % (e.grade, e.expires), True))
            else:
                old = kb.get(rid, where)
                kb.retire(rid, r.get("why", ""), where=where, today=today)
                outcome = "retired"
                if r.get("statement"):
                    try:
                        new = kb.add(r["statement"], scope=old.scope, tags=list(old.tags), grade=r.get("grade", ""),
                                     cls=old.cls, source=r.get("source", ""), tried=tried, checked=checked,
                                     where=where, today=today)
                        outcome += ", the corrected fact added as %s" % new.id
                    except (kb.Refused, kb.KBError) as err:
                        out.append(Applied(rid, verdict, "retired, but the corrected fact was refused: %s"
                                           % _reasons(err), False))
                        continue
                out.append(Applied(rid, verdict, outcome, True))
        except (kb.Refused, kb.KBError) as err:
            out.append(Applied(rid, verdict, "refused: %s" % _reasons(err), False))
    return out, calibration


def _reasons(err: Exception) -> str:
    return "the knowledge base rejected the result"


# --------------------------------------------------------------------------- command line


def _weekly_state(value: dict, path: Path) -> None:
    try:
        with _directory(path.parent):
            pass
        _public_json(value)
        _write(path, json.dumps(dict(value, at=mirror._now()), sort_keys=True) + "\n")
    except (OSError, kb.KBError):
        return


def weekly(p: config.Paths, **kwargs) -> int:
    if config.is_work_user():
        print("awb refresh: the weekly run is the owner's; the work user does not update the mirrors", file=sys.stderr)
        return 2
    try:
        with _locked(p.shared / "refresh", ".weekly.lock"):
            return _weekly(p, **kwargs)
    except kb.KBError as err:
        # its text carries no value by its own rule; "another refresh is still running" was hidden behind one line
        print("awb refresh weekly: cannot complete the run (%s)" % err, file=sys.stderr)
        return 1
    except OSError as err:
        print("awb refresh weekly: cannot complete the run: %s" % oserr.line(err), file=sys.stderr)
        return 1


def _weekly(p: config.Paths, *, today: datetime.date | None = None, state: Path | None = None) -> int:
    """`awb refresh weekly`: every part with the update, as the owner's timer awb-refresh-weekly.timer runs it every
    Saturday 17:00 UTC, before the read tier of the fact-check at 19:00 takes what the refresh requested. The result
    goes into the state file `awb owner status` reads (ownerwait.refresh_state_path): a part that ended in an error,
    or a run that broke off, is the item "refresh: weekly run failed: <reason>" until a run goes through; something
    overdue is the report's business, not a failure. Exit 0 went through, 1 failed, 2 refused for the work user."""
    from awb import ownerwait

    if config.is_work_user():
        print("awb refresh: the weekly run is the owner's; the work user does not update the mirrors", file=sys.stderr)
        return 2
    try:
        parts, report = run(p, update=True, today=today, job=jobs.Job("refresh", None, budget=WEEKLY_BUDGET))
    except Exception as err:            # anything that broke the run off shows in owner status, not only the journal
        reason = "the run broke off (%s)" % type(err).__name__
        _weekly_state({"state": "failed", "reason": reason}, state or ownerwait.refresh_state_path())
        print("awb refresh weekly: failed, %s" % reason, file=sys.stderr)
        return 1
    parts = [_finish(x) for x in parts]
    failed = [x for x in parts if x.error]
    if failed:
        reason = "; ".join("%s: %s" % (x.name, x.error) for x in failed)
        _weekly_state({"state": "failed", "reason": reason, "report": _public(str(report))},
                                      state or ownerwait.refresh_state_path())
        print("awb refresh weekly: failed, %s" % reason, file=sys.stderr)
        return 1
    _weekly_state({"state": "done", "report": _public(str(report)), "overdue": sum(x.overdue for x in parts),
                                   "requested": {k: sum(x.requested.get(k, 0) for x in parts)
                                                 for k in recheck.REQUEST_KINDS}},
                                  state or ownerwait.refresh_state_path())
    print("awb refresh weekly: " + request_line(parts))
    print("awb refresh weekly: report %s" % _public(str(report)))
    return 0


WEEKLY_BUDGET = 6000.0
"""Seconds of the weekly run (the documentation mirror is the long part): it ends before the read tier of 19:00."""


def main(argv: list[str] | None = None) -> int:
    """`awb refresh [--part P]...`, `awb refresh apply RESULTS` and `awb refresh weekly`."""
    from awb.cli import SafeParser

    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["weekly"]:
        if argv[1:]:
            print("awb refresh weekly: takes no arguments", file=sys.stderr)
            return 2
        return weekly(config.paths())
    if argv[:1] == ["apply"]:
        ap = SafeParser(prog="awb refresh apply", description="Record the results of a re-check.")
        ap.add_argument("results", type=Path)
        ap.add_argument("--plants", type=Path, default=None, help="planted false facts and their batches (JSON)")
        try:
            args = ap.parse_args(argv[1:])
        except SystemExit as exc:
            return exc.code if isinstance(exc.code, int) else 2
        try:
            rows = read_results(args.results)
            plants = _json(_read(args.plants)) if args.plants else {}
            _validate_plants(plants)
            applied, calibration = apply(rows, plants=plants)
        except (kb.KBError, OSError, ValueError, RecursionError) as err:
            print("awb refresh apply: %s" % (err if isinstance(err, kb.KBError) else type(err).__name__),
                  file=sys.stderr)
            return 2
        for line in calibration:
            print("plant: " + line)
        for a in applied:
            print("%s  %-9s  %s" % (a.id, a.verdict, a.outcome))
        counts: dict[str, int] = {}
        for a in applied:
            key = a.verdict if a.ok else "not applied"
            counts[key] = counts.get(key, 0) + 1
        print("awb refresh apply: %s" % ", ".join("%d %s" % (n, k) for k, n in sorted(counts.items())))
        return 0 if all(a.ok for a in applied) else 1

    ap = SafeParser(prog="awb refresh", description="The refresh of TCP knowledge: mirrors, release notes, "
                                                    "prices, knowledge, wipe, projects, defaults, dataset; a report "
                                                    "each run.")
    ap.add_argument("--part", action="append", choices=PARTS, default=[])
    ap.add_argument("--no-update", action="store_true", help="read the mirrors, do not bring them up to date")
    ap.add_argument("--all", action="store_true", dest="show_all",
                    help="release-notes: list every entry that fits a note, not the first %d" % RN_LIMIT)
    ap.add_argument("--max-state-age", type=int, default=MAX_STATE_AGE)
    ap.add_argument("--budget", type=float, default=jobs.DEFAULT_BUDGET)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    job = jobs.Job("refresh", None, budget=args.budget)
    try:
        parts, report = run(config.paths(), parts=tuple(args.part) or PARTS, update=not args.no_update,
                            max_state_age=args.max_state_age, job=job, show_all=args.show_all)
    except kb.KBError as err:
        print("awb refresh: cannot complete the run (%s)" % err, file=sys.stderr)
        return 2
    except OSError as err:
        print("awb refresh: cannot complete the run: %s" % oserr.line(err), file=sys.stderr)
        return 2
    except ValueError:
        print("awb refresh: cannot complete the run", file=sys.stderr)
        return 2
    for part in parts:
        print("%-10s %s" % (part.name, "ERROR " + part.error if part.error else
                            ("%d overdue" % part.overdue if part.overdue else "nothing overdue")))
    print("awb refresh: " + request_line(parts))
    print("awb refresh: report %s" % _public(str(report)))
    if any(p.error for p in parts):
        return 2
    return 1 if any(p.overdue for p in parts) else 0


if __name__ == "__main__":
    sys.exit(main())
