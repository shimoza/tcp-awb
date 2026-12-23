"""A VMware inventory from an RVTools export, for `awb migrate`, and what stands in the way of each machine.

The export is the workbook with one sheet per tab or the CSV file of a single tab. It reaches a project through the
import only, which turns a sheet into a Markdown table under its heading (`## vInfo`) and a CSV file into one table
without a heading, so a table without a heading is recognised by its columns. The import replaces names in every tab by
the same token, so the tabs still join; they join by the VM UUID when both tabs carry it.

Column names differ between versions. They are matched against lists of known names, a wanted column that is missing is
named (`missing`) and never taken as "nothing there". The names were read from public files on 2026-12-23:

    4.1.2 to 4.3.x   MiB, Disk Key, no sharing mode   the sample exports of github.com/rhpds/etx-virt_delivery
    4.4.1 and later  Sharing mode, EFI Secure boot    the same repository and github.com/kubev2v/migration-planner
    4.7.1            as an invented sample writes it  github.com/linuxelitebr/rvtma-release
    before 4.1.2     MB in place of MiB               the release notes of 4.1.2 and the import of kubev2v/migration-planner
    vInfoVMName ...  the database column names        github.com/sbroenne/RvToolsMerge (its table for vInfo and vMemory)

RVTools counts in binary units in every version: 4.1.2 only corrected the labels from MB to MiB. The memory of vInfo has
no unit in its heading and is MiB too. Sizes are kept in GiB here; an image import limit is given in GB, so the two are
compared in bytes.

A limit is read from the knowledge base when the command runs, from the fact the rule names. A fact that is gone or
that no longer carries the number turns the line into "check"; no number of a limit stands in this file.
"""
from __future__ import annotations

import re
from decimal import Decimal, DecimalException
from typing import Callable

from awb import calc, kb

GIB = Decimal(1024 ** 3)
GB = Decimal(10 ** 9)

# the wanted columns per tab: field -> the normalised names it has had, the one of the newest version first
COLUMNS: dict[str, dict[str, tuple[str, ...]]] = {
    "vInfo": {
        "vm": ("vm", "vm name"), "uuid": ("vm uuid", "uuid"), "power": ("powerstate", "power state"),
        "template": ("template",), "placeholder": ("srm placeholder", "srm place holder"),
        "vcpu": ("cpus",), "memory": ("memory", "memory mib", "memory mb"), "disk count": ("disks", "num virtual disks"),
        "os configured": ("os according to the configuration file", "os"),
        "os tools": ("os according to the vmware tools", "os tools"),
        "firmware": ("firmware",), "secure boot": ("efi secure boot",), "hw version": ("hw version",),
        "licence": ("licence", "license", "licences", "licenses", "licence statement", "license statement", "lizenz",
                    "lizenzen"),
        "software": ("software", "installed software", "application", "applications", "database", "anwendung"),
    },
    "vCPU": {"vm": ("vm", "vm name"), "uuid": ("vm uuid", "uuid"), "vcpu": ("cpus",)},
    "vMemory": {"vm": ("vm", "vm name"), "uuid": ("vm uuid", "uuid"), "memory": ("size mib", "size mb")},
    "vDisk": {
        "vm": ("vm", "vm name"), "uuid": ("vm uuid", "uuid"), "label": ("disk",), "key": ("disk key", "key"),
        "size": ("capacity mib", "capacity mb"), "raw": ("raw",), "raw mode": ("raw comp mode",),
        "sharing": ("sharing mode",), "bus": ("shared bus",), "thin": ("thin", "thin provisioned"),
        "path": ("path",),
    },
    "vNetwork": {"vm": ("vm", "vm name"), "uuid": ("vm uuid", "uuid"), "network": ("network",),
                 "adapter": ("adapter",)},
    "vSnapshot": {"vm": ("vm", "vm name"), "uuid": ("vm uuid", "uuid")},
    "vTools": {"vm": ("vm", "vm name"), "uuid": ("vm uuid", "uuid"), "tools": ("tools",)},
    "vUSB": {"vm": ("vm", "vm name"), "uuid": ("vm uuid", "uuid"), "device": ("device type",)},
}
OPTIONAL = {("vInfo", "licence"), ("vInfo", "software"), ("vDisk", "raw mode"), ("vDisk", "key")}
"""Columns nobody misses: the first two are the customer's own, the last two only sharpen another column."""

