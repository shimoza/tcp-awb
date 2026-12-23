"""An invented RVTools export of twelve machines that carries every obstacle of awb/tcp/rvtools.py once.

The tabs and headings are those of the public sample exports named in awb/tcp/rvtools.py (RVTools 4.4.1 and later; `old`
gives the headings with MB of the versions before 4.1.2). The names come from tests/fixtures.py or are plain roles.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from tests import fixtures as fx

CUSTOMER = fx.CUSTOMER_FORMS[1].lower()
DOMAIN = fx.CUSTOMER_DOMAIN
WIN = "Microsoft Windows Server %s (64-bit)"
RHEL, SLES = "Red Hat Enterprise Linux 9 (64-bit)", "SUSE Linux Enterprise 15 (64-bit)"
UBUNTU, ORACLE = "Ubuntu Linux (64-bit)", "Oracle Linux 8 (64-bit)"
SA = "own licences with Software Assurance for Windows and SQL Server"

# name, vCPU, memory MiB, OS, disks in MiB, what the machine adds
MACHINES = (
    ("web-01", 2, 4096, RHEL, (40960,), {"licence": "own subscription"}),
    ("app-01", 4, 16384, WIN % "2019", (81920,), {"snapshot": True}),
    ("db-01", 8, 65536, WIN % "2022", (102400, 512000), {"software": "SQL Server 2019 Standard", "licence": SA}),
    ("file-01", 4, 16384, UBUNTU, (40960, 41943040), {}),
    ("old-01", 2, 8192, WIN % "2012 R2", (61440,), {}),
    ("efi-01", 4, 16384, WIN % "2022", (81920,), {"firmware": "efi", "licence": "from the provider"}),
    ("node-01", 4, 32768, UBUNTU, (40960, 102400), {"shared": 2}),
    ("san-01", 4, 16384, UBUNTU, (40960, 102400), {"raw": 2}),
    ("many-01", 8, 32768, UBUNTU, (40960,) + (10240,) * 25, {}),
    ("test-01", 1, 2048, UBUNTU, (20480,), {"power": "poweredOff"}),
    ("key-01", 2, 8192, SLES, (40960,), {"usb": True}),
    ("ora-01", 8, 65536, ORACLE, (40960, 102400), {"software": "Oracle Database 19c Enterprise", "licence": "own licences"}),
)


def _uuid(n: int) -> str:
    return "4210%04x-1111-4222-8333-0123456789ab" % n


def tabs(old: bool = False) -> dict[str, list[list]]:
    """The tabs of the export, header first. `old` writes MB where the newer versions write MiB."""
    mib = "MB" if old else "MiB"
    info = [["VM", "Powerstate", "Template", "SRM Placeholder", "DNS Name", "CPUs", "Memory", "NICs", "Disks",
             "Primary IP Address", "Network #1", "Provisioned " + mib, "In Use " + mib, "EFI Secure boot", "Firmware",
             "HW version", "Annotation", "Licence", "Software", "Datacenter", "Cluster", "Host",
             "OS according to the configuration file", "OS according to the VMware Tools", "VM ID", "VM UUID"]]
    disk = [["VM", "Powerstate", "Template", "Disk", "Disk Key", "Capacity " + mib, "Raw", "Disk Mode"]
            + ([] if old else ["Sharing mode"]) + ["Thin", "Controller", "Shared Bus", "Path", "Raw LUN ID",
                                                   "Raw Comp. Mode", "VM UUID"]]
    net = [["VM", "Powerstate", "NIC label", "Adapter", "Network", "Switch", "Connected", "Mac Address",
            "IPv4 Address", "VM UUID"]]
    snap = [["VM", "Powerstate", "Name", "Description", "Date / time", "Filename", "Size %s (vmsn)" % mib,
             "Size %s (total)" % mib, "VM UUID"]]
    tools = [["VM", "Powerstate", "Tools", "Tools Version", "Upgradeable", "VM UUID"]]
    cpu = [["VM", "Powerstate", "CPUs", "Sockets", "Cores p/s", "VM UUID"]]
    mem = [["VM", "Powerstate", "Size " + mib, "Overhead", "Consumed", "VM UUID"]]
    usb = [["VM", "Powerstate", "Device Node", "Device Type", "Connected", "Family", "Speed", "VM UUID"]]
    for n, (role, vcpu, memory, os_, disks, more) in enumerate(MACHINES, start=1):
        vm, uid, power = "%s-%s" % (CUSTOMER, role), _uuid(n), more.get("power", "poweredOn")
        info.append([vm, power, "False", "False", "%s.%s" % (role, DOMAIN), vcpu, memory, 1, len(disks),
                     "10.20.30.%d" % n, "VLAN 120 Server", sum(disks) + memory, sum(disks) // 2,
                     "True" if more.get("firmware") else "False", more.get("firmware", "bios"), 19,
                     "Owner: %s" % fx.PERSON_FORMS[0] if n == 1 else "", more.get("licence", ""),
                     more.get("software", ""), fx.PLACE_FORMS[0], "Cluster-01", "esx-01.%s" % DOMAIN, os_,
                     "" if power == "poweredOff" else os_, "vm-%d" % (100 + n), uid])
        for d, size in enumerate(disks, start=1):
            raw = more.get("raw") == d
            row = [vm, power, "False", "Hard disk %d" % d, 1999 + d, size, str(raw), "persistent"]
            row += [] if old else ["sharingMultiWriter" if more.get("shared") == d else "sharingNone"]
            row += [str(d == 1 and not raw), "VMware paravirtual SCSI",
                    "physicalSharing" if old and more.get("shared") == d else "noSharing",
                    "[datastore-01] %s/%s_%d.vmdk" % (vm, vm, d), "naa.6000-01" if raw else "",
                    "physicalMode" if raw else "", uid]
            disk.append(row)
        net.append([vm, power, "Network adapter 1", "Vmxnet3", "VLAN 120 Server", "vSwitch0", "True",
                    "00:50:56:00:00:%02x" % n, "10.20.30.%d" % n, uid])
        tools.append([vm, power, "toolsOk", "12352", "False", uid])
        cpu.append([vm, power, vcpu, 1, vcpu, uid])
        mem.append([vm, power, memory, 60, memory // 2, uid])
        if more.get("snapshot"):
            snap.append([vm, power, "before update", "", "2026/11/02 08:15:00", "%s-Snapshot1.vmsn" % vm, 12, 2048, uid])
        if more.get("usb"):
            usb.append([vm, power, "USB 1", "HID", "True", "vendorSpecific", "low", uid])
    return {"vInfo": info, "vCPU": cpu, "vMemory": mem, "vDisk": disk, "vNetwork": net, "vUSB": usb,
            "vSnapshot": snap, "vTools": tools,
            "vMetaData": [["RVTools major version", "RVTools version"], ["4", "4.1.0.0" if old else "4.7.1.4"]]}


def write_xlsx(path: Path, old: bool = False) -> Path:
    import openpyxl

    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in tabs(old).items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    book.save(path)
    return path


def write_csv(folder: Path, names: tuple[str, ...], old: bool = False, delimiter: str = ",") -> list[Path]:
    out = []
    for name in names:
        f = folder / ("RVTools_tab%s.csv" % name)
        with f.open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh, delimiter=delimiter).writerows(tabs(old)[name])
        out.append(f)
    return out


def write_copy(path: Path, old: bool = False) -> Path:
    """The export as the import leaves it: one Markdown table per tab under its heading, codes in place of names."""
    lines = []
    for name, rows in tabs(old).items():
        lines += ["## %s" % name] + ["| %s |" % " | ".join(str(c) for c in r) for r in rows[:1]]
        lines += ["|" + " --- |" * len(rows[0])] + ["| %s |" % " | ".join(str(c) for c in r) for r in rows[1:]] + [""]
    text = "\n".join(lines)
    for name, code in ((DOMAIN, fx.CUSTOMER_CODE + "-DOM-1"), (CUSTOMER, fx.CUSTOMER_CODE),
                       (fx.PERSON_FORMS[0], fx.PERSON_CODE), (fx.PLACE_FORMS[0], fx.PLACE_CODE)):
        text = text.replace(name, code)
    # the commit gate takes a UUID and a MAC for an identifier: the committed example carries short ones
    text = re.sub(r"4210([0-9a-f]{4})-1111-4222-8333-0123456789ab", r"uuid-\1", text)
    text = re.sub(r"00:50:56:00:00:([0-9a-f]{2})", r"MAC-\1", text)
    path.write_text(text, encoding="utf-8")
    return path


# the statements of the knowledge base the two modules read, as they stood on 2026-12-23: id -> (statement, tried)
FACTS = {
    "KB-DGJI": ("An EVS data disk on T Cloud Public (TCP) has a size of 10 GiB to 32,768 GiB "
                "(32 TiB). A system disk is at most 1,024 GiB (1 TiB).", ()),
    "KB-MXW6": ("The IMS user guide decides the image import path per single disk file, not per VM: a file no larger than "
                "128 GB in a supported format is imported directly, a file between 128 GB and 1 TB has to be converted to "
                "RAW and goes through fast import, and 1 TB is the documented maximum for one file.", ()),
    "KB-TPDJ": ("IMS refuses the direct import of a fixed VHD system disk file of 161061274112 bytes, the 128 GB limit is "
                "checked on the file size.", ()),
    "KB-S7TT": ("The tool package for fast import that the IMS documentation links is gone.", ()),
    "KB-ULTQ": ("The IMS list of operating systems supported for imported private images has Windows 10 64bit as the "
                "newest client Windows, and Windows 11 is absent from it.",
                ("docs mirror supported OS table: the Windows rows are Windows 10 64bit, Windows 7 and Windows Server 2008 "
                 "R2 to 2022, the newest client is Windows 10 64bit",)),
    "KB-2HS3": ("When an external image file is registered in IMS, the system tries to identify the OS in the file.", ()),
    "KB-GZPY": ("The same Windows Server 2012 R2 image boots on the older flavor families s2, s3 and c4 (large.4) and does "
                "not boot on the newer families s7n, c7n and s9 in eu-de-01.", ()),
    "KB-ZGOO": ("Windows Server 2012 R2 with every update still does not boot on s7n.large.4 but boots on c4.large.4.", ()),
    "KB-YK4H": ("Registering an external image file as a private image takes an optional boot mode parameter with the "
                "values BIOS and UEFI.", ()),
    "KB-6KHR": ("An ECS on c7n.large.2 in eu-de that boots from a UEFI image runs OVMF.", ()),
    "KB-PJIW": ("Per the ECS user guide, UEFI secure boot is supported by the instance flavors Pi5e, C9 and M9, and in "
                "eu-de-01 the instance must have at least eight vCPUs. Secure boot is disabled by default.", ()),
    "KB-Z4I7": ("Files in -flat.vmdk format and file packages that contain snapshot or delta volumes are not supported.", ()),
    "KB-4WQV": ("An EVS shared disk on T Cloud Public (TCP) can be attached to at most 16 servers (ECSs or BMSs).", ()),
    "KB-O5CS": ("A shared EVS disk can be used only as a data disk, not as a system disk.", ()),
    "KB-4K2X": ("A shared EVS disk has no cluster management of its own.", ()),
    "KB-DMN5": ("The TCP service description states that up to 32 block storage devices may be assigned per Elastic Cloud "
                "Server, while the ECS user manual states 24 at creation and up to 60 after attachment.", ()),
    "KB-R5NU": ("External hardware devices such as USB devices, bank USB keys and dongles cannot be loaded on a BMS.", ()),
    "KB-SOBG": ("The TCP service description, section 3.1.4.2 in revision 18.11.2026, allows own licences in private images "
                "or with public images where the software manufacturer permits it (Bring Your Own License), but limits the "
                "customer's use of Microsoft Windows Server and Microsoft SQL Server licences to Physical and Dedicated "
                "Hosts. A self-managed SQL Server or a Windows Server under an own licence therefore needs a Dedicated Host "
                "(DeH) or a physical server and may not run on a shared ECS.", ()),
    "KB-WSHM": ("The user guide lists SUSE Linux Enterprise Server, Oracle Enterprise Linux and Red Hat Enterprise Linux as "
                "the OSs that support BYOL.", ()),
    "KB-VW7J": ("The DeH user guide describes BYOL for an OS or software licence that is counted by physical sockets or by "
                "physical cores. The guide tells the customer to confirm with the licence provider first that the existing "
                "licence may be used on a DeH.", ()),
    "KB-6VVI": ("Customer-owned Microsoft Windows Server and SQL Server licenses (bring your own license) may be used on "
                "physical and dedicated hosts.", ()),
    "KB-752O": ("SQL Server on TCP runs through managed RDS for SQL Server with the licence included, through the customer's "
                "own licence on a Dedicated Host or Physical ECS, or through Managed Services.", ()),
    "KB-WFB7": ("The ECS price listing (sn=ecs) of eu-de carried six operating system tiers on each of its 66 flavors on "
                "2026-09-24: Open Linux, Oracle Linux, RedHat Linux, SUSE Linux, SUSE for SAP and Windows. None of the six "
                "ECS service names carried a SQL Server line; SQL Server appears under rds and ms-man-db.", ()),
    "KB-U7RP": ("The service supports Oracle Enterprise Edition with the customer's own license (BYOL) only.", ()),
    "KB-7C3L": ("Under TCP Managed Services the customer provides all licences and always provides the licence for an "
                "Oracle DBMS.", ()),
    "KB-6EWX": ("The " "Microsoft clause of the T Cloud Public (TCP) service description names Windows Server 2016, 2019 and "
                "2022 as the sublicensed versions.", ()),
}


def entry(kb_id: str, statement: str | None = None, expires: str = "none", retired: str = "", why: str = ""):
    from awb import kb

    text, tried = FACTS.get(kb_id, ("", ()))
    return kb.Entry(id=kb_id, scope="tcp", tags=("ims",), grade="docs", checked="2026-12-23", cls="stable", expires=expires,
                    source="documentation mirror", tried=tried, statement=text if statement is None else statement,
                    retired=retired, why=why)


def facts(changed: dict | None = None):
    """The facts above in place of the knowledge base; `changed` replaces an entry by another or by None (gone)."""
    from awb import kb
    from awb.tcp import rvtools

    held = {i: entry(i) for i in FACTS} | (changed or {})

    def get(kb_id: str):
        if held.get(kb_id) is None:
            raise kb.KBError("there is no entry %s" % kb_id)
        return held[kb_id]

    return rvtools.Facts(get)
