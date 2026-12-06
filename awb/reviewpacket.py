"""The review packet and the review channel: what a model reviewer is given and how its verdict counts.

A model that reviews another model's work sees primary material only, never the executor's story of it.
`awb review packet DELIVERABLE [--summary FILE]` writes that material to `reviews/<name>/packet/`:

    contract.md      the original request as `awb review init` recorded it (request, reader, questions, scope)
    deliverable.txt  the artefact itself, as text
    claims.tsv       the claim list without the verdict column (id, line, kind, risk, sentence, evidence, grade):
                     the detector's rows and the evidence they point to, never the author's own verdict
    checks.json      the deterministic results: the level-0 check (writing, budget, claims, offered services)
    summary.md       only with --summary: a note of the author, capped at SUMMARY_MAX characters
    packet.json      the packet id, the hashes it binds and its size

The packet id binds the artefact and the request: the SHA-256 of the deliverable bytes and of contract.md.

The size cap. A packet above REVIEW_MAX_BYTES (REVIEW_MAX_TOKENS estimated at BYTES_PER_TOKEN bytes a token) is
refused with a message that asks for a split: nothing is cut, no old packet is left behind and nothing passes.
`awb review pass` refuses a tier 2 or 3 deliverable above the same cap.

The channel. The review workflows (workflows/review.js, workflows/request-check.js) stamp the packet id into every
lens file they write, and their Record step runs `awb review seal DELIVERABLE`, which writes the SHA-256 of each
lens file of the current packet into `reviews/<name>/channel.log`, once. A lens file that names a packet, and from
the first packet on every lens file, counts in `awb review pass` only when it is sealed with exactly its bytes and
carries the packet of the text and request of now:

- a lens judged on another text or request does not count (the packet differs);
- a lens changed after its seal does not count (its hash differs), so no finding is closed by editing the file;
- a sealed lens never carries "confirmed-fixed" or "softened": those are the author's word about his own fix. A
  finding is closed by rewriting the text and running the review again, which judges the new text.

Before any packet a lens file without one is the old shape and counts as before; record.json keeps their number as
`unbound`. Making the channel mandatory for those too would change the setup of about 40 tests that write lens files
by hand, so it waits for the owner.

The channel runs under the same user as the session, so a session that sets out to forge a seal can (see
docs/limits.md): the commit gate and the owner's own review stay the backstop. What the channel stops is the easy
way out, a hand edit of a verdict or a verdict carried over to another text.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from awb import review

REVIEW_MAX_TOKENS = 60_000
BYTES_PER_TOKEN = 4
REVIEW_MAX_BYTES = REVIEW_MAX_TOKENS * BYTES_PER_TOKEN
SUMMARY_MAX = 2000
"""The most a note of the author may carry into a review, in characters."""

PACKET = "packet"
PACKET_FILE = "packet.json"
CHANNEL = "channel.log"
HAND_OUTCOMES = ("confirmed-fixed", "softened")
PACKET_PARTS = ("contract.md", "deliverable.txt", "claims.tsv", "checks.json", "summary.md")
CLAIM_COLUMNS = tuple(c for c in review.CLAIM_FIELDS if c != "verdict")


class TooBig(review.Refused):
    """The review material is above the cap: split the deliverable."""


def too_big_message(size: int) -> str:
    return ("the review material is %d bytes (about %d tokens), above the cap of %d tokens (%d bytes): a review "
            "never cuts its input, so split the deliverable into parts and review each part"
            % (size, size // BYTES_PER_TOKEN, REVIEW_MAX_TOKENS, REVIEW_MAX_BYTES))


def size_problem(size: int) -> str | None:
    return too_big_message(size) if size > REVIEW_MAX_BYTES else None


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def packet_id(path: Path, folder: Path) -> str:
    """The id of the packet of the deliverable at `path` and the contract in its review `folder` as they are now."""
    contract = review._file_bytes(Path(folder) / review.CONTRACT)
    data = review._read_bytes(Path(path))
    return _sha(("awb-review-packet\n%s\n%s\n" % (_sha(data), _sha(contract))).encode("ascii"))[:16]


def _channel_lines(folder: Path) -> list[list[str]]:
    try:
        raw = review._file_text(Path(folder) / CHANNEL)
    except FileNotFoundError:
        return []
    return [line.split(" ") for line in raw.splitlines() if line.strip()]


def _append(folder: Path, line: str) -> None:
    fd = os.open(Path(folder) / CHANNEL, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o640)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def channel_open(folder: Path) -> bool:
    """True once a packet was issued for this review: from then on every lens file must come through the channel."""
    return any(p[0] == "packet" for p in _channel_lines(folder))


def _seals(folder: Path) -> dict[tuple[str, str], str]:
    return {(p[1], p[2]): p[3] for p in _channel_lines(folder) if p[0] == "seal" and len(p) == 4}


def _claims_without_verdict(path: Path) -> str:
    rows = review.load_claims(path) if path.exists() else []
    out = ["\t".join(CLAIM_COLUMNS)]
    for r in rows:
        out.append("\t".join(review._cell(getattr(r, c)) for c in CLAIM_COLUMNS))
    return "\n".join(out) + "\n"


def _parts(path: Path, folder: Path, summary: str | None) -> dict[str, bytes]:
    data = review._read_bytes(path)
    if review._read_plain(data) is not None:
        text, _ = review._deliverable_text(path, data)
    else:
        with review._review_snapshot(path, data) as snap:
            text, _ = review._deliverable_text(snap, data)
    l0 = review.l0(path)
    parts = {
        "contract.md": review._file_bytes(folder / review.CONTRACT),
        "deliverable.txt": text.encode("utf-8"),
        "claims.tsv": _claims_without_verdict(folder / review.CLAIMS).encode("utf-8"),
        "checks.json": (json.dumps({"l0": l0.summary()}, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    }
    if summary is not None:
        parts["summary.md"] = summary.encode("utf-8")
    return parts


def _remove_packet(folder: Path) -> None:
    shutil.rmtree(Path(folder) / PACKET, ignore_errors=True)


@review._serialized
def build(deliverable, summary: str | None = None) -> dict:
    """`awb review packet`: write the packet of the deliverable, or refuse it (TooBig, Refused for a long note)."""
    path, project, rel = review._existing_file(deliverable)
    folder = review.review_dir(project, rel)
    if not (folder / review.CONTRACT).is_file():
        raise review.ReviewError("no contract: run awb review init first")
    if summary is not None and len(summary) > SUMMARY_MAX:
        raise review.Refused("the note is %d characters, above the cap of %d: give the reviewer the artefact, the "
                             "checks and the request, and at most a short note" % (len(summary), SUMMARY_MAX))
    parts = _parts(path, folder, summary)
    size = sum(len(v) for v in parts.values())
    problem = size_problem(size)
    if problem:
        _remove_packet(folder)
        raise TooBig(problem)
    pid = packet_id(path, folder)
    _remove_packet(folder)
    out = folder / PACKET
    for name, data in parts.items():
        review._write_atomic(out / name, data.decode("utf-8"))
    meta = {"id": pid, "deliverable": "%s/%s" % (review.DELIVERABLES, rel), "bytes": size,
            "tokens_estimate": size // BYTES_PER_TOKEN, "cap_tokens": REVIEW_MAX_TOKENS,
            "sha256": {k: _sha(v) for k, v in parts.items()}}
    review._write_atomic(out / PACKET_FILE, json.dumps(meta, indent=2, sort_keys=True) + "\n")
    if ["packet", pid] not in [p[:2] for p in _channel_lines(folder)]:
        _append(folder, "packet %s" % pid)
    return meta


def _lens(path: Path):
    try:
        data = review._json_file(path)
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _hand_closed(data: dict) -> int:
    findings = data.get("findings")
    if not isinstance(findings, list):
        return 0
    return sum(1 for f in findings if isinstance(f, dict) and f.get("outcome") in HAND_OUTCOMES)


@review._serialized
def seal(deliverable) -> tuple[list[str], list[str]]:
    """`awb review seal`: seal every lens file of the current packet once. Returns (sealed, refused) lens names."""
    path, project, rel = review._existing_file(deliverable)
    folder = review.review_dir(project, rel)
    if not channel_open(folder):
        raise review.ReviewError("no packet: run awb review packet first")
    pid = packet_id(path, folder)
    seals = _seals(folder)
    sealed, refused = [], []
    for f in review._lens_files(folder / review.LENSES):
        data = _lens(f) if f.is_file() else None
        if data is None or data.get("packet") != pid:
            continue
        digest = _sha(review._file_bytes(f))
        old = seals.get((f.name, pid))
        if old == digest:
            continue
        if old is not None or _hand_closed(data):
            refused.append(f.name)
            continue
        _append(folder, "seal %s %s %s" % (f.name, pid, digest))
        sealed.append(f.name)
    return sealed, refused


def _unbound_lenses(folder: Path) -> list[dict]:
    out = []
    for f in review._lens_files(Path(folder) / review.LENSES):
        data = _lens(f) if f.is_file() else None
        if data is not None and "packet" not in data:
            out.append(data)
    return out


def unbound(folder: Path) -> int:
    """How many lens files carry no packet: the record keeps the count."""
    return len(_unbound_lenses(folder))


def problems(path: Path, folder: Path, tier: int) -> list[str]:
    """What `awb review pass` refuses for the input cap and the channel."""
    out: list[str] = []
    if tier >= 2:
        try:
            text, _ = review._deliverable_text(path)
            size = len(text.encode("utf-8")) + len(review._file_bytes(Path(folder) / review.CONTRACT))
        except (OSError, review.ReviewError):
            size = 0
        problem = size_problem(size)
        if problem:
            out.append(problem)
    strict = channel_open(folder)
    pid = packet_id(path, folder)
    seals = _seals(folder)
    for f in review._lens_files(Path(folder) / review.LENSES):
        data = _lens(f) if f.is_file() else None
        label = "the lens %s" % f.name
        if data is None:
            continue   # lens_summary already names a malformed file
        if not strict and "packet" not in data:
            continue   # an unbound lens before any packet: counted as unbound in the record
        if data.get("packet") != pid:
            out.append("%s was not judged on the text and request of now: run the review on the packet again" % label)
            continue
        if _hand_closed(data):
            out.append("%s closes a finding by hand: rewrite the text and run the review again, the new run "
                       "decides" % label)
            continue
        if seals.get((f.name, pid)) != _sha(review._file_bytes(f)):
            out.append("%s did not come through the review channel or changed after its seal: run the review "
                       "again" % label)
    return out