# how a table without a heading is known: every name of the first set, one of the second
SIGNATURES = (
    ("vCPU", {"vm", "cpus", "sockets"}, ()),
    ("vDisk", {"vm"}, ("capacity mib", "capacity mb"), ("raw", "thin", "thin provisioned", "disk mode")),
    ("vMemory", {"vm"}, ("size mib", "size mb"), ("consumed", "overhead", "ballooned")),
    ("vUSB", {"vm", "device type"}, ("family", "speed", "bus number")),
    ("vSnapshot", {"vm", "name"}, ("date time", "size mib vmsn", "size mb vmsn")),
    ("vTools", {"vm", "tools"}, ("tools version", "upgradeable")),
    ("vNetwork", {"vm", "network"}, ("adapter", "mac address", "switch")),
    ("vInfo", {"vm", "powerstate", "cpus", "memory"}, ()),
)

FAMILIES = {
    "vmware-general": ("VMware machine, up to 4 GiB of memory per vCPU", "general-dedicated", ""),
    "vmware-memory": ("VMware machine, more than 4 GiB of memory per vCPU", "memory", ""),
}
"""VMware has no machine families: the memory per vCPU decides between the two TCP classes. The form is that of
migrate.AZURE_FAMILIES (the source class, the TCP class, a flag)."""

_DB_NAME_RE = re.compile(r"^v(?:Info|CPU|Memory|Disk|Network|Snapshot|Tools|USB)(?=[A-Z])")
_HEADING_RE = re.compile(r"^#+\s*(%s)\s*$" % "|".join(COLUMNS), re.M)


def header(name: str) -> str:
    """A heading in one spelling; the database names (vInfoVMName, vMemorySizeMiB) become the words they stand for."""
    name = name.strip()
    if _DB_NAME_RE.match(name):
        name = _DB_NAME_RE.sub("", name).replace("MiB", "Mib").replace("CPUs", "Cpus").replace("NICs", "Nics")
        name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())


def _signature(row: list[str]) -> str | None:
    names = {header(c) for c in row}
    for tab, every, *some in SIGNATURES:
        if every <= names and all(not one or names & set(one) for one in some):
            return tab
    return None


def tabs(text: str, tables: Callable[[str], list[list[list[str]]]]) -> list[tuple[str, list[list[str]]]]:
    """The known tabs of a text as (tab, rows with the header first). A heading names its tab; without any heading
    each table is known by its columns. A tab with a heading and no table is there and empty."""
    parts = _HEADING_RE.split(text)
    if len(parts) > 1:
        out = []
        for name, body in zip(parts[1::2], parts[2::2]):
            found = tables(re.split(r"^#+\s", body, maxsplit=1, flags=re.M)[0])
            out.append((name, found[0] if found else []))
        return out
    return named(tables(text))


def named(tables: list[list[list[str]]]) -> list[tuple[str, list[list[str]]]]:
    return [(tab, t) for t in tables if t for tab in [_signature(t[0])] if tab]


def number(text: str) -> Decimal | None:
    """A count or a size in MiB. RVTools writes whole numbers; a CSV may group them by the locale of the machine that
    wrote it (102,400 or 102.400), which is never a fraction here."""
    s = re.sub(r"[\s  ']", "", text or "")
    if re.fullmatch(r"[0-9]{1,3}(?:([.,])[0-9]{3})(?:\1[0-9]{3})*", s):
        s = re.sub(r"[.,]", "", s)
    try:
        v = Decimal(s.replace(",", "."))
    except DecimalException:
        return None
    return v if v.is_finite() and v >= 0 else None


