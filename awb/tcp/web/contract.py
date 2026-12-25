"""The contract of the web API: docs/api/openapi.yaml is written from this module and checked against it.

The web console talks to one gateway. Behind it the project, tenant, creation, materials and chat backends answer
under /api/. This module describes those routes as deployed on 2026-10-02, in OpenAPI 3.1: every field, every
status, every error text and a safe example of each answer. It is the only source of the file: `awb api write`
writes it, `awb api check` and tests/test_web_contract.py refuse a file that drifted from this module, an example
that does not fit its own schema, an unresolved reference or an operation without its state.

Every operation carries x-awb-state: deployed runs in production as written, repository exists in the repository
only. The examples carry codes and invented values only: no name, no secret and no id the gate would refuse (a
request id or a hash repeats one character).

Standard library only. The YAML writer covers this document: block mappings and sequences, plain scalars only where
YAML 1.1 and 1.2 both read them as the same string, double quotes everywhere else and literal blocks for texts of
several lines.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import re
import sys
from pathlib import Path

from awb import codes

REPO = Path(__file__).resolve().parents[3]
CONTRACT_FILE = REPO / "docs" / "api" / "openapi.yaml"
VERSION = "0.1.0"
DEPLOYED = "2026-10-02"
STATES = ("deployed", "repository")
METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")

PROJECT_CODE = "^%s$" % codes.TCP_PROJECT
CUSTOMER_CODE = "^%s$" % codes.CUST
REQUEST_ID = r"^[a-f0-9]{32}$"
MATERIAL_ID = r"^M-[A-Z]{24}$"
SOURCE_ID = r"^[a-f0-9]{64}$"
TENANT_KINDS = ["ecs", "evs", "eip", "vpc", "ims"]
DEPLOYED_KINDS = ["engagement", "lab", "topic", "code"]
REPOSITORY_KINDS = ["query", "project"]
READS_AS = {"engagement": "query", "topic": "query", "code": "query", "lab": "project"}
NEXT_PAGES = ["/", "/ask"]   # where a sign-in may go: the console and the one server-rendered page left

# Invented sample values. An id or a hash repeats one character, so the gate never reads it as a real one.
REQ = "f" * 32
ETAG = "a" * 32
SOURCE = "e" * 64
SOURCE2 = "d" * 64
MAT = "M-ABCDEFGHIJKLMNOPQRSTUVWX"
MAT2 = "M-BCDEFGHIJKLMNOPQRSTUVWXY"
SNAPSHOT = dt.datetime(2026, 10, 4, 9, 25, 3, tzinfo=dt.timezone.utc)

# Error texts used by more than one route, exactly as the deployed backends send them.
SIGNED_OUT = "Sign in to open the project data."
LOCKED_REGISTER = "The customer register is locked or unavailable. Retry this submission when it is unlocked."
BUSY_REGISTER = "The vault daemon is reloading, try again. Retry this submission in a moment."
NOT_FINISHED = "The operation could not finish. Retry the same submission to check its result."
OTHER_SUBMISSION = "This request already belongs to another submission. Reopen the form."
INPUT_DOWN = "The input service is unavailable. Check the bucket connection and vault."
NO_PROJECT = "Project not found."
CUSTOMER_RETIRED = "The customer is unavailable or retired."
REOPEN = "Reopen this project before importing files."
CUSTOMER_CHANGED = "The project customer changed. This input cannot be used in its new context."
NOT_READY = "The selected input is not ready in this project."
KEYS_LOCKED = "The key service is locked. The owner unlocks it in his terminal."
KEYS_DOWN = "The key service is unavailable. Try again later."
PROJECT_READ_FAILED = (
    "The data check is locked. Project content was not returned.",
    "The data check is unavailable. Project content was not returned.",
    "The registered project folder cannot be opened safely.",
    "The registered project folder is unavailable.",
    "Project data could not be read. Try again shortly.",
)
CHECK_LOCKED = "The data check is locked. Nothing was sent."
CHECK_DOWN = "The data check is unavailable. Nothing was sent."
USAGE_DOWN = "The usage record is unavailable. No new questions can be sent."
NAME_FOUND = "The text contains a name, address or protected value. Use project and customer codes."
BUSY = "Another answer is being prepared. Try again when it finishes."
BUDGET_SPENT = ("The budget of today is used up: all users of this console share 40 questions and 300,000 tokens a day. "
                "It starts again at 00:00 UTC.")
SHORT_BUDGET = ("What is left of the budget of today is too little for an answer. Your question did not count. The budget "
                "starts again at 00:00 UTC.")
NO_ANSWERS = (
    ("The answer service has no credit left, so nobody gets an answer right now. Your question did not count. Tell the "
     "owner of this console that the key needs credit.", "credit"),
    ("The answer service does not accept the key of this console. Your question did not count. Tell the owner of this "
     "console that the key is not readable or not valid.", "credit"),
    ("The answer service is overloaded or has a fault right now. Your question did not count. Try again in a few "
     "minutes.", "service"),
    ("The answer service cannot be reached from this console. Your question did not count. Tell the owner of this "
     "console when it stays like this.", "service"),
    ("The answer service did not accept the request. Your question did not count. Tell the owner of this console, the "
     "fault is on this side.", "service"),
    ("The answer service did not answer in time. The question may have been charged, so it counts. Try again with a "
     "shorter question.", "service"),
)
"""The sentences of awb/tcp/ask.py for a call of the model service without an answer, each with its reason."""
PROJECT_GONE = "This project is unavailable."
CONTEXT_FAILED = "Project context could not be loaded. Nothing was sent."
SNAPSHOT_TOO_LARGE = "The project snapshot is too large."
COPY_FAILED = (
    "The imported working copy is unavailable.",
    "The imported working copy changed. Import it again before use.",
    "The working copy contains protected values. Owner review is required.",
)
SCOPE_NOTE = ("Counts cover resources visible to the connected account in the configured regions. "
              "They are not filtered by creator.")
COVERAGE_NOTE = ("Coverage: ECS servers, EVS disks, elastic IPs, VPCs and private images. "
                 "Other services are not included.")
LISTING_ERRORS = [
    "The read connection is unavailable.",
    "Read access unavailable (HTTP <status>).",
    "Read access unavailable.",
    "The service returned no readable inventory.",
    "The service returned an incomplete inventory.",
    "Inventory pagination repeated a resource.",
    "The inventory is incomplete.",
    "The inventory exceeds the supported page limit.",
]
GATEWAY_LINES = ["Invalid host.", "Invalid request target.", "Not found.", "Method not allowed.",
                 "The site is busy. Try again in a moment."]
IMPORT_MESSAGES = [
    "Waiting for processing.",
    "Downloading and checking the selected version.",
    "Adding the checked working copy to the project.",
    "Checking publication of the saved working copy.",
    "Ready text copy. Embedded images are not included.",
    "The same content is already imported as <id>.",
    "Unrecognised names require owner review in the intake report. Register or approve them, then retry.",
    "The original could not be sealed. Owner review is required before release.",
    "The document could not be read completely. Review it or provide a supported text version.",
    "The document could not be read completely. Provide a supported text version.",
    "No usable text was extracted from this file.",
    "This task description may contain private information. Use the customer source or ask the owner to review it.",
    "This file contains no readable text.",
    "Extracted text is too large. Split this document into smaller files.",
    "The working copy contains protected values. Owner review is required.",
    "The staged document changed. Owner review is required.",
    "The filename is unsupported.",
    "The file exceeds the import limit.",
    "The source changed. Refresh the file list and import its current version.",
    "The project customer changed. Import again with the correct customer.",
    "Import stopped. Check the connection and vault, then retry. Source files were preserved.",
    "Processing was interrupted. Retry the import; source files were preserved.",
    "Processing timed out or stopped. Retry with a smaller supported document.",
    "The working copy failed its final data check.",
    "The project is unavailable or its customer changed.",
    "The registered project folder is unsupported.",
    "An input with this identifier already exists with different content.",
    "The local response exceeds the size limit.",
    "The AWB bucket connection is not configured.",
    "Bucket read access is unavailable (HTTP <status>).",
    "The bucket could not be read. Try again later.",
    "Project not found.",
    "Reopen this project before importing files.",
    "The customer is unavailable or retired.",
    KEYS_LOCKED,
    KEYS_DOWN,
    "Ready text copy from the project folder.",
]
TURN_FAILURES = [
    SHORT_BUDGET, *(text for text, _ in NO_ANSWERS),
    "The model returned no usable usage record. The token allowance remains reserved.",
    "The model declined this question.",
    "The model returned an empty answer.",
    "The model requested an unsupported tool.",
    "The model returned no usable tool request.",
    "The answer reached its tool limit. Ask a narrower question.",
    "The answer did not fit in the token limit. Ask a narrower question.",
    "The answer could not be completed. It will not be resent automatically.",
    "The service restarted before completion. This request will not be resent automatically.",
    CHECK_LOCKED,
    CHECK_DOWN,
    NAME_FOUND,
    USAGE_DOWN,
]

DESCRIPTION = "\n".join((
    "The HTTP interface of the Architect Workbench web console. The console page and every route below are served",
    "by one gateway. It checks the session and the request, then hands the request to the backend that owns the",
    "route.",
    "",
    "State: this document describes what is deployed, the gateway and the backends of 2026-10-02. Production is",
    "frozen while the backend moves into the repository. Every operation carries x-awb-state: deployed runs in",
    "production as written here, repository exists in the repository only and is not deployed yet.",
    "",
    "One change waits in the repository: the project kinds. The deployed backend knows engagement, lab, topic and",
    "code. The repository knows query and project and reads the old words as one of them (schema Kind).",
    "GET /api/project-options always serves the kinds of the running backend.",
    "",
    "Planned, not in this version: the same routes under /api/v1/ with the old paths kept until the interface has",
    "switched, and GET /api/v1/version with the backend commit and the time of the deploy.",
    "",
    "Rules for every route:",
    "- Customers, projects and tenants appear as codes (CUST-Q7M4, tcp-q7m4, test-1). Only /api/customers carries",
    "  registered names, for the owner's own console.",
    "- A backend answers JSON. A refusal is {\"error\": \"<one sentence>\"}, at times with field, terminal, code or",
    "  matches. A refusal of the gateway itself is one line of text/html.",
    "- A write carries request_id, 32 lower-case hex characters made by the browser for one submission. The same",
    "  request_id with the same content returns the first result, so a retry after a broken connection is safe.",
    "  The same request_id with other content is refused with 409.",
    "- A POST needs the session cookie, the site's own Origin, Sec-Fetch-Site same-origin or none, one",
    "  Content-Length of at most 16384 bytes and the content type of its route.",
    "- Times are ISO 8601 in UTC unless a field says otherwise. HEAD works wherever GET does.",
    "- Without a session every /api/ route answers 401 and a page answers 303 to /login.",
    "- Any path: a wrong host gets 400 Invalid host., a target that is not a path 400 Invalid request target.,",
    "  an unknown path 404 Not found. and a method other than GET, HEAD or POST 405 Method not allowed., each as",
    "  one line of text/html (info.x-awb-texts). Without a session, when 64 requests without a session are already",
    "  open, any path gets 503 The site is busy. Try again in a moment. with Retry-After: 5; when 4 of them from the",
    "  same address (the /64 of an IPv6 address) are already open, any path gets 429 with the same text and",
    "  Retry-After: 5, before a byte of the body is read. The headers of any request and the body of a request",
    "  without a session must arrive within 5 seconds (408 Request timed out. for a body, the connection closed",
    "  for headers); a request with a session has 20 seconds for its body.",
    "",
    "The gateway also serves the server-rendered Ask page /ask. It is HTML, the console does not call it and it is",
    "not part of this contract. The portal's pages /kb, /price, /projects, /reviews, /tenants and /health went",
    "with the portal on 2026-10-17: the console reads /api/kb, /api/price, /api/usage, /api/projects, /api/board",
    "and /api/tenants instead.",
    "",
    "The owner host (T9 step 2, repository): a second host name, owner_host of /etc/awb/paths.conf, served by the",
    "same gateway with its own exact Origin. Its sign-in is /login there with the username, the password and a",
    "six-digit code of the owner's authenticator app (fields csrf, username, password, code); a wrong password, a",
    "wrong or used code and a name that waits get one answer, The username, password or code is incorrect., and",
    "each failure moves that name's next try 1 to 60 seconds ahead, never a lock. It sets __Host-awb-owner",
    "(Secure, HttpOnly, SameSite=Strict, no Max-Age: 15 minutes idle, one hour at most); the main host never sets",
    "it and the owner host never accepts __Host-awb-session. GET / there is the owner page of the release. The",
    "operations with the server owner_host and the security owner live there only: on the main host GET and POST",
    "/api/customers, /api/customer-operations/{request_id}, POST /api/projects, /api/project-operations/{request_id},",
    "every /api/projects/{code}/materials route and every /api/owner/ route answer 404 Not found. before any",
    "backend is asked. The reader routes answer on both hosts. A POST on the owner host also needs Sec-Fetch-Site",
    "same-origin and the header X-AWB-CSRF with the csrf of GET /api/owner/state. No operation unlocks, locks or",
    "takes a passphrase or a key.",
))


# ---------------------------------------------------------------------------------------------------- builders

def _typed(kind: str, description: str, nullable: bool, extra: dict) -> dict:
    s: dict = {"type": [kind, "null"] if nullable else kind}
    if description:
        s["description"] = description
    s.update(extra)
    return s


def string(description: str = "", nullable: bool = False, **extra) -> dict:
    return _typed("string", description, nullable, extra)


def integer(description: str = "", nullable: bool = False, **extra) -> dict:
    return _typed("integer", description, nullable, extra)


def number(description: str = "", nullable: bool = False, **extra) -> dict:
    return _typed("number", description, nullable, extra)


def boolean(description: str = "") -> dict:
    return _typed("boolean", description, False, {})


def array(items: dict, description: str = "", **extra) -> dict:
    s: dict = {"type": "array"}
    if description:
        s["description"] = description
    s["items"] = items
    s.update(extra)
    return s


def _nullable_obj(properties: dict, nullable: bool = True, description: str = "") -> dict:
    """An answer object that may be null."""
    return {**obj(properties, description=description), "nullable": nullable}


def obj(properties: dict, required: list | None = None, description: str = "", closed: bool = False) -> dict:
    """An object. Every property is required unless `required` names fewer. A request is closed: the backend
    refuses fields it does not know. An answer stays open, so a new field is an additive change."""
    s: dict = {"type": "object"}
    if description:
        s["description"] = description
    s["properties"] = properties
    req = list(properties) if required is None else list(required)
    if req:
        s["required"] = req
    if closed:
        s["additionalProperties"] = False
    return s


def _nullable(schema: dict) -> dict:
    """The object schema, null allowed in its place."""
    return {**schema, "type": [schema["type"], "null"]}


def ref(name: str) -> dict:
    return {"$ref": "#/components/schemas/" + name}


def _slug(text: str, taken: dict) -> str:
    base = "-".join(re.findall(r"[a-z0-9]+", text.lower())[:5]) or "example"
    slug, n = base, 2
    while slug in taken:
        slug, n = "%s-%d" % (base, n), n + 1
    return slug


def _examples(values: dict) -> dict:
    return {name: {"value": value} for name, value in values.items()}


def answer(description: str, schema: dict, examples: dict, media: str = "application/json", headers=None) -> dict:
    r: dict = {"description": description}
    if headers:
        r["headers"] = headers
    r["content"] = {media: {"schema": schema, "examples": _examples(examples)}}
    return r


def refusal(description: str, *messages) -> dict:
    """A refusal of a backend: {"error": ...}. One example per message, a str or a dict with the extra fields."""
    values: dict = {}
    for m in messages:
        value = {"error": m} if isinstance(m, str) else dict(m)
        values[_slug(value["error"], values)] = value
    return answer(description, ref("Error"), values)


def gateway(description: str, *lines: str) -> dict:
    """A refusal of the gateway itself: one line of text, sent as text/html."""
    values: dict = {}
    for line in lines:
        values[_slug(line, values)] = line + "\n"
    return answer(description, {"type": "string"}, values, media="text/html")


def redirect(description: str, location: str, cookie: str = "") -> dict:
    headers = {"Location": {"description": location, "schema": {"type": "string"}}}
    if cookie:
        headers["Set-Cookie"] = {"description": cookie, "schema": {"type": "string"}}
    return {"description": description, "headers": headers}


def merge(*maps: dict) -> dict:
    """Responses by status from several sources. One status keeps every content type and every example."""
    out: dict = {}
    for m in maps:
        for status, resp in m.items():
            if status not in out:
                out[status] = copy.deepcopy(resp)
                continue
            have = out[status]
            if resp["description"] not in have["description"]:
                have["description"] += " " + resp["description"]
            for media, body in resp.get("content", {}).items():
                content = have.setdefault("content", {})
                if media in content:
                    known = content[media]["examples"]
                    for name, ex in body["examples"].items():
                        if all(other["value"] != ex["value"] for other in known.values()):
                            known[_slug(name, known)] = copy.deepcopy(ex)
                else:
                    content[media] = copy.deepcopy(body)
    return out


API_COMMON = {
    "401": refusal("No valid session. Sign in first.", SIGNED_OUT),
    "502": gateway("The backend did not answer, or its answer was too large.",
                   "The AWB service is temporarily unavailable.", "The response was too large."),
}
POST_COMMON = {
    "400": gateway("The gateway refused the request.", "A single content length is required.", "Incomplete request."),
    "403": gateway("The gateway refused a request from another site.",
                   "Open Ask on the AWB site to submit a question.", "Cross-site requests are not allowed."),
    "408": gateway("The body did not arrive in time.", "Request timed out."),
    "413": gateway("The body is larger than 16384 bytes.", "Request is too large."),
    "415": gateway("The body has the wrong content type.", "Use the Ask form."),
}
PAGE_SIGNED_OUT = {"303": redirect("No valid session.", "/login?next=<the page, or / for any other path>")}


def operation(op_id: str, tag: str, summary: str, responses: dict, *, description: str = "",
              parameters: list | None = None, body: dict | None = None, api: bool = True, post: bool = False,
              security: list | None = None, state: str | None = None) -> dict:
    """One operation. A route without a state gets none and `check` names it (C16: it counted as deployed)."""
    op: dict = {"operationId": op_id, "tags": [tag], "summary": summary}
    if description:
        op["description"] = description
    if parameters:
        op["parameters"] = parameters
    if body is not None:
        op["requestBody"] = body
    resp = merge(responses, API_COMMON if api else {}, POST_COMMON if post else {})
    op["responses"] = dict(sorted(resp.items()))
    if security is not None:
        op["security"] = security
    if state is not None:
        op["x-awb-state"] = state
    return op


def json_body(schema: str, examples: dict, description: str = "") -> dict:
    b: dict = {"required": True}
    if description:
        b["description"] = description
    b["content"] = {"application/json": {"schema": ref(schema), "examples": _examples(examples)}}
    return b


def form_body(schema: dict, examples: dict) -> dict:
    return {"required": True,
            "content": {"application/x-www-form-urlencoded": {"schema": schema, "examples": _examples(examples)}}}


def path_param(name: str, description: str, pattern: str) -> dict:
    return {"name": name, "in": "path", "required": True, "description": description,
            "schema": {"type": "string", "pattern": pattern}}


CODE = path_param("code", "The project code: tcp- and four characters of a to z and 2 to 7.", PROJECT_CODE)
REQUEST = path_param("request_id", "The request_id of the submission.", REQUEST_ID)
MATERIAL = path_param("material_id", "An import of this project: M- and 24 capital letters.", MATERIAL_ID)


# ---------------------------------------------------------------------------------------------------- examples

P_QUERY = {"code": "tcp-k2wd", "kind": "query", "customer": "none", "state": "active", "created": "2026-10-01",
           "goal": "Compare the object storage classes of TCP for archive data", "goal_redacted": False,
           "open_items": 2, "live_resources": 0, "updated": "2026-10-03T16:40:12.511204+00:00",
           "status": {"summary": "The prices of the three storage classes are fetched.",
                      "next": "Compare the retrieval fees.", "updated": "2026-10-03T16:40:12.511204+00:00",
                      "behind": 0, "redacted": False}}
P_HOLDS = {"bucket_grants": [{"tenant": "tcp-10491", "bucket": "lab-images"}], "kept_buckets": ["awb-lab-kept-one"],
           "lab_run": {"id": "run-20261128-071500-ab2c", "tenant": "tcp-10491", "started": "2026-11-28T07:15:00Z",
                       "last_call": "2026-11-28T09:00:00Z", "calls": 12, "live_creates": 2, "kept": 1,
                       "progress": {"step": 3, "of": 7, "at": "2026-11-28T09:00:00Z",
                                    "next": "2026-11-28T09:20:00Z"}}}
P_LAB = {"code": "tcp-m3fx", "kind": "lab", "customer": "none", "state": "active", "created": "2026-09-30",
         "goal": "Test a virtual firewall appliance on a test tenant", "goal_redacted": False,
         "open_items": 5, "live_resources": 3, "updated": "2026-10-02T11:05:47.902114+00:00",
         "status": {"summary": "The appliance image is imported; its boot waits on a disk controller.",
                    "next": "Repeat the boot test once the controller is offered.",
                    "updated": "2026-10-01T20:58:03.120411+00:00", "behind": 3, "redacted": False}}
P_CUSTOMER = {"code": "tcp-q7m4", "kind": "engagement", "customer": "CUST-Q7M4", "state": "closed",
              "created": "2026-09-22", "goal": "Plan the move of the customer's file servers to TCP",
              "goal_redacted": False, "open_items": 0, "live_resources": None, "updated": None,
              "status": {"summary": None, "next": None, "updated": None, "behind": None, "redacted": False}}
P_DETAIL = dict(P_QUERY, documents={
    "SCOPE.md": {"text": "# Scope\n\n- goal: Compare the object storage classes of TCP for archive data\n",
                 "status": "available", "redacted": False, "modified": "2026-10-01T09:02:31.104577+00:00"},
    "STATE.md": {"text": "# State\n\nStatus: The prices of the three storage classes are fetched.\nNext: Compare the "
                         "retrieval fees.\n", "status": "available",
                 "redacted": False, "modified": "2026-10-03T16:40:12.511204+00:00"},
    "OPEN.md": {"text": "# Open\n\n- confirm the retrieval fee\n- check the minimum storage time\n",
                "status": "available", "redacted": False, "modified": "2026-10-03T16:31:55.020931+00:00"},
    "RESOURCES.md": {"text": "", "status": "missing", "redacted": False, "modified": None},
}, deliverables={"status": "available", "truncated": False, "items": [
    {"file": "deliverables/storage-classes.md", "state": "valid", "tier": 1, "redacted": False}]},
    waiting={"items": [], "total": 0},
    app={"host": "awb-test", "folder": "/work/tcp-k2wd"},
    requests={"status": "available", "minutes": 35, "items": [
        {"date": "2026-10-03", "start": "2026-10-03T14:10+02:00", "end": "2026-10-03T14:45+02:00",
         "kind": "inquiry", "tags": ["obs"], "minutes": 35, "done": "Checked the bucket policy of a partner document"}]},
    fetched_at="2026-10-04T09:30:00.120034+00:00")
P_BOARD = {"source": "AWB project register", "generated_at": "2026-10-06T12:00:00.204511+00:00",
           "summary": {"projects": 2, "current": 1, "lagging": 1, "without_status": 0},
           "projects": [
               dict(P_QUERY, waiting_on={"items": [], "total": 0},
                    waiting={"items": [], "total": 0},
                    app={"host": "awb-test", "folder": "/work/tcp-k2wd"},
                    open={"items": ["confirm the retrieval fee", "check the minimum storage time"], "total": 2},
                    deliverables={"status": "available", "counts": {"valid": 1}}, board_redacted=False),
               dict(P_LAB, waiting_on={"items": ["A ticket to the operator on the disk controller."], "total": 1},
                    waiting={"items": [{"text": "A ticket to the operator on the disk controller.",
                                        "where": "project session"}], "total": 1},
                    open={"items": ["boot test on the second flavor", "token path", "test instance", "EIP",
                                    "Terraform deployment"], "total": 5},
                    deliverables={"status": "available", "counts": {"valid": 3, "stale": 1}},
                    board_redacted=False)],
           "build": "build: B-001 done 11:40, B-002 asked; live eb928d2, main 1a2b3c4, 1 not deployed",
           "steps": [{"about": "tcp-q7m4", "who": "project session", "what": "awb review status"}],
           "platform": {"events": [
               {"type": "incident", "status": "analysing", "impact": 2, "start": "2026-10-06T09:40:00Z", "end": None,
                "regions": ["EU-DE"], "title": "Degraded access to the object store", "id": 412},
               {"type": "maintenance", "status": "planned", "impact": 1, "start": "2026-10-09T22:00:00Z",
                "end": "2026-10-10T02:00:00Z", "regions": ["EU-DE", "EU-NL"], "title": "Network maintenance",
                "id": 415}],
               "pulled": "2026-10-06T11:45:02Z", "attempted": "2026-10-06T11:45:02Z", "result": "ok",
               "stale": False}}
TAGS = ["ecs", "obs", "vpc"]
BUDGET = {"questions_left": 31, "tokens_left": 254880, "daily_questions": 40, "daily_tokens": 300000,
          "resets": "00:00 UTC"}
TURN = {"id": REQ, "project": "tcp-k2wd", "question": "Which storage class fits data that is read once a year?",
        "answer": "The cold class fits: it has the lowest storage price, and reading data back costs a retrieval fee.",
        "status": "complete", "error": "", "created": "2026-10-04T09:31:02.551203+00:00",
        "completed": "2026-10-04T09:31:09.004417+00:00", "tokens": 5120, "tools": "[\"kb_find\", \"price_find\"]",
        "context_time": "2026-10-04 09:31 UTC", "material_ids": "[]", "material_sources": "[]"}
PENDING = dict(TURN, answer="", status="pending", completed=None, tokens=0, tools="[]",
               material_ids="[\"%s\"]" % MAT,
               material_sources="[{\"id\": \"%s\", \"file\": \"%s.md\", \"version\": 1, "
                                "\"imported\": \"2026-10-03T08:15\", \"truncated\": false}]" % (MAT, MAT))
RESOURCES = [
    {"handle": "ecs-1a2b3c4d", "kind": "ecs", "region": "eu-de", "state": "ACTIVE", "size": "s3.large.2",
     "amount": None, "project": "tcp-m3fx", "project_source": "tag", "expiry": "2026-10-31",
     "created": "2026-09-30T10:12:44+00:00"},
    {"handle": "evs-5e6f7a8b", "kind": "evs", "region": "eu-de", "state": "in-use", "size": "40 GiB", "amount": 40,
     "project": "tcp-m3fx", "project_source": "tag", "expiry": "2026-10-31", "created": "2026-09-30T10:12:40+00:00"},
    {"handle": "vpc-9c0d1e2f", "kind": "vpc", "region": "eu-de", "state": "OK", "size": "", "amount": None,
     "project": "", "project_source": None, "expiry": "", "created": None},
]
_COST_ITEM = {"tenant": "test-1", "region": "eu-de", "os": "", "attached": "", "unit_price": None, "unit": "",
              "record": "", "reason": "", "remarks": [], "project": "tcp-m3fx", "project_source": "tag", "note": None}
COST_ITEMS = [
    dict(_COST_ITEM, handle="ecs-1", kind="ecs", state="ACTIVE", size="s3.large.2", os="linux", status="priced",
         monthly=62.05, unit_price="0.085000", unit="h", record="TEST_S3_LARGE_2_LNX"),
    dict(_COST_ITEM, handle="evs-2", kind="evs", state="available", size="100 GB SSD", status="priced", monthly=12.0,
         unit_price="0.120000", unit="GB/month", record="TEST_EVS_SSD", project="no project", project_source="none"),
    dict(_COST_ITEM, handle="evs-1", kind="evs", state="in-use", size="40 GB SSD", attached="ecs-1", status="priced",
         monthly=4.8, unit_price="0.120000", unit="GB/month", record="TEST_EVS_SSD", project_source="server"),
    dict(_COST_ITEM, handle="eip-1", kind="eip", state="DOWN", size="5 Mbit/s", status="no price", monthly=None,
         reason="no record of an elastic IP in the price API (it covers part of the catalog, KB-RMW2)",
         remarks=["bandwidth and traffic not counted"], project="no project", project_source="none",
         note="kept by the owner: the address of a demo"),
]
COST = {
    "computed": "2026-10-04T09:30:00Z", "currency": "EUR", "hours_per_month": 730, "total": 78.85, "no_price": 1,
    "complete": False, "unknown_tenants": [],
    "prices": [{"region": "eu-de", "state": "list", "fetched_at": "2026-10-04 09:30 UTC",
                "cached_at": "2026-10-04 06:00:00", "age_days": 0, "records": 7, "reason": ""}],
    "tenants": [{"alias": "test-1", "snapshot": "2026-10-04", "taken": "2026-10-04T06:00:00Z", "status": "complete",
                 "unreadable": [], "items": 4, "no_price": 1, "total": 78.85}],
    "by_kind": [{"kind": "ecs", "amount": 62.05, "items": 1, "no_price": 0},
                {"kind": "evs", "amount": 16.8, "items": 2, "no_price": 0},
                {"kind": "eip", "amount": 0.0, "items": 1, "no_price": 1}],
    "by_project": [{"project": "tcp-m3fx", "amount": 66.85, "items": 2, "no_price": 0},
                   {"project": "no project", "amount": 12.0, "items": 2, "no_price": 1}],
    "top": [{"tenant": "test-1", "handle": h, "kind": k, "monthly": m}
            for h, k, m in (("ecs-1", "ecs", 62.05), ("evs-2", "evs", 12.0), ("evs-1", "evs", 4.8))],
    "waste": [{"group": "stopped_server_disks", "label": "disks of stopped servers", "amount": 0.0, "items": []},
              {"group": "unattached_disks", "label": "disks not attached", "amount": 12.0,
               "items": [{"tenant": "test-1", "handle": "evs-2", "kind": "evs", "monthly": 12.0}]},
              {"group": "unbound_eips", "label": "elastic IPs not bound", "amount": 0.0, "items": []}],
    "items": COST_ITEMS,
    "notes": [{"handle": "test-1/eip-1", "note": "kept by the owner: the address of a demo", "date": "2026-10-03"}],
}
INVENTORY = {
    "cost": COST,
    "tenants": [{
        "alias": "test-1", "name": "test-1", "old_alias": None, "project_grants": True, "regions": ["eu-de"],
        "domain_digits": "00000001",
        "domain_status": "available",
        "scope": "accessible", "scope_label": "All resources visible to the connected account",
        "ownership_verified": False, "collected_at": "2026-10-04T09:25:03+00:00",
        "coverage": [{"region": "eu-de", "kind": "ecs", "status": "complete", "count": 1},
                     {"region": "eu-de", "kind": "evs", "status": "complete", "count": 1},
                     {"region": "eu-de", "kind": "eip", "status": "complete", "count": 0},
                     {"region": "eu-de", "kind": "vpc", "status": "complete", "count": 1},
                     {"region": "eu-de", "kind": "ims", "status": "unavailable", "count": None,
                      "error": "Read access unavailable (HTTP 403)."}],
        "resources": RESOURCES, "errors": [],
        "counts": {"ecs": 1, "evs": 1, "eip": 0, "vpc": 1, "ims": None, "running": 1, "stopped": 0,
                   "attached_disks": 1, "disk_gib": 40},
        "status": "partial"}],
    "collected_at": "2026-10-04T09:25:03+00:00", "timestamp": SNAPSHOT.timestamp(), "refreshing": False,
    "stale": False, "error": "", "registered_count": 1, "refresh_interval_seconds": 300,
    "scope_note": SCOPE_NOTE, "coverage_note": COVERAGE_NOTE,
}
IMPORT_READY = {"id": MAT, "name": MAT + ".pdf", "source": "customer", "state": "ready",
                "message": "Ready text copy. Embedded images are not included.",
                "created": "2026-10-03T08:15:00+00:00", "version": 1, "filename": MAT + ".md", "size": 182344,
                "extension": ".pdf"}
IMPORT_HELD = {"id": MAT2, "name": MAT2 + ".xlsx", "source": "customer", "state": "held",
               "message": IMPORT_MESSAGES[6], "created": "2026-10-03T08:16:21+00:00", "version": 1,
               "filename": MAT2 + ".md", "size": 52211, "extension": ".xlsx"}
FILES = [
    {"id": SOURCE, "name": "file 1.pdf", "etag": ETAG, "size": 182344, "modified": "2026-10-03T07:58:12.000Z",
     "status": "imported", "supported": True, "location": "Project folder", "extension": ".pdf"},
    {"id": SOURCE2, "name": "file 2.vsdx", "etag": "b" * 32, "size": 52211, "modified": "2026-10-03T07:59:40.000Z",
     "status": "new", "supported": False, "location": "Unassigned inbox", "extension": ".vsdx"},
]


# ---------------------------------------------------------------------------------------------------- schemas

ANSWER_FAILED = "The answer could not be built. Try again shortly."
KB_ANSWER = {"source": "AWB knowledge base", "fetched_at": "2026-10-16T09:30:00.120034+00:00",
             "query": "cold storage", "withheld": 0,
             "facts": [{"id": "KB-Q7M4", "statement": "The cold storage class is billed per GB and month.",
                        "grade": "live", "class": "stable", "checked": "2026-10-04", "expires": "2027-04-04",
                        "expired": False, "lacks": [],
                        "source": "https://docs.example.test/obs/storage-classes, read 2026-10-04",
                        "links": ["https://docs.example.test/obs/storage-classes"]}]}
PRICE_ANSWER = {"source": "price API, fetched 2026-10-16 09:31 UTC", "service": "ecs", "region": "eu-de",
                "terms": ["PAYG", "R12", "R36"], "total": 1, "truncated": False,
                "records": [{"flavor": "s3.large.2", "name": "General computing", "os": "Linux", "unit": "h",
                             "currency": "EUR", "prices": {"PAYG": "0.0500", "R12": None, "R36": "20.00"}}],
                "rates": [{"hourly": True, "tier": None, "terms": {
                    "PAYG": {"state": "price", "amount": "0.0500", "per_month": "36.50"},
                    **{t: {"state": "not_offered", "amount": None, "per_month": None}
                       for t in ("R12", "R24", "RU12", "RU24", "RU36")},
                    "R36": {"state": "price", "amount": "20.00", "per_month": "20.00"}}}],
                "hours_per_month": 730, "note": None, "fetched_at": "2026-10-16 09:31 UTC", "list_date": "2026-10-14"}
NO_PRICE_ANSWER = {**PRICE_ANSWER, "service": "dms", "region": "eu-ch2", "total": 0, "records": [], "rates": [],
                   "note": "The price list holds no prices for dms in eu-ch2. The Swiss offer (eu-ch2) has a price list "
                           "of its own in Swiss francs and a price calculator of its own. The public price list read "
                           "here holds only a few rows for eu-ch2 and no server, disk or database (checked on "
                           "2026-10-08). Ask Telekom for a Swiss price."}
TEXTS_ANSWER = {"rows": [{"id": "0123456789abcdef", "kind": "report", "project": None, "title": "Report for December",
                          "shared": True, "changed": "2026-12-25T09:00:00Z",
                          "versions": [{"id": "0123456789abcdef", "lang": "original"},
                                       {"id": "fedcba9876543210", "lang": "de"}]}]}
PICTURE_CODE = "^(%s|%s)$" % (codes.CUST, codes.TCP_PROJECT)
TEXT_ANSWER = {"id": "0123456789abcdef", "changed": "2026-12-25T09:00:00Z", "lang": "original", "found": [],
               "withheld": False, "subject": "", "html": "<h1>Report for December</h1>\n<p>Two projects ended.</p>",
               "pictures": 0, "missing": []}
AVAILABILITY_ANSWER = {
    "source": "service description of T Cloud Public", "revision": "2026-11-18",
    "price_lists": {"eu-de": "2026-12-19", "eu-nl": "2026-12-19"}, "regions": ["eu-de", "eu-nl"],
    "swiss_note": "The service description covers eu-de and eu-nl. The Swiss offer (eu-ch2) is an offer of its own and "
                  "no public service description of it was found (checked on 2026-10-08), so nothing here says yes or no "
                  "for it. Ask Telekom before you promise a service there.",
    "services": [
        {"service": "Object Storage Service", "short": "OBS", "names": ["Object Storage Service", "OBS"],
         "words": ["bucket"], "area": "Storage", "section": "3.3.1", "offered": "yes", "status": "offered", "note": "",
         "regions": {"eu-de": {"offered": "yes", "checked": "2026-12-19", "basis": "service description and price list",
                               "note": "", "facts": []},
                     "eu-nl": {"offered": "open", "checked": None, "basis": None, "facts": [],
                               "note": "The service description lists it, but no price list and no fact proves it for "
                                       "this region. Check it first."}}},
        {"service": "Bare Metal Server", "short": "BMS", "names": ["Bare Metal Server", "BMS"], "words": [],
         "area": "", "section": "", "offered": "no", "status": "not offered",
         "note": "the documentation or the price API may still know it, which is no offer",
         "regions": {r: {"offered": "no", "checked": "2026-11-18", "basis": "service description", "note": "",
                         "facts": []} for r in ("eu-de", "eu-nl")}}]}
USAGE_ANSWER = {"source": "calls to the TCP API", "recorded": True, "month": "2026-10",
                "days": [{"day": "2026-10-15", "calls": 41, "throttled": 0, "errors": 1, "waited_seconds": 10.2,
                          "services": [{"service": "ecs", "calls": 30}, {"service": "evs", "calls": 11}]},
                         {"day": "2026-10-16", "calls": 12, "throttled": 2, "errors": 0, "waited_seconds": 3.1,
                          "services": [{"service": "ecs", "calls": 12}]}],
                "total": {"calls": 53, "throttled": 2, "errors": 1}}
OWNER_ASKS = [
    {"code": "tcp-q7m4", "file": "2026-11-16-tcp-q7m4-1.md", "title": "the import stops at a file of 30 MB",
     "withheld": None, "created": "2026-11-16T08:02:11Z", "blocks": True},
    {"code": "tcp-k2wd", "file": "2026-11-17-tcp-k2wd-2.md", "title": None, "withheld": "name",
     "created": "2026-11-17T14:40:00Z", "blocks": False, "reopened": 2}]
OWNER_DESK_ASKS = [
    {"code": "tcp-q7m4", "file": "2026-11-18-tcp-q7m4-1.md", "title": "a DNS record for the lab host",
     "withheld": None, "created": "2026-11-18T09:15:00Z", "blocks": False}]
OWNER_QUEUE = {"rows": [
    {"id": "Q-0025", "who": "development", "project": None, "what": "dev asks and queue on the owner page",
     "next": "review the page", "withheld": None, "created": "2026-11-19T10:00:00Z",
     "next_changed": "2026-11-19T10:00:00Z", "stale": True},
    {"id": "Q-0031", "who": "owner", "project": "tcp-q7m4", "what": None, "next": None, "withheld": "name",
     "created": "2026-11-20T07:00:00Z", "next_changed": "2026-11-20T07:00:00Z", "stale": False}], "readable": True}
OWNER_RUNNING = [
    {"kind": "check", "id": "C-301", "project": None, "since": "2026-11-20T09:10:00Z", "eta": "2026-11-20T09:52:00Z",
     "overdue": False},
    {"kind": "lab", "id": "win1", "project": "tcp-q7m4", "since": "2026-11-20T08:00:00Z",
     "eta": "2026-11-20T12:00:00Z", "overdue": False},
    {"kind": "vault", "id": "vault", "project": None, "since": "2026-11-20T09:20:00Z", "eta": None,
     "overdue": False}]
OWNER_WINLAB_SENT = {
    "readable": True,
    "rows": [{"machine": "lab-1", "project": "tcp-q7m4", "commands": 57, "puts": 3, "bytes": 43014144,
              "unread": 41943040, "refused": 1, "last": "2026-11-28T18:02:11Z"}],
    "refused": [{"time": "2026-11-28T17:40:03Z", "machine": "lab-1", "project": "tcp-q7m4", "op": "put_chunk",
                 "classes": "name", "what": "file"}],
    "rules": [{"machine": "lab-1", "state": "on", "at": "2026-11-28T17:00:00Z"},
              {"machine": "lab-2", "state": "missing", "at": "2026-11-28T09:12:40Z"}]}
OWNER_MIGRATION = {
    "readable": True,
    "kit": [{"tenant": "cust-1", "bucket": "<bucket:CUST-Q7M4:kit>", "day": "2026-11-30"}],
    "targets": [{"project": "tcp-q7m4", "tenant": "cust-1", "kind": "server", "name": "migr-vm-app-01",
                 "run": "run-20261130-091608-ab2c", "day": "2026-11-30"}]}
OWNER_ENDED = [
    {"kind": "job", "id": "awb-refresh-weekly", "project": None, "start": "2026-11-20T06:00:00Z",
     "end": "2026-11-20T06:41:00Z", "outcome": "red"},
    {"kind": "labrun", "id": "run-20261120-071500-ab2c", "project": "tcp-q7m4", "start": "2026-11-20T07:15:00Z",
     "end": "2026-11-20T08:02:00Z", "outcome": "ok"}]
OWNER_GRANTS = {
    "readable": True,
    "bucket": [{"tenant": "tcp-10491", "bucket": "lab-images", "project": "tcp-q7m4", "day": "2026-11-27",
                "word": "yes, the image bucket goes to this project", "withheld": None}],
    "egress": [{"host": "docs.example.org", "project": "tcp-k2wd", "until": "2026-12-05", "active": True,
                "why": None, "withheld": "name"}]}
OWNER_KEPT = [{"project": "tcp-q7m4", "tenant": "tcp-10491", "region": "eu-de", "bucket": "awb-lab-kept-one",
               "run": "run-20261120-071500-ab2c", "date": "2026-11-20"}]
OWNER_LAB_RUNS = [dict(P_HOLDS["lab_run"], project="tcp-m3fx")]
EVENT_KINDS = ("task", "check", "deploy", "lab", "ask", "labrun", "job", "vault", "keys", "login", "budget",
                "transfer")
EVENT_KINDS_TEXT = ("task, check, deploy, lab (a lab window), ask (a dev ask), labrun (awb lab run), job (a run of "
                    "an awb timer unit), vault or keys (the daemon locked or down), login (a lapsed Claude login), "
                    "budget (the build on the API key after a subscription limit or the weekly key cap reached) or "
                    "transfer (a winlab get or put).")
EVENT_ID_TEXT = ("The task or check id, the short commit of a deploy, the lab machine, the dev ask handle, the lab "
                 "run, the timer unit without .service, vault, keys, build-user, key-fallback, key-cap or the lab "
                 "machine and process id of a transfer (lab-1@4242).")
HEALTH_ANSWER = {
    "generated_at": "2026-11-20T09:30:00Z",
    "now_readable": True,
    "health": [
        {"id": "vault", "label": "Vault", "state": "ok", "value": "unlocked", "detail": None},
        {"id": "keys", "label": "Key service", "state": "bad", "value": "locked", "detail": "no tenant key is loaded"},
        {"id": "runner", "label": "Build runner", "state": "ok", "value": "running C-301",
         "detail": "state of 2026-11-20T09:28:41Z"},
        {"id": "release", "label": "Live release", "state": "warn", "value": "1111111",
         "detail": "main 2222222, 2 not deployed"},
        {"id": "disk", "label": "Disk free", "state": "ok", "value": "41%", "detail": "41.0 GB of 100 GB"},
        {"id": "web", "label": "awb-web", "state": "ok", "value": "live release", "detail": "1111111"}],
    "now": [
        {"kind": "check", "id": "C-301", "state": "running", "start": "2026-11-20T09:12:05Z", "end": None,
         "note": None},
        {"kind": "task", "id": "B-077", "state": "queued", "start": "2026-11-20T09:20:00Z", "end": None,
         "note": None},
        {"kind": "lab", "id": "tcp-q7m4", "state": "ends soon", "start": None, "end": "2026-11-20T10:10:00Z",
         "note": "window as opened"},
        {"kind": "deploy", "id": "2222222", "state": "pending", "start": None, "end": None,
         "note": "2 commits on main, live 1111111"}]}
HEALTH_HELD = {
    "generated_at": "2026-11-20T09:30:00Z",
    "now_readable": True,
    "health": [dict(t, state="warn", detail="on the API key until 12:30 MEZ") if t["id"] == "runner" else t
               for t in HEALTH_ANSWER["health"]],
    "now": [
        {"kind": "transfer", "id": "lab-1@4242", "state": "running", "start": "2026-11-20T09:05:00Z", "end": None,
         "note": "holds the deploy"},
        {"kind": "deploy", "id": "2222222", "state": "pending", "start": None, "end": None,
         "note": "2 commits on main, live 1111111; waits for the transfer of tcp-q7m4"}]}


def _schemas() -> dict:
    summary = {
        "code": ref("ProjectCode"),
        "kind": ref("Kind"),
        "customer": ref("CustomerOrNone"),
        "state": string("Deleted projects are not listed.", enum=["active", "parked", "closed"]),
        "created": string("The day the project was created.", format="date"),
        "goal": string("The goal line of SCOPE.md as written (the console runs no "
                       "content check on the files of a project)."),
        "goal_redacted": boolean("Always false: the console runs no content check on the files of a project. Kept for the shape."),
        "open_items": integer("Lines of OPEN.md that start with a dash; null when OPEN.md cannot be read.",
                              nullable=True),
        "live_resources": integer("Rows of RESOURCES.md whose state is not deleted, kept or not created; null when "
                                  "RESOURCES.md cannot be read.", nullable=True),
        "updated": string("The latest change of SCOPE.md, STATE.md, OPEN.md or RESOURCES.md; null when none can "
                          "be read.", nullable=True, format="date-time"),
        "status": ref("ProjectStatus"),
    }
    # one function per part keeps each part readable; the order of the parts is the order of the document
    return {
        **_schemas_error(summary),
        **_schemas_price_answer(summary),
        **_schemas_tenant_cost(),
        **_schemas_owner_facts(),
        **_schemas_owner_docs_reports(),
        **_schemas_owner_running(summary),
        **_schemas_wipe_review(),
        **_schemas_docs_review_action(),
    }


def _schemas_error(summary: dict) -> dict:
    """The schemas Error to PriceRecord of the contract, in the order of the document."""
    return {
        "Error": obj({
            "error": string("One sentence for the person at the screen. It carries no name and no submitted "
                            "value."),
            "field": string("The form field the refusal is about."),
            "terminal": boolean("true: this request_id will never succeed. Reopen the form, which makes a new "
                                "request_id."),
            "code": string("The code the stuck submission reserved."),
            "matches": array(ref("CustomerCode"), "Existing customers with the same name."),
            "reason": string("Only POST /api/ask: why no answer came. budget: the daily budget is used up. busy: "
                             "another answer is being prepared. credit: the key has no credit or is not accepted, the "
                             "owner has to act. service: the model service is overloaded, out of reach or refused. "
                             "error: anything else. name is no longer sent: no content check runs (B-089).",
                             enum=["name", "budget", "busy", "credit", "service", "error"]),
            "questions_left": integer("Only POST /api/ask: the questions left today; null when the usage record "
                                      "cannot be read.", nullable=True),
        }, required=["error"], description="A refusal of a backend."),
        "ProjectCode": string("A project code.", pattern=PROJECT_CODE),
        "CustomerCode": string("A customer code.", pattern=CUSTOMER_CODE),
        "CustomerOrNone": string("A customer code, or none for an internal project.",
                                 pattern="^(none|%s)$" % codes.CUST),
        "RequestId": string("Made by the browser for one submission: 32 lower-case hex characters. A retry sends "
                            "the same one.", pattern=REQUEST_ID),
        "MaterialId": string("An import: M- and 24 capital letters.", pattern=MATERIAL_ID),
        "Kind": {
            "type": "string",
            "description": "The kind of a project as stored. A query works with the knowledge base, the docs and "
                           "live prices; a project also reaches a test tenant. The repository writes query and "
                           "project only, older projects keep their word and it reads as x-awb-reads-as says. "
                           "The deployed backend still writes the four old words.",
            "enum": REPOSITORY_KINDS + DEPLOYED_KINDS,
            "x-awb-reads-as": dict(READS_AS),
        },
        "ProjectStatus": obj({
            "summary": string("The Status: line of STATE.md as written, one sentence; null when STATE.md "
                              "has none yet.", nullable=True),
            "next": string("The Next: line of STATE.md as written, one sentence; null when STATE.md has "
                           "none yet.", nullable=True),
            "updated": string("When STATE.md last changed; null when it cannot be read.", nullable=True,
                              format="date-time"),
            "behind": integer("Commits of the project newer than STATE.md. More than 0: the recorded status lags "
                              "behind the work. null when the history cannot be read.", nullable=True),
            "redacted": boolean("Always false: the console runs no content check on the files of a project. Kept for the shape."),
        }, description="The recorded status of a project: the two lines STATE.md opens with. The working session "
                       "updates them after every step that changes the status; its stop hook holds a reply while "
                       "commits are newer than STATE.md."),
        "ProjectApp": obj({
            "host": string("The SSH alias of the work user in paths.conf: work_ssh_host, else work_host (the host "
                           "awb start prints)."),
            "folder": string("The verified project folder under projects in paths.conf."),
        }, description="Absent without a configured destination. Project access restrictions also cover app."),
        "LabRunProgress": obj({
            "step": integer("The step the run is at, from 1."),
            "of": integer("How many steps the run has, at most 99."),
            "at": string("When the session reported it.", format="date-time"),
            "next": string("When the run looks again, as the session said; null when it named no wait. A time "
                           "that has passed means the check is overdue.", format="date-time", nullable=True),
        }, required=["step", "of", "at", "next"],
           description="Present only on a run whose session reported where it stands (awb lab run progress): "
                       "counts and times, no text of the session. The pages show it in German time."),
        "ProjectLabRun": obj({
            "id": string("The run of awb lab run.", pattern=r"^run-[0-9]{8}-[0-9]{6}-[a-z0-9]{4}$"),
            "tenant": string("The tenant alias of the run."),
            "started": string(format="date-time"),
            "last_call": string("The last change of the run record (every call rewrites it); null when not "
                                "readable.", nullable=True),
            "calls": integer("The calls of the run so far."),
            "live_creates": integer("What an end of the run would still delete."),
            "kept": integer("The kept buckets of the project."),
            "for_answer": boolean("Present and true only while the run backs a customer answer the owner has not "
                                  "checked: awb lab run end waits for his word (--owner-word)."),
            "progress": ref("LabRunProgress"),
        }, required=["id", "tenant", "started", "last_call", "calls", "live_creates", "kept"],
           description="The open lab run of a project: codes, counts and times only."),
        "ProjectHolds": obj({
            "bucket_grants": array(obj({"tenant": string(), "bucket": string()}),
                                   "The bucket grants of the owner the project holds, at most 20. awb close "
                                   "refuses while one is left: awb tenant bucket-revoke TENANT BUCKET."),
            "kept_buckets": array(string(), "The buckets awb lab run end --keep left, at most 20. awb close refuses "
                                            "while one is left: awb lab kept drop NAME."),
            "lab_run": {**ref("ProjectLabRun"), "nullable": True},
        }, description="What blocks a close of the project and its open lab run, from the summary the owner's "
                       "timer writes every minute (<shared>/owner-waits/holds.json). Absent when the summary is "
                       "missing or older than three hours: not measured."),
        "ProjectSummary": obj(dict(summary, app=ref("ProjectApp"), holds=ref("ProjectHolds")),
                              required=list(summary),
                              description="One project of the list."),
        "ProjectList": obj({
            "source": string(enum=["AWB project register"]),
            "fetched_at": string(format="date-time"),
            "projects": array(ref("ProjectSummary"), "Latest change first."),
        }),
        "ProjectDocument": obj({
            "text": string("The file as written; empty when it is missing or cannot be read."),
            "status": string(enum=["available", "missing", "unavailable"]),
            "redacted": boolean("Always false: the console runs no content check on the files of a project. Kept for the shape."),
            "modified": string(nullable=True, format="date-time"),
        }),
        "Deliverables": obj({
            "status": string("unavailable when the folders cannot be read safely.",
                             enum=["available", "unavailable"]),
            "items": array(obj({
                "file": string("deliverables/<name>."),
                "state": string(enum=["valid", "stale", "missing", "unreadable"]),
                "tier": integer("The tier of the review record; null without a record.", nullable=True),
                "redacted": boolean("Always false: the console runs no content check on the files of a project. Kept for the shape."),
            }), "At most 300."),
            "truncated": boolean("true when there were more than 300. Absent when status is unavailable."),
        }, required=["status", "items"]),
        "ProjectDetail": obj(dict(summary, **{
            "app": ref("ProjectApp"),
            "holds": ref("ProjectHolds"),
            "waiting": ref("WaitingItems"),
            "documents": obj({name: ref("ProjectDocument")
                              for name in ("SCOPE.md", "STATE.md", "OPEN.md", "RESOURCES.md")}),
            "deliverables": ref("Deliverables"),
            "requests": ref("ProjectRequests"),
            "fetched_at": string(format="date-time"),
        }), required=list(summary) + ["waiting", "documents", "deliverables", "fetched_at"],
            description="One project with its four files, waiting locations and its deliverables."),
        "RequestItem": obj({
            "date": string("The day of the request.", format="date"),
            "start": string("When it started, German time to the minute with its offset."),
            "end": string("When it ended, German time to the minute with its offset."),
            "kind": string("The kind of work of the ledger."),
            "tags": array(string(), "The technologies (rules/tags.txt)."),
            "minutes": integer("End minus start; the owner corrects start or end with awb ledger fix-request."),
            "done": string("What was asked and done, a plain description as written."),
        }, description="One request item of the ledger (awb ledger request): a side task done inside a project "
                       "session, its own item, never counted as the host project's work."),
        "ProjectRequests": obj({
            "status": string("unavailable when the ledger cannot be read here.", enum=["available", "unavailable"]),
            "items": array(ref("RequestItem"), "The requests done inside this project in the last 90 days, newest "
                                               "first, at most 100."),
            "minutes": integer("The minutes of all of them."),
        }, description="The side tasks done inside this project's session; absent from an older data service."),
        "WaitingItems": obj({
            "items": array(obj({
                "text": string("The waiting item as written."),
                "where": string("Uses the command recognizer of awb owner status. Explicit tooling or "
                                "development labels select development; here selects here. Otherwise project "
                                "session. A wholly withheld item selects here.",
                                enum=["project session", "his terminal", "development", "here"]),
            }), "At most five items from STATE.md under Waiting on, in file order."),
            "total": integer("The number of waiting items before the display limit."),
        }),
        "BoardItems": obj({
            "items": array(string(), "At most five, as written, in the order of the file."),
            "total": integer("How many there are in the file."),
        }),
        "BoardProject": obj(dict(summary, **{
            "app": ref("ProjectApp"),
            "waiting": ref("WaitingItems"),
            "waiting_on": ref("BoardItems"),
            "open": ref("BoardItems"),
            "deliverables": obj({
                "status": string("unavailable when the folders cannot be read safely.",
                                 enum=["available", "unavailable"]),
                "counts": obj({state: integer() for state in ("valid", "stale", "missing", "unreadable")},
                              required=[], description="Deliverables per review state; a state with none is left "
                                                       "out."),
            }),
            "board_redacted": boolean("Always false: the console runs no content check on the files of a project. Kept for the shape."),
            "wait_hours": number("Hours the oldest open item of the project has waited on the owner, from the wait "
                                 "history of his timer; null when it is not recorded.", nullable=True),
        }), required=list(summary) + ["waiting", "waiting_on", "open", "deliverables", "board_redacted"],
            description="One active project on the board. waiting adds locations to the legacy waiting_on strings."),
        "KbFact": obj({
            "id": string("The entry id, KB- and four characters.", pattern="^%s$" % codes.KB_WIDE),
            "statement": string("The checked statement."),
            "grade": string("How it is known.", enum=["live", "contract", "docs", "said", "assumed"]),
            "class": string("The class of the fact, for example stable."),
            "checked": string("The date it was checked.", format="date"),
            "expires": string("The date it stops being safe to rely on; null for a fact without a time expiry, which "
                              "holds until a reason for a recheck appears.", nullable=True),
            "expired": boolean("true when expires is before today."),
            "source": string("Where the fact comes from, as its entry names it: a page, a section, a call or a test."),
            "links": array(string(), "The web addresses the source names."),
            "lacks": array(string(), "The words of the question the fact has no word for; empty when it has all."),
        }, description="One fact of the knowledge base."),
        "KbAnswer": obj({
            "source": string(enum=["AWB knowledge base"]),
            "fetched_at": string("When the answer was put together.", format="date-time"),
            "query": string("The words searched for, cut to 200 characters."),
            "withheld": integer("Facts left out because a name registered after their add stands in them."),
            "facts": array(ref("KbFact"), "At most 30 facts that are not retired, best match first."),
        }, description="The facts that carry the words searched for."),
        "FactReport": obj({
            "fact": string("The id of the fact.", pattern="^%s$" % codes.KB_WIDE),
            "text": string("What is wrong and where the right answer stands: 1 to 1000 characters after trimming.",
                           minLength=1, maxLength=1000),
        }, closed=True),
        "FactReportSent": obj({"message": string("What happens now, for the reader.")}),
        "PriceRecord": obj({
            "flavor": string("The flavor, empty for a product without one."),
            "name": string("The product name."),
            "os": string("The OS unit, empty without one."),
            "unit": string("The unit the price is for, for example h or GB/month."),
            "currency": string("The currency of the amounts."),
            "prices": obj({
                "PAYG": string("Pay as you go.", nullable=True),
                "R12": string("Reserved for 12 months.", nullable=True),
                "R36": string("Reserved for 36 months.", nullable=True),
            }, description="Each amount as a decimal text, null when the price API gives none."),
        }, description="One price record."),
    }


def _schemas_price_answer(summary: dict) -> dict:
    """The schemas PriceAnswer to TenantInventory of the contract, in the order of the document."""
    return {
        "PriceTerm": obj({
            "state": string("price: amount holds it. not_offered: the term is not offered. free: a tier without a "
                            "charge. no_price: the price list holds none, which can mean free or on request. unknown: "
                            "the record has no readable value.",
                            enum=["price", "not_offered", "free", "no_price", "unknown"]),
            "amount": string("The amount as the price list has it: PAYG per unit, every reserved term per month.",
                             nullable=True),
            "per_month": string("The amount of a month, two decimals: hours_per_month hours of an hourly rate or the "
                                "flat amount of a reserved term; null for a rate that is not per hour.",
                                nullable=True),
        }, description="One term of a price record, ready to show: a zero of the price list is never an amount."),
        "PriceRate": obj({
            "hourly": boolean("true when the unit is per hour."),
            "tier": string("The range of a tiered price, for example 2 to 1000; null without tiers.", nullable=True),
            "terms": obj({t: ref("PriceTerm") for t in PRICE_TERMS}, description="PAYG is pay as you go, R12 to R36 "
                         "Reserved for so many months, RU12 to RU36 the same paid upfront, as an amount per month."),
        }, description="What the record of the same place in records says per term."),
        "PriceAnswer": obj({
            "source": string("Where the prices come from and when they were fetched."),
            "service": string("The service asked for."),
            "region": string("The region asked for.", enum=["eu-de", "eu-nl", "eu-ch2"]),
            "terms": array(string(), "The price terms of each record."),
            "total": integer("The records that fit the flavor and the part of the name."),
            "truncated": boolean("true when more than 60 records fit and only the first 60 are returned."),
            "records": array(ref("PriceRecord"), "At most 60 records."),
            "rates": array(ref("PriceRate"), "One per record, in the same order."),
            "hours_per_month": integer("The hours of a month behind per_month of an hourly rate."),
            "note": string("One sentence or two for the reader: no prices for this service and region, a region with a "
                           "price list of its own; null without one.", nullable=True),
            "fetched_at": string("When the price API was read.", nullable=True),
            "list_date": string("The day of the price list the API answered from; null when it does not say.",
                                nullable=True),
        }, description="The price records of one service, from the public price API at the moment of the request."),
        "RegionOffer": obj({
            "offered": string("yes or no only with a proof for this region; open: the service description lists the "
                              "service and nothing proves it for this region.", enum=["yes", "no", "open"]),
            "checked": string("The day of the proof; null while open.", nullable=True),
            "basis": string("What proves it; null while open.", nullable=True,
                            enum=["service description", "service description and price list", "facts", None]),
            "note": string("What to know about this region, empty without anything."),
            "facts": array(string(pattern="^%s$" % codes.KB_WIDE), "The facts behind it."),
        }, description="One service in one region."),
        "ServiceOffer": obj({
            "service": string("The name in the service description."),
            "short": string("The short name, empty without one."),
            "names": array(string(), "Every name of the service."),
            "words": array(string(), "Other words people use for it, for a search."),
            "area": string("The area of the service description, for example Storage; empty for a service it does "
                           "not list."),
            "section": string("The section of the service description; empty for a service it does not list."),
            "offered": string("On the platform as a whole.", enum=["yes", "no"]),
            "status": string("The chapter: offered, optional or preview; not offered for one it does not list.",
                             enum=["offered", "optional", "preview", "not offered"]),
            "note": string("What to know, for example the day from which it is no longer available."),
            "regions": obj({"eu-de": ref("RegionOffer"), "eu-nl": ref("RegionOffer")}),
        }, description="One service of the platform."),
        "Availability": obj({
            "source": string(enum=["service description of T Cloud Public"]),
            "revision": string("The date of the service description.", format="date"),
            "price_lists": obj({"eu-de": string(format="date"), "eu-nl": string(format="date")}, required=[],
                               description="The day of the price list read for a region; left out without one."),
            "regions": array(string(), "The regions of the service description."),
            "swiss_note": string("Why eu-ch2 has no answer here."),
            "services": array(ref("ServiceOffer"), "In the order of the service description, then those it does not "
                                                   "list."),
        }, description="Which service is offered in which region: the lists of awb service check, with the price "
                       "list and the facts as the proof for a region."),
        "UsageDay": obj({
            "day": string("The day.", format="date"),
            "calls": integer("Calls to the TCP API."),
            "throttled": integer("Calls the API answered with 429."),
            "errors": integer("Calls without an answer or with a 5xx status."),
            "waited_seconds": number("Seconds the Workbench waited between calls."),
            "services": array(obj({"service": string("The service name, for example ecs."),
                                   "calls": integer("Calls to it.")}), "Calls by service, by name."),
        }, description="The calls to the TCP API of one day."),
        "UsageAnswer": obj({
            "source": string(enum=["calls to the TCP API"]),
            "month": string("The month, the current one.", pattern="^[0-9]{4}-[0-9]{2}$"),
            "recorded": boolean("false when the month has no record of calls: the zeros are then no measurement."),
            "days": array(ref("UsageDay"), "Days with a call, oldest first. Empty when none was recorded."),
            "total": obj({
                "calls": integer("Calls of the month."),
                "throttled": integer("Calls answered with 429."),
                "errors": integer("Calls without an answer or with a 5xx status."),
            }),
        }, description="What the Workbench sent to the TCP API this month, counted from its own record."),
        "Board": obj({
            "source": string(enum=["AWB project register"]),
            "generated_at": string("When the board was put together.", format="date-time"),
            "summary": obj({
                "projects": integer("Active projects."),
                "current": integer("Projects whose recorded status has its two lines and no later commit."),
                "lagging": integer("Projects with commits newer than their recorded status."),
                "without_status": integer("Projects whose STATE.md has no Status: line yet."),
            }),
            "projects": array(ref("BoardProject"), "Active projects, latest change first."),
            "parked": array(obj({
                "code": string(), "kind": string(), "customer": string(),
                "reason": string("As written; empty without one."),
                "since": string("The day the project was parked; null when not recorded.", nullable=True),
                "board_redacted": boolean(),
            }), "Parked projects (awb projects park) by code: their OPEN.md items are in no count."),
            "build": string("The build line of the self-build from <shared>/build/state.tsv: the tasks, live, main and "
                            "how many are not deployed. Ids, state words, short hashes and times only."),
            "limited": boolean("Present and true for a reader limited to some projects: only what is of his "
                               "projects, no build line."),
            "view": string("Present and reader for a login of the reader level: the items that wait on the owner, "
                           "the owner's decisions, wait_hours and the steps of the owner's terminal are left out.",
                           enum=["reader"]),
            "steps": array(obj({
                "about": string("`build` for the build line, else the project code whose deliverables the step is for."),
                "who": string("Whose step it is.", enum=["development", "desk", "project session", "your terminal"]),
                "what": string("The command of the step: ids and fixed words, never a path of the host."),
            }), "Whose step a line of the board is and its command: a red check of the build line (awb build wait C-NNN), the deliverables "
                "of a project without a review record. Empty when no line needs a step."),
            "platform": ref("BoardPlatform"),
        }, required=["source", "generated_at", "summary", "projects", "build", "platform"],
            description="The status of every active project for management, codes only."),
        "BoardPlatform": obj({
            "events": array(obj({
                "type": string(enum=["incident", "maintenance", "info"]),
                "status": string("A word of the status page, for example analysing, fixing, planned or in progress."),
                "impact": integer("0 to 3.", minimum=0, maximum=3),
                "start": string("UTC, ISO 8601.", format="date-time"),
                "end": string("UTC, ISO 8601; null while the event has no end.", nullable=True, format="date-time"),
                "regions": array(string(enum=["EU-DE", "EU-NL", "EU-CH2", "Global"])),
                "title": string("At most 100 printable characters, after the data check; empty when the page's "
                                "title did not match its form."),
                "id": integer("The event id of the status page."),
            }), "The open incidents first (impact, then start), then the planned maintenances by start."),
            "pulled": string("When the last good pull of the status page ran; null when none did.", nullable=True,
                             format="date-time"),
            "attempted": string("When the last pull ran, good or not; null without a state file.", nullable=True,
                                format="date-time"),
            "result": string("ok or the reason the last pull failed: timeout, http or json; none without a state "
                             "file.", enum=["ok", "timeout", "http", "json", "none"]),
            "stale": boolean("True when the last good pull is more than 2 hours old or there is none: the board "
                             "says `status not pulled since`."),
        }, description="The public status page of the platform (status.otc-service.com) as `awb platform-status "
                       "pull` last stored it, every cell matched again when read."),
        "ProjectOptions": obj({
            "kinds": array(string(), "The kinds the running backend accepts, in the order to show. Deployed: "
                                     "engagement, lab, topic, code. Repository: query, project."),
            "tags": array(string(), "The technology tags a project may carry."),
        }),
        "ProjectCreateRequest": obj({
            "request_id": ref("RequestId"),
            "kind": string("One of the kinds of GET /api/project-options."),
            "goal": string("What the project is for, without customer names: 1 to 500 characters after trimming.",
                           minLength=1, maxLength=500),
            "customer": ref("CustomerOrNone"),
            "tags": array(string(), "Tags of GET /api/project-options. Default: none.", maxItems=20),
        }, required=["request_id", "kind", "goal"], closed=True),
        "CreationResult": obj({
            "code": string("The new code.", pattern="^(%s|%s)$" % (codes.TCP_PROJECT, codes.CUST)),
            "created": boolean("Always true."),
            "warning": string("The work is done but a side step is not. Show it to the person."),
        }, required=["code", "created"]),
        "OperationStatus": obj({
            "status": string("unknown: no submission with this request_id. pending: reserved, not finished. "
                             "complete: done, the fields of the creation result follow.",
                             enum=["unknown", "pending", "complete"]),
            "code": string("The reserved or created code."),
            "created": boolean(),
            "warning": string(),
        }, required=["status"]),
        "Customer": obj({
            "code": ref("CustomerCode"),
            "name": string("The customer code again (D-NOW, 2026-10-08): the forms of the register never reach the "
                           "console; the field stays for the page of 2026-10-06."),
            "aliases": array(string(), "Always empty since D-NOW."),
            "active": boolean("false when every form is retired."),
            "state": string("active or retired (D-F3 = no: code, state and project count).",
                            enum=["active", "retired"]),
            "projects": integer("The projects of this customer that are not deleted; null when the project register "
                                "cannot be read.", nullable=True),
        }, required=["code", "name", "aliases", "active"]),
        "CustomerList": obj({"customers": array(ref("Customer"), "Ordered by code.")}),
        "CustomerCreateRequest": obj({
            "request_id": ref("RequestId"),
            "name": string("2 to 200 characters on one line, without brackets, pipes, hashes or notes.",
                           minLength=2, maxLength=200),
            "aliases": array(string(minLength=2, maxLength=200), "Other written forms.", maxItems=10),
        }, required=["request_id", "name"], closed=True),
        "Coverage": obj({
            "region": string(),
            "kind": string(enum=TENANT_KINDS),
            "status": string(enum=["complete", "unavailable"]),
            "count": integer(nullable=True),
            "error": {**string("Why the listing failed."), "x-awb-texts": list(LISTING_ERRORS)},
        }, required=["region", "kind", "status", "count"]),
        "Resource": obj({
            "handle": string("A stable handle: the kind and eight hex characters, never the cloud id.",
                             pattern=r"^(ecs|evs|eip|vpc|ims)-[0-9a-f]{8}$"),
            "kind": string(enum=TENANT_KINDS),
            "region": string(),
            "state": string("The status the service reports, or Unknown."),
            "size": string("The flavor of a server, GiB of a disk, Mbit/s of an elastic IP or the minimum disk of "
                           "an image; empty when unknown."),
            "amount": number("The number behind size; null when there is none.", nullable=True),
            "project": string("The project from the awb-project tag or else from the name; empty when none."),
            "project_source": string(nullable=True, enum=["tag", "name", None]),
            "expiry": string("The awb-expiry tag, YYYY-MM-DD; empty when none."),
            "created": string(nullable=True, format="date-time"),
        }),
        "Counts": obj({**{k: integer(nullable=True) for k in TENANT_KINDS + ["running", "stopped", "attached_disks"]},
                       "disk_gib": number(nullable=True)},
                      description="Counted over complete listings only; null when a listing of that kind is "
                                  "incomplete."),
        "Tenant": obj({
            "alias": string("The tenant alias as the tenant register holds it, for example test-1."),
            "name": string("The name of the tenant as the commands take it: tcp-NNNNN for an alias test-NNNNN "
                           "(its old name, taken until 2026-12-27), else the alias."),
            "old_alias": string("The alias when the register still holds the old name test-NNNNN; null "
                                "otherwise.", nullable=True),
            "project_grants": boolean("False for a tenant the owner took out of the project grants: the key "
                                      "service answers no session for it, the owner and this inventory keep it."),
            "regions": array(string()),
            "domain_name": string("The IAM domain name of the account; null when it cannot be read. Only in "
                                  "GET /api/owner/tenants on the owner host (RT-17).", nullable=True),
            "domain_digits": string("The digits that end the IAM domain name (its account number); null without "
                                    "them.", nullable=True),
            "domain_status": string(enum=["available", "unavailable"]),
            "scope": string("projects for a reader limited to some projects: his resources alone.",
                            enum=["accessible", "projects"]),
            "scope_label": string(),
            "ownership_verified": boolean("Always false: the counts are not filtered by creator."),
            "collected_at": string(nullable=True, format="date-time"),
            "coverage": array(ref("Coverage")),
            "resources": array(ref("Resource")),
            "errors": {**array(string()), "x-awb-texts": ["The full IAM domain name is unavailable."]},
            "counts": ref("Counts"),
            "status": string(enum=["complete", "partial"]),
            "shared": array(obj({"bucket": string("A shared lab bucket of the tenant, for example awb-sqlserver-lab."),
                                 "role": string("The key role of the key service for it (a name, never a key)."),
                                 "user": string("The IAM user whose key the role holds."),
                                 "use": string("What the bucket is for.")}, required=["bucket", "role", "user", "use"]),
                            "The shared lab buckets the tenant carries (the SQL Server tests of awb tenant "
                            "sqlserver); empty without one."),
        }, required=["alias", "regions", "domain_status", "scope", "scope_label",
                     "ownership_verified", "collected_at", "coverage", "resources", "errors", "counts", "status"]),
        "TenantInventory": obj({
            "limited": boolean("Present and true for a reader limited to some projects: only the tenants that carry a "
                               "resource of his projects, these resources and their counts alone and no cost."),
            "tenants": array(ref("Tenant"), "Only the tenants that are still registered."),
            "collected_at": string(nullable=True, format="date-time"),
            "timestamp": number("Seconds since 1970 of the snapshot; absent before the first one."),
            "refreshing": boolean(),
            "stale": boolean("true when the snapshot is older than refresh_interval_seconds."),
            "error": {**string("Why the last refresh failed; empty when it did not."),
                      "x-awb-texts": ["The inventory could not be refreshed. The previous snapshot is shown when "
                                      "available."]},
            "registered_count": integer(),
            "refresh_interval_seconds": integer(),
            "scope_note": string(),
            "coverage_note": string(),
            "cost": ref("TenantCost"),
        }, required=["tenants", "collected_at", "refreshing", "stale", "error", "registered_count",
                     "refresh_interval_seconds", "scope_note", "coverage_note", "cost"]),
    }


def _schemas_tenant_cost() -> dict:
    """The schemas TenantCost to OwnerState of the contract, in the order of the document."""
    return {
        "TenantCost": {**obj({
            "computed": string("When the owner's awb tenant cost made the estimate, UTC."),
            "currency": string(enum=["EUR"]),
            "hours_per_month": integer("The hours of a month the hourly rates are multiplied with: 730."),
            "total": number("The sum of the priced items per month; the items without a price are not in it."),
            "no_price": integer("How many items have no price record and are left out of every sum."),
            "complete": boolean("false when an item has no price or a listing of a tenant was not readable."),
            "unknown_tenants": array(string(), "The tenants with a listing their read key could not read "
                                               "and the ones without a snapshot."),
            "prices": array(ref("CostPrice")),
            "tenants": array(ref("CostTenant")),
            "by_kind": array(obj({"kind": string(enum=["ecs", "evs", "eip"]), "amount": number(),
                                  "items": integer(), "no_price": integer()})),
            "by_project": array(obj({"project": string("A project code or no project."), "amount": number(),
                                     "items": integer(), "no_price": integer()})),
            "top": array(ref("CostItemBrief"), "The dearest items, at most ten."),
            "waste": array(obj({
                "group": string(enum=["stopped_server_disks", "unattached_disks", "unbound_eips"]),
                "label": string(), "amount": number(), "items": array(ref("CostItemBrief")),
            }), "No item with an owner note is in a group."),
            "items": array(ref("CostItem"), "Every item, the dearest first and the ones without a price last."),
            "notes": array(obj({"handle": string("ALIAS/HANDLE; a bare handle when written by hand."),
                                "note": string(), "date": string(format="date")})),
        }, description="The monthly estimate of the test tenants (B-048), the content of cost.json that the "
                       "owner's awb tenant cost writes; null before the first one. Aliases, handles, project "
                       "codes and price record ids only, never a resource name or id."),
            "type": ["object", "null"]},
        "CostPrice": obj({
            "region": string(),
            "state": string("list: the price API answered with records.", enum=["list", "empty", "unknown"]),
            "fetched_at": string(nullable=True),
            "cached_at": string("The time of the API's own cache, server time.", nullable=True),
            "age_days": integer("Days between the API's cache and the fetch (KB-5LLN).", nullable=True),
            "records": integer(),
            "reason": string("Why the listing is unknown; empty otherwise."),
        }),
        "CostTenant": obj({
            "alias": string(),
            "snapshot": string("The day of the snapshot priced.", nullable=True),
            "taken": string(nullable=True),
            "status": string("partial: a listing of the snapshot was not readable.",
                             enum=["complete", "partial", "no snapshot"]),
            "unreadable": array(obj({"region": string(), "kinds": array(string())})),
            "items": integer(),
            "no_price": integer(),
            "total": number(),
        }),
        "CostItemBrief": obj({"tenant": string(), "handle": string(), "kind": string(),
                              "monthly": number(nullable=True)}),
        "CostItem": obj({
            "tenant": string(),
            "handle": string("The handle of the snapshot, ecs-3; numbered per tenant."),
            "kind": string(enum=["ecs", "evs", "eip"]),
            "region": string(),
            "state": string(),
            "size": string("The flavor, N GB TYPE or N Mbit/s of the snapshot."),
            "os": string("windows, linux or unknown for a server; empty otherwise."),
            "attached": string("The handles of the servers a disk is attached to; empty otherwise."),
            "status": string("stopped: a stopped server, 0 (KB-VTTM).", enum=["priced", "stopped", "no price"]),
            "monthly": number("EUR a month; null without a price.", nullable=True),
            "unit_price": string("The PAYG rate of the record as the API gives it.", nullable=True),
            "unit": string(),
            "record": string("The id of the price record."),
            "reason": string("Why there is no price; empty otherwise."),
            "remarks": array(string()),
            "project": string("The project code; no project when there is none."),
            "project_source": string("tag; server: the project of the server of the disk; none.", enum=["tag", "server", "none"]),
            "note": string("The owner's note on the item.", nullable=True),
        }),
        "MaterialImport": obj({
            "id": ref("MaterialId"),
            "name": string("The import id and the extension of the source file (D-F3 = no: no file name crosses)."),
            "source": string("brief: the lab inbox. customer: the owner's bucket, through the intake.",
                             enum=["brief", "customer"]),
            "state": string("queued, processing and publishing run. ready: the working copy is in input/. "
                            "duplicate: the same content as an earlier import. held: the owner has to look. "
                            "failed: stopped, a new import may be tried.",
                            enum=["queued", "processing", "publishing", "ready", "duplicate", "held", "failed"]),
            "message": {**string("One sentence on the state."), "x-awb-texts": list(IMPORT_MESSAGES)},
            "created": string(format="date-time"),
            "version": integer("The version of this source file in the project."),
            "filename": string("The working copy in the project as its id and extension: <id>.md."),
            "size": integer("Bytes of the source file."),
            "extension": string("The extension of the source file in lower case, empty without one."),
        }, required=["id", "name", "source", "state", "message", "created", "version", "filename", "size"]),
        "MaterialHistory": obj({
            "items": array(ref("MaterialImport"), "Latest first, at most 500."),
            "busy": boolean("true while an import runs."),
        }),
        "SourceFile": obj({
            "id": string("Stable for this project, source and file.", pattern=SOURCE_ID),
            "name": string("file and its place in the listing with the extension, file 3.pdf (D-F3 = no)."),
            "extension": string("The extension in lower case, empty without one."),
            "etag": string("The version of the file in the bucket."),
            "size": integer(),
            "modified": string("As the bucket reports it."),
            "status": string("new: never imported. updated: imported before, changed since. imported: this "
                             "version is ready or a duplicate. processing: this version is being imported.",
                             enum=["new", "updated", "imported", "processing"]),
            "supported": boolean("false for an unknown type, an empty file or one above the limit."),
            "location": string(enum=["Unassigned inbox", "Project folder"]),
        }, required=["id", "name", "etag", "size", "modified", "status", "supported", "location"]),
        "MaterialSources": obj({
            "source": string(enum=["brief", "customer"]),
            "files": array(ref("SourceFile")),
            "limit_mb": integer("The largest file in MB."),
        }),
        "ImportRequest": obj({
            "request_id": ref("RequestId"),
            "files": array(obj({
                "id": string(pattern=SOURCE_ID),
                "etag": string("The etag of the listing. A file that changed since is refused."),
            }, closed=True), "1 to 10 files of the last listing, each once.", minItems=1, maxItems=10),
        }, closed=True),
        "UploadStored": obj({
            "id": string("The id of the object in the project's folder in/; the file name stays in the browser."),
            "extension": string(),
            "size": integer(),
            "folder": string("Always in/."),
            "message": string("The sentence for the page: the session takes the file from in/."),
        }, required=["id", "extension", "size", "folder", "message"]),
        "ImportAccepted": obj({
            "imports": array(ref("MaterialId"), "One id per file, in the order sent. A version imported before "
                                                "keeps its id."),
        }),
        "MaterialText": obj({
            "id": ref("MaterialId"),
            "version": integer(),
            "filename": string("The id and the extension of the working copy."),
            "extension": string(),
            "imported": string(format="date-time"),
            "text": string("The checked working copy, at most 256 KiB."),
        }, required=["id", "version", "filename", "imported", "text"]),
        "OwnerDaemon": obj({
            "state": string("From the daemon's ping: unlocked, locked, plain (no encryption), down or unknown.",
                            enum=["unlocked", "locked", "plain", "down", "unknown"]),
            "since": string("Since when it is in this state; null when the daemon does not say.", nullable=True),
        }),
        "OwnerState": obj({
            "vault": ref("OwnerDaemon"),
            "keys": ref("OwnerDaemon"),
            "deployed": obj({"release": string("The live release: a commit, pre-deploy or plain.", nullable=True),
                             "journal": string("The state of the last deploy's journal.", nullable=True)}),
            "page": obj({"size": integer("Bytes of the live page.", nullable=True),
                         "time": string("When the live page was installed.", nullable=True),
                         "backup_time": string("When the newest backup was made.", nullable=True),
                         "backups": integer("The backups kept.")}),
            "written": string("When the owner's timer wrote the status (every minute).", format="date-time"),
            "stale": boolean("true when the status is older than five minutes."),
            "csrf": string("The value of X-AWB-CSRF for the POSTs of this owner session, valid 10 minutes."),
            "shared_password_active": boolean("true while the single login of auth.json still works (no users "
                                              "file yet)."),
            "dev_asks": array(ref("OwnerDevAsk"), "The open dev asks (Q-0025), oldest first, at most 200; empty "
                                                  "for a status file without them."),
            "desk_asks": array(ref("OwnerDevAsk"), "The open asks to the desk (awb desk ask: data movement, "
                                                   "permissions, web lookups), oldest first, at most 200; empty "
                                                   "for a status file without them."),
            "queue": ref("OwnerQueue"),
            "running": array(ref("OwnerRunning"), "What runs now (Q-0014), oldest first, at most 200; empty for a "
                                                  "status file without it."),
            "ended": array(ref("OwnerEnded"), "What ended in the last 24 hours (Q-0014 phase 2), oldest first, at "
                                              "most 200; empty for a status file without it."),
            "career_feed": ref("OwnerCareerFeed"),
            "de_words": ref("OwnerDeWords"),
            "browser": ref("OwnerBrowser"),
            "wipe_learn": ref("OwnerWipeLearn"),
            "import_failed": array(obj({
                "project": string("The project code of the import."),
                "stamp": string("The stamp of the import: what awb import CODE --redo STAMP takes."),
                "file": string("The file id, F-XXXX."),
                "state": string("The state of the file in the intake report: failed, unreadable or another word."),
            }, required=["project", "stamp", "file", "state"]),
                "The files whose import failed (no copy written) and that no redo brought yet, oldest first, at "
                "most 200; their originals are in the vault. Empty for a status file without them."),
            "import_held": array(obj({
                "project": string("The project code of the import."),
                "stamp": string("The stamp of the import."),
                "file": string("The file id, F-XXXX."),
                "state": string("The state of the file in the intake report: unsupported, unreadable or failed."),
            }, required=["project", "stamp", "file", "state"]),
                "The failed files a redo does not bring (no reader for the format, an empty file, an image without "
                "a text layer or the same failure again after a redo), oldest first, at most 200; for development, "
                "with no redo command. Empty for a status file without them."),
            "import_redone": array(obj({
                "project": string("The project code of the ask."),
                "stamp": string("The stamp of the import that was redone, or - when the dry run did not find it."),
                "file": string("The file id, F-XXXX."),
                "at": string("When the timer handled it, UTC, YYYY-MM-DDTHH:MM:SSZ."),
                "result": string("redone: the copy was rebuilt; left: the copy stays as it was, why says why."),
                "why": string("Fixed words and counts: dry run ok on release X, dry run says withheld, replaced "
                              "less now (person 3 to 1) and the like."),
                "ask": string("The handle of the development ask the release closed."),
                "release": string("The first 7 characters of the release that closed the ask."),
            }, required=["project", "stamp", "file", "at", "result", "why", "ask", "release"]),
                "The copies the timer awb-import-auto rebuilt by itself after an intake fix (awb/redoauto.py, "
                "decision U1), or left with the reason, in the last 14 days, newest first, at most 200. Empty for a "
                "status file without them."),
            "grants": ref("OwnerGrants"),
            "kept": array(ref("OwnerKept"), "The buckets awb lab run end --keep left, by project and bucket, at "
                                            "most 200; empty for a status file without them."),
            "lab_runs": array(ref("OwnerLabRun"), "The open lab runs, oldest first, at most 200; empty for a "
                                                  "status file without them."),
            "winlab_sent": ref("OwnerWinlabSent"),
            "migration": ref("OwnerMigration"),
            "host": ref("OwnerHost"),
            "requests": ref("OwnerRequests"),
            "docs_reports": ref("OwnerDocsReports"),
            "budget": ref("OwnerBudget"),
            "facts": ref("OwnerFacts"),
            "channels": ref("OwnerChannels"),
            "clients": ref("OwnerClients"),
            "lean": ref("OwnerLean"),
            "demand": ref("OwnerDemand"),
            "questions": ref("OwnerQuestions"),
            "check_ignores": array(obj({
                "project": string("The project code."),
                "count": integer("The fingerprints in .awb/check-ignore.tsv of the project (awb check ignore and "
                                 "the baseline): heuristic findings that are silent there."),
            }, required=["project", "count"]),
                "The live projects with check fingerprints (B-122), by code, at most 1000; never a reason or a value. "
                "Empty for a status file without them."),
            "unread": array(string(), "The fields the owner's timer could not read, or not in full, and those it left "
                                      "out for their shape: names only (UNREAD_FIELDS of awb/status_shape.py). The "
                                      "page never shows such a field as none or in green. Empty when all was read or "
                                      "for a status file without it."),
        }, required=["vault", "keys", "deployed", "page", "written", "stale", "csrf", "shared_password_active"]),
    }


def _schemas_owner_facts() -> dict:
    """The schemas OwnerFacts to OwnerBudget of the contract, in the order of the document."""
    return {
        "OwnerFacts": obj({
            "readable": boolean("false when the owner's timer could not read the knowledge base or the check history; "
                                "then nothing else."),
            "date": string("The day of the statistics."),
            "facts": integer("Standing facts."),
            "by_grade": obj({g: integer() for g in ("live", "contract", "docs", "said", "assumed")}, required=[],
                            description="Standing facts by grade."),
            "untimed": integer("Facts without a time expiry: they hold until a reason appears."),
            "no_source": integer("Facts without a time expiry that no source can bring back: they name no service of "
                                 "the catalogue and cite no docs page. They hold until a project disputes them."),
            "expired": integer("Facts past their time expiry."),
            "checks": integer("Lines of the check history."),
            "outcomes": obj({o: integer() for o in ("confirmed", "amended", "refuted", "not run", "disputed",
                                                    "added")}, required=[], description="The history by outcome."),
            "not_run": obj({w: integer() for w in ("cap", "deny list", "console", "stock", "other")}, required=[],
                           description="Checks that could not run, by why."),
            "rates": obj({k: array(obj({"key": string("The grade, the service (first tag) or the class."),
                                        "checks": integer("Decided checks."),
                                        "errors": integer("Amended or refuted."),
                                        "rate": number("errors / checks.")}), "Highest rate first.")
                          for k in ("grade", "service", "class")}, required=[],
                         description="The error rate of the decided checks by grade, service and class."),
            "wasted": array(obj({"id": string("KB-XXXX."), "service": string(), "class": string(),
                                 "streak": integer("Confirmed unchanged in a row."),
                                 "resources": integer("Lab resources of those checks, where a run recorded them."),
                                 "minutes": integer("Lab minutes of those checks."),
                                 "left_queue": boolean("Left the recheck queue until a reason appears.")}),
                            "Facts confirmed unchanged two or more times in a row, longest streak first, at most 50."),
            "wasted_count": integer("All such facts."),
            "wasted_minutes": integer("Their lab minutes."),
            "left_queue": integer("Facts out of the queue after three unchanged confirmations."),
            "weekly": array(obj({"week": string("ISO week."), "from": string("Its Monday."),
                                 "added": integer(), "amended": integer(), "refuted": integer(),
                                 "expired": integer()}), "The last eight weeks, newest first."),
            "queue": obj({k: integer() for k in ("dispute", "service description", "docs mirror", "release note",
                                                 "unsettled", "timer", "never live", "left")}, required=[],
                         description="The recheck queue by the kind of its leading reason."),
        }, required=["readable"], description="The fact statistics (awb kb stats): the check history, the error rate by "
                                              "grade, service and class, wasted rechecks, weekly growth and the "
                                              "recheck queue by reason. Ids, counts, tags and classes only."),
        "OwnerDemand": obj({
            "readable": boolean("false when the demand file (awb kb demand --write) is missing, unreadable or older "
                                "than eight days; then nothing else."),
            "generated": string("When the file was written, UTC, or empty."),
            "today": string("The day the heatmap was built."),
            "weeks": array(string("ISO week."), "The weeks of the heatmap, oldest first, at most 26."),
            "classes": obj({k: integer() for k in ("hot", "warm", "cold", "on-request")}, required=[],
                           description="Services per class."),
            "services": array(obj({
                "service": string("The service key (the tag of the knowledge base)."),
                "class": string("hot, warm, cold or on-request."),
                "total": integer("Signals in the weeks shown."),
                "last": string("The last week with a signal, or empty."),
                "cells": array(integer(), "Signals per week, in the order of weeks."),
            }, required=["service", "class", "total", "last", "cells"]), "Hot first, then by total, at most 120."),
        }, required=["readable"], description="How often each TCP service was needed (awb kb demand): ledger tags, "
                                              "lab calls and fact checks per ISO week, and the class the recheck "
                                              "queue reads (a cold or on-request service is not refreshed ahead of "
                                              "demand). Service keys, weeks and counts only."),
        "OwnerQuestions": obj({
            "readable": boolean("false when the owner's timer could not read the ledger; then nothing else."),
            "today": string("The day the report was built."),
            "since": string("The first day read (the Monday eight weeks back)."),
            "weeks": integer("The weeks read."),
            "inquiries": integer("Ledger entries of kind inquiry with a question type."),
            "answered": integer("Those that name facts and no gap."),
            "misses": integer("New tasks of a project session that found fewer than two facts."),
            "cells": array(obj({
                "qtype": string("The question type (awb ledger add --qtype)."),
                "service": string("The service key, or none."),
                "asked": integer(), "answered": integer(), "gaps": integer(),
            }, required=["qtype", "service", "asked", "answered", "gaps"]), "Most asked first, at most 120."),
            "gaps": array(obj({
                "date": string("The day."), "project": string("The project code or none."),
                "qtype": string("The question type."), "services": array(string("A service key.")),
                "gap": string("What no fact covered, one line as written."),
            }, required=["date", "project", "qtype", "services", "gap"]), "Newest first, at most 50."),
            "miss_services": array(obj({"service": string("The service key, or none."), "count": integer()},
                                       required=["service", "count"]), "Misses per service, most first."),
            "candidates": array(obj({
                "kind": string("qtype or service.", enum=["qtype", "service"]),
                "key": string("The question type or the service key."),
                "gaps": integer(), "misses": integer(),
            }, required=["kind", "key", "gaps", "misses"]),
                "A question type or service with three or more gaps and misses together, the most first, at most 10."),
        }, required=["readable"], description="What customers and partners ask in the projects (awb kb questions): "
                                              "the inquiries of the ledger by type and service, the share the facts "
                                              "answered, the gaps, the new tasks the facts missed and the candidates "
                                              "for the TCP Facts MCP server. Codes, keys, counts and the gap lines."),
        "OwnerRequests": obj({
            "readable": boolean("false when the owner's timer could not read the ledger."),
            "since": string("The first day of the rows (30 days back); null for a status file without them.",
                            nullable=True),
            "rows": array(obj(dict(inside=string("The host project code the request was done inside or none."),
                                   **{k: v for k, v in (("date", string("The day.")),
                                                        ("start", string("When it started, German time.")),
                                                        ("end", string("When it ended, German time.")),
                                                        ("kind", string("The kind of work.")),
                                                        ("tags", array(string(), "The technologies.")),
                                                        ("minutes", integer("The time spent.")),
                                                        ("done", string("What was asked and done, as written.")))})),
                          "Newest first, at most 200."),
        }, description="The request items of the ledger (awb ledger request): side tasks done inside a project "
                       "session, each its own item; empty for a status file without them."),
        "OwnerBudget": obj({
            "readable": boolean("false when the owner's timer could not build the model budget; then nothing else."),
            "at": string("When the decision was made.", format="date-time"),
            "subscription": obj({
                "mode": string("burn (the weekly window resets soon with much left), save (use runs ahead of the "
                               "even pace), normal or unknown (no fresh reading).",
                               enum=["burn", "save", "normal", "unknown"]),
                "used": number("Percent of the weekly window of all models used.", nullable=True),
                "closed": array(string(), "Models whose weekly window is at 95 percent or more (all for the whole "
                                          "window)."),
                "hours_to_reset": number("Hours to the weekly reset.", nullable=True),
                "reset": string("The weekly reset.", nullable=True, format="date-time"),
                "read_at": string("When the reading was taken (statusline or the app's usage card).", nullable=True,
                                  format="date-time"),
                "models": obj({m: number("Percent used of the weekly window of %s." % m)
                               for m in ("fable", "opus", "sonnet", "haiku")}, required=[],
                              description="Percent used of the weekly window per model, as far as read."),
            }, required=["mode"]),
            "credit": obj({
                "mode": string("spend (the grants lapse unused at the pace of the last 7 days), save (little left), "
                               "normal or unknown (no reading or one older than 8 days).",
                               enum=["spend", "save", "normal", "unknown"]),
                "why": string("One line why."),
                "stale": boolean("true when the billing reading is older than 8 days."),
                "read_at": string("When the billing reading was taken.", nullable=True, format="date-time"),
                "source": string("home billing reading, owner command or owner's word.", nullable=True),
                "grants": array(obj({
                    "name": string("The grant as the Console billing page names it."),
                    "remaining_usd": number("USD left at the reading."),
                    "estimate_usd": number("USD left now: the key spend since the reading taken off the earliest "
                                           "grant first."),
                    "expires": string("When it lapses.", format="date-time")}), "Earliest expiry first."),
                "purchased_usd": number("The purchased balance now (estimate).", nullable=True),
                "awb_left": number("USD of the Workbench share left.", nullable=True),
                "home_left": number("USD of the home harness share left.", nullable=True),
                "share": obj({"awb": number(), "home": number()}, description="The shares the owner confirmed."),
                "org": _nullable_obj({"limit_usd": number("The organisation monthly spend limit."),
                            "spent_usd": number("Spent this month at the reading."),
                            "resets": string("The day the month's spend resets (UTC).", format="date")},
                           nullable=True, description="The Console Spend limits page at the reading; null when not "
                                                      "read. Only the owner changes the limit."),
            }, required=["mode"]),
            "runner": obj({
                "build_mode": string("build_model of the host file."),
                "pot": string("key, login, login-only or pinned login|key."),
                "key_cap_usd": number("The weekly key cap of the decision; null: the one of the host file.",
                                      nullable=True)}),
            "fable_credit_usd": number("USD of Fable runs on the key so far (the cap is a rule)."),
            "models": obj({c: obj({"id": string("The full model id (ask: the model of the Ask page)."),
                                   "pot": string("login (the subscription) or key (the API credit).")})
                           for c in ("mechanical", "build", "review", "judgment", "ask")}, required=[],
                          description="Per task class the model id and the pot."),
            "sync": obj({"at": string("The last sync of the shared file.", nullable=True, format="date-time"),
                         "ok": _typed("boolean", "Whether it worked; null when it never ran.", True, {})}),
            "account": obj({
                "read_at": string("When the claude.ai account reading was taken.", nullable=True, format="date-time"),
                "source": string("browser, screenshot or app.", nullable=True),
                "currency": string("The currency of the account numbers.", nullable=True),
                "usage_credits": _nullable_obj({"balance": number("Usage credits left."),
                                      "cap": number("The monthly cap.", nullable=True),
                                      "spent": number("Spent of the cap this month.", nullable=True),
                                      "on": _typed("boolean", "Whether they are switched on; null unknown.", True, {}),
                                      "auto_reload": _typed("boolean", "Auto-reload; null unknown.", True, {})},
                                     nullable=True, description="The usage credits of the claude.ai account."),
                "fable_resets": _nullable_obj({"count": integer("Free Fable resets available."),
                                     "expires": string("When they expire.", nullable=True, format="date-time")},
                                    nullable=True, description="Only the owner uses a reset."),
                "cloud_credit": _nullable_obj({"balance": number("Credit left for cloud sessions."),
                                     "expires": string("When it lapses.", nullable=True, format="date-time")},
                                    nullable=True, description="The credit of Claude cloud sessions; null not read."),
                "reading_hours": number("Age in hours of the older of the Console and the account reading; null "
                                        "when one is missing.", nullable=True),
                "reading_due": boolean("true when the daily browser reading is older than 24 h or incomplete: the "
                                       "numbers stay with their date."),
                "failures": array(obj({
                    "page": string("console, account or usage.", enum=["console", "account", "usage"]),
                    "at": string("When the reading failed.", format="date-time"),
                    "reason": string("One line why: no browser, a login page, a number not found, a timeout."),
                    "state": string("open: no reading since; fallback: the numbers come from another source.",
                                    enum=["open", "fallback"]),
                    "source": string("The source of the last reading of that page.", nullable=True)}),
                    "Readings that could not be taken, until a reading of that page replaces them.")},
                description="The claude.ai account numbers and the age of the daily browser reading; missing in a "
                            "status written before 2026-12-08."),
            "proposals": array(string(), "What waits on the owner's word, with its rule or command."),
            "warnings": array(string(), "Low balance, a lapsing grant, an expiring key, a stale reading."),
        }, required=["readable"], description="The model budget (awb budget): the subscription and the API credit, "
                                              "the runner's pot, the model per task class. Read only."),
    }


def _schemas_owner_docs_reports() -> dict:
    """The schemas OwnerDocsReports to OwnerWinlabSent of the contract, in the order of the document."""
    return {
        "OwnerDocsReports": obj({
            "readable": boolean("false when the owner's timer could not read the drafts."),
            "folder": string("The folder on the owner's side the draft files lie in; null for a status file without "
                             "the field.", nullable=True),
            "rows": array(obj({
                "id": string("The id of the draft (DR-NNNN)."),
                "state": string("draft until the owner said yes (awb docs report approve), then approved; an approved "
                                "text that was edited later is a draft again. rework: the owner sent it back with a "
                                "comment. publishing: his Publish was taken. published: the issue exists.",
                                enum=["draft", "rework", "approved", "publishing", "published"]),
                "repo": string("The repository of opentelekomcloud-docs the issue belongs to."),
                "kb": string("The knowledge base fact that records the live proof."),
                "checked": string("The day of that live check.", format="date"),
                "title": string("The title of the issue."),
                "url": string("The address of the documentation page, empty when the text names none."),
                "drafted": string("The day the draft was written.", format="date"),
                "file": string("The name of the draft file in the folder."),
            }), "Newest first, at most 200; a dropped draft is not listed."),
        }, description="The drafts of issues for the official documentation (awb docs report): each from "
                       "a fact proven live, read by the owner before anything is posted. From the status file, so "
                       "up to a minute old; the review section reads /api/owner/docs-reports. Empty for a status "
                       "file without them."),
        "OwnerHost": obj({
            "state": string("off (a host without the check), missing (the check never wrote), stale (the last check "
                            "is older than 45 minutes), ok or bad.", enum=["off", "missing", "stale", "ok", "bad"]),
            "written": string("When the check last wrote.", nullable=True),
            "units": array(obj({"unit": string("An awb service whose last run failed or an awb timer that would not "
                                               "fire."),
                                "result": string("The result word of systemd, or disabled, inactive for a timer."),
                                "since": string("When the check first saw it.")}),
                           "The awb units that failed, at most 50."),
            "drift": array(obj({"path": string("A file the seal writes, or the account step the seal would still "
                                               "run."),
                                "what": string("missing, content, mode or account."),
                                "repair": string("deploy (the next sudo awb deploy writes it) or seal (only the "
                                                 "full seal does)."),
                                "since": string("When the check first saw it.")}),
                           "The files of the seal that differ from the live release, at most 50."),
            "access": array(obj({"area": string("A place of the shared side (its first two folder names) or CODE/input, "
                                                "CODE/deliverables of a project."),
                                 "count": integer("The files and folders there that the owner wrote and the work user "
                                                  "cannot read, or a deliverable the owner cannot read.")}),
                            "Where one side wrote what the other cannot read, at most 50."),
            "unchecked": array(string(), "drift, units or access when that part of the check could not run."),
        }, description="The regular check of the host (awb host watch, awb-host-watch.timer, root, every 15 "
                       "minutes) as the owner's timer read it into the status file; off for a status file without it. "
                       "While the owner's timer itself fails the page shows the stale status as a red tile and "
                       "awb board show still reads the check's own file."),
        "OwnerLean": obj({
            "readable": boolean("false when the owner's timer could not read the switch; then nothing else."),
            "on": boolean("true when the host file says lean = on."),
            "week": string("The ISO week (UTC) the counts are of."),
            "settings": string("The client settings file of lean mode against the switch: installed, missing or "
                               "differs.", enum=["installed", "missing", "differs"]),
            "start_model": string("The model a new session starts with while the switch is on.", nullable=True),
            "jobs": array(obj({
                "job": string("The job: side, lessons or crosscheck."),
                "used": integer("What it used this week."),
                "cap": integer("Its cap per week (lean_cap_JOB of the host file, else the default)."),
                "unit": string("starts or tokens.", enum=["starts", "tokens"]),
            }), "The jobs that use the login by themselves, at most 10."),
        }, required=["readable"], description="Lean mode (awb context lean): small models, a weekly cap per "
                                              "automatic job and short hook texts for a small subscription. Read "
                                              "only: the owner switches it with sudo awb context lean on|off. "
                                              "Missing in a status written before 2026-12-23."),
        "OwnerClients": obj({
            "written": string("When the check last wrote.", nullable=True),
            "rows": array(obj({
                "user": string("Whose client: owner, work or build.", enum=["owner", "work", "build"]),
                "version": string("The version it names.", nullable=True),
                "updated": string("The day its program file was written.", nullable=True),
                "from": string("The first day its login may end.", nullable=True),
                "until": string("The last day its login may end.", nullable=True),
                "state": string("ok, soon (less than 7 days), over (ended or missing), off (the owner's client "
                                "without a login), unknown (signed in, no date) or silent (no answer).",
                                enum=["ok", "soon", "over", "off", "unknown", "silent"]),
            }), "The Claude Code clients of the host, at most 3."),
        }, description="The Claude Code command lines of the host, their version and the end of their login "
                       "(awb host clients), checked twice a day with the host check; no account data. No rows "
                       "for a status file without it."),
        "OwnerChannels": obj({
            "rows": array(obj({
                "channel": string("mail (the key service's notify to the SMN topic), delivery (confirmed subscriptions "
                                  "of the topic), cts-alert (the CTS alert of a new access key), host-watch, "
                                  "owner-status or timer NAME (an awb timer job)."),
                "state": string("ok, silent (no proof for longer than its rhythm), failing, unknown or off.",
                                enum=["ok", "silent", "failing", "unknown", "off"]),
                "last": string("The time of the last proof: the last sent mail, check or run.", nullable=True),
                "why": string("Why, in fixed words and numbers."),
            }), "Every channel that tells the owner something, at most 40."),
            "bad": integer("The rows that are silent or failing."),
        }, description="The liveness of the owner's alert channels (awb watch channels, awb/channels.py) as the "
                       "owner's timer read it; no rows for a status file without it."),
        "OwnerGrants": obj({
            "readable": boolean("false when a grants file is there and cannot be read: the lists may be "
                                "incomplete and are never to be taken for no grant."),
            "bucket": array(obj({
                "tenant": string("The tenant alias."),
                "bucket": string("The bucket the owner granted."),
                "project": string("The project that holds the grant."),
                "day": string("The day of his word, YYYY-MM-DD."),
                "word": string("His word after the name check; null when withheld.", nullable=True, maxLength=200),
                "withheld": string("The classes that withheld his word or unavailable; null when shown.",
                                   nullable=True),
            }), "The bucket grants of awb tenant bucket-grants, by tenant and bucket, at most 200."),
            "egress": array(obj({
                "host": string("The host the grant opens."),
                "project": string("The project the grant was given for."),
                "until": string("The last day, YYYY-MM-DD."),
                "active": boolean("false once the last day has passed."),
                "why": string("The reason after the name check; null when withheld.", nullable=True, maxLength=200),
                "withheld": string("The classes that withheld the reason or unavailable; null when shown.",
                                   nullable=True),
            }), "The egress grants of awb egress allow --list, by last day, at most 200."),
        }, description="The grants the owner gave (console gap 6); read only, a revoke stays a command."),
        "OwnerKept": obj({
            "project": string("The project the bucket was kept for."),
            "tenant": string("The tenant alias."),
            "region": string(nullable=True),
            "bucket": string("The kept bucket; awb lab kept drop NAME removes it."),
            "run": string("The lab run that kept it.", nullable=True),
            "date": string("The day it was kept, YYYY-MM-DD.", nullable=True),
        }),
        "OwnerLabRun": obj({
            "project": string("The project of the run."),
            "id": string("The run of awb lab run.", pattern=r"^run-[0-9]{8}-[0-9]{6}-[a-z0-9]{4}$"),
            "tenant": string("The tenant alias of the run."),
            "started": string(format="date-time"),
            "last_call": string("The last change of the run record (every call rewrites it); null when not "
                                "readable.", nullable=True),
            "calls": integer("The calls of the run so far."),
            "live_creates": integer("What an end of the run would still delete."),
            "kept": integer("The kept buckets of the project."),
            "for_answer": boolean("Present and true only while the run backs a customer answer the owner has not "
                                  "checked: awb lab run end waits for his word (--owner-word)."),
            "progress": ref("LabRunProgress"),
        }, required=["project", "id", "tenant", "started", "last_call", "calls", "live_creates", "kept"],
           description="An open lab run (console gap 9): codes, counts and times only."),
        "OwnerCareerFeed": obj({
            "date": string("The day of the newest cv-evidence-DATE.md of <shared>/career-feed/; null when there is "
                           "none.", nullable=True),
            "records": integer("Its records (the headings of the file, a count only); null when not readable.",
                               nullable=True),
            "late": boolean("true when this week has no feed and Saturday 12:00 German time has passed."),
        }, description="The weekly feed of awb career feed (B-115); no date and not late for a status file "
                       "without it."),
        "OwnerDeWords": obj({
            "present": boolean("true when the local German word list of the wipe is on this host (awb rules "
                               "build-de-words, never committed)."),
            "words": integer("Its word count; 0 when absent."),
            "built": string("The day it was built; null when absent.", nullable=True),
        }, description="The local German word list of the wipe (D-W1); absent and 0 words for a status file "
                       "without it."),
        "OwnerBrowser": obj({
            "set": boolean("true when the host file names the browser project sessions may use (browser_device, "
                           "the deviceId of a Chrome profile with Claude in Chrome); false: every Chrome tool of a "
                           "project session is refused."),
        }, description="The browser of the project sessions (awb/browserguard.py); never the id itself, false for "
                       "a status file without it."),
        "OwnerWipeLearn": obj({
            "learned": integer("Words the wipe tokenised and learned as harmless after the calibration pack let them "
                               "through: kept as written from the next import on."),
            "waiting": integer("Words that wait for the review of the steering session or for the pack."),
            "refused": integer("Words the pack or the review refused: they stay wiped."),
        }, description="The learning loop of the wipe (awb wipe-learn): counts only, never a word; 0 for a status "
                       "file without it."),
        "OwnerMigration": obj({
            "readable": boolean("false when the kit file or the run records could not be read: the lists may be "
                                "incomplete."),
            "kit": array(obj({
                "tenant": string("The alias of the customer tenant."),
                "bucket": string("Its kit bucket (awb tenant kit), as its token when its name is registered."),
                "day": string("The day the owner registered it, YYYY-MM-DD."),
            }), "The kit buckets of the customer tenants: awb lab obs put|get --kit reaches their kit/ and reports/ "
                "without a run and nothing deletes them."),
            "targets": array(obj({
                "project": string("The project code of the run."),
                "tenant": string("The alias of the customer tenant."),
                "kind": string(enum=["server", "volume"]),
                "name": string("The name of the target server (migr-vm-*); for a volume the server it belongs to."),
                "run": string("The lab run that kept it."),
                "day": string("The day it was kept, YYYY-MM-DD.", nullable=True),
            }), "What a lab run on a customer tenant kept as the target of a migration, at most 200."),
        }, description="The kit buckets and the kept targets of a migration (awb lab migrate-veeam, D1 and D3); "
                       "read only, a change stays a command of the owner."),
        "OwnerWinlabSent": obj({
            "readable": boolean("false when the lab broker did not answer the owner's timer."),
            "rows": array(obj({
                "machine": string("The lab machine."),
                "project": string("The project code of the window."),
                "commands": integer("Commands sent (run and start)."),
                "puts": integer("Puts begun."),
                "bytes": integer("Bytes of all chunks sent."),
                "unread": integer("Bytes of them the exit check did not read: a binary put or what lies after "
                                  "8 MiB."),
                "refused": integer("Calls the exit check refused."),
                "last": string("The time of the last line.", format="date-time"),
            }), "One row per machine and project of the last 7 days."),
            "refused": array(obj({
                "time": string("When it was refused.", format="date-time"),
                "machine": string("The lab machine."),
                "project": string("The project code."),
                "op": string(enum=["run", "put_chunk", "get_chunk", "stat"]),
                "classes": string("The classes found: name, secret, private-key, token; never the text."),
                "what": string(enum=["command", "file", "path"]),
            }), "The last 20 refusals of the exit check, newest first."),
            "rules": array(obj({
                "machine": string("The lab machine."),
                "state": string("on: the block rule that takes the internet from the lab account is there and "
                                "untouched since setup.ps1. missing: setup.ps1 with the rule never ran there. "
                                "changed: off, wrong or touched after setup; the next open is refused. unknown: "
                                "never read.", enum=["on", "missing", "changed", "unknown"]),
                "at": string("When awb winlab open or close last read it.", nullable=True),
            }), "The egress rule of every lab machine (F5 variant C1), by name."),
        }, description="What went out to the lab machines (the exit check of WinLab, F5), as the lab broker "
                       "recorded it: numbers, machine names, project codes, class words and times only, never a "
                       "text, a path or a hash. Empty for a status file without it."),
    }


def _schemas_owner_running(summary: dict) -> dict:
    """The schemas OwnerRunning to WipeReviewResult of the contract, in the order of the document."""
    return {
        "OwnerRunning": obj({
            "kind": string(EVENT_KINDS_TEXT, enum=list(EVENT_KINDS)),
            "id": string(EVENT_ID_TEXT, pattern=r"^[A-Za-z0-9][A-Za-z0-9._@/-]{0,79}$"),
            "project": string("A project code or null.", nullable=True),
            "since": string("When it started; for vault, keys and login when the lock or the lapse was seen.",
                            format="date-time"),
            "eta": string("When it is expected to end: the median of the last of its kind, the end of a lab window; "
                          "null when not known.", nullable=True),
            "overdue": boolean("true when the ETA passed."),
        }, description="An item of the events file (awb/events.py) that started and has not ended."),
        "OwnerEnded": obj({
            "kind": string(EVENT_KINDS_TEXT, enum=list(EVENT_KINDS)),
            "id": string(EVENT_ID_TEXT, pattern=r"^[A-Za-z0-9][A-Za-z0-9._@/-]{0,79}$"),
            "project": string("A project code or null.", nullable=True),
            "start": string("When it started; null when its start is not in the events file.", nullable=True),
            "end": string("When it ended; for vault, keys and login when it was unlocked or back.",
                          format="date-time"),
            "outcome": string("ok, red, stopped or needs-you.", enum=["ok", "red", "stopped", "needs-you"]),
        }, description="An item of the events file (awb/events.py) that ended in the last 24 hours."),
        "UiRun": obj({
            "id": string("The run id of the UI queue."),
            "state": string(enum=["queued", "running", "ready", "completed", "failed", "cancelled", "unknown"]),
            "finished": string(nullable=True),
            "validation": string("The first word of the run's validation.", nullable=True, enum=["PASS", "FAIL", None]),
            "diff_bytes": integer("Bytes of the run's change.diff.", nullable=True),
            "candidate_only": boolean("A run that leaves the applied source alone (state ready when done)."),
            "publishable": boolean("true for the one run Publish takes: the newest PASS run that is completed "
                                   "(ready for a candidate-only run)."),
        }),
        "UiRuns": obj({"runs": array(ref("UiRun"), "The newest first, at most 20."),
                       "written": string(format="date-time"), "stale": boolean()}),
        "UiRunsPageRun": obj({
            "id": string("The run id of the UI queue."),
            "state": string(enum=["queued", "running", "ready", "completed", "failed", "cancelled", "unknown"]),
            "created": string("When the run was submitted.", nullable=True),
            "finished": string(nullable=True),
            "validation": string("The first word of the run's validation.", nullable=True, enum=["PASS", "FAIL", None]),
            "summary": string("The summary of the run's result.json, one line of at most 300 characters, a path or "
                              "a file name in it shown as [file]; null when there is none or it is withheld.",
                              nullable=True),
            "withheld": string("Why the summary is withheld: the classes the name check found (name, secret, "
                               "token, private-key, comma separated) or unavailable (the check could not run); "
                               "null when nothing is withheld.", nullable=True),
        }, closed=True),
        "UiRunsPage": obj({"runs": array(ref("UiRunsPageRun"), "The newest first, at most 20."),
                           "written": string(format="date-time"), "stale": boolean()}),
        "IntakeCount": obj({
            "customer": ref("CustomerCode"),
            "waiting": integer("Candidates that wait for awb register review.", nullable=True),
            "time": string("The time of the last report.", nullable=True),
            "imports": array(obj({
                "n": integer("The number of awb import CODE --redo-list: 1 is the newest.", minimum=1),
                "stamp": string("The stamp awb import CODE --redo STAMP takes.",
                                pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{6}$"),
                "files": integer("The files of the import that wrote copies."),
                "folder": boolean("true for a folder import."),
                "redo_tokens": obj({"before": integer(), "after": integer()}, description="On the import of the last redo: the total tokens of awb compare of the earlier "
                                   "report against the redo's; absent on the others."),
            }, required=["n", "stamp", "files", "folder"]), "The newest imports of the customer that wrote copies, at most 5; absent when there is none.",
                maxItems=5),
        }, required=["customer", "waiting", "time"]),
        "PublishRequest": obj({
            "run_id": string("The run the owner page offers: the newest PASS run.", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"),
            "code": string("A six-digit code of the owner's authenticator app, of the current 30-second step.",
                           pattern=r"^[0-9]{6}$"),
        }, closed=True),
        "PublishResult": obj({
            "published": boolean("Always true."),
            "backup": string("The name the page before was kept under; null when there was none.", nullable=True),
        }),
        "ProjectRequestNew": obj({
            "goal": string("What the project should find out or build. No customer or person name: the name and "
                           "secret check refuses one.", minLength=1, maxLength=500),
            "notes": string("Notes for the owner, optional.", maxLength=1000),
            "kind": string("The kind asked for; project when left out.", enum=["query", "project"]),
        }, required=["goal"], closed=True, description="A reader's request for a project. There is no customer field: "
           "the owner chooses the customer when he creates the project."),
        "ProjectRequestCheck": {**obj({
            "found": string("name or secret for the first text the one text screen refuses, null when all pass.",
                            nullable=True, enum=["name", "secret", None]),
        }, description="The answer of POST /internal/text-check of the project creation socket, which the gateway "
           "alone calls (no route of the site). A body that is not {texts: [1 to 4 strings]} is refused with 400 and "
           "the text in x-awb-texts."), "x-awb-texts": ["Invalid text check."]},
        "ProjectRequest": obj({
            "id": string("The id of the request.", pattern=r"^R-[a-z2-7]{6}$"),
            "created": string("When it was sent, UTC.", format="date-time"),
            "goal": string("The goal as sent."),
            "notes": string("The notes as sent; empty when none."),
            "kind": string("The kind asked for.", enum=["query", "project"]),
            "state": string("open, created (the code is in code) or declined (the reason, if any, in reason).",
                            enum=["open", "created", "declined"]),
            "code": ref("ProjectCode"),
            "reason": string("The owner's reason of a decline."),
            "decided": string("When the owner decided it, UTC.", format="date-time"),
        }, required=["id", "created", "goal", "notes", "kind", "state"]),
        "OwnerProjectRequest": obj({
            "id": string("The id of the request.", pattern=r"^R-[a-z2-7]{6}$"),
            "login": string("The login of the reader who sent it."),
            "created": string("When it was sent, UTC.", format="date-time"),
            "goal": string("The goal as sent."),
            "notes": string("The notes as sent; empty when none."),
            "kind": string("The kind asked for.", enum=["query", "project"]),
            "state": string("open, created or declined.", enum=["open", "created", "declined"]),
            "code": ref("ProjectCode"),
            "reason": string("The reason of a decline."),
            "decided": string("When it was decided, UTC.", format="date-time"),
        }, required=["id", "login", "created", "goal", "notes", "kind", "state"]),
        "ProjectRequestList": obj({
            "requests": array(ref("ProjectRequest"), "The requests of this login, the newest first."),
            "can_create": boolean("Whether this page may create a project: always false on the main host, where "
                                  "creation is not served (T9 step 2). The portal shows New project only when true."),
            "can_request": boolean("Whether this login may send a request: false for the single login of "
                                   "auth.json, which is no personal login."),
            "kinds": array(string(enum=["query", "project"]), "The kinds a request may ask for."),
        }),
        "ProjectRequestSent": obj({
            "request": ref("ProjectRequest"),
            "message": string("The confirmation the portal shows."),
        }),
        "OwnerProjectRequestList": obj({
            "requests": array(ref("OwnerProjectRequest"), "Every request kept, the newest first."),
            "passwords": {**array(obj({
                "login": string("The login, one the users file has."),
                "asked": string("When the person first asked, UTC.", format="date-time"),
                "last": string("When the person last asked, UTC.", format="date-time"),
                "count": integer("How often."),
            }), "Who asked on the sign-in page for a new password and still waits, the oldest first; null when the "
                "list cannot be read. The reset is awb web user reset LOGIN."), "type": ["array", "null"]},
            "open": integer("The open ones.", minimum=0),
            "kinds": array(string(enum=["query", "project"]), "The kinds of a request."),
        }),
        "OwnerProjectRequestCreate": obj({
            "id": string("The request.", pattern=r"^R-[a-z2-7]{6}$"),
            "request_id": string("The request id of the creation, as POST /api/projects takes it; the same one "
                                 "again after a broken connection.", pattern=REQUEST_ID),
            "customer": ref("CustomerOrNone"),
            "kind": string("The kind; the kind asked for when left out.", enum=["query", "project"]),
            "tags": array(string(), "Tags of GET /api/project-options.", maxItems=20),
        }, required=["id", "request_id"], closed=True, description="The goal is the request's own, never sent "
           "again."),
        "OwnerProjectRequestDecline": obj({
            "id": string("The request.", pattern=r"^R-[a-z2-7]{6}$"),
            "reason": string("A short reason the reader sees, one line, without names.", maxLength=200),
        }, required=["id"], closed=True),
        "OwnerProjectRequestDone": obj({
            "request": ref("OwnerProjectRequest"),
            "code": ref("ProjectCode"),
            "warning": string("The warning of the creation, as POST /api/projects gives it."),
        }, required=["request"]),
        "TakeDefaultRequest": obj({
            "code": ref("ProjectCode"),
            "item": integer("The place the item had in the list. It never chooses the item: a place moves when an "
                            "item above is settled.", minimum=0),
            "handle": string("The handle of the item on the page, from GET /api/owner/items.",
                             pattern=r"^[a-z0-9]{4}-([1-9][0-9]{2}|[1-9][0-9]{4})$"),
            "digest": string("The digest of the item on the page, from GET /api/owner/items.",
                             pattern=r"^[0-9a-f]{16}$"),
        }, description="The service answers the open item that has this handle and this digest. Additional fields are "
                       "ignored; no request text enters the note."),
        "TakeDefaultResult": obj({
            "code": ref("ProjectCode"),
            "item": integer("The place of the item in OPEN.md now.", minimum=0),
            "note": string("Project-relative note handle under notes/from-dev/."),
            "taken": boolean("True for a new note; false for an item already recorded in the ledger."),
        }),
        "WipeReviewRow": obj({
            "id": string("The id of the review row.", pattern=r"^WL-[0-9]{4,6}$"),
            "customer": string("The customer code of the import, or the project code of a project without one."),
            "projects": array(ref("ProjectCode"), "The projects of that customer on this host."),
            "file": string("The file id of the import, or - when the row names none."),
            "token": string("The token the wipe wrote, like [person 1]."),
            "rule": string("The rule of the wipe that found the value, in words."),
            "reason": string("Why the row waits: person-class, strong-rule, first-name, surname, name-part or "
                             "unknown-word."),
            "day": string(format="date"),
            "stamp": string("The stamp of the private report of the import that took the file; - when it is gone."),
        }, description="Codes and fixed words only: the value never stands in a row."),
        "WipeReviewGroup": obj({
            "customer": string("The customer code, or the project code of a project without one."),
            "projects": array(ref("ProjectCode")),
            "stamp": string("The stamp of the import."),
            "count": integer(minimum=1),
            "rows": array(string(pattern=r"^WL-[0-9]{4,6}$"), "The ids of the group in queue order."),
        }),
        "WipeReviewResult": obj({
            "id": string(pattern=r"^WL-[0-9]{4,6}$"),
            "kind": string("learned, refused-pack, refused-owner, waiting (left waiting, the text says why) or none "
                           "(no such row, or decided before).",
                           enum=["learned", "refused-pack", "refused-owner", "waiting", "none"]),
            "text": string("The outcome as awb wipe-learn accept|refuse prints it: codes and fixed words."),
        }),
    }


def _schemas_wipe_review() -> dict:
    """The schemas WipeReview to DocsReviewItem of the contract, in the order of the document."""
    return {
        "WipeReview": obj({
            "rows": array(ref("WipeReviewRow"), "The waiting rows in queue order: everything the imports left "
                          "since the last decision."),
            "groups": array(ref("WipeReviewGroup"), "The rows per project and import, newest import first."),
            "running": boolean("A decision runs now; the page asks again every few seconds until it ends."),
            "results": array(ref("WipeReviewResult"), "The results of the last decision, kept in memory until the "
                             "next one; empty while one runs."),
        }),
        "WipeReviewValue": obj({
            "id": string(pattern=r"^WL-[0-9]{4,6}$"),
            "value": string("The wiped value, read from the private report again (digest check); null when the "
                            "report no longer carries it.", nullable=True),
            "line": string("About 60 characters of the original around the value, the value marked >>like "
                           "this<<; null when the original or the value in it is not found.", nullable=True),
        }),
        "WipeReviewDecision": obj({
            "refuse": array(string(pattern=r"^WL-[0-9]{4,6}$"), "The rows the owner marked: refused.", maxItems=500),
            "accept": array(string(pattern=r"^WL-[0-9]{4,6}$"), "Every other row the page listed: learned "
                            "through the calibration pack in one run.", maxItems=500),
        }, required=[], closed=True, description="At least one id; no id on both sides."),
        "WipeReviewStarted": obj({
            "started": boolean("Always true."),
            "refuse": integer(minimum=0),
            "accept": integer(minimum=0),
        }),
        "CrosscheckRow": obj({
            "id": string("The id of the finding.", pattern=r"^XC-[0-9]{4,6}$"),
            "found": string(format="date"),
            "code": string("The customer code or project code of the folder of the copy in the outbox."),
            "file": string("The file id or paste name of the copy, like F-AB2C.md."),
            "line": integer("The line of the copy.", minimum=1),
            "start": integer("The first column of the flagged words, 1-based.", minimum=1),
            "end": integer("The last column of the flagged words, inclusive.", minimum=1),
            "kind": string("What the second model took the words for.",
                           enum=["person", "company", "place", "mail", "phone", "address", "id", "other"]),
            "model": string("The model of the run that found it."),
        }, description="Codes, kinds and numbers only: the words never stand in a row."),
        "CrosscheckCounts": obj({
            "candidate": integer(minimum=0), "confirmed": integer(minimum=0), "pattern": integer(minimum=0),
            "refused": integer(minimum=0),
            "exceptions": integer("The standing exceptions: refused words the next run drops.", minimum=0),
        }),
        "CrosscheckLast": obj({
            "confirmed": integer(minimum=0), "exceptions": integer(minimum=0), "refused": integer(minimum=0),
            "held": integer("Rows the confirm path held (copy changed, no customer code, register refused).",
                            minimum=0),
        }, description="The counts of the last Apply of this service, kept in memory until the next one."),
        "CrosscheckReview": obj({
            "rows": array(ref("CrosscheckRow"), "The open candidates in log order."),
            "count": integer("The number of open candidates.", minimum=0),
            "counts": ref("CrosscheckCounts"),
            "last": {**ref("CrosscheckLast"), "nullable": True},
        }),
        "CrosscheckLine": obj({
            "id": string(pattern=r"^XC-[0-9]{4,6}$"),
            "before": string("Up to 120 characters of the line before the words, ... when cut."),
            "words": string("The flagged words as they stand in the copy."),
            "after": string("Up to 120 characters of the line after the words, ... when cut."),
        }),
        "CrosscheckDecision": obj({
            "confirm": array(string(pattern=r"^XC-[0-9]{4,6}$"), "The rows ticked live customer data: confirmed.",
                             maxItems=500),
            "refuse": array(string(pattern=r"^XC-[0-9]{4,6}$"), "Every other row the page listed: refused, its words a "
                            "standing exception.", maxItems=500),
        }, required=[], closed=True, description="At least one id; no id on both sides."),
        "CrosscheckApplied": obj({
            "confirmed": integer(minimum=0), "exceptions": integer(minimum=0), "refused": integer(minimum=0),
            "held": integer(minimum=0),
            "results": array(obj({"id": string(pattern=r"^XC-[0-9]{4,6}$"),
                                  "outcome": string("The outcome as awb anon crosscheck confirm|refuse prints it: "
                                                    "codes and fixed words.")})),
        }),
        "OpenDecision": obj({
            "handle": string("The handle awb owner status prints after the word decision.",
                             pattern=r"^open-[1-9][0-9]{2,4}$"),
            "digest": string("The first 16 signs of the SHA-256 of the whole entry; take-default needs it beside the "
                             "handle.", pattern=r"^[0-9a-f]{16}$"),
            "waits": integer("Hours since the date of the entry; null when it names none.", nullable=True, minimum=0),
            "topic": string("What the entry is about, may be empty."),
            "question": string("The sentence of the entry that asks."),
            "effect": string("The other sentences before the default; empty when the entry has none."),
            "default": string("What holds when he takes the default, in full."),
            "answered": string("The line of his word when he answered here and the steering session has not settled "
                               "the entry yet, else null.", nullable=True),
            "aged": string("default (in force since the day of since) or parked (needs his word when it matters) on an "
                           "entry he has not answered in 14 days: it waits on him no longer. Null on a live one.",
                           enum=["default", "parked", None], nullable=True),
            "since": string("The day it stopped waiting on him; null on a live one.", format="date", nullable=True),
        }),
        "OpenDecisions": obj({"readable": boolean("Always true; what cannot be read is a 503."),
                              "rows": array(ref("OpenDecision"), "In the order of the diary.")}),
        "OpenDecisionTake": obj({"handle": string(pattern=r"^open-[1-9][0-9]{2,4}$"),
                                 "digest": string(pattern=r"^[0-9a-f]{16}$")}, closed=True),
        "OpenDecisionTaken": obj({"handle": string(), "word": string("The line of his word as it is kept."),
                                  "taken": boolean("false when it was answered before: nothing was written.")}),
        "FinishedTextRow": obj({
            "id": string("The id of the first version, a hash of the place of the file.", pattern=r"^[0-9a-f]{16}$"),
            "kind": string("letter or report.", enum=["letter", "report"]),
            "project": string("The project code; null when the text names none.", nullable=True),
            "title": string("The first heading or the subject; Title withheld when the check finds something in it."),
            "shared": boolean("true when every login may read it."),
            "changed": string("The last change of any version."),
            "versions": array(obj({"id": string(pattern=r"^[0-9a-f]{16}$"),
                                   "lang": string(enum=["original", "en", "de", "ru"])}), "The original first."),
        }),
        "FinishedTexts": obj({"rows": array(ref("FinishedTextRow"), "The newest first.")}),
        "FinishedText": obj({
            "id": string(pattern=r"^[0-9a-f]{16}$"), "changed": string("The last change of the file."),
            "lang": string(enum=["original", "en", "de", "ru"]),
            "found": array(string(), "The kinds the name and secret check found, never a value."),
            "withheld": boolean("true when a secret or a home path is in the text: html and subject are empty."),
            "subject": string("The subject line of a letter, else empty."),
            "html": string("The text as HTML of a fixed set of elements; a found name is blanked. For the owner a picture "
                           "is an img with its PNG or JPEG as a data address, its words and its width; a reader gets "
                           "its words alone."),
            "pictures": integer("How many pictures the html carries.", minimum=0),
            "missing": array(string(), "The pictures that are not shown: file name and reason."),
        }),
        "FinishedMail": obj({
            "id": string(pattern=r"^[0-9a-f]{16}$"),
            "mail": string("The mail file (.eml): subject, plain text, HTML and the pictures inside, marked X-Unsent so "
                           "that a mail program opens it as a new mail."),
            "pictures": integer("How many pictures it carries.", minimum=0),
            "missing": array(string(), "The pictures left out: file name and reason."),
        }),
        "HeldPictures": obj({
            "count": integer("The held pictures of all groups.", minimum=0),
            "damaged": integer("The files whose record cannot be read; they are in no group.", minimum=0),
            "groups": array(obj({
                "customer": string("The code the pictures are held under: a customer or a project.",
                                   pattern=PICTURE_CODE),
                "projects": array(string(pattern="^%s$" % codes.TCP_PROJECT), "The active, then the parked projects they can "
                                  "go to."),
                "files": array(obj({
                    "file": string("The file id of the import."), "kind": string("The kind of the file."),
                    "date": string("The day of the import."),
                    "pictures": array(obj({
                        "n": integer("The number in the file.", minimum=1), "ext": string("The type."),
                        "bytes": integer(minimum=0),
                        "shown": boolean("false for a type or size the page cannot show: released on the terminal."),
                    })),
                }), "The newest import first."),
            }), "The code of the newest import first."),
        }),
        "HeldPicture": obj({
            "file": string("The file id."), "n": integer(minimum=1),
            "type": string(enum=["image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp", "image/svg+xml"]),
            "data": string("The picture without its metadata, base64."),
        }),
        "PictureRelease": obj({
            "customer": string("The code the pictures are held under.", pattern=PICTURE_CODE),
            "project": string("The project they go to.", pattern="^%s$" % codes.TCP_PROJECT),
            "file": string("The file id."),
            "numbers": array(integer(minimum=1), "The pictures the owner looked at and left ticked.", maxItems=200),
        }, closed=True),
        "PictureReleased": obj({
            "file": string("The file id."), "project": string(pattern="^%s$" % codes.TCP_PROJECT),
            "released": integer(minimum=0), "folder": string("The folder in the project."),
            "warnings": array(string(), "What the owner should know, codes and places only."),
        }),
        "DocsReviewGithub": obj({
            "helper": boolean("true when the GitHub helper of the host answers (awb/tcp/docsgithub.py)."),
            "post": boolean("true when that helper may post; false on a host where it only reads."),
            "account": string("The GitHub account the helper posts as; empty without the helper."),
        }, description="What the host can do on GitHub. Without the helper the owner opens the filled form of the "
                       "repository in his browser and records the address of his issue."),
        "DocsReviewRow": obj({
            "id": string("The id of the draft.", pattern=DOCS_ID),
            "state": string("draft (waits for the owner), rework (waits for its drafter), approved, publishing (a "
                            "post was started and did not come back with an issue), published or dropped.",
                            enum=DOCS_STATES),
            "category": string("What the draft is.", enum=DOCS_CATEGORIES),
            "doc_type": string("The type of the document, from the path of the page: User guide, API reference."),
            "section": string("The section of the document, from the folders of the page."),
            "flags": array(string(enum=["out-of-date-apis", "faq"]), "out-of-date-apis: the page lies under "
                           "Out-of-date APIs and the owner decides whether it is worth an issue."),
            "repo": string("The repository of opentelekomcloud-docs the issue belongs to."),
            "kb": string("The knowledge base fact that records the live proof."),
            "checked": string("The day of that live check.", format="date"),
            "title": string("The title of the issue."),
            "drafted": string("The day the draft was written.", format="date"),
            "version": integer("The number of the text that stands.", minimum=1),
            "issue": string("The address of the issue once it is published, else empty."),
            "waits": string("Who has to act: owner, drafter or nobody (empty).", enum=["owner", "drafter", ""]),
        }),
        "DocsReview": obj({
            "readable": boolean("false when the drafts could not be read; rows is empty then."),
            "counts": obj({state: integer(minimum=0) for state in DOCS_STATES}, description="The drafts per state."),
            "rows": array(ref("DocsReviewRow"), "Every draft, the newest first, at most 200."),
            "github": ref("DocsReviewGithub"),
        }),
        "DocsReviewField": obj({
            "label": string("The label of the field as the issue form of the repository names it."),
            "text": string("The text of the field."),
            "locked": boolean("true for the address of the page, which the draft builds itself."),
        }),
        "DocsReviewEvent": obj({
            "n": integer(minimum=1),
            "at": string("UTC.", format="date-time"),
            "actor": string("owner (the console), drafter, command (awb docs report in a shell), file (a hand edit "
                            "of the draft file) or service.", enum=["owner", "drafter", "command", "file", "service"]),
            "action": string("What was done, in words: drafted, edited, category, comment, rewritten, approved, "
                             "publish started, published and so on."),
            "version": integer("The version the action left.", minimum=1),
            "state": string("The state the action left.", enum=DOCS_STATES),
            "note": string("The comment, the reason or the address that belongs to the action; empty for none."),
        }),
        "DocsReviewVersion": obj({
            "n": integer(minimum=1),
            "at": string(format="date-time"),
            "actor": string(enum=["owner", "drafter", "command", "file", "service"]),
            "sha256": string("The SHA-256 of the text of this version.", pattern="^[0-9a-f]{64}$"),
        }),
        "DocsReviewIssue": obj({
            "number": integer(minimum=1), "title": string(), "url": string(),
            "state": string("open, closed or empty."), "created": string("The day it was opened."),
            "term": string("The search term that found it."),
            "same_title": boolean("true when it carries the title of the draft."),
        }, required=["number", "title", "url"]),
        "DocsReviewChecks": _nullable(obj({
            "at": string(format="date-time"),
            "page": string("same: the page at its HEAD still carries the quoted text. changed: it does not, the "
                           "error may be fixed. unreadable: GitHub could not be read.",
                           enum=["same", "changed", "unreadable"]),
            "terms": array(string(), "The terms of the duplicate search."),
            "duplicates": {"type": ["array", "null"], "items": ref("DocsReviewIssue"),
                           "description": "The issues of the repository that carry a term; null when the search "
                                          "could not be read."},
        }, description="The last look at GitHub (action check), read without a login; null before the first.")),
        "DocsReviewPrepared": obj({
            "confirm": string("The word the publish request must carry: good once, for ten minutes, for this draft "
                              "and this text."),
            "sha256": string(pattern="^[0-9a-f]{64}$"),
            "repo": string(), "title": string("The title exactly as it would be posted."),
            "body": string("The body exactly as it would be posted."),
            "seconds": integer("How long the word is good."),
            "github": ref("DocsReviewGithub"),
        }),
        "DocsReviewItem": obj({
            "id": string(pattern=DOCS_ID), "state": string(enum=DOCS_STATES),
            "waits": string(enum=["owner", "drafter", ""]),
            "can": array(string(enum=["edit", "category", "comment", "take-back", "approve", "drop", "restore",
                                      "publish", "record", "find", "release"]),
                         "What may be done with the draft now."),
            "blocked": string("Why the draft cannot be approved as it stands; empty when it can."),
            "category": string(enum=DOCS_CATEGORIES),
            "category_why": string("The one line that says why it is this category; empty for none."),
            "categories": array(string(), "Every category the owner may choose."),
            "doc_type": string(), "section": string(),
            "flags": array(string(enum=["out-of-date-apis", "faq"])),
            "repo": string(), "form": string("The file of the issue form the text was written for."),
            "form_name": string("The name of that form: Bug Report or Feature Demand."),
            "kb": string(), "grade": string(), "checked": string(format="date"),
            "evidence": string("The kind of live evidence: live call, lab run or price API."),
            "page": string("The page in the docs mirror."),
            "page_url": string("The public address of the page; empty when the text names none."),
            "mirror_commit": string(), "page_read": string("How the page was read when the draft was written."),
            "drafted": string(format="date"), "drafter": string("Who writes this draft: dev or a project code."),
            "version": integer(minimum=1),
            "sha256": string("The SHA-256 of the text that stands. An action names it and the version as its base.",
                             pattern="^[0-9a-f]{64}$"),
            "approved": string("The day of the yes; empty without one."),
            "issue": string("The address of the issue; empty until it is published."),
            "posted": string("The day it was published; empty before."),
            "dropped": string(), "why": string("The reason of a drop."),
            "dup_terms": array(string(), "The key terms of the duplicate search."),
            "title": string(),
            "fields": array(ref("DocsReviewField"), "The fields of the issue in the order of the form."),
            "comment": string("The owner's last comment while the draft is in rework; empty otherwise."),
            "versions": array(ref("DocsReviewVersion")),
            "events": array(ref("DocsReviewEvent"), "Every action, oldest first."),
            "checks": ref("DocsReviewChecks"),
            "addresses": obj({
                "form": string("The address of the issue form of the repository with every field filled, for the "
                               "owner's browser; empty when it cannot be built (no form, too long)."),
                "search": string("The address of the issue search of the repository for the first key term."),
            }),
            "diff": obj({"from": integer(), "to": integer(),
                         "lines": array(obj({"kind": string(enum=["same", "del", "add"]), "text": string()}))},
                        description="With from and to in the query: the lines of one version against another."),
            "found": array(ref("DocsReviewIssue"), "After the action find: the issues the account opened lately."),
            "prepare": ref("DocsReviewPrepared"),
            "note": string("After a publish: what happened when no issue was recorded; empty when one was."),
        }, required=["id", "state", "waits", "can", "blocked", "category", "category_why", "categories", "doc_type",
                     "section", "flags", "repo", "form", "form_name", "kb", "grade", "checked", "evidence", "page",
                     "page_url", "mirror_commit", "page_read", "drafted", "drafter", "version", "sha256",
                     "approved", "issue", "posted", "dropped", "why", "dup_terms", "title", "fields", "comment",
                     "versions", "events", "checks", "addresses"]),
    }


def _schemas_docs_review_action() -> dict:
    """The schemas DocsReviewAction to AskAnswer of the contract, in the order of the document."""
    return {
        "DocsReviewAction": obj({
            "id": string(pattern=DOCS_ID),
            "action": string("edit, category, comment, take-back, approve, drop, restore, check, find, record, "
                             "release or prepare.",
                             enum=["edit", "category", "comment", "take-back", "approve", "drop", "restore", "check",
                                   "find", "record", "release", "prepare"]),
            "base": obj({"version": integer(minimum=1), "sha256": string(pattern="^[0-9a-f]{64}$")}, closed=True,
                        description="The version and the hash the owner saw. Required for edit, category, comment "
                                    "and approve (400 without it); when the draft changed since, the action is refused with 409."),
            "fields": {"type": "object", "additionalProperties": {"type": "string"},
                       "description": "For edit: title and the text of every field by its label."},
            "category": string("For category.", enum=DOCS_CATEGORIES),
            "why": string("For category: the line that says why. For drop: the reason.", maxLength=300),
            "terms": string("For category: up to three key terms of the duplicate search, split by ;"),
            "comment": string("For comment: the text for the model.", maxLength=2000),
            "url": string("For record: the address of the issue."),
        }, required=["id", "action"], closed=True),
        "DocsReviewPublish": obj({
            "id": string(pattern=DOCS_ID),
            "sha256": string("The hash of the approved text the owner read.", pattern="^[0-9a-f]{64}$"),
            "confirm": string("The word of the action prepare."),
        }, closed=True),
        "OwnerIntake": obj({"customers": array(ref("IntakeCount"), "Ordered by code."),
                            "unread": boolean("true when the counts could not be read: an empty list is no answer."),
                            "written": string(format="date-time"), "stale": boolean()}),
        "OwnerItem": obj({
            "code": ref("ProjectCode"),
            "item": integer("Original zero-based projects._owner_items index in OPEN.md, before filtering; null on the "
                            "money line and the answer line of a project, which stand in no OPEN.md.",
                            minimum=0, nullable=True),
            "text": string("The short owner-status text after the name check.", maxLength=110),
            "has_default": boolean("A nonempty Default: on the full checked item, even beyond the short text."),
            "app": string("The checked UX18 app line from paths.conf, or a fixed unavailable/withheld line."),
            "handle": string("The handle of `awb owner answer`: the four signs of the project code and digits from "
                             "the hash of the item text. It belongs to the text, not to the place of the item.",
                             pattern=r"^[a-z0-9]{4}-([1-9][0-9]{2}|[1-9][0-9]{4})$"),
            "digest": string("The first 16 signs of the SHA-256 of the whole item text. take-default needs it beside "
                             "the handle: a handle can come back for another text.", pattern=r"^[0-9a-f]{16}$"),
            "parked": integer("Only on an item that waits on him no longer: the hours since its last touch. It is not "
                              "in the open list and not in its count; it comes back when it is touched. With important: "
                              "the item went into the money line or the answer line of its project. With aged: an "
                              "item with a date, 14 days old; without: one without a date, 21 days (504 h) old (his "
                              "yes U5 of 2026-12-21).", minimum=0),
            "aged": string("Beside parked: default, the default is in force and the session goes on with it; parked, it "
                           "needs his word when it matters and no default is taken (awb/ownerage.py).",
                           enum=["default", "parked"]),
            "since": string("Beside aged: the day the item stopped waiting on him.", format="date"),
            "important": string("Only on an important item, which never ages: what it is about. The rows start with "
                                "the important ones, the costliest and the oldest first.",
                                enum=["resource", "customer", "deadline", "security"]),
            "per_day": number("EUR per day of the resources an important item is "
                              "about, from the last cost estimate; absent when it is not known.", minimum=0),
        }, required=["code", "item", "text", "has_default", "app"], closed=True),
        "OwnerItems": obj({"items": array(ref("OwnerItem"), "Project decisions in owner status order and limits."),
                           "written": string(format="date-time"), "stale": boolean()}),
        "OwnerDevAsk": obj({
            "code": ref("ProjectCode"),
            "file": string("The file of the ask in <shared>/notices/dev/ (dev_asks) or <shared>/notices/desk/ "
                           "(desk_asks).",
                           pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}-%s-[1-9][0-9]{0,3}\.md$" % codes.PROJECT),
            "title": string("The title after the name check; null when withheld.", nullable=True, maxLength=120),
            "withheld": string("The classes that withheld the title or unavailable; null when shown.",
                               nullable=True),
            "created": string(format="date-time"),
            "blocks": boolean("The project is blocked until development or the desk answers."),
            "reopened": integer("How often the ask came back after a close (awb dev reopen); absent when never.",
                                minimum=1, maximum=999),
        }, required=["code", "file", "title", "withheld", "created", "blocks"]),
        "OwnerQueueRow": obj({
            "id": string("The row id of awb queue.", pattern=r"^[A-Za-z][A-Za-z0-9-]{0,39}$"),
            "who": string("owner, desk, development or session:CODE."),
            "project": string("A project code or null.", nullable=True),
            "what": string("The work after the name check, cut to 240 characters; null when withheld.",
                           nullable=True, maxLength=300),
            "next": string("The next step after the name check, cut to 240 characters; null when withheld.",
                           nullable=True, maxLength=300),
            "withheld": string("The classes that withheld the texts or unavailable; null when shown.",
                               nullable=True),
            "created": string(format="date-time"),
            "next_changed": string("When the next step last changed.", format="date-time"),
            "stale": boolean("The next step is unchanged for 24 hours, as awb queue list marks it."),
        }),
        "OwnerQueue": obj({"rows": array(ref("OwnerQueueRow"), "The open rows, oldest first, at most 200."),
                           "readable": boolean("false when the owner's timer could not read the queue.")},
                          description="The open rows of awb queue (Q-0025)."),
        "HealthTile": obj({
            "id": string(enum=["vault", "keys", "runner", "release", "disk", "web"]),
            "label": string("The label of the tile."),
            "state": string(enum=["ok", "warn", "bad", "unknown"]),
            "value": string("A fixed word with an id, a short hash or a number."),
            "detail": string("One more fixed line or null. The runner tile says \"on the API key until HH:MM MEZ\" "
                             "(warn) or \"key cap reached until ...\" (bad) while the build budget is switched.",
                             nullable=True),
        }),
        "NowItem": obj({
            "kind": string("task, check, lab (a lab window), deploy or transfer (a winlab get or put of the last 6 "
                           "hours with no end, which holds a deploy while its process lives).",
                           enum=["task", "check", "lab", "deploy", "transfer"]),
            "id": string("A task or check id, a project code (lab), a short hash (deploy) or the lab machine and "
                         "process id of a transfer (lab-1@4242)."),
            "state": string("The state word: running, queued, hung, held, asked, answered, widened, green (a task "
                            "or check), open or ends soon (lab), the journal state or pending (deploy), running or "
                            "stale (transfer: stale when its process is gone)."),
            "start": string("When it started, UTC; null when not known or not meant.", nullable=True,
                            format="date-time"),
            "end": string("When it ends, UTC; a lab window only.", nullable=True, format="date-time"),
            "note": string("One fixed line or null. A pending deploy names the project whose running transfer it "
                           "waits for.", nullable=True),
        }),
        "Health": obj({
            "generated_at": string(format="date-time"),
            "health": array(ref("HealthTile"), "The six tiles in a fixed order."),
            "now": array(ref("NowItem"), "Running first, then by start; the lab windows by end; the transfers; the "
                                         "deploys last."),
            "now_readable": boolean("false when the events or the state of the runner could not be read: an empty "
                                    "list is then no answer."),
        }, description="The health strip and the Now block of both console pages (Q-0026)."),
        "ChatTurn": obj({
            "id": ref("RequestId"),
            "project": ref("ProjectCode"),
            "question": string("After the data check. [Text withheld by the data check.] when a later check "
                               "withholds it."),
            "answer": string("Empty while pending and after a failure."),
            "status": string(enum=["pending", "complete", "failed"]),
            "error": {**string("Why it failed; empty otherwise. A failed turn is never resent by itself."),
                      "x-awb-texts": list(TURN_FAILURES)},
            "created": string(format="date-time"),
            "completed": string(nullable=True, format="date-time"),
            "tokens": integer("Tokens this answer used."),
            "tools": string("A JSON array as text: the sources the answer used (kb_find, price_find, tenant_now and, "
                            "with selected inputs, input_find)."),
            "context_time": string("When the project snapshot was taken, YYYY-MM-DD HH:MM UTC.", nullable=True),
            "material_ids": string("A JSON array as text: the inputs the question selected."),
            "material_sources": string("A JSON array as text: id, file, version, imported and truncated of each "
                                       "input, and for a long input the places of the passages sent, such as "
                                       "\"3, 7 of 12\"."),
        }),
        "Budget": obj({
            "questions_left": integer(),
            "tokens_left": integer(),
            "daily_questions": integer(),
            "daily_tokens": integer(),
            "resets": string(enum=["00:00 UTC"]),
        }),
        "ChatHistory": obj({
            "project": ref("ProjectCode"),
            "turns": array(ref("ChatTurn"), "Oldest first, the last 100."),
            "older_turns": integer("Turns before the first one shown."),
            "budget": ref("Budget"),
            "model": string("The model that answers."),
        }),
        "ChatRequest": obj({
            "question": string("1 to 1000 characters after trimming. It goes to the model as written, without a content check (B-089).",
                               minLength=1, maxLength=1000),
            "request_id": ref("RequestId"),
            "material_ids": array(ref("MaterialId"), "Up to five ready inputs of this project, each once.",
                                  maxItems=5),
        }, required=["question", "request_id"], closed=True),
        "ChatAccepted": obj({"turn": ref("ChatTurn"), "budget": ref("Budget")}),
        "AskRequest": obj({
            "question": string("1 to 1000 characters after trimming. It goes to the model as written, without a content check (B-089).",
                               minLength=1, maxLength=1000),
            "mail": string("A text the question is about, such as a customer mail: at most 6000 characters, sent with "
                           "the question as source material and as written.", maxLength=6000),
            "request_id": ref("RequestId"),
        }, required=["question"], closed=True,
            description="request_id is optional: the same one with the same question returns the first answer "
                        "instead of asking again."),
        "AskPrice": obj({
            "source": string("Where and when the price API was read, to show beside the price."),
            "flavor": string(nullable=True), "name": string(nullable=True), "os": string(nullable=True),
            "unit": string(nullable=True), "currency": string(nullable=True),
            "prices": obj({t: string(nullable=True) for t in PRICE_TERMS},
                          description="The price by term as a decimal text; PAYG is pay as you go, R and RU the "
                                      "reserved terms in months. null where the API has none."),
        }),
        "AskAnswer": obj({
            "request_id": ref("RequestId"),
            "answer": string("Plain text, no Markdown."),
            "facts": array(string(pattern="^%s$" % codes.KB_ANY_LENGTH), "The fact ids the answer names and a lookup returned."),
            "prices": array(ref("AskPrice"), "The price records the live price API handed to the model for this "
                            "answer, at most 50. The answer text says which of them it quotes."),
            "tools": array(string(enum=["kb_find", "price_find", "tenant_now"]), "The sources the answer used."),
            "questions_left": integer("Questions left today; null when the usage record cannot be read.",
                                      nullable=True),
        }),
    }


# ---------------------------------------------------------------------------------------------------- paths

def _session_paths() -> dict:
    page = {"type": "string"}
    sign_in = "<!doctype html><html lang=\"en\"><head><title>Sign in · AWB</title></head><body>" \
              "<form action=\"/login\" method=\"post\">...</form></body></html>"
    form = obj({
        "csrf": string("The hidden field of the sign-in page; it must equal the __Host-awb-login cookie, is "
                       "valid for 600 seconds and is taken once."),
        "username": string(maxLength=100),
        "password": string("Needed for a sign-in, left out with forgot.", maxLength=200),
        "next": string("Where to go after the sign-in.", enum=NEXT_PAGES),
        "forgot": string("1: the person forgot the password. The owner sees the login in his list of requests (GET "
                         "/api/owner/project-requests, passwords) and sets a new one himself; the answer is the same "
                         "for a login that does not exist. 5 an hour per address, 60 for the site.", enum=["1"]),
    }, required=["csrf", "username"], closed=True)
    return {
        "/login": {
            "get": operation("signInPage", "session", "The sign-in page.", {
                "200": answer("The form. Sets the __Host-awb-login cookie for 600 seconds.", page,
                              {"page": sign_in}, media="text/html"),
                "303": redirect("Already signed in.", "The next page."),
                "400": gateway("The query cannot be read.", "Invalid query."),
            }, parameters=[{"name": "next", "in": "query", "required": False,
                            "description": "A page to open after the sign-in. Anything else becomes /.",
                            "schema": {"type": "string"}}], api=False, security=[], state="deployed"),
            "post": operation("signIn", "session", "Sign in with the username and the password.", {
                "303": redirect("Signed in.", "The next page.",
                                "__Host-awb-session: valid for 8 hours, Secure, HttpOnly, SameSite=Lax."),
                "200": answer("The username or the password is wrong, or the request for a new password was taken: the form "
                              "again, with the reason or what happens now.", page,
                              {"page": sign_in.replace("<form", "<p role=\"alert\" class=\"error\">The username "
                                                       "or password is incorrect.</p><form"),
                               "forgotten": sign_in.replace("<form", "<p role=\"status\" class=\"note\">The owner of "
                                                            "this console is asked. When the username exists you get a "
                                                            "new password from the owner in person or by phone, never "
                                                            "by mail.</p><form")}, media="text/html"),
                "403": merge(
                    {"403": answer("The form expired or came from another site: the form again, with the reason.",
                                   page, {"page": sign_in.replace("<form", "<p role=\"alert\" class=\"error\">The "
                                                                  "sign-in form expired. Please try again.</p><form")},
                                   media="text/html")},
                    {"403": gateway("The form was not sent from the site.", "Open this form on the AWB site.")},
                )["403"],
                "503": answer("No pbkdf2 slot came free within 3 seconds (not counted as a failure), or the session "
                              "table is full: the form again, with the reason.", page,
                              {"busy": sign_in.replace("<form", "<p role=\"alert\" class=\"error\">The sign-in is "
                                                       "busy. Try again in a moment.</p><form"),
                               "full": sign_in.replace("<form", "<p role=\"alert\" class=\"error\">The workspace "
                                                       "has too many open sessions. Try again later.</p><form"),
                               "forgotten": sign_in.replace("<form", "<p role=\"alert\" class=\"error\">Your request "
                                                            "could not be stored. Call the owner of this console."
                                                            "</p><form")},
                              media="text/html"),
                "429": answer("Eight failed attempts from one address (the /64 of an IPv6 address) within a minute or "
                              "a sign-in of that address still running, or a cooldown: the login "
                              "failed 5 times within 15 minutes (it waits 15 minutes, doubled for each further "
                              "series up to 24 hours), or the site had 30 failures within the hour. Or the "
                              "per-address slot cap: 4 requests without a session from that address are still "
                              "open, answered before a byte of the body is read with the busy text of "
                              "info.x-awb-texts and Retry-After: 5.", page,
                              {"page": sign_in.replace("<form", "<p role=\"alert\" class=\"error\">Too many "
                                                       "attempts. Try again in one minute.</p><form"),
                               "cooldown": sign_in.replace("<form", "<p role=\"alert\" class=\"error\">Too many "
                                                           "failed sign-ins. Try again later.</p><form"),
                               "forgotten": sign_in.replace("<form", "<p role=\"alert\" class=\"error\">Too many "
                                                            "requests. Try again in an hour or call the owner of this "
                                                            "console.</p><form", 1),
                               "slots": "The site is busy. Try again in a moment.\n"},
                              media="text/html"),
                "400": gateway("The form cannot be read.", "A single content length is required.", "Invalid form."),
                "413": gateway("The form is larger than 16384 bytes.", "Request is too large."),
                "415": gateway("The body is not a form.", "Use the sign-in form."),
            }, body=form_body(form, {"sign-in": {"csrf": "<the hidden field>", "username": "<username>",
                                                 "password": "<password>", "next": "/"},
                                     "forgotten": {"csrf": "<the hidden field>", "forgot": "1",
                                                   "username": "<username>"}}),
                api=False, security=[], state="deployed"),
        },
        "/logout": {
            "get": operation("signOutPage", "session", "A page that asks before signing out.", {
                "200": answer("The page with one button.", page,
                              {"page": "<html><head><title>Sign out - AWB</title></head><body><h1>Sign out of AWB?"
                                       "</h1><form method=\"post\" action=\"/logout\"><button>Sign out</button>"
                                       "</form></body></html>"}, media="text/html"),
                **PAGE_SIGNED_OUT,
            }, api=False, state="deployed"),
            "post": operation("signOut", "session", "End the session.", {
                "303": redirect("Signed out.", "/login", "__Host-awb-session cleared."),
                "403": gateway("Not sent from the site, or no session.", "Open this form on the AWB site.",
                               "Sign in before submitting a question."),
                "400": gateway("The form cannot be read.", "A single content length is required.", "Invalid form."),
                "413": gateway("The form is larger than 16384 bytes.", "Request is too large."),
                "415": gateway("The body is not a form.", "Use the sign-in form."),
            }, body=form_body(obj({}, closed=True), {"empty": {}}), api=False, state="deployed"),
        },
    }


def _page_paths() -> dict:
    page = {"type": "string"}
    console = ("<!doctype html><html lang=\"en\"><head><title>Architect Workbench</title></head><body>...</body>"
               "</html>")
    ask_page = "<!doctype html><html lang=\"en\"><head><title>Ask · AWB</title></head><body>...</body></html>"

    def console_op(op_id: str) -> dict:
        return operation(op_id, "pages", "The console: one HTML page with its own script.", {
            "200": answer("The page, with a Content-Security-Policy that allows its inline scripts only.", page,
                          {"page": console}, media="text/html"),
            "503": gateway("The page cannot be read.", "The workspace is temporarily unavailable."),
            **PAGE_SIGNED_OUT,
        }, api=False, state="deployed")

    return {
        "/": {"get": console_op("getConsole")},
        "/architect-workbench.html": {"get": console_op("getConsoleByName")},
        "/ask": {
            "get": operation("askPage", "pages", "The Ask page: one general question, answered only from the "
                             "checked sources.", {
                                 "200": answer("The page.", page, {"page": ask_page}, media="text/html"),
                                 "502": API_COMMON["502"],
                                 **PAGE_SIGNED_OUT,
                             }, api=False, state="deployed"),
            "post": operation("askGeneral", "pages", "Send one general question from the Ask page.", {
                "200": answer("The page with the answer and its sources, or with the reason it failed.", page,
                              {"page": ask_page}, media="text/html"),
                "400": refusal("The question cannot be used.", "Write a question of 1 to 1000 characters.",
                               "The request could not be read."),
                "403": gateway("No session.", "Sign in before submitting a question."),
                "415": gateway("The body is not a form.", "Use the Ask form."),
                "422": refusal("The question holds a name or a protected value.", NAME_FOUND),
                "429": refusal("One answer at a time, and a daily budget.", BUSY, BUDGET_SPENT),
                "503": refusal("A check or the usage record is unavailable.", CHECK_LOCKED, CHECK_DOWN, USAGE_DOWN,
                               "The question could not be accepted. Check the conversation before trying again."),
                "502": API_COMMON["502"],
            }, body=form_body(obj({"q": string("The question.", minLength=1, maxLength=1000),
                               "mail": string("A text the question is about.", maxLength=6000)}, required=["q"],
                              closed=True),
                              {"question": {"q": "Which flavors does the region eu-de offer for SAP HANA?"}}),
                api=False, post=True, state="deployed"),
        },
    }


def _project_paths() -> dict:
    read_failed = refusal("The data check or a project folder is unavailable. Nothing was returned.",
                          *PROJECT_READ_FAILED)
    created = {"code": "tcp-k2wd", "created": True}
    return {
        "/api/projects": {
            "get": operation("listProjects", "projects", "The registered projects that are not deleted.", {
                "200": answer("The list.", ref("ProjectList"), {"three-projects": {
                    "source": "AWB project register", "fetched_at": "2026-10-04T09:30:00.120034+00:00",
                    "projects": [P_QUERY, dict(P_LAB, holds=P_HOLDS), P_CUSTOMER]}}),
                "503": read_failed,
            }, state="deployed"),
            "post": operation("createProject", "projects", "Create a project.", {
                "201": answer("Created, or the result of the first submission with this request_id.",
                              ref("CreationResult"), {
                                  "created": created,
                                  "recovered": dict(created, warning="Project recovered after an interrupted "
                                                    "request. Its first activity entry may be missing."),
                                  "no-activity-entry": dict(created, warning="Project created. The first activity "
                                                            "entry could not be written."),
                              }),
                "400": refusal("The content is refused. The project check of the backend may also refuse with a "
                               "sentence of its own.",
                               "Unsupported form fields.", "A valid request ID is required.",
                               "Choose a project type and enter a goal of up to 500 characters.",
                               "Select a valid customer or Internal project.", "Select tags from the list.",
                               {"error": "Select a customer for customer work.", "field": "customer"},
                               {"error": "This customer is unavailable or retired. Select an active customer.",
                                "field": "customer"},
                               "Invalid request."),
                "409": refusal("The request_id belongs to another submission, or a reserved project needs the "
                               "owner's look.",
                               {"error": OTHER_SUBMISSION, "terminal": True},
                               {"error": "The reserved project needs inspection.", "terminal": True,
                                "code": "tcp-k2wd"},
                               {"error": "Creation was interrupted. The reserved folder needs inspection before "
                                         "retrying.", "terminal": True, "code": "tcp-k2wd"}),
                "503": refusal("A register or the creation service is unavailable. Retry with the same request_id.",
                               "The customer register is unavailable. Try again later.", LOCKED_REGISTER,
                               BUSY_REGISTER, NOT_FINISHED),
            }, description="Creates the project folder with its files and registers it. No AI call and no cloud "
                           "resource. The engagement rule (a customer is required) exists in the deployed backend "
                           "only.",
                body=json_body("ProjectCreateRequest", {
                    "internal-query": {"request_id": REQ, "kind": "query",
                                       "goal": "Compare the object storage classes of TCP for archive data",
                                       "customer": "none", "tags": ["obs"]},
                    "customer-work": {"request_id": REQ, "kind": "engagement",
                                      "goal": "Plan the move of the customer's file servers to TCP",
                                      "customer": "CUST-Q7M4", "tags": []},
                }), post=True, state="deployed"),
        },
        "/api/projects/{code}": {
            "get": operation("getProject", "projects", "One project with its files and deliverables.", {
                "200": answer("The project.", ref("ProjectDetail"), {"query": P_DETAIL}),
                "404": refusal("No such project.", "This project is not registered or has been deleted."),
                "503": read_failed,
            }, parameters=[CODE], state="deployed"),
        },
        "/api/board": {
            "get": operation("getBoard", "projects", "The status of every active project for management.", {
                "200": answer("The board.", ref("Board"), {"two-projects": P_BOARD}),
                "503": refusal("The data check or a project folder is unavailable. Nothing was returned. While "
                               "the vault is locked the error opens with the time of the lock.",
                               "locked since 2026-10-07T06:02:11Z. " + PROJECT_READ_FAILED[0],
                               *PROJECT_READ_FAILED[1:]),
            }, description="Read on every request from the project files, like the list: the recorded status with "
                           "the time of STATE.md and the commits newer than it, what the project waits on (the ## "
                           "Waiting on items of STATE.md), the first items of OPEN.md, the deliverables by review "
                           "state and the live resources. Codes only. `awb board` writes the same as a dated "
                           "Markdown and HTML file on the owner side. The field `platform` lists the open incidents "
                           "and the planned maintenances of the platform with the time of the last pull. A login "
                           "of the reader level gets no item that waits on the owner and no decision of the owner, "
                           "here, in the list and on one project (its STATE.md, OPEN.md and SCOPE.md).",
                           state="repository"),
        },
        "/api/project-options": {
            "get": operation("getProjectOptions", "projects", "What the create form offers.", {
                "200": answer("The kinds and the tags of the running backend.", ref("ProjectOptions"), {
                    "deployed": {"kinds": list(DEPLOYED_KINDS), "tags": list(TAGS)},
                    "repository": {"kinds": list(REPOSITORY_KINDS), "tags": list(TAGS)},
                }),
                "503": refusal("The creation service could not answer.", NOT_FINISHED),
            }, state="deployed"),
        },
        "/api/project-operations/{request_id}": {
            "get": operation("getProjectOperation", "projects", "The state of a project submission, for a retry "
                             "after a broken connection.", {
                                 "200": answer("The state.", ref("OperationStatus"), {
                                     "unknown": {"status": "unknown"},
                                     "pending": {"status": "pending", "code": "tcp-k2wd"},
                                     "complete": {"status": "complete", "code": "tcp-k2wd", "created": True},
                                 }),
                                 "503": refusal("The creation service could not answer.", NOT_FINISHED),
                             }, parameters=[REQUEST], state="deployed"),
        },
    }


def _customer_paths() -> dict:
    return {
        "/api/customers": {
            "get": operation("listCustomers", "customers", "The customer codes for the console.", {
                "200": answer("Every customer code, active or retired; no registered form.", ref("CustomerList"), {
                    "one-customer": {"customers": [{"code": "CUST-Q7M4", "name": "CUST-Q7M4",
                                                    "aliases": [], "active": True, "state": "active",
                                                    "projects": 2}]}}),
                "503": refusal("The register cannot be read.", LOCKED_REGISTER, BUSY_REGISTER, NOT_FINISHED),
            }, description="Codes only since D-NOW (2026-10-08, his decision D-F3 = no): no registered name crosses "
                           "Cloudflare to the browser.", state="repository"),
            "post": operation("createCustomer", "customers", "Register a new customer: refused from the web since "
                              "D-NOW; customers are registered with awb register add on the owner's terminal.", {
                "403": refusal("Since D-NOW every submission of the web is refused, valid or not.",
                               "New customers are registered on the owner's terminal, not in the console."),
                "201": answer("Registered, or the result of the first submission with this request_id.",
                              ref("CreationResult"), {"created": {"code": "CUST-Q7M4", "created": True}}),
                "400": refusal("The content is refused.", "Unsupported form fields.", "A valid request ID is required.",
                               "Enter a customer name and at most 10 alternative names.",
                               "Names must contain 2 to 200 characters on one line.",
                               "Use a name without brackets, pipes, hashes or notes.", "Invalid request."),
                "409": refusal("The request_id belongs to another submission, or the name is taken.",
                               {"error": OTHER_SUBMISSION, "terminal": True},
                               {"error": "This customer was retired. Open the customer register.", "terminal": True,
                                "code": "CUST-Q7M4"},
                               {"error": "The saved customer needs inspection before retrying.", "terminal": True,
                                "code": "CUST-Q7M4"},
                               {"error": "A customer with this name already exists. Select the existing customer.",
                                "matches": ["CUST-Q7M4"]}),
                "503": refusal("The register is unavailable. Retry with the same request_id.",
                               "The customer was saved but is not ready for projects. Retry this submission.",
                               LOCKED_REGISTER, BUSY_REGISTER, NOT_FINISHED),
            }, description="The name and its other forms go into the owner's register and the customer gets a new "
                           "code. A name that exists already is never merged: the answer names the existing codes.",
                body=json_body("CustomerCreateRequest", {
                    "new-customer": {"request_id": REQ, "name": "<registered name>", "aliases": ["<short form>"]}}),
                post=True, state="repository"),
        },
        "/api/customer-operations/{request_id}": {
            "get": operation("getCustomerOperation", "customers", "The state of a customer submission, for a retry "
                             "after a broken connection.", {
                                 "200": answer("The state.", ref("OperationStatus"), {
                                     "unknown": {"status": "unknown"},
                                     "pending": {"status": "pending", "code": "CUST-Q7M4"},
                                     "complete": {"status": "complete", "code": "CUST-Q7M4", "created": True},
                                 }),
                                 "503": refusal("The register is unavailable.", LOCKED_REGISTER, BUSY_REGISTER,
                                                NOT_FINISHED),
                             }, parameters=[REQUEST], state="deployed"),
        },
    }


def _tenant_paths() -> dict:
    return {
        "/api/tenants": {
            "get": operation("getTenants", "tenants", "What runs on the test tenants, from the last snapshot.", {
                "200": answer("The snapshot.", ref("TenantInventory"), {"one-tenant": INVENTORY}),
                "503": refusal("The inventory cannot be read.", "The tenant inventory is unavailable."),
            }, description="Read only. Servers, disks, elastic IPs, VPCs and private images of each registered test "
                           "tenant in its regions. A snapshot older than 300 seconds starts a refresh in the "
                           "background and is still returned with stale true. In the repository version the "
                           "inventory runs as its own service and system user (awb-console), which alone may read "
                           "the test tenants without a project; sessions still need an active project. cost is the "
                           "monthly estimate the owner's awb tenant cost keeps (B-048), null before the first one.",
                parameters=[{"name": "refresh", "in": "query", "required": False,
                             "description": "1 starts a refresh in the background, at most every 30 seconds.",
                             "schema": {"type": "string", "enum": ["1"]}}], state="deployed"),
        },
    }


def _reference_paths() -> dict:
    def query(name, description, required=False, **schema):
        return {"name": name, "in": "query", "required": required, "description": description,
                "schema": dict({"type": "string"}, **schema)}

    return {
        "/api/kb": {
            "get": operation("searchKnowledge", "reference", "The checked facts that carry the words searched for.", {
                "200": answer("The facts, best match first.", ref("KbAnswer"), {"one-fact": KB_ANSWER}),
                "400": refusal("No words to search for.", "Give the words to search for in q."),
                "503": refusal("The name check cannot run, so no fact is shown.",
                               "The name check cannot run, so no fact is shown.", ANSWER_FAILED),
            }, description="The facts that match the words, best first (an everyday word for the same thing counts "
                           "too: maximum finds capped, disk finds storage), with the query and the count withheld: "
                           "retired entries are left out, every entry passes the name check of today's register and a name registered after its add is "
                           "counted in withheld and never shown. Reads the knowledge base only.",
                parameters=[query("q", "The words to search for, cut to 200 characters.", True)],
                state="deployed"),
        },
        "/api/kb/report": {
            "post": operation("reportFact", "reference", "Say that a fact is wrong.", {
                "201": answer("Stored for the owner side.", ref("FactReportSent"), {"sent": {
                    "message": "Thank you. The report went to the owner side of this console. When the fact is "
                               "corrected it shows here with its new check date."}}),
                "400": refusal("A field is missing, too long or does not read.",
                               "A report has a fact and a text, nothing else.", "Write what is wrong with the fact.",
                               "The report is at most 1000 characters long.", "The report has a control character."),
                "403": refusal("The single login of auth.json reports nothing, or another site sent it.",
                               "A report needs a personal login. Ask the owner for one.",
                               "Cross-site requests are not allowed.", "Not allowed."),
                "404": refusal("No such fact.", "This fact is not in the knowledge base any more. Search again."),
                "429": refusal("10 reports of a login within an hour (refused ones count) or 50 open reports.",
                               "Too many tries. Try again in an hour.",
                               "Too many reports are open. Tell the owner of this console directly."),
                "503": refusal("The report could not be stored.", "The report could not be stored. Try again later."),
            }, description="Same origin only. The report becomes a desk ask (awb desk list, notices/desk of the shared "
                           "side) with the login of the session, the fact id and the fact as it reads now; the desk sees "
                           "it at its next prompt, the owner console under Open work. No mail, nothing leaves the host. "
                           "No content check runs (B-089).",
                body=json_body("FactReport", {"first": {"fact": "KB-Q7M4", "text": "The page of the price list says "
                                                                                    "per TB, not per GB."}}),
                post=True, state="repository"),
        },
        "/api/price": {
            "get": operation("lookUpPrice", "reference", "The price records of one service.", {
                "200": answer("The records.", ref("PriceAnswer"), {"one-record": PRICE_ANSWER,
                                                                   "no prices in the region": NO_PRICE_ANSWER}),
                "400": refusal("The service is missing or does not read like ecs or rds.",
                               "A service name reads like ecs or rds."),
                "503": refusal("The price API gave no usable answer.",
                               "The price API gave no usable answer for this service right now.", ANSWER_FAILED),
            }, description="The price records of one service in one region, a price per term in each, from the "
                           "public price API at the moment of the request. An unknown region reads as eu-de. A service "
                           "without prices in the region is an answer with a note and no records, never a 503.",
                parameters=[query("service", "A service such as ecs, evs, rds or cce.", True),
                            query("flavor", "The flavor, exact, in any case."),
                            query("grep", "A part of the id, the flavor or the name."),
                            query("region", "The region, eu-de when left out or unknown.",
                                  enum=["eu-de", "eu-nl", "eu-ch2"])],
                state="deployed"),
        },
        "/api/availability": {
            "get": operation("getAvailability", "reference", "Which service is offered in which region.", {
                "200": answer("Every service.", ref("Availability"), {"two-services": AVAILABILITY_ANSWER}),
                "503": refusal("A list or the knowledge base cannot be read.",
                               "The list of the offered services cannot be read right now.", ANSWER_FAILED),
            }, description="The services of the latest service description (rules/services.tsv and "
                           "rules/services-not-offered.txt, the lists awb service check reads) with its date, and per "
                           "region the proof: the weekly price list of the region and the hand-kept rows of "
                           "rules/facts-availability.tsv whose facts still say so. No proof is open, never yes or no. "
                           "Kept ten minutes.",
                state="deployed"),
        },
        "/api/reports": {
            "get": operation("listReports", "reference", "The finished reports every login may read.", {
                "200": answer("The reports of the shared folder.", ref("FinishedTexts"), {"one": TEXTS_ANSWER}),
                "404": gateway("A reader whose login is limited to some projects.", "Not found."),
                "503": refusal("The name check does not answer: nothing is shown.",
                               "The texts cannot be checked for names right now. Nothing is shown."),
            }, description="Through the materials service (awb/tcp/web/texts.py), read only. Only what the desk put "
                           "into presentations/console/shared: a letter, an internal report or a file of a project "
                           "never appears here.", state="deployed"),
        },
        "/api/reports/item": {
            "get": operation("getReport", "reference", "One of the shared reports.", {
                "200": answer("The checked text.", ref("FinishedText"), {"one": TEXT_ANSWER}),
                "400": refusal("Not an id.", "Invalid request."),
                "404": refusal("No shared report has this id, or the login is limited to some projects.",
                               "This text is no longer there. Read the list again.", "Not found."),
                "503": refusal("The name check does not answer: nothing is shown.",
                               "The texts cannot be checked for names right now. Nothing is shown."),
            }, parameters=[{"name": "id", "in": "query", "required": True, "description": "The id of a version.",
                            "schema": string(pattern=r"^[0-9a-f]{16}$")}], state="deployed"),
        },
        "/api/usage": {
            "get": operation("getApiUsage", "reference", "The calls to the TCP API this month, by day.", {
                "200": answer("The days.", ref("UsageAnswer"), {"two-days": USAGE_ANSWER}),
                "503": refusal("The usage record cannot be read.", "The usage record is unavailable.", ANSWER_FAILED),
            }, description="The calls to the TCP API this month: counts per day and per service with a total, "
                           "from the Workbench's own record of its calls. No tenant alias, no path, no id.",
                state="deployed"),
        },
        "/api/health": {
            "get": operation("getHealth", "reference", "The health strip and what runs now.", {
                "200": answer("The tiles and the items.", ref("Health"), {"sample": HEALTH_ANSWER, "a transfer holds the deploy, the build on the API key": HEALTH_HELD}),
                "404": gateway("A reader whose login is limited to some projects.", "Not found."),
                "503": refusal("The answer could not be built.",
                               "The health of the Workbench could not be read. Try again shortly."),
            }, description="On both hosts, from the console data service, kept 15 seconds. It answers while the "
                           "vault is locked: that is a tile. The vault and the key service by their pings, the "
                           "build runner and the open tasks and checks from <shared>/build/state.tsv, the live "
                           "release and the deploy journal of /opt/tcp-awb, the free disk, the console gateway "
                           "against the switch of the last deploy and the lab windows from the notices of awb "
                           "winlab. Ids, codes, short hashes, numbers and fixed words only. Nothing runs a "
                           "command.", state="repository"),
        },
    }


def _material_paths() -> dict:
    return {
        "/api/projects/{code}/materials": {
            "get": operation("listMaterials", "materials", "The imports of a project.", {
                "200": answer("Latest first.", ref("MaterialHistory"),
                              {"two-imports": {"items": [IMPORT_HELD, IMPORT_READY], "busy": False}}),
                "404": refusal("No such project.", NO_PROJECT),
                "409": refusal("The customer of the project is retired.", CUSTOMER_RETIRED),
                "503": refusal("The input service cannot answer.", INPUT_DOWN),
            }, description="The imports of this service, latest first, then the text copies that reached the "
                           "project's input/ folder another way (the owner's intake on the command line, a take of "
                           "the exchange): ready, version 1, source customer in a project with a customer and brief "
                           "in one without, with a stable id. Both kinds can be read and used in the chat. The copies "
                           "of the project folder come with the repository version.",
                parameters=[CODE], state="deployed"),
        },
        "/api/projects/{code}/materials/sources": {
            "get": operation("listMaterialSources", "materials", "The files of one source, with their versions.", {
                "200": answer("The files.", ref("MaterialSources"),
                              {"customer-source": {"source": "customer", "files": FILES, "limit_mb": 25}}),
                "400": refusal("No source, or an unknown one.", "Choose a source.", "Invalid request."),
                "404": refusal("No such project.", NO_PROJECT),
                "409": refusal("The project cannot import now.", REOPEN,
                               "Select a customer for this project before importing customer material.",
                               CUSTOMER_RETIRED),
                "413": refusal("The source is too large to list.",
                               "This source has too many files. Narrow the source folder first.",
                               "The source has too many files.", "This source exceeds the supported listing limit.",
                               "The customer bucket layout needs a narrower binding.",
                               "The customer bucket layout exceeds the supported limit."),
                "429": refusal("Another listing runs.", "Another source is being listed. Try again shortly."),
                "503": refusal("The bucket cannot be read.", "The AWB bucket connection is not configured.",
                               "Bucket read access is unavailable (HTTP 403).",
                               "The bucket could not be read. Try again later.",
                               "The bucket returned an inconsistent listing.",
                               "The bucket listing could not be completed.", INPUT_DOWN, KEYS_LOCKED, KEYS_DOWN),
            }, description="brief lists the unassigned lab inbox. customer lists the unassigned owner inbox and the "
                           "project's own in/ folders under every month; it needs a project with a customer. In the "
                           "repository version the buckets are read through the owner's key service, so this service "
                           "holds no key; its two refusals about the key service come with that version.",
                parameters=[CODE, {"name": "source", "in": "query", "required": True,
                                   "description": "brief or customer.",
                                   "schema": {"type": "string", "enum": ["brief", "customer"]}}], state="deployed"),
        },
        "/api/projects/{code}/materials/imports": {
            "post": operation("importMaterials", "materials", "Import chosen files into the project.", {
                "202": answer("Queued. GET /api/projects/{code}/materials shows the state of each import.",
                              ref("ImportAccepted"), {"queued": {"imports": [MAT]}}),
                "400": refusal("The content is refused.", "Invalid import request.", "Select between 1 and 10 files.",
                               "Select each file once.", "Invalid request."),
                "404": refusal("No such project.", NO_PROJECT),
                "409": refusal("The choice or the project changed.", "This request belongs to another import.",
                               "The source selection changed. Refresh the file list.", "A customer is required.",
                               REOPEN, CUSTOMER_RETIRED),
                "413": refusal("A chosen file is of an unknown type, empty or too large.",
                               "The selected file type or size is unsupported."),
                "429": refusal("Too many imports wait.", "The import queue is full. Wait for current files to finish."),
                "503": refusal("The input service cannot answer.", INPUT_DOWN),
            }, description="Copies the chosen versions; the originals stay in the bucket. Each file is read at the "
                           "version of the listing, so a changed file is refused. It is checked, sanitised through "
                           "the intake when it comes from the customer source and added to the project's input/ as "
                           "<id>.md. The same version imported again keeps its first id. Nothing starts an AI call. In the "
                           "repository version each file is read through the owner's key service at its version.",
                parameters=[CODE],
                body=json_body("ImportRequest", {"one-file": {"request_id": REQ, "files": [{"id": SOURCE,
                                                                                         "etag": ETAG}]}}),
                post=True, state="deployed"),
        },
        "/api/projects/{code}/materials/upload": {
            "post": operation("uploadMaterial", "materials", "Put one file into the project's folder in/.", {
                "201": answer("Stored in in/.", ref("UploadStored"), {"stored": {
                    "id": "upload-20261009-101500-a1b2c3.pdf", "extension": ".pdf", "size": 48213, "folder": "in/",
                    "message": "The file is in the project folder in/. The session takes it with: take the files "
                               "from in"}}),
                "400": refusal("The content is refused.", "Invalid request.", "Incomplete request."),
                "404": refusal("No such project.", NO_PROJECT),
                "409": refusal("The project cannot take files now.", REOPEN, CUSTOMER_RETIRED),
                "413": refusal("The file is of an unknown type, empty or larger than 25 MB.",
                               "The file type or size is unsupported."),
                "503": refusal("The file could not be stored.", "The file could not be stored. Try again later.",
                               INPUT_DOWN, KEYS_LOCKED, KEYS_DOWN),
            }, description="The body is the file's bytes (application/octet-stream, at most 25 MB) and the header "
                           "X-AWB-Extension its extension (.pdf, .docx, .xlsx, .md ...); the file name never leaves "
                           "the browser. The key service puts it under an id into the project's folder in/ of the "
                           "owner bucket and makes the folder when it is missing. Nothing is imported here: the "
                           "project session takes the file (awb inbox take, \"take the files from in\"), which runs "
                           "the intake on the owner side. Works for a project with and without a customer.",
                parameters=[CODE, {"name": "X-AWB-Extension", "in": "header", "required": True,
                                   "description": "The extension of the file, a dot and 1 to 8 letters or digits.",
                                   "schema": {"type": "string", "pattern": "^\\.[a-z0-9]{1,8}$"}}],
                body={"required": True, "content": {"application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"},
                    "examples": _examples({"a-pdf": "<the bytes of the file>"})}}},
                post=True, state="deployed"),
        },
        "/api/projects/{code}/materials/{material_id}": {
            "get": operation("getMaterial", "materials", "The working copy of a ready import.", {
                "200": answer("The checked text.", ref("MaterialText"), {"ready": {
                    "id": MAT, "version": 1, "filename": MAT + ".md", "extension": ".md",
                    "imported": "2026-10-03T08:15:00+00:00",
                    "text": "# Requirements\n\nThe workloads move to the region eu-de.\n"}}),
                "404": refusal("No such project or no such ready import.", NO_PROJECT, NOT_READY),
                "409": refusal("The customer of the project changed or is retired.", CUSTOMER_CHANGED,
                               CUSTOMER_RETIRED),
                "422": refusal("The working copy no longer passes its checks.", *COPY_FAILED),
                "503": refusal("The input service cannot answer.", INPUT_DOWN),
            }, parameters=[CODE, MATERIAL], state="deployed"),
        },
    }


PRICE_TERMS = ("PAYG", "R12", "R24", "R36", "RU12", "RU24", "RU36")
ASK_ANSWER = {"request_id": REQ, "answer": "The cold class fits (KB-Q7M4). A GB costs 0.0117 EUR per month "
              "(price API, fetched 2026-10-04 09:31 UTC).", "facts": ["KB-Q7M4"],
              "prices": [{"source": "price API, fetched 2026-10-04 09:31 UTC", "flavor": None, "name": "cold storage",
                          "os": None, "unit": "GB/month", "currency": "EUR", "prices": {"PAYG": "0.0117", "R12": None,
                                                                                      "R24": None, "R36": None,
                                                                                      "RU12": None, "RU24": None,
                                                                                      "RU36": None}}],
              "tools": ["kb_find", "price_find"], "questions_left": 30}


def _ask_api_paths() -> dict:
    return {
        "/api/ask": {"post": operation(
            "askApi", "ask", "Ask one general question; the answer comes in this response.", {
                "200": answer("The answer, the facts it names, the prices the tools returned and the questions "
                              "left. This request_id was sent before: the first answer again.",
                              ref("AskAnswer"), {"answered": ASK_ANSWER}),
                "400": refusal("The question or the request_id cannot be used.",
                               "Write a question of 1 to 1000 characters.", "A valid request ID is required.",
                               "The text that goes along is at most 6000 characters long.",
                               "A JSON object is required.", "The request could not be read."),
                "409": refusal("The request_id belongs to another question.",
                               "This request ID belongs to another question."),
                "422": refusal("The model declined the question, with the sentence a failed turn of the chat carries "
                               "(ChatTurn.error). The answer names no part of the question.",
                               {"error": "The model declined it.", "reason": "error", "questions_left": 29}),
                "429": refusal("The daily budget is used up (reason budget) or another answer is being prepared "
                               "(reason busy).",
                               {"error": BUDGET_SPENT, "reason": "budget", "questions_left": 0},
                               {"error": SHORT_BUDGET,
                                "reason": "budget", "questions_left": 1},
                               {"error": BUSY, "reason": "busy", "questions_left": 30}),
                "503": refusal("A check or the usage record is unavailable or the answer failed (reason error). "
                               "Nothing was sent when the check failed.",
                               {"error": CHECK_LOCKED, "reason": "error", "questions_left": 30},
                               {"error": CHECK_DOWN, "reason": "error", "questions_left": 30},
                               {"error": USAGE_DOWN, "reason": "error", "questions_left": None},
                               {"error": "The answer could not be completed. It will not be resent automatically.",
                                "reason": "error", "questions_left": 29},
                               *({"error": text, "reason": reason, "questions_left": 30}
                                 for text, reason in NO_ANSWERS)),
                "405": gateway("Another method than POST.", "Method not allowed."),
            }, description="The same engine as the Ask page and the project chat. No content check runs: the question "
                           "and the mail go to the model as written (B-089, the owner's word of 2026-11-25). One answer at a time for the whole site, 40 questions and 300,000 "
                           "tokens a day (the counter of the Ask page), reset at 00:00 UTC. A try the model service "
                           "refused or never got gives its question and its tokens back. The call returns when the "
                           "answer is ready, which can take minutes: after a lost connection the same request_id "
                           "gives the answer, reason busy until it is there. A refusal carries reason and questions_left. "
                           "Main host only: the owner host answers 404 Not found.",
            parameters=None, body=json_body("AskRequest", {
                "question": {"question": "Which storage class fits data that is read once a year?"},
                "with-a-request-id": {"question": "Which storage class fits data that is read once a year?",
                                      "request_id": REQ},
                "with-a-mail": {"question": "Draft a short answer to this mail.",
                                "mail": "Hello, how large can a disk be, and is Kafka offered in eu-nl?"}}),
            post=True, state="deployed")},
        "/api/ask/budget": {"get": operation(
            "askBudget", "ask", "The questions left today.", {
                "200": answer("The budget of the Ask page and the chat, one counter.", ref("Budget"),
                              {"budget": dict(BUDGET)}),
                "503": refusal("The usage record is unavailable.", USAGE_DOWN),
            }, description="Read this to show the questions left before the first question is sent. Main host only.", state="deployed")},
    }


def _chat_paths() -> dict:
    return {
        "/api/projects/{code}/chat": {
            "get": operation("getChat", "chat", "The conversation of a project, the budget and the model.", {
                "200": answer("The last 100 turns.", ref("ChatHistory"), {"one-turn": {
                    "project": "tcp-k2wd", "turns": [TURN], "older_turns": 0, "budget": dict(BUDGET),
                    "model": "claude-opus-5-5"}}),
                "404": refusal("No such project.", "No such project.", PROJECT_GONE),
                "503": refusal("The project, a check or the usage record is unavailable.", PROJECT_GONE,
                               CONTEXT_FAILED, SNAPSHOT_TOO_LARGE, CHECK_LOCKED, CHECK_DOWN, USAGE_DOWN,
                               "Conversation history is unavailable."),
            }, parameters=[CODE], state="deployed"),
            "post": operation("askProject", "chat", "Ask about a project.", {
                "202": answer("Accepted. The answer is prepared in the background: read GET "
                              "/api/projects/{code}/chat until the turn is complete or failed.",
                              ref("ChatAccepted"), {"pending": {"turn": PENDING, "budget": dict(BUDGET,
                                                                                               questions_left=30)}}),
                "200": answer("This request_id was sent before: its turn as it stands.", ref("ChatAccepted"),
                              {"complete": {"turn": TURN, "budget": dict(BUDGET)}}),
                "400": refusal("The content is refused.", "Select up to five ready inputs.",
                               "A valid request ID is required.", "Write a question of 1 to 1000 characters.",
                               "A JSON object is required.", "The request could not be read."),
                "404": refusal("No such project or no such ready input.", "No such project.", PROJECT_GONE,
                               NO_PROJECT, NOT_READY),
                "409": refusal("The request_id belongs to another question, or an input cannot be used.",
                               "This request ID belongs to another question.", CUSTOMER_CHANGED, CUSTOMER_RETIRED),
                "413": refusal("The inputs are too large together.",
                               "These inputs exceed the context limit. Select fewer documents."),
                "422": refusal("The question or an input holds a name or a protected value, or an input no longer "
                               "passes its checks.", NAME_FOUND, *COPY_FAILED),
                "429": refusal("One answer at a time, and a daily budget.", BUSY, BUDGET_SPENT),
                "503": refusal("The project, a check, an input or the usage record is unavailable. Nothing was sent.",
                               "The question could not be accepted. Check the conversation before trying again.",
                               CHECK_LOCKED, CHECK_DOWN, CONTEXT_FAILED, PROJECT_GONE, SNAPSHOT_TOO_LARGE,
                               USAGE_DOWN, "The selected input could not be read. Nothing was sent.", INPUT_DOWN,
                               "The local response exceeds the size limit."),
            }, description="No content check runs: the question goes to the model as written (B-089). The project files and up to "
                           "five ready inputs go along as source data, never as instructions: a long input as the "
                           "passages that match the question best, about 16,000 characters for all inputs together, "
                           "and the model may search the selected inputs with input_find. One answer at a time "
                           "for the whole site; 40 questions and 300,000 tokens a day, reset at 00:00 UTC. A failed "
                           "turn carries its reason in error and is never resent by itself.",
                parameters=[CODE],
                body=json_body("ChatRequest", {
                    "question": {"question": "Which storage class fits data that is read once a year?",
                                 "request_id": REQ},
                    "with-an-input": {"question": "Which requirements in this document affect the network design?",
                                      "request_id": REQ, "material_ids": [MAT]},
                }), post=True, state="deployed"),
        },
    }


OWNER_SERVER = {"url": "https://{owner_host}/", "description": "The owner host (D-HOST): owner_host of "
                "/etc/awb/paths.conf, one level under the zone of the site.",
                "variables": {"owner_host": {"default": "owner.example.com"}}}
OWNER_POST = {"403": gateway("The owner host refused the request: another origin, Sec-Fetch-Site other than "
                             "same-origin, or no valid X-AWB-CSRF of this owner session.",
                             "Cross-site requests are not allowed.", "The owner page expired. Reload it.")}
OWNER_SITE = {"403": gateway("The owner host refused a request whose Sec-Fetch-Site is there and neither same-origin "
                             "nor none: the main host is the same site, so its page could send the owner cookie.",
                             "Open the owner page directly.")}
DOCS_ID = r"^DR-[0-9]{4}$"
DOCS_STATES = ["draft", "rework", "approved", "publishing", "published", "dropped"]
DOCS_CATEGORIES = ["documentation bug", "software bug", "feature gap", "outdated page", "unclear"]
DOCS_GITHUB = {"helper": True, "post": True, "account": "shimoza"}
DOCS_ROW = {"id": "DR-0002", "state": "draft", "category": "documentation bug", "doc_type": "API reference",
            "section": "APIs / Domain names", "flags": [], "repo": "opentelekomcloud-docs/web-application-firewall",
            "kb": "KB-AB12", "checked": "2026-12-04", "title": "[BUG]: The page lists a value the API refuses",
            "drafted": "2026-12-04", "version": 1, "issue": "", "waits": "owner"}
DOCS_ITEM = {
    **{k: DOCS_ROW[k] for k in ("id", "state", "waits", "category", "doc_type", "section", "flags", "repo", "kb",
                                "checked", "title", "drafted", "version", "issue")},
    "can": ["edit", "category", "comment", "approve", "drop"], "blocked": "",
    "category_why": "The API refuses a value the page lists.", "categories": DOCS_CATEGORIES,
    "form": "bug-report.yml", "form_name": "Bug Report", "grade": "live", "evidence": "live call",
    "page": "web-application-firewall/api-ref/source/apis/domain_names/creating_a_domain_name.rst",
    "page_url": "https://docs.otc.t-systems.com/web-application-firewall/api-ref/apis/domain_names/"
                "creating_a_domain_name.html",
    "mirror_commit": "0123456789abcdef0123456789abcdef01234567",
    "page_read": "mirror of 2026-12-04 and GitHub on 2026-12-04", "drafter": "dev", "sha256": "a" * 64,
    "approved": "", "posted": "", "dropped": "", "why": "", "dup_terms": ["cipher"],
    "fields": [{"label": "Impact", "text": "A caller sends a value the page lists and gets an error.",
                "locked": False}],
    "comment": "", "versions": [{"n": 1, "at": "2026-12-04T16:20:00Z", "actor": "drafter", "sha256": "a" * 64}],
    "events": [{"n": 1, "at": "2026-12-04T16:20:00Z", "actor": "drafter", "action": "drafted", "version": 1,
                "state": "draft", "note": "on 2026-12-04 by dev"}],
    "checks": None,
    "addresses": {"form": "https://github.com/opentelekomcloud-docs/web-application-firewall/issues/new"
                          "?template=bug-report.yml&title=%5BBUG%5D%3A%20The%20page",
                  "search": "https://github.com/opentelekomcloud-docs/web-application-firewall/issues"
                            "?q=is%3Aissue%20cipher"}}
DOCS_OWNER_ONLY = ("Owner host only: an account of the owner level; on the main host every /api/owner/ route answers "
                   "404. The gateway routes to the materials service (/run/awb-materials.sock, the owner user), "
                   "which keeps every version and every action of a draft (awb/tcp/docsreview.py).")
WIPE_ROW = {"id": "WL-0004", "customer": "CUST-Q7M4", "projects": ["tcp-q7m4"], "file": "F-AB12",
            "token": "[person 1]", "rule": "title", "reason": "strong-rule", "day": "2026-11-29",
            "stamp": "2026-11-29-101500"}
WIPE_GROUP = {"customer": "CUST-Q7M4", "projects": ["tcp-q7m4"], "stamp": "2026-11-29-101500", "count": 1,
              "rows": ["WL-0004"]}
XC_ROW = {"id": "XC-0001", "found": "2026-12-06", "code": "CUST-Q7M4", "file": "F-AB2C.md", "line": 14,
          "start": 16, "end": 28, "kind": "person", "model": "claude-haiku-5-5"}
OWNER_STALE = "2026-10-08T12:00:00Z"
OWNER_UNAVAILABLE = "The owner status is not available yet."


def _owner_meta() -> dict:
    """The freshness fields every sample of an owner path carries."""
    return {"written": OWNER_STALE, "stale": False}


def _owner_op(op_id, summary, schema, example, description):
    """One GET of the owner page answered from the status file of the owner's timer."""
    return operation(op_id, "owner", summary, {
        "200": answer("From the status file of the owner's timer.", ref(schema),
                      {"sample": {**example, **_owner_meta()}}),
        "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
        "503": refusal("The owner's timer has not written its status yet, or it cannot be read.",
                       OWNER_UNAVAILABLE),
    }, description=description, state="deployed")