def _yes(text: str) -> bool | None:
    s = text.strip().lower()
    return True if s in ("true", "1", "yes", "wahr") else False if s in ("false", "0", "no", "falsch") else None


def machines(found: list[tuple[str, list[list[str]]]]) -> tuple[list[dict], list[str]]:
    """One dict per machine of the vInfo tabs, joined with the other tabs, and what the export does not say."""
    present = {tab for tab, _ in found}
    missing = ["tab %s" % tab for tab in COLUMNS if tab not in present and tab not in ("vCPU", "vMemory")]
    lacks: dict[tuple[str, str], bool] = {}

    def rows(tab: str):
        for name, table in found:
            if name != tab or not table:
                continue
            heads = [header(c) for c in table[0]]
            cols = {}
            for field, names in COLUMNS[tab].items():
                at = next((heads.index(n) for n in names if n in heads), None)
                if at is None and (tab, field) not in OPTIONAL and (tab, field) != (tab, "uuid"):
                    lacks[(tab, field)] = True
                cols[field] = at
            for cells in table[1:]:
                if any(c.strip() for c in cells):
                    yield {f: (cells[i].strip() if i is not None and i < len(cells) else "") for f, i in cols.items()}

    out, by_uuid, by_name = [], {}, {}
    for r in rows("vInfo"):
        if not r["vm"]:
            continue
        m = {"name": r["vm"], "vcpu": number(r["vcpu"]), "memory": number(r["memory"]), "power": r["power"],
             "template": bool(_yes(r["template"])), "placeholder": bool(_yes(r["placeholder"])),
             "os_configured": r["os configured"], "os_tools": r["os tools"], "firmware": r["firmware"].lower(),
             "secure_boot": bool(_yes(r["secure boot"])), "hw_version": r["hw version"], "licence": r["licence"],
             "software": r["software"], "disk_count": number(r["disk count"]), "tools": "", "disks": [],
             "networks": [], "snapshots": 0, "usb": 0, "notes": []}
        out.append(m)
        by_name.setdefault(m["name"], []).append(m)
        if r["uuid"]:
            by_uuid.setdefault(r["uuid"], []).append(m)
    strangers: dict[str, int] = {}

    def owner(tab: str, r: dict) -> dict | None:
        same = by_uuid.get(r["uuid"], ()) if r["uuid"] else ()
        if len(same) != 1:
            same = by_name.get(r["vm"], ())
        if len(same) == 1:
            return same[0]
        for m in same:
            note = "the name stands more than once in the export and the tab %s has no VM UUID to tell them apart" % tab
            if note not in m["notes"]:
                m["notes"].append(note)
        if not same:
            strangers[tab] = strangers.get(tab, 0) + 1
        return None

    paths: dict[str, list[tuple[dict, dict]]] = {}
    for tab in COLUMNS:
        for r in rows(tab) if tab != "vInfo" else ():
            m = owner(tab, r)
            if m is None:
                continue
            if tab == "vCPU":
                m["vcpu"] = m["vcpu"] if m["vcpu"] is not None else number(r["vcpu"])
            elif tab == "vMemory":
                m["memory"] = m["memory"] if m["memory"] is not None else number(r["memory"])
            elif tab == "vNetwork":
                if r["network"] and r["network"] not in m["networks"]:
                    m["networks"].append(r["network"])
                if "sriov" in re.sub(r"[^a-z]", "", r["adapter"].lower()):
                    m["passthrough"] = True
            elif tab == "vSnapshot":
                m["snapshots"] += 1
            elif tab == "vUSB":
                m["usb"] += 1
            elif tab == "vTools":
                m["tools"] = r["tools"]
            elif tab == "vDisk":
                size = number(r["size"])
                if size is None:
                    m["notes"].append("a disk without a readable size")
                shared = r["sharing"].lower() == "sharingmultiwriter" or r["bus"].lower() not in ("", "nosharing", "none")
                d = {"label": r["label"], "gib": calc.text(size / 1024) if size is not None else "",
                     "thin": _yes(r["thin"]), "raw": bool(_yes(r["raw"])), "raw_mode": r["raw mode"], "shared": shared}
                key = number(r["key"])
                m["disks"].append((key if key is not None else Decimal(len(m["disks"])), len(m["disks"]), d))
                if r["path"]:
                    paths.setdefault(r["path"], []).append((m, d))
    for users in paths.values():
        if len({id(m) for m, _ in users}) > 1:
            for _, d in users:
                d["shared"] = True
    for m in out:
        m["disks"] = [d for _, _, d in sorted(m["disks"], key=lambda x: x[:2])]
        if m["disk_count"] is not None and "vDisk" in present and m["disk_count"] != len(m["disks"]):
            m["notes"].append("vInfo counts %s disks and vDisk lists %d" % (calc.text(m["disk_count"]), len(m["disks"])))
    if "vInfo" in present:
        if ("vInfo", "vcpu") in lacks and out and all(m["vcpu"] is not None for m in out):
            del lacks[("vInfo", "vcpu")]
        if ("vInfo", "memory") in lacks and out and all(m["memory"] is not None for m in out):
            del lacks[("vInfo", "memory")]
    missing += ["column %s of %s (known as: %s)" % (f, tab, ", ".join(COLUMNS[tab][f])) for tab, f in lacks]
    missing += ["%d rows of %s belong to no machine of vInfo" % (n, tab) for tab, n in strangers.items()]
    return out, missing


def inventory_rows(found: list[tuple[str, list[list[str]]]], first: int) -> tuple[list[dict], list[str]]:
    """The machines as rows of migration/inventory.json, numbered from R-`first`."""
    found_machines, missing = machines(found)
    out = []
    for n, m in enumerate(found_machines, start=first):
        vcpu, memory = m["vcpu"] or None, m["memory"] / 1024 if m["memory"] else None
        family = ""
        if vcpu and memory:
            family = "vmware-memory" if memory / vcpu > 4 else "vmware-general"
        out.append({
            "row": "R-%d" % n, "source": "vmware", "name": m["name"], "size": "", "family": family,
            "vcpu": calc.text(vcpu) if vcpu else "", "vcpu_source": "inventory" if vcpu else "",
            "memory_gib": calc.text(memory) if memory else "", "memory_source": "inventory" if memory else "",
            "os": m["os_tools"] or m["os_configured"], "disk_gb": "", "count": "1", "notes": m["notes"],
            "os_configured": m["os_configured"], "os_tools": m["os_tools"], "power": m["power"], "tools": m["tools"],
            "template": m["template"], "placeholder": m["placeholder"], "firmware": m["firmware"],
            "secure_boot": m["secure_boot"], "hw_version": m["hw_version"], "disks": m["disks"],
            "networks": m["networks"], "snapshots": m["snapshots"], "usb": m["usb"],
            "passthrough": bool(m.get("passthrough")), "licence": m["licence"], "software": m["software"]})
    return out, missing


# --------------------------------------------------------------------------- the facts