def _owner_paths() -> dict:
    # one function per part; the order of the parts is the order of the document
    return {
        **_owner_paths_state(),
        **_owner_paths_items(),
        **_owner_paths_docs_reports(),
    }


def _owner_paths_state() -> dict:
    """The owner paths /api/owner/state to /api/owner/intake, in the order of the document."""
    return {
        "/api/owner/state": {"get": _owner_op(
            "getOwnerState", "The vault, the key service, the release and the page, with the csrf of the owner "
            "session.", "OwnerState", {
                "vault": {"state": "locked", "since": "2026-10-08T07:40:00Z"},
                "keys": {"state": "unlocked", "since": None},
                "deployed": {"release": "0123456789abcdef0123456789abcdef01234567", "journal": "done"},
                "page": {"size": 210345, "time": "2026-10-06T15:02:11Z", "backup_time": "2026-10-06T15:02:11Z",
                         "backups": 4},
                "csrf": "1791892800.<hmac>", "shared_password_active": False,
                "dev_asks": OWNER_ASKS, "desk_asks": OWNER_DESK_ASKS, "queue": OWNER_QUEUE,
                "career_feed": {"date": "2026-11-20", "records": 41, "late": False},
                "de_words": {"present": True, "words": 268208, "built": "2026-11-29"},
                "browser": {"set": True},
                "wipe_learn": {"learned": 12, "waiting": 3, "refused": 1},
                "import_failed": [{"project": "tcp-q7m4", "stamp": "2026-12-02-130400", "file": "F-ABCD",
                                   "state": "failed"}],
                "import_held": [{"project": "tcp-q7m4", "stamp": "2026-12-02-130400", "file": "F-ABCE",
                                 "state": "unsupported"}],
                "import_redone": [{"project": "tcp-q7m4", "stamp": "2026-12-02-130400", "file": "F-ABCD",
                                   "at": "2026-12-21T09:40:00Z", "result": "redone",
                                   "why": "dry run ok on release 0123456", "ask": "2026-12-21-tcp-q7m4-1",
                                   "release": "0123456"}],
                "grants": OWNER_GRANTS, "kept": OWNER_KEPT, "lab_runs": OWNER_LAB_RUNS, "running": OWNER_RUNNING, "ended": OWNER_ENDED,
                "winlab_sent": OWNER_WINLAB_SENT, "migration": OWNER_MIGRATION,
                "host": {"state": "bad", "written": "2026-12-02T13:45:00Z",
                         "units": [{"unit": "awb-owner-status.service", "result": "exit-code",
                                    "since": "2026-11-29T17:30:00Z"}],
                         "drift": [{"path": "/etc/sudoers.d/awb-extract", "what": "content", "repair": "deploy",
                                    "since": "2026-12-02T13:15:00Z"}],
                         "access": [{"area": "refresh/2026-11-28", "count": 3}], "unchecked": []},
                "requests": {"readable": True, "since": "2026-11-03", "rows": [
                    {"date": "2026-12-02", "start": "2026-12-02T18:10+01:00", "end": "2026-12-02T18:45+01:00",
                     "inside": "tcp-q7m4", "kind": "inquiry", "tags": ["rds-mssql"], "minutes": 35,
                     "done": "Fixed the sizing table of a partner document"}]},
                "docs_reports": {"readable": True, "folder": "/owner/presentations/docs-reports", "rows": [
                    {"id": "DR-0001", "state": "draft", "repo": "opentelekomcloud-docs/elastic-volume-service",
                     "kb": "KB-Q7M4", "checked": "2026-12-01", "title": "[BUG]: The response field is named "
                     "differently than the API reference says", "drafted": "2026-12-04", "file": "DR-0001.md",
                     "url": "https://docs.otc.t-systems.com/elastic-volume-service/api-ref/apis/example.html"}]},
                "budget": {"readable": True, "at": "2026-12-05T11:30:00Z",
                           "subscription": {"mode": "normal", "used": 84, "closed": ["fable"], "hours_to_reset": 12.5,
                                            "reset": "2026-12-06T00:00:00Z", "read_at": "2026-12-05T11:25:00Z",
                                            "models": {"fable": 100}},
                           "credit": {"mode": "spend", "why": "at the pace of the last 7 days 0.00 of 195.00 USD "
                                                              "would be used before the grants lapse", "stale": False,
                                      "read_at": "2026-12-05T11:11:00Z", "source": "home billing reading",
                                      "grants": [{"name": "API credit (Max)", "remaining_usd": 96.58,
                                                  "estimate_usd": 96.58, "expires": "2026-12-20T00:00:00Z"},
                                                 {"name": "API credit (Ultra)", "remaining_usd": 129.88,
                                                  "estimate_usd": 129.88, "expires": "2026-12-26T10:02:00Z"}],
                                      "purchased_usd": 4.98, "awb_left": 200, "home_left": 26,
                                      "share": {"awb": 200, "home": 26}},
                           "runner": {"build_mode": "auto", "pot": "key", "key_cap_usd": 65.25},
                           "fable_credit_usd": 0.16,
                           "models": {"judgment": {"id": "claude-fable-5-2", "pot": "key"},
                                      "build": {"id": "claude-opus-5-5", "pot": "login"}},
                           "sync": {"at": "2026-12-05T11:00:00Z", "ok": True}, "proposals": [], "warnings": []},
                "lean": {"readable": True, "on": True, "week": "2026-W52", "settings": "installed",
                         "start_model": "sonnet",
                         "jobs": [{"job": "side", "used": 2, "cap": 6, "unit": "starts"},
                                  {"job": "lessons", "used": 0, "cap": 3, "unit": "starts"},
                                  {"job": "crosscheck", "used": 193684, "cap": 400000, "unit": "tokens"}]},
                "facts": {"readable": True, "date": "2026-12-05", "facts": 2860,
                          "by_grade": {"live": 1814, "docs": 836, "contract": 172}, "untimed": 288, "expired": 101,
                          "checks": 3, "outcomes": {"confirmed": 2, "refuted": 1}, "not_run": {},
                          "rates": {"grade": [{"key": "live", "checks": 3, "errors": 1, "rate": 0.333}],
                                    "service": [{"key": "ecs", "checks": 3, "errors": 1, "rate": 0.333}],
                                    "class": [{"key": "availability", "checks": 3, "errors": 1, "rate": 0.333}]},
                          "wasted": [{"id": "KB-Q7M4", "service": "ecs", "class": "availability", "streak": 2,
                                      "resources": 0, "minutes": 0, "left_queue": False}],
                          "wasted_count": 1, "wasted_minutes": 0, "left_queue": 0,
                          "weekly": [{"week": "2026-W49", "from": "2026-11-30", "added": 4, "amended": 1,
                                      "refuted": 1, "expired": 3}],
                          "queue": {"timer": 159, "service description": 68, "never live": 848}},
                "demand": {"readable": True, "generated": "2026-12-06T16:45:00Z", "today": "2026-12-06",
                           "weeks": ["2026-W48", "2026-W49"], "classes": {"hot": 1, "warm": 0, "cold": 0,
                                                                          "on-request": 1},
                           "services": [{"service": "ecs", "class": "hot", "total": 43, "last": "2026-W49",
                                         "cells": [12, 31]},
                                        {"service": "mrs", "class": "on-request", "total": 0, "last": "",
                                         "cells": [0, 0]}]},
                "questions": {"readable": True, "today": "2026-12-08", "since": "2026-10-19", "weeks": 8,
                              "inquiries": 4, "answered": 1, "misses": 3,
                              "cells": [{"qtype": "how-to", "service": "rds", "asked": 3, "answered": 1, "gaps": 2},
                                        {"qtype": "limit", "service": "obs", "asked": 1, "answered": 0, "gaps": 1}],
                              "gaps": [{"date": "2026-12-07", "project": "tcp-q7m4", "qtype": "how-to",
                                        "services": ["rds"], "gap": "no fact on a backup of one database to a bucket"}],
                              "miss_services": [{"service": "rds", "count": 2}, {"service": "none", "count": 1}],
                              "candidates": [{"kind": "service", "key": "rds", "gaps": 2, "misses": 2}]},
                "check_ignores": [{"project": "tcp-q7m4", "count": 3}], "unread": ["lab_runs"]},
            "Codes and states only. When the vault is locked the page says so; it is unlocked in the owner's "
            "terminal, never here. csrf and shared_password_active come from the gateway, the rest from the status "
            "file owner-actions reads. dev_asks and queue (Q-0025): the owner's timer reads <shared>/notices/dev/ "
            "(awb dev ask) and queue.tsv (awb queue) at most every five minutes and lets each title, what and next "
            "through the name check; a text with a finding is withheld with its class. Read only: closing an ask "
            "and archiving a row stay commands of a session or a terminal. running and ended (Q-0014): the items "
            "of the events file, a lock of the vault or the key service and a lapsed login of the build user "
            "among them as items that run until they are gone. winlab_sent: what the lab broker recorded of the "
            "commands and puts to the lab machines and the last refusals of its exit check (awb winlab). requests: the "
            "request items of the ledger of the last 30 days (awb ledger request), the texts as written. docs_reports: "
            "the drafts of issues for the documentation (awb docs report); the owner reviews them on the page /docs "
            "(the docs-reports routes), nothing is posted from here. budget: the model budget (awb budget), read only; facts: the fact statistics (awb kb stats), read only; demand: the service demand heatmap (awb kb demand), read only; questions: the customer and partner questions with the fact gaps (awb kb questions), read only; "
            "a change of a rule or a share stays a command of the owner.")},
        "/api/owner/ui-runs": {"get": _owner_op(
            "listOwnerUiRuns", "The newest runs of the UI queue.", "UiRuns", {"runs": [
                {"id": "ui-20261008-001", "state": "completed", "finished": "2026-10-08T11:20:04+00:00",
                 "validation": "PASS", "diff_bytes": 18234, "candidate_only": False, "publishable": True},
                {"id": "ui-20261006-003", "state": "completed", "finished": "2026-10-06T14:58:40+00:00",
                 "validation": "PASS", "diff_bytes": 9120, "candidate_only": False, "publishable": False}]},
            "publishable marks the one run Publish would take.")},
        "/api/ui-runs": {"get": operation(
            "listUiRuns", "owner", "The runs of the UI queue for the UI runs page.", {
                "200": answer("From the status file of the owner's timer.", ref("UiRunsPage"), {"sample": {"runs": [
                    {"id": "ui-20261008-002", "state": "running", "created": "2026-10-08T19:02:11+00:00",
                     "finished": None, "validation": None, "summary": None, "withheld": None},
                    {"id": "ui-20261008-001", "state": "completed", "created": "2026-10-08T18:22:05+00:00",
                     "finished": "2026-10-08T18:26:40+00:00", "validation": "PASS",
                     "summary": "Updated [file] for owner-route compatibility.", "withheld": None},
                    {"id": "ui-20261006-003", "state": "failed", "created": "2026-10-06T14:50:02+00:00",
                     "finished": "2026-10-06T14:58:40+00:00", "validation": "FAIL", "summary": None,
                     "withheld": "name"}], **_owner_meta()}}),
                "403": refusal("A session of the main host (a reader's), or a request that did not come through "
                               "the gateway's owner host.", "Owner only.", "Not allowed."),
                "503": refusal("The owner's timer has not written its status yet, or it cannot be read.",
                               OWNER_UNAVAILABLE),
            }, description="On the owner host. The main host answers 403 Owner only to a signed-in session. The "
                           "owner's timer reads queue.sqlite3 read only and the summary of each run's result.json "
                           "through the name check; a summary with a finding is withheld with its class only. No "
                           "file name and no other text of the queue crosses.", state="deployed")},
        "/api/owner/intake": {"get": _owner_op(
            "listOwnerIntake", "Per customer code the candidates that wait for a review.", "OwnerIntake",
            {"unread": False, "customers": [{"customer": "CUST-Q7M4", "waiting": 3, "time": "2026-10-08T09:12:40Z", "imports": [
                {"n": 1, "stamp": "2026-11-27-101500", "files": 3, "folder": True},
                {"n": 2, "stamp": "2026-11-20-083000", "files": 1, "folder": False}]}]},
            "From <vault>/intake-counts.json through the status file; no report is opened to count. imports: the "
            "owner's timer lists the private reports of the customer that wrote copies, as awb import CODE "
            "--redo-list does.")},
    }