class Facts:
    """The facts a rule names, read from the knowledge base once per run."""

    def __init__(self, get: Callable = kb.get):
        self._get, self._seen = get, {}

    def entry(self, kb_id: str):
        """The standing entry of an id (a merged one leads to the one that took it in) or None."""
        if kb_id not in self._seen:
            e, seen = None, set()
            wanted = kb_id
            while wanted and wanted not in seen:
                seen.add(wanted)
                try:
                    e = self._get(wanted)
                except (kb.KBError, OSError):
                    e = None
                wanted = e.merged_into if e is not None else ""
            self._seen[kb_id] = e if e is not None and not e.is_retired else None
        return self._seen[kb_id]

    def says(self, kb_id: str, pattern: str, tried: bool = False) -> re.Match | None:
        """The match of a pattern in the statement of a fact (with `tried` also in what was read for it)."""
        e = self.entry(kb_id)
        if e is None:
            return None
        text = " ".join((e.statement,) + (tuple(e.tried) if tried else ()))
        return re.search(pattern, " ".join(text.split()), re.I)

    def limit(self, kb_id: str, pattern: str) -> Decimal | None:
        m = self.says(kb_id, pattern)
        return Decimal(m.group(1).replace(",", "")) if m else None

    def cite(self, *ids: str) -> str:
        """The ids that stand, an expired one marked."""
        out = []
        for i in dict.fromkeys(ids):
            e = self.entry(i)
            if e is not None:
                out.append(e.id + (" (expired, check again)" if e.is_expired() else ""))
        return ", ".join(out)


# --------------------------------------------------------------------------- what stands in the way

PREPARE, LEAVE_OUT, ASK, CHECK = "prepare", "leave out?", "ask the customer", "check"
FIELDS = ("row", "kind", "what", "reason", "facts")
ALL = "all"          # the row of a line that is no single machine's


def _size(gib: str) -> str:
    g = Decimal(gib)
    return "%s GiB (%s GB)" % (calc.text(g, 0) if g == g.to_integral_value() else calc.text(g, 1),
                               calc.text(g * GIB / GB, 0))


def _disk_lines(row: dict, facts: Facts) -> list[tuple]:
    out = []
    data = facts.limit("KB-DGJI", r"data disk\b.{0,80}?has a size of [\d,]+ GiB to ([\d,]+) GiB")
    system = facts.limit("KB-DGJI", r"system disk is at most ([\d,]+) GiB")
    direct = facts.limit("KB-MXW6", r"no larger than ([\d,]+) GB in a supported format is imported directly")
    largest = facts.limit("KB-MXW6", r"between [\d,]+ GB and ([\d,]+) TB")
    sized = [(n, d) for n, d in enumerate(row["disks"], start=1) if d["gib"] and not d["raw"]]
    unread = [w for w, v in (("EVS disk", data), ("EVS system disk", system), ("direct import", direct),
                             ("fast import", largest)) if v is None]
    if sized and unread:
        out.append((CHECK, "disk size", "no fact gives the limit of: %s" % ", ".join(unread), ()))
    if sized and system is not None and sized[0][0] == 1 and Decimal(sized[0][1]["gib"]) > system:
        out.append((PREPARE, "system disk too large", "disk 1 has %s and is taken as the system disk, which has at most "
                    "%s GiB" % (_size(sized[0][1]["gib"]), system), ("KB-DGJI",)))
    over = [(n, d) for n, d in sized if data is not None and Decimal(d["gib"]) > data]
    if over:
        out.append((PREPARE, "disk too large", "%s: a data disk has at most %s GiB, so the data goes to several disks"
                    % ("; ".join("disk %d has %s" % (n, _size(d["gib"])) for n, d in over), data), ("KB-DGJI",)))
    big = [(n, d) for n, d in sized if largest is not None and Decimal(d["gib"]) * GIB > largest * 1000 * GB]
    if big:
        out.append((PREPARE, "disk too large for the image import", "%s: the documented maximum of one image file is "
                    "%s TB, a larger one has to come over another way" % (
                        "; ".join("disk %d has %s" % (n, _size(d["gib"])) for n, d in big), largest), ("KB-MXW6",)))
    slow = [(n, d) for n, d in sized if direct is not None and Decimal(d["gib"]) * GIB > direct * GB
            and (n, d) not in big]
    if slow:
        out.append((CHECK, "size of the image file", "%s: the direct import takes a file of at most %s GB. The limit is "
                    "on the exported file, which the export does not show; a larger file needs the fast import" % (
                        "; ".join("disk %d has %s" % (n, _size(d["gib"])) for n, d in slow), direct),
                    ("KB-MXW6", "KB-TPDJ", "KB-S7TT")))
    return out


_SERVER_RE = re.compile(r"windows server (\d{4})( r2)?( or later)?", re.I)


def _os_lines(row: dict, facts: Facts) -> list[tuple]:
    os_ = row["os"]
    if "windows" not in os_.lower():
        return [] if os_ else [(ASK, "operating system unknown", "the export names none", ())]
    ids = ("KB-ULTQ",)
    span = facts.says("KB-ULTQ", r"Windows Server (\d{4})( R2)? to (\d{4})", tried=True)
    m = _SERVER_RE.search(os_)
    if span is None:
        return [(CHECK, "operating system", "no fact gives the Windows versions the image import supports", ())]
    if m is None:
        client = re.search(r"windows (\d+)\b", os_, re.I)
        listed = client and facts.says("KB-ULTQ", r"Windows %s\b(?! is absent)" % client.group(1), tried=True)
        if client and client.group(1) != "11" and listed and "32-bit" not in os_:
            return []
        return [(PREPARE, "operating system not supported", "%s is not in the list of the image import" % os_, ids)]
    if m.group(3):
        return [(ASK, "Windows version", "the export says %r: which version runs there?" % os_, ())]
    version = (int(m.group(1)), bool(m.group(2)))
    out = []
    if "32-bit" in os_ or not (int(span.group(1)), bool(span.group(2))) <= version <= (int(span.group(3)), True):
        out.append((PREPARE, "operating system not supported", "%s is not in the list of the image import, which names "
                    "Windows Server %s%s to %s" % (os_, span.group(1), span.group(2) or "", span.group(3)), ids))
    if version[0] == 2012:
        live = facts.says("KB-GZPY", r"boots on the older flavor families (.+?) and does not boot on the newer families "
                                     r"(.+?) in ")
        if live:
            out.append((PREPARE if version[1] else CHECK, "operating system and flavor", "%sWindows Server 2012 R2 "
                        "booted in a live test on %s and did not boot on %s: the flavor of the map has to be one it "
                        "boots on" % (("" if version[1] else "is it 2012 or 2012 R2? ",) + live.groups()),
                        ("KB-GZPY", "KB-ZGOO")))
    return out