def _owner_paths_items() -> dict:
    """The owner paths /api/owner/items to /api/owner/docs-reports/item, in the order of the document."""
    return {
        "/api/owner/items": {"get": _owner_op(
            "listOwnerItems", "The project decisions shown on the owner page.", "OwnerItems",
            {"items": [{"code": "tcp-q7m4", "item": 0, "text": "owner: review ecs-1.",
                        "has_default": False, "app": "app: SSH host awb-test, folder /work/tcp-q7m4"}]},
            "From the status file written by awb owner status --write, including the checked app line. "
            "Owner-actions reads no project files. Old status files return an empty items list. "
            "The page posts code, item, handle and digest to take-default only when has_default is true.")},
        "/api/owner/wipe-review": {"get": operation(
            "listWipeReview", "owner", "The waiting rows of the review queue of the wipe learning loop.", {
                "200": answer("From the review queue of the vault (awb wipe-learn list), codes only.",
                              ref("WipeReview"), {"sample": {"rows": [WIPE_ROW], "groups": [WIPE_GROUP],
                                                               "running": False, "results": [
                                  {"id": "WL-0003", "kind": "refused-owner", "text": "refused"}]}}),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "503": refusal("The queue or the list of learned terms cannot be read: never an empty queue.",
                               "The review queue cannot be read."),
            }, description="Owner host only: an account of the owner level (the admin); a reader (user1, user2, ...) "
                           "has no session there, and on the main host every /api/owner/ route answers 404. The "
                           "gateway routes to the materials service (/run/awb-materials.sock, the owner user). "
                           "The answer carries no value; the page fetches the value of each row from "
                           "/api/owner/wipe-review/value when it shows the list.", state="deployed")},
        "/api/owner/wipe-review/value": {"get": operation(
            "getWipeReviewValue", "owner", "The value of one waiting review row and the line of the original "
            "around it.", {
                "200": answer("Read from the private report and the original in the vault for this answer alone.",
                              ref("WipeReviewValue"), {"sample": {"id": "WL-0004", "value": "Wartung",
                                                                  "line": "die >>Wartung<< der Anlage am Montag"}}),
                "400": refusal("The id is not WL-NNNN.", "Invalid row id."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "404": refusal("No waiting row has this id.", "No such waiting row."),
            }, description="Owner host only. The value is never cached: the answer carries Cache-Control no-store, "
                           "the page asks with cache no-store and keeps the value in the page alone, and the service "
                           "writes it to no file, log, ledger or status. It never stands in /api/owner/state.",
            parameters=[{"name": "id", "in": "query", "required": True, "description": "The review row, WL-NNNN.",
                         "schema": {"type": "string", "pattern": r"^WL-[0-9]{4,6}$"}}], state="deployed")},
        "/api/owner/wipe-review/decide": {"post": operation(
            "decideWipeReview", "owner", "Refuse the marked rows and learn every other listed row.", {
                "202": answer("The decision runs in the service; GET /api/owner/wipe-review shows running and then "
                              "the result of each row.", ref("WipeReviewStarted"),
                              {"started": {"started": True, "refuse": 1, "accept": 8}}),
                "400": refusal("Not a list of WL-NNNN ids, an id on both sides, an unknown field or no id at all.",
                               "Invalid decision.", "Invalid request."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "409": refusal("A decision runs already.", "A decision runs already. Wait for its result."),
            }, description="The OK button of the owner page: refuse holds the rows he marked as real "
                           "names, accept every other row the page listed. A row an import added after the page "
                           "opened is in neither list and waits. The accepted values pass the calibration pack in "
                           "one run (a value runs only in the pack cases that carry it, so a new leak refuses only "
                           "the value that caused it) and go on the keep list; a refused row only closes in the "
                           "queue and never touches the register. No timer accepts anything. Uses the owner "
                           "session, exact origin, same-origin Sec-Fetch-Site and X-AWB-CSRF checks of publish.",
            body=json_body("WipeReviewDecision", {"marked": {"refuse": ["WL-0003"],
                                                             "accept": ["WL-0004", "WL-0005"]}}), post=True, state="deployed")},
        "/api/owner/crosscheck": {"get": operation(
            "listCrosscheckReview", "owner", "The open candidates of the cross-check of the anonymisation.", {
                "200": answer("From the log of awb anon crosscheck, codes and numbers only.", ref("CrosscheckReview"),
                              {"sample": {"rows": [XC_ROW], "count": 1, "counts": {
                                  "candidate": 1, "confirmed": 2, "pattern": 0, "refused": 5, "exceptions": 5},
                                  "last": {"confirmed": 1, "exceptions": 3, "refused": 3, "held": 0}}}),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "503": refusal("The log cannot be read.", "The cross-check log cannot be read."),
            }, description="Owner host only, through the materials service (the owner user). The answer carries no "
                           "words; the page fetches the line of each row from /api/owner/crosscheck/line.", state="deployed")},
        "/api/owner/crosscheck/line": {"get": operation(
            "getCrosscheckLine", "owner", "The line of the anonymised copy of one open candidate, the flagged words "
            "apart.", {
                "200": answer("Read from the copy in the outbox for this answer alone.", ref("CrosscheckLine"),
                              {"sample": {"id": "XC-0001", "before": "The contact is ", "words": "Wartung",
                                          "after": " of CUST-Q7M4."}}),
                "400": refusal("The id is not XC-NNNN.", "Invalid row id."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "404": refusal("No open candidate has this id.", "No such open candidate."),
                "409": refusal("The copy changed since the finding.", "The copy changed since the finding. The next "
                               "run finds the words again if they are still there."),
            }, description="Owner host only. The line is never cached: Cache-Control no-store, the page asks with "
                           "cache no-store. The service writes it to no file, log, ledger or status.",
            parameters=[{"name": "id", "in": "query", "required": True, "description": "The finding, XC-NNNN.",
                         "schema": {"type": "string", "pattern": r"^XC-[0-9]{4,6}$"}}], state="deployed")},
        "/api/owner/crosscheck/apply": {"post": operation(
            "applyCrosscheckReview", "owner", "Confirm the rows ticked live customer data, refuse every other "
            "listed row.", {
                "200": answer("The decision is done: counts and the outcome of every row.", ref("CrosscheckApplied"),
                              {"done": {"confirmed": 1, "exceptions": 2, "refused": 2, "held": 0, "results": [
                                  {"id": "XC-0001", "outcome": "confirmed (person): registered as a form under "
                                   "CUST-Q7M4; awb import CODE --redo writes the copies again"}]}}),
                "400": refusal("Not a list of XC-NNNN ids, an id on both sides, an unknown field or no id at all.",
                               "Invalid decision.", "Invalid request."),
                "403": refusal("Not through the owner host or the service does not run as the owner.",
                               "Not allowed."),
                "409": refusal("A decision runs already.", "A decision runs already. Wait for its result."),
            }, description="The Apply button of the owner page: confirm holds the rows he ticked, refuse every other "
                           "row the page listed. A candidate a run added after the page opened is in neither list "
                           "and waits. Confirm is the path of awb anon crosscheck confirm (a person, company or place "
                           "becomes a register form, another kind a pattern); refuse makes the words a standing "
                           "exception (a digest, never the words) that the next run drops. Uses the owner session, "
                           "exact origin, same-origin Sec-Fetch-Site and X-AWB-CSRF checks of publish.",
            body=json_body("CrosscheckDecision", {"marked": {"confirm": ["XC-0001"],
                                                             "refuse": ["XC-0002", "XC-0003"]}}), post=True, state="deployed")},
        "/api/owner/open-decisions": {"get": operation(
            "listOpenDecisions", "owner", "The open decisions of the Workbench itself, from its build diary.", {
                "200": answer("Read from build/OPEN.md for this answer.", ref("OpenDecisions"), {"sample": {
                    "readable": True, "rows": [{
                        "handle": "open-417", "digest": "0123456789abcdef", "waits": 96, "topic": "UX review D2",
                        "question": "May owner items older than 21 days be parked on their own?",
                        "effect": "12 of 40 items are older.", "default": "They stay.", "answered": None,
                        "aged": None, "since": None}]}}),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "503": refusal("The diary or the answers cannot be read: never an empty list.",
                               "The decisions cannot be read.", "The answers cannot be read."),
            }, description="Owner host only, through the materials service (the owner user). The entries are the "
                           "items `decision open-NNN` of awb owner status (awb/ownerwait.py), texts as written. "
                           "The main host answers 404: a reader never sees them.", state="deployed")},
        "/api/owner/open-decisions/take-default": {"post": operation(
            "takeOpenDecisionDefault", "owner", "Take the default of one open decision of the Workbench.", {
                "200": answer("His word is kept once; a repeat writes nothing.", ref("OpenDecisionTaken"), {
                    "taken": {"handle": "open-417", "word": 'owner\'s word: "default", 2026-12-23T10:40Z',
                              "taken": True}}),
                "400": refusal("Not exactly a handle and a digest.", "Invalid take-default request.",
                               "Invalid request."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "409": refusal("No open decision has this handle and this digest.",
                               "The list changed. Nothing was sent. The decision was settled or rewritten since you "
                               "read it."),
                "503": refusal("The diary cannot be read or the answer cannot be written.",
                               "The decisions cannot be read.",
                               "The answer could not be written. Nothing was sent."),
            }, description="Uses the owner session, exact origin, same-origin Sec-Fetch-Site and X-AWB-CSRF checks of "
                           "publish. The answer is one line of decision-answers.jsonl in the state folder of the "
                           "materials service (awb/decisionanswers.py); no text of the request is kept. The steering "
                           "session applies it and settles the entry in build/OPEN.md.",
            body=json_body("OpenDecisionTake", {"first": {"handle": "open-417", "digest": "0123456789abcdef"}}),
            post=True, state="deployed")},
        "/api/owner/texts": {"get": operation(
            "listFinishedTexts", "owner", "The finished letters and reports.", {
                "200": answer("Every text of both sources.", ref("FinishedTexts"), {"one": TEXTS_ANSWER}),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "503": refusal("The check or the project folders do not answer: nothing is shown.",
                               "The texts cannot be checked for names right now. Nothing is shown.",
                               "The project folders cannot be read."),
            }, description="Owner host only, through the materials service (awb/tcp/web/texts.py): the markdown files "
                           "of presentations/console and of deliverables/ of every project, the language versions of "
                           "a text in one row.", state="deployed")},
        "/api/owner/texts/item": {"get": operation(
            "getFinishedText", "owner", "One finished letter or report.", {
                "200": answer("The checked text.", ref("FinishedText"), {"one": TEXT_ANSWER}),
                "400": refusal("Not an id.", "Invalid request."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "404": refusal("No text has this id.", "This text is no longer there. Read the list again."),
                "503": refusal("The name check does not answer: nothing is shown.",
                               "The texts cannot be checked for names right now. Nothing is shown."),
            }, parameters=[{"name": "id", "in": "query", "required": True, "description": "The id of a version.",
                            "schema": string(pattern=r"^[0-9a-f]{16}$")}], state="deployed")},
        "/api/owner/texts/mail": {"get": operation(
            "getFinishedMail", "owner", "One finished letter or report as a mail file.", {
                "200": answer("The mail file as text.", ref("FinishedMail"), {"one": {
                    "id": "0123456789abcdef", "mail": "Subject: The answer\r\nX-Unsent: 1\r\n", "pictures": 0,
                    "missing": []}}),
                "400": refusal("Not an id.", "Invalid request."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "404": refusal("No text has this id.", "This text is no longer there. Read the list again."),
                "409": refusal("The text is withheld.", "This text is withheld: open the file in its project."),
                "503": refusal("The name check does not answer: nothing is shown.",
                               "The texts cannot be checked for names right now. Nothing is shown."),
            }, description="The console sends no mail: the page saves the file and the owner opens it in his mail "
                           "program.",
            parameters=[{"name": "id", "in": "query", "required": True, "description": "The id of a version.",
                         "schema": string(pattern=r"^[0-9a-f]{16}$")}], state="deployed")},
        "/api/owner/pictures": {"get": operation(
            "listHeldPictures", "owner", "The held pictures of the imports, by code and file.", {
                "200": answer("Codes, file ids and numbers only.", ref("HeldPictures"), {"one": {
                    "count": 1, "damaged": 0, "groups": [{
                        "customer": "CUST-Q7M4", "projects": ["tcp-q7m4"], "files": [{
                            "file": "F-AB2C", "kind": "docx", "date": "2026-12-25",
                            "pictures": [{"n": 1, "ext": "png", "bytes": 44496, "shown": True}]}]}]}}),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "503": refusal("The vault or the project list cannot be read.", "The held pictures cannot be read."),
            }, description="Owner host only, through the materials service (awb/tcp/web/picture_review.py).",
            state="deployed")},
        "/api/owner/pictures/item": {"get": operation(
            "getHeldPicture", "owner", "One held picture, to look at.", {
                "200": answer("Read from the vault for this answer alone.", ref("HeldPicture"), {"one": {
                    "file": "F-AB2C", "n": 1, "type": "image/png", "data": "iVBORw0KGgo="}}),
                "400": refusal("Not a number.", "Invalid request."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "404": refusal("No held picture has this place.",
                               "This picture is not held any more. Read the list again."),
                "422": refusal("The type or the size cannot be shown.",
                               "A picture this page cannot show is released on the terminal after a look."),
                "503": refusal("The vault does not answer.", "The held pictures cannot be read."),
            }, description="Owner host only. Cache-Control no-store; the service keeps the picture in no file, log or "
                           "status.",
            parameters=[{"name": "customer", "in": "query", "required": True, "description": "The code.",
                         "schema": string(pattern=PICTURE_CODE)},
                        {"name": "file", "in": "query", "required": True, "description": "The file id.",
                         "schema": string()},
                        {"name": "n", "in": "query", "required": True, "description": "The number in the file.",
                         "schema": string(pattern=r"^[0-9]{1,4}$")}], state="deployed")},
        "/api/owner/pictures/release": {"post": operation(
            "releaseHeldPictures", "owner", "Release the pictures of one file the owner looked at.", {
                "200": answer("They are in input/FILEID-img/ of the project.", ref("PictureReleased"), {"one": {
                    "file": "F-AB2C", "project": "tcp-q7m4", "released": 1, "folder": "input/F-AB2C-img/",
                    "warnings": []}}),
                "400": refusal("A field is missing, unknown or malformed or the adapter refuses the content.",
                               "Invalid request.", "Invalid picture.", "Invalid picture digest or size."),
                "403": refusal("Not through the owner host or the service does not run as the owner.", "Not allowed."),
                "409": refusal("Not held any more, a name in the metadata, no live project or a release runs.",
                               "This picture is not held any more. Read the list again.",
                               "A release runs already. Wait for its result."),
                "422": refusal("The page cannot show one of them.",
                               "A picture this page cannot show is released on the terminal after a look."),
                "503": refusal("The vault, the register or the project adapter does not answer.",
                               "The held pictures cannot be read."),
            }, description="The checks of awb images release: the hash, the metadata and the names a picture carries "
                           "besides its pixels. The project adapter lands the pictures; when one does not land, "
                           "nothing is marked released. Uses the owner session, exact origin, same-origin "
                           "Sec-Fetch-Site and X-AWB-CSRF checks of publish.",
            body=json_body("PictureRelease", {"one": {"customer": "CUST-Q7M4", "project": "tcp-q7m4",
                                                      "file": "F-AB2C", "numbers": [1]}}), post=True,
            state="deployed")},
        "/api/owner/docs-reports": {"get": operation(
            "listDocsReview", "owner", "The drafts of issues for the TCP documentation, each with what it is and "
            "its state.", {
                "200": answer("Read from the store of the drafts for this answer: codes, public page paths and the "
                              "titles of the issues.", ref("DocsReview"), {"sample": {
                                  "readable": True, "counts": {**dict.fromkeys(DOCS_STATES, 0), "draft": 1},
                                  "rows": [DOCS_ROW], "github": DOCS_GITHUB}}),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
            }, description=DOCS_OWNER_ONLY + " Every draft states its category (documentation bug, software bug, "
                           "feature gap, outdated page, unclear), the type and the section of its document and "
                           "the flag out-of-date-apis before its text.", state="repository")},
        "/api/owner/docs-reports/item": {"get": operation(
            "getDocsReviewItem", "owner", "One draft in full: its text, its versions, its history and what may be "
            "done with it.", {
                "200": answer("The draft as it stands. The first read of a draft written before the review "
                              "existed starts its history.", ref("DocsReviewItem"), {"sample": DOCS_ITEM}),
                "400": refusal("The id is not DR-NNNN or the query carries another field.", "Invalid request."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "404": refusal("No draft has this id, or it has no such version.", "no draft DR-0009",
                               "No such version."),
                "503": refusal("The drafts cannot be read or their history does not chain.",
                               "The drafts cannot be read or written right now."),
            }, description=DOCS_OWNER_ONLY + " With from and to the answer carries diff, the lines of one version "
                           "against another.",
            parameters=[{"name": "id", "in": "query", "required": True, "description": "The draft, DR-NNNN.",
                         "schema": {"type": "string", "pattern": DOCS_ID}},
                        {"name": "from", "in": "query", "required": False, "description": "A version number.",
                         "schema": {"type": "integer", "minimum": 1}},
                        {"name": "to", "in": "query", "required": False, "description": "A version number.",
                         "schema": {"type": "integer", "minimum": 1}}], state="repository")},
    }


def _owner_paths_docs_reports() -> dict:
    """The owner paths /api/owner/docs-reports/act to /api/owner/tenants, in the order of the document."""
    return {
        "/api/owner/docs-reports/act": {"post": operation(
            "actOnDocsReview", "owner", "One action of the owner on one draft.", {
                "200": answer("The draft after the action; prepare adds the text as it would be posted and the "
                              "word of the second confirmation, find the issues it found.",
                              ref("DocsReviewItem"), {"approved": {**DOCS_ITEM, "state": "approved",
                                                                   "approved": "2026-12-05",
                                                                   "can": ["edit", "category", "comment", "drop",
                                                                           "publish", "record"]}}),
                "400": refusal("Not an action of the list, no draft id or a field of the wrong type.",
                               "Invalid request."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "404": refusal("No draft has this id.", "no draft DR-0009"),
                "409": refusal("The draft changed since the owner read it; nothing was written.",
                               "DR-0002 changed since you read it (it is version 3 now): read it again"),
                "422": refusal("The action was refused; the message names fields and kinds, never a value.",
                               "Impact: name", "category: unclear, decide what it is first (awb docs report set "
                                               "DR-0002 --category ...)", "DR-0002 is published"),
                "502": refusal("check or find: GitHub could not be read.",
                               "GitHub could not be read. Try again in a minute."),
                "503": refusal("The store cannot be written, the name check cannot run or the GitHub helper does "
                               "not run on this host.",
                               "The GitHub helper does not run on this host. Use the search link instead."),
            }, description="edit saves the title and every field as a new version after the screen read the new "
                           "text (a text it stops is not saved); an approved draft is a draft again. category "
                           "sets what the draft is; one that needs the other issue form sends it to rework. "
                           "comment is the owner's word for the model: the draft goes to rework and its drafter "
                           "rewrites it (awb docs report rework, rewrite). approve binds the yes to the hash of "
                           "the text and refuses the category unclear. drop needs a reason, restore undoes it. "
                           "check reads the page again and searches the repository for an issue that says the "
                           "same. prepare is the first step of a post. record takes the address of the issue the "
                           "owner opened himself; find and release are for a post whose outcome is not known. "
                           "Uses the owner session, exact origin, same-origin Sec-Fetch-Site and X-AWB-CSRF "
                           "checks of publish.",
            body=json_body("DocsReviewAction", {"approve": {"id": "DR-0002", "action": "approve",
                                                            "base": {"version": 1, "sha256": "a" * 64}},
                                                "comment": {"id": "DR-0002", "action": "comment",
                                                            "comment": "Name the region of the test."}}),
            post=True, state="repository")},
        "/api/owner/docs-reports/publish": {"post": operation(
            "publishDocsReview", "owner", "The second confirmation of a post: open the issue on GitHub.", {
                "200": answer("The draft after the post. published with the address of the issue, approved again "
                              "when GitHub refused it, publishing when the outcome is not known; note says which.",
                              ref("DocsReviewItem"), {"published": {
                                  **DOCS_ITEM, "state": "published", "waits": "", "can": [], "posted": "2026-12-05",
                                  "issue": "https://github.com/opentelekomcloud-docs/web-application-firewall/"
                                           "issues/41", "note": ""}}),
                "400": refusal("No draft id or no hash.", "Invalid request."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "409": refusal("The word of prepare is missing, used, older than ten minutes or for another text; "
                               "or the text is not the approved one.",
                               "The confirmation is missing, used or older than ten minutes. Open Publish again "
                               "and read the text."),
                "422": refusal("The draft is not approved or the screen stops its text now.",
                               "DR-0002 is draft"),
                "503": refusal("The host has no GitHub helper or it may not post; nothing changed.",
                               "Posting is switched off on the GitHub helper of this host."),
            }, description="A post takes two requests: the action prepare lays the title and the body before the "
                           "owner and gives a word, this request carries it back. The service then runs the "
                           "screen once more, writes the line publish started and asks the GitHub helper "
                           "(awb/tcp/docsgithub.py), which checks that line and the hash again and opens the "
                           "issue with gh as the account of the host. Nothing here posts a draft a second time: "
                           "after an unknown outcome the issue is looked for first. No test and no session "
                           "reaches this step: the helper posts only under its own unit.",
            body=json_body("DocsReviewPublish", {"publish": {"id": "DR-0002", "sha256": "a" * 64,
                                                             "confirm": "0123456789abcdef"}}), post=True, state="repository")},
        "/api/owner/items/take-default": {"post": operation(
            "takeOwnerItemDefault", "owner", "Take the default of a project owner item.", {
                "200": answer("One project note, its prompt notice and one ledger line; a repeat writes nothing.",
                              ref("TakeDefaultResult"), {
                                  "taken": {"code": "tcp-q7m4", "item": 0,
                                            "note": "notes/from-dev/2026-11-14-1.md", "taken": True},
                                  "repeat": {"code": "tcp-q7m4", "item": 0,
                                             "note": "notes/from-dev/2026-11-14-1.md", "taken": False}}),
                "400": refusal("A project code and an integer item are required, handle and digest are strings.",
                               "Invalid take-default request."),
                "403": refusal("The request did not come through the gateway's owner host.", "Not allowed."),
                "409": refusal("No open owner item has this handle and this digest (it was settled or rewritten; a page "
                               "from before 2026-12-14 names none). Nothing is written and the page "
                               "reads its list again. An inactive project and an item without a Default: are "
                               "refused with the second text.",
                               "The list changed. Nothing was sent. Reload the page and choose again.",
                               "The project or owner item is unavailable."),
                "503": refusal("The project, note writer, name check or ledger is unavailable.",
                               "The owner action could not finish."),
            }, description="Development only. Uses the owner session, exact origin, same-origin Sec-Fetch-Site "
                           "and X-AWB-CSRF checks of publish. The gateway routes to /run/awb-project-create.sock; "
                           "the create service projects role runs as awb and checks the owner level header. "
                           "Here code is a project code. The service reads "
                           "OPEN.md with the owner status parser and writes through awb projects note's writer: "
                           "the owner takes the default of item: <first 110 characters as owner status prints it>. "
                           "Extra body fields are ignored. A receipt for the full item prevents duplicate writes "
                           "across concurrent requests and service restarts. At its next prompt the session reads "
                           "the note, acts on the default and closes the item under UX6.",
            body=json_body("TakeDefaultRequest", {"first": {
                "code": "tcp-q7m4", "item": 0, "handle": "q7m4-417", "digest": "0123456789abcdef"}}), post=True, state="deployed")},
        "/api/owner/publish": {"post": operation(
            "publishOwnerRun", "owner", "Publish the newest PASS run of the UI queue.", {
                "200": answer("Published; the page before is kept as a backup and the newest 10 backups stay.",
                              ref("PublishResult"), {"published": {"published": True,
                                                                   "backup": "index.html.before-ui-20261008-001"}}),
                "400": refusal("The request is not {run_id, code}.", "Invalid publish request."),
                "403": refusal("The code is missing, wrong, of an older step or used before (the gateway and "
                               "owner-actions each check it), or the request did not come through the owner host.",
                               "The code is missing or not current.", "Not allowed."),
                "409": refusal("The root unit refused the run: not the newest PASS run, not newer than the last "
                               "published one, the same bytes as the live page, or a check of the page.",
                               "Publish refused: only the newest PASS run can be published.",
                               "Publish refused: the run is not newer than the last published one.",
                               "Publish refused: the page is the same as the live page.",
                               "Publish refused: the page is refused: name: 1 line."),
                "503": refusal("The publish unit did not answer.", "The publish service is unavailable."),
            }, description="Needs a fresh TOTP code besides the owner session and its X-AWB-CSRF. The gateway checks "
                           "the code, owner-actions checks it again against its own copy of the secret, then hands "
                           "the run id alone to a root unit that runs the checked publish code with --newest. A "
                           "rollback stays a command of the owner's terminal.",
            body=json_body("PublishRequest", {"newest": {"run_id": "ui-20261008-001", "code": "123456"}}),
            post=True, state="deployed")},
        "/api/owner/tenants": {"get": operation(
            "getOwnerTenants", "owner", "The test tenants with the IAM domain names.", {
                "200": answer("The snapshot.", ref("TenantInventory"), {"one-tenant": dict(INVENTORY, tenants=[
                    dict(INVENTORY["tenants"][0], domain_name="sample-domain-00000001")])}),
                "503": refusal("The inventory cannot be read.", "The tenant inventory is unavailable."),
            }, description="As GET /api/tenants, with domain_name (RT-17).",
            parameters=[{"name": "refresh", "in": "query", "required": False,
                         "description": "1 starts a refresh in the background, at most every 30 seconds.",
                         "schema": {"type": "string", "enum": ["1"]}}], state="deployed")},
    }


def _request_paths() -> dict:
    """A reader asks for a project; the owner creates it or declines it on the owner host (2026-12-09)."""
    sent = {"id": "R-abcdef", "created": "2026-12-09T09:30:00Z", "goal": "Size a three-tier web shop on CCE for "
            "CUST-Q7M4", "notes": "", "kind": "project", "state": "open"}
    created = {**sent, "state": "created", "code": "tcp-k2wd", "decided": "2026-12-09T10:02:00Z"}
    declined = {**sent, "id": "R-bcdefg", "state": "declined", "reason": "Covered by tcp-q7m4.",
                "decided": "2026-12-09T10:05:00Z"}
    owner = {**sent, "login": "reader1"}
    shared = (
        "The gateway answers these routes itself: it keeps the requests in project-requests.json of its state folder "
        "(/var/lib/awb-web), written whole and atomically under a lock file, at most 500 rows (the oldest decided "
        "ones go first). A created request is also the grant: its code joins the project list of the requesting "
        "login (G10), as awb web user projects would. awb web requests list|create ID|decline ID does the same "
        "from the owner's terminal.")
    return {
        "/api/project-requests": {
            "get": operation("listProjectRequests", "projects", "The project requests of this login.", {
                "200": answer("The requests and what the page may offer.", ref("ProjectRequestList"), {
                    "two": {"requests": [created, declined], "can_create": False, "can_request": True,
                            "kinds": ["query", "project"]},
                    "none": {"requests": [], "can_create": False, "can_request": True,
                             "kinds": ["query", "project"]}}),
                "503": refusal("The request file cannot be read.", "The request list cannot be read right now."),
            }, description="The portal asks this once at load and decides from can_create whether it shows New "
                           "project (never on the main host) and from can_request whether it shows Request a "
                           "project. " + shared, state="repository"),
            "post": operation("sendProjectRequest", "projects", "Ask the owner for a project.", {
                "201": answer("Stored as open.", ref("ProjectRequestSent"), {"sent": {
                    "request": sent, "message": "Request R-abcdef is sent. The owner decides it; its state shows "
                                                "here."}}),
                "400": refusal("A field is missing, too long or of the wrong type, or the name and secret check "
                               "refused a text (the answer names the kind, never the value).",
                               "Enter the goal.", "The goal is at most 500 characters long.",
                               "The notes is at most 1000 characters long.", "The goal must be text.",
                               "The goal has a control character.", "The kind is query or project.",
                               "A request has a goal, notes and a kind, nothing else.", "Invalid request.",
                               "The text contains a name, an address or another protected value. Write codes "
                               "(CUST-XXXX, tcp-xxxx), never a customer or person name.",
                               "The text contains a password, a key or a token. Leave it out."),
                "403": refusal("The single login of auth.json sends no request, or another site sent it.",
                               "A project request needs a personal login. Ask the owner for one.",
                               "Cross-site requests are not allowed."),
                "429": refusal("A limit of this login: 20 submissions an hour (refused ones count), 5 requests a "
                               "day, 10 open requests.", "Too many tries. Try again in an hour.",
                               "At most 5 requests a day. Try again tomorrow.",
                               "You have 10 open requests. Wait until the owner decides them."),
                "503": refusal("The name check cannot run, or the request file cannot be read or is full: nothing "
                               "was saved.", "The name check cannot run right now, so nothing was saved. Try "
                               "again later.", "The request list cannot be read right now.",
                               "The request list is full. Ask the owner to decide the open requests."),
            }, description="Same origin only. The goal and the notes go through the one text screen of the project "
                           "creation service (POST /internal/text-check of /run/awb-project-create.sock, the gateway "
                           "alone calls it; the schema ProjectRequestCheck). " + shared,
                body=json_body("ProjectRequestNew", {"first": {"goal": "Size a three-tier web shop on CCE for "
                                                                       "CUST-Q7M4", "kind": "project"}}),
                post=True, state="repository"),
        },
        "/api/owner/project-requests": {
            "get": operation("listOwnerProjectRequests", "owner", "Every project request of the readers.", {
                "200": answer("The requests with their logins.", ref("OwnerProjectRequestList"), {
                    "one": {"requests": [owner], "open": 1, "passwords": [{
                        "login": "reader1", "asked": "2026-12-23T08:10:00Z", "last": "2026-12-23T08:12:00Z",
                        "count": 2}], "kinds": ["query", "project"]}}),
                "503": refusal("The request file cannot be read.", "The request list cannot be read right now."),
            }, description=shared, state="deployed"),
        },
        "/api/owner/project-requests/create": {
            "post": operation("createRequestedProject", "owner", "Create the project of an open request.", {
                "201": answer("Created; the request reads created with its code and the login may open it.",
                              ref("OwnerProjectRequestDone"), {"created": {
                                  "request": {**owner, "state": "created", "code": "tcp-k2wd",
                                              "decided": "2026-12-09T10:02:00Z"}, "code": "tcp-k2wd"}}),
                "400": refusal("The body or a field is not valid; the creation's own refusals come as they are.",
                               "A request id reads R-xxxxxx.", "Unsupported form fields.", "Invalid request.",
                               "Select a valid customer or Internal project."),
                "404": refusal("No such request.", "No such request."),
                "409": refusal("The request is decided already or being created right now.",
                               "This request is decided already.", "This request is being created right now."),
                "502": refusal("The creation service gave no usable answer; the same request_id again is safe.",
                               "The project service did not answer. Press Create again: the same submission is "
                               "checked and never made twice.", "The project was not created."),
                "503": refusal("The request file cannot be read or written.",
                               "The request list cannot be read right now."),
            }, description="The same creation as POST /api/projects (the project creation socket, its journal by "
                           "request_id), with the goal of the request. " + shared,
                body=json_body("OwnerProjectRequestCreate", {"first": {"id": "R-abcdef", "request_id": "f" * 32,
                                                                        "customer": "CUST-Q7M4"}}), post=True, state="deployed"),
        },
        "/api/owner/project-requests/decline": {
            "post": operation("declineProjectRequest", "owner", "Decline an open request.", {
                "200": answer("Declined; the reader sees the state and the reason.", ref("OwnerProjectRequestDone"),
                              {"declined": {"request": {**owner, "state": "declined", "reason": "Covered by "
                                                        "tcp-q7m4.", "decided": "2026-12-09T10:05:00Z"}}}),
                "400": refusal("The body is not valid or the name and secret check refused the reason.",
                               "A request id reads R-xxxxxx.", "A decline has an id and a reason, nothing else.",
                               "The reason is at most 200 characters long.", "Invalid request.",
                               "The text contains a name, an address or another protected value. Write codes "
                               "(CUST-XXXX, tcp-xxxx), never a customer or person name."),
                "404": refusal("No such request.", "No such request."),
                "409": refusal("The request is decided already.", "This request is decided already."),
                "503": refusal("The name check cannot run or the request file cannot be read or written.",
                               "The name check cannot run right now, so nothing was saved. Try again later.",
                               "The request list cannot be read right now."),
            }, description=shared,
                body=json_body("OwnerProjectRequestDecline", {"first": {"id": "R-abcdef",
                                                                         "reason": "Covered by tcp-q7m4."}}),
                post=True, state="deployed"),
        },
    }


def _owner_only(paths: dict) -> None:
    """The operations of the owner host: its server, the owner session, repository state, the owner host's refusal
    of a request from another origin (every method) and its own refusals on a POST."""
    for path, item in paths.items():
        for method, op in item.items():
            if method not in METHODS:
                continue
            moved = (path in ("/api/customers", "/api/customer-operations/{request_id}",
                              "/api/project-operations/{request_id}") or path.startswith("/api/projects/{code}/materials")
                     or (path == "/api/projects" and method == "post"))
            if not (moved or path.startswith("/api/owner/") or path == "/api/ui-runs"):
                continue
            op["security"] = [{"owner": []}]
            op["servers"] = [OWNER_SERVER]
            op["x-awb-state"] = "repository"
            if moved:
                op["description"] = (op.get("description", "") + " On the owner host only since T9 step 2; the main "
                                     "host answers 404 Not found.").strip()
            op["responses"] = dict(sorted(merge(op["responses"], OWNER_SITE).items()))
            if method == "post":
                op["responses"] = dict(sorted(merge(op["responses"], OWNER_POST).items()))


def build() -> dict:
    """The whole document."""
    paths: dict = {}
    for part in (_session_paths, _page_paths, _project_paths, _customer_paths, _tenant_paths, _reference_paths,
                 _material_paths,
                 _chat_paths, _ask_api_paths, _owner_paths, _request_paths):
        paths.update(part())
    _owner_only(paths)
    # the owner view of the tenants refuses exactly as the reader view: one answer, kept as one object
    paths["/api/owner/tenants"]["get"]["responses"]["503"] = paths["/api/tenants"]["get"]["responses"]["503"]
    return {
        "openapi": "3.1.0",
        "info": {"title": "Architect Workbench web API", "version": VERSION, "description": DESCRIPTION,
                 "x-awb-deployed": DEPLOYED, "x-awb-texts": list(GATEWAY_LINES)},
        "servers": [{"url": "/", "description": "The site itself: the console and the API share one origin."}],
        "security": [{"session": []}],
        "tags": [
            {"name": "session", "description": "Sign in and sign out. A session lasts up to 8 hours."},
            {"name": "pages", "description": "The HTML pages the console uses."},
            {"name": "projects", "description": "The project register, read and create."},
            {"name": "customers", "description": "The customer register. Owner only: it carries names."},
            {"name": "tenants", "description": "The test tenants, read only."},
            {"name": "reference", "description": "The knowledge base, the prices and the API usage, read only."},
            {"name": "materials", "description": "Inputs from the buckets, copied into a project."},
            {"name": "ask", "description": "One general question, answered from checked sources only."},
            {"name": "chat", "description": "Questions about a project, answered from checked sources only."},
            {"name": "owner", "description": "The owner level on its own host: states and counts, never a name."},
        ],
        "paths": paths,
        "components": {
            "securitySchemes": {"session": {
                "type": "apiKey", "in": "cookie", "name": "__Host-awb-session",
                "description": "Set by POST /login. Valid for 8 hours, Secure, HttpOnly, SameSite=Lax."},
                "owner": {
                "type": "apiKey", "in": "cookie", "name": "__Host-awb-owner",
                "description": "Set by POST /login on the owner host after the password and a TOTP code. Secure, "
                               "HttpOnly, SameSite=Strict, no Max-Age: 15 minutes idle, one hour at most."}},
            "schemas": _schemas(),
        },
    }


def operations(doc: dict):
    """(method, path, operation) for every operation of the document."""
    for path, item in doc.get("paths", {}).items():
        for method, op in item.items():
            if method in METHODS:
                yield method, path, op


# ---------------------------------------------------------------------------------------------------- checks

def _resolve(doc: dict, schema: dict) -> dict:
    for _ in range(20):
        if not (isinstance(schema, dict) and "$ref" in schema):
            return schema
        target = schema["$ref"]
        name = target[len("#/components/schemas/"):] if target.startswith("#/components/schemas/") else None
        if name is None or name not in doc.get("components", {}).get("schemas", {}):
            raise KeyError(target)
        schema = doc["components"]["schemas"][name]
    raise KeyError("a loop of references")


def _is(value, kind: str) -> bool:
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, {"string": str, "boolean": bool, "object": dict, "array": list,
                              "null": type(None)}.get(kind, ()))


def _format_ok(value: str, name: str | None) -> bool:
    """Whether a text has the format its schema names: date and date-time (with a zone), the two the contract uses."""
    import datetime

    try:
        if name == "date":
            return datetime.date.fromisoformat(value).isoformat() == value
        if name == "date-time":
            return "T" in value and datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False
    return True


def validate(doc: dict, value, schema: dict, where: str = "$") -> list[str]:
    """What is wrong with `value` against `schema`. Strict: a property the schema does not list is a finding even
    in an open object, because an example shows only documented fields. Findings name paths, never values."""
    try:
        schema = _resolve(doc, schema)
    except KeyError:
        return ["%s: unresolved reference" % where]
    kinds = schema.get("type")
    if kinds is not None:
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if not any(_is(value, k) for k in kinds):
            return ["%s: not of type %s" % (where, " or ".join(kinds))]
    out = []
    if "enum" in schema and not any(value == e and type(value) is type(e) for e in schema["enum"]):
        out.append("%s: not one of the listed values" % where)
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append("%s: does not match the pattern" % where)
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", len(value)):
            out.append("%s: length out of range" % where)
        if not _format_ok(value, schema.get("format")):
            out.append("%s: not a %s" % (where, schema["format"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < schema.get("minimum", value) or value > schema.get("maximum", value):
            out.append("%s: out of range" % where)
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", len(value)):
            out.append("%s: number of items out of range" % where)
        if "items" in schema:
            for i, item in enumerate(value):
                out += validate(doc, item, schema["items"], "%s[%d]" % (where, i))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        out += ["%s: %s is missing" % (where, name) for name in schema.get("required", []) if name not in value]
        for name, item in value.items():
            if name in props:
                out += validate(doc, item, props[name], "%s.%s" % (where, name))
            else:
                out.append("%s: %s is not in the schema" % (where, name))
    return out


def _refs(node, where: str = "$"):
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str):
            yield where, node["$ref"]
        for key, value in node.items():
            yield from _refs(value, "%s.%s" % (where, key))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _refs(value, "%s[%d]" % (where, i))


def _check_body(doc: dict, where: str, body: dict) -> list[str]:
    if "schema" not in body:
        return [where + ": no schema"]
    examples = body.get("examples") or {}
    out = [] if examples else [where + ": no example"]
    for name, example in examples.items():
        if "value" not in example:
            out.append("%s example %s: no value" % (where, name))
        else:
            out += validate(doc, example["value"], body["schema"], "%s example %s" % (where, name))
    return out


def check(doc: dict) -> list[str]:
    """Every finding of the document. Empty when it is consistent."""
    out = []
    if doc.get("openapi") != "3.1.0":
        out.append("openapi: not 3.1.0")
    for key in ("title", "version"):
        if not doc.get("info", {}).get(key):
            out.append("info: no %s" % key)
    tags = {t.get("name") for t in doc.get("tags", [])}
    seen: set = set()
    for path, item in doc.get("paths", {}).items():
        if not path.startswith("/"):
            out.append("%s: a path starts with a slash" % path)
        for key in item:
            if key not in METHODS and key != "parameters":
                out.append("%s: unknown key %s" % (path, key))
        template = set(re.findall(r"{([^}]+)}", path))
        for method, op in ((m, o) for m, o in item.items() if m in METHODS):
            where = "%s %s" % (method.upper(), path)
            op_id = op.get("operationId")
            if not op_id:
                out.append(where + ": no operationId")
            elif op_id in seen:
                out.append(where + ": the operationId is used twice")
            seen.add(op_id)
            if not op.get("summary"):
                out.append(where + ": no summary")
            if not op.get("tags") or any(t not in tags for t in op["tags"]):
                out.append(where + ": a tag that is not declared")
            if op.get("x-awb-state") not in STATES:
                out.append(where + ": no x-awb-state (%s)" % " or ".join(STATES))
            params = op.get("parameters", [])
            declared = {p.get("name") for p in params if p.get("in") == "path"}
            if declared != template:
                out.append(where + ": the path parameters do not match the path")
            if any(p.get("in") == "path" and p.get("required") is not True for p in params):
                out.append(where + ": a path parameter that is not required")
            responses = op.get("responses") or {}
            if not responses:
                out.append(where + ": no responses")
            for status, resp in responses.items():
                if not re.fullmatch(r"[1-5]\d\d", str(status)):
                    out.append("%s %s: not a status code" % (where, status))
                    continue
                if not resp.get("description"):
                    out.append("%s %s: no description" % (where, status))
                for media, body in resp.get("content", {}).items():
                    out += _check_body(doc, "%s %s %s" % (where, status, media), body)
                    if media == "application/json" and int(status) >= 400 and body.get("schema") != ref("Error"):
                        out.append("%s %s: a JSON refusal without the Error schema" % (where, status))
            for media, body in (op.get("requestBody") or {}).get("content", {}).items():
                out += _check_body(doc, "%s request %s" % (where, media), body)
    for where, target in _refs(doc):
        try:
            _resolve(doc, {"$ref": target})
        except KeyError:
            out.append("%s: unresolved reference" % where)
    return out


# ---------------------------------------------------------------------------------------------------- YAML

_PLAIN = re.compile(r"[A-Za-z_/][A-Za-z0-9 _./()+,'<>=!?-]*")
_RESERVED = {"true", "false", "null", "yes", "no", "on", "off", "y", "n", "~"}


def _plain(s: str) -> bool:
    return bool(_PLAIN.fullmatch(s)) and s.lower() not in _RESERVED and not s.endswith(" ")


def _scalar(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return value if _plain(value) else json.dumps(value, ensure_ascii=False)
    raise TypeError("no YAML form for %s" % type(value).__name__)


def _literal(s: str) -> list[str] | None:
    """The lines of a literal block for `s`, or None when a block would not read back the same."""
    if "\n" not in s or s.endswith("\n\n") or s.startswith((" ", "\n")) or "\t" in s or "\r" in s:
        return None
    lines = s[:-1].split("\n") if s.endswith("\n") else s.split("\n")
    if any(line != line.rstrip() or any(ord(c) < 32 for c in line) for line in lines):
        return None
    return lines


def _entry(head: str, value, indent: int, lines: list[str]) -> None:
    if isinstance(value, dict) and value:
        lines.append(head)
        _mapping(value, indent + 2, lines)
    elif isinstance(value, list) and value:
        lines.append(head)
        _sequence(value, indent + 2, lines)
    elif isinstance(value, (dict, list)):
        lines.append(head + (" {}" if isinstance(value, dict) else " []"))
    elif isinstance(value, str) and _literal(value) is not None:
        lines.append(head + (" |" if value.endswith("\n") else " |-"))
        lines.extend((" " * (indent + 2) + line) if line else "" for line in _literal(value))
    else:
        lines.append(head + " " + _scalar(value))


def _key(key: str) -> str:
    return key if _plain(key) else json.dumps(key, ensure_ascii=False)


def _mapping(d: dict, indent: int, lines: list[str]) -> None:
    for key, value in d.items():
        _entry(" " * indent + _key(key) + ":", value, indent, lines)


def _sequence(items: list, indent: int, lines: list[str]) -> None:
    pad = " " * indent
    for value in items:
        if isinstance(value, dict) and value:
            for n, (key, item) in enumerate(value.items()):
                _entry((pad + "- " if n == 0 else pad + "  ") + _key(key) + ":", item, indent + 2, lines)
        elif isinstance(value, list) and value:
            lines.append(pad + "-")
            _sequence(value, indent + 2, lines)
        else:
            _entry(pad + "-", value, indent, lines)


def to_yaml(doc: dict) -> str:
    lines: list[str] = []
    _mapping(doc, 0, lines)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------------- command

def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb api", description="The contract of the web API: docs/api/openapi.yaml.")
    sub = ap.add_subparsers(dest="command")
    s = sub.add_parser("write", help="write docs/api/openapi.yaml from awb/tcp/web/contract.py")
    s.add_argument("--out", type=Path, default=CONTRACT_FILE)
    s = sub.add_parser("check", help="check the contract and that the file was written from it")
    s.add_argument("--file", type=Path, default=CONTRACT_FILE)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    if args.command not in ("write", "check"):
        ap.print_usage(sys.stderr)
        return 2
    doc = build()
    problems = check(doc)
    count = sum(1 for _ in operations(doc))
    if args.command == "write":
        if not problems:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(to_yaml(doc), encoding="utf-8")
            print("awb api: wrote %s, %d operations" % (args.out.name, count))
    else:
        try:
            if args.file.read_text(encoding="utf-8") != to_yaml(doc):
                problems.append("the file differs from awb/tcp/web/contract.py: run awb api write")
        except OSError:
            problems.append("the file cannot be read")
        if not problems:
            print("awb api: the contract is consistent, %d operations" % count)
    for problem in problems:
        print("awb api: " + problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