def _lines(row: dict, facts: Facts) -> list[tuple]:
    out = []
    power = row["power"].lower()
    if row["template"]:
        out.append((LEAVE_OUT, "template", "a template is no running machine", ()))
    if row["placeholder"]:
        out.append((LEAVE_OUT, "placeholder", "the placeholder of a machine that is replicated from another site, which "
                    "would count twice", ()))
    if power and power != "poweredon":
        out.append((LEAVE_OUT, "powered off" if power == "poweredoff" else "suspended",
                    "it did not run when the export was made: does it still have to move?", ()))
    out += _os_lines(row, facts) + _disk_lines(row, facts)
    if row["firmware"] == "efi":
        ids = [i for i, says in (("KB-YK4H", r"boot mode parameter .*UEFI"), ("KB-6KHR", r"boots from a UEFI image"))
               if facts.says(i, says)]
        out.append((PREPARE, "UEFI", "the image has to be registered with the boot mode UEFI", tuple(ids)) if ids else
                   (CHECK, "UEFI", "no fact says how a UEFI machine is imported", ()))
    if row["secure_boot"]:
        m = facts.says("KB-PJIW", r"supported by the instance flavors (.+?)\.")
        out.append((PREPARE, "Secure Boot", "supported by the flavors %s" % m.group(1), ("KB-PJIW",)) if m else
                   (CHECK, "Secure Boot", "no fact names the flavors that support it", ()))
    if row["snapshots"]:
        ok = facts.says("KB-Z4I7", r"snapshot or delta volumes are not supported")
        text = "%d open: delete or consolidate them before the export" % row["snapshots"]
        out.append((PREPARE, "snapshots", text + ", the import takes no file package with snapshot or delta volumes",
                    ("KB-Z4I7",)) if ok else (CHECK, "snapshots", text, ()))
    shared = [n for n, d in enumerate(row["disks"], start=1) if d["shared"]]
    if shared:
        m = facts.says("KB-4WQV", r"attached to at most (\d+) servers")
        out.append((PREPARE, "shared disk", "disk %s: a shared EVS disk goes to at most %s servers, is a data disk only "
                    "and needs its cluster software; which machines use it?" % (", ".join(map(str, shared)), m.group(1)),
                    ("KB-4WQV", "KB-O5CS", "KB-4K2X")) if m else
                   (CHECK, "shared disk", "disk %s: no fact on shared disks" % ", ".join(map(str, shared)), ()))
    raw = ["disk %d%s" % (n, " (%s)" % d["raw_mode"] if d["raw_mode"] else "") for n, d in
           enumerate(row["disks"], start=1) if d["raw"]]
    if raw:
        out.append((ASK, "raw device disk", "%s is a LUN of the storage and no disk file: what is on it and who else "
                    "uses it? No fact covers the import of such a disk" % ", ".join(raw), ()))
    if row["disks"]:
        few = facts.limit("KB-DMN5", r"states (\d+) at creation")
        contract = facts.limit("KB-DMN5", r"up to (\d+) block storage devices")
        n = len(row["disks"])
        if few is None or contract is None:
            out.append((CHECK, "number of disks", "no fact gives the maximum per server, this one has %d" % n, ()))
        elif n > min(few, contract):
            out.append((PREPARE, "many disks", "%d disks: the user manual allows %s at creation, the service description "
                        "%s per server and the two are not settled" % (n, few, contract), ("KB-DMN5",)))
    if row["usb"]:
        bms = facts.says("KB-R5NU", r"USB devices.{0,80}cannot be loaded")
        out.append((CHECK, "USB device", "%d connected (a dongle?): no fact covers USB on an ECS%s" % (
            row["usb"], ", on a Bare Metal Server it is not possible" if bms else ""), ("KB-R5NU",) if bms else ()))
    if row["passthrough"]:
        out.append((CHECK, "passthrough device", "a network adapter in passthrough mode (SR-IOV): no fact covers it", ()))
    return out


def obstacles(inv: dict, facts: Facts) -> list[dict]:
    """What stands in the way of each VMware machine, then the lines that are no single machine's."""
    rows = [r for r in inv["rows"] if r.get("source") == "vmware"]
    out = [dict(zip(FIELDS, (r["row"], kind, what, reason, facts.cite(*ids))))
           for r in rows for kind, what, reason, ids in _lines(r, facts)]

    def add(kind: str, what: str, reason: str, *ids: str) -> None:
        out.append(dict(zip(FIELDS, (ALL, kind, what, reason, facts.cite(*ids)))))

    systems: dict[str, list[str]] = {}
    for r in rows:
        if r["os"]:
            systems.setdefault(r["os"], []).append(r["row"])
    other = ["%s: %s" % (o, " ".join(ids)) for o, ids in sorted(systems.items()) if "windows" not in o.lower()]
    if other:
        add(CHECK, "operating system in the import list", "the base names the Windows versions only; look up in the IMS "
            "user guide: %s" % "; ".join(other), "KB-2HS3")
    if systems:
        add(CHECK, "end of support", "no fact carries the end of support of an operating system at its vendor: %s"
            % ", ".join(sorted(systems)))
    if rows:
        add(ASK, "passthrough devices", "an RVTools export lists no PCI device or GPU a machine uses directly: is there "
            "one?")
    for text in inv.get("missing", ()):
        add(CHECK, "not in the export", text)
    return out
