# VMware machines from an RVTools export

`awb migrate` reads an RVTools export beside an Azure list. The phases stay the same: discover, map, estimate, plan,
review. Two steps are new: what stands in the way of each machine and the licences.

## The export

The customer exports with RVTools: one workbook with every tab or the CSV of single tabs. The owner takes it in with
`awb import CODE`. The copy carries codes in place of names, the numbers, sizes, OS names and headings stay. The import
refuses a workbook above one million cells, which is roughly 1700 machines with every tab and many own attributes. Ask
for the CSV of the tabs vInfo, vCPU, vMemory, vDisk, vNetwork, vSnapshot, vTools and vUSB then.

An RVTools export knows no licence and no database. Ask the customer to add two columns to vInfo (own attributes in
vCenter do it): `Licence`, for example "own licences with Software Assurance", and `Software`, for example "SQL Server
2019 Standard". An Azure list takes the same two columns.

Column names differ between versions and are matched by a list of known names (`awb/tcp/rvtools.py`):

| RVTools | what is different | read from |
|---|---|---|
| before 4.1.2 | the headings say MB, the values are MiB all the same | the release notes of 4.1.2 and a public parser |
| 4.1.2 to 4.3 | MiB, no column Sharing mode | public sample exports without a version tab, dated by their columns |
| 4.4.1 and later | Sharing mode, EFI Secure boot | the same, and an invented public sample that says 4.7.1 |
| database column names (vInfoVMName) | for vInfo and vMemory only | the table of a public merge tool |

The public samples hold vInfo, vCPU, vMemory and vDisk of real exports. The headings of vNetwork, vSnapshot, vTools and
vUSB come from public parsers and the invented sample. A wanted tab or column that is missing is named in the output
and never read as "there is none".

## The commands

```bash
awb migrate init --from vmware
awb migrate inventory input/F-XXXX.md                  # or several files, an Azure list among them
awb migrate obstacles
awb migrate map
awb migrate licences
awb migrate estimate
```

VMware has no machine families. A machine with up to 4 GiB of memory per vCPU goes to the dedicated general purpose
flavors, one with more to the memory optimized ones.

Every limit is read from the knowledge base when the command runs, with the id of its fact. A fact that is gone or
changed turns the line into "check". What no fact carries is a question. PCI passthrough is not in an RVTools export at
all, so it is always asked.

The gate of discover wants a word in `migration/discover.md` on every row of `migration/obstacles.tsv`. The gate of the
estimate wants `migration/licences.md` and a word in `migration/estimate-notes.md` on every machine whose OS licence is
open or bound to a dedicated host or that runs SQL Server or an Oracle database.

The answers of `awb migrate licences` stand on facts too. When a fact is missing, retired without a successor,
expired or says something else, the line names it and its question comes back. A general rule of a vendor is shown as
"Microsoft's terms say that ..., your own agreement decides". What only Telekom, a vendor or the customer can say is
asked of him, once per inventory with the machines behind it. This is no legal advice.

`awb migrate obstacles` gives the end of support of every operating system and SQL Server version at its vendor: past,
within 12 months or later, with the date. A version nobody knows stays a check.

## The licences in the estimate

| the customer says | Linux with a subscription | Windows Server |
|---|---|---|
| own licence | the open Linux row | the Windows row, the open Linux row beside it: an own licence runs on a dedicated host only, which is not priced |
| from the provider | the row of the OS | the Windows row |
| nothing, or not clear | the row of the OS, the open Linux row beside it | the Windows row, the open Linux row beside it |

The second total shows what the open Linux rows cost with own licences. The licence of SQL Server or an Oracle database
is in no ECS price and so in no total. That an own Windows licence needs a dedicated host is told only while its fact
stands; without it the licence is open. The edition of an Oracle database is asked only when `Software` does not name it.

## A worked example

[examples/rvtools-sample.md](examples/rvtools-sample.md) is an invented export of twelve machines as the import leaves
it. Each obstacle is in it once. The output is of 2026-12-23, with the facts and prices of that day.

`awb migrate obstacles`:

```text
R-2   prepare: snapshots: 1 open: delete or consolidate them before the export, the import takes no file package with snapshot or delta volumes [KB-Z4I7]
R-3   check: size of the image file: disk 2 has 500 GiB (537 GB): the direct import takes a file of at most 128 GB. The limit is on the exported file, which the export does not show; a larger file needs the fast import [KB-MXW6, KB-TPDJ, KB-S7TT]
R-4   prepare: disk too large: disk 2 has 40960 GiB (43980 GB): a data disk has at most 32768 GiB, so the data goes to several disks [KB-DGJI]
R-4   prepare: disk too large for the image import: disk 2 has 40960 GiB (43980 GB): the documented maximum of one image file is 1 TB, a larger one has to come over another way [KB-MXW6]
R-5   prepare: operating system and flavor: Windows Server 2012 R2 booted in a live test on s2, s3 and c4 (large.4) and did not boot on s7n, c7n and s9: the flavor of the map has to be one it boots on [KB-GZPY (expired, check again), KB-ZGOO (expired, check again)]
R-6   prepare: UEFI: the image has to be registered with the boot mode UEFI [KB-YK4H, KB-6KHR]
R-6   prepare: Secure Boot: supported by the flavors Pi5e, C9 and M9, and in eu-de-01 the instance must have at least eight vCPUs [KB-PJIW]
R-7   prepare: shared disk: disk 2: a shared EVS disk goes to at most 16 servers, is a data disk only and needs its cluster software; which machines use it? [KB-4WQV, KB-O5CS, KB-4K2X]
R-8   ask the customer: raw device disk: disk 2 (physicalMode) is a LUN of the storage and no disk file: what is on it and who else uses it? No fact covers the import of such a disk
R-9   prepare: many disks: 26 disks: the user manual allows 24 at creation, the service description 32 per server and the two are not settled [KB-DMN5]
R-10  leave out?: powered off: it did not run when the export was made: does it still have to move?
R-11  check: USB device: 1 connected (a dongle?): no fact covers USB on an ECS, on a Bare Metal Server it is not possible [KB-R5NU]
all   check: operating system in the import list: the base names the Windows versions only; look up in the IMS user guide: Oracle Linux 8 (64-bit): R-12; Red Hat Enterprise Linux 9 (64-bit): R-1; SUSE Linux Enterprise 15 (64-bit): R-11; Ubuntu Linux (64-bit): R-4 R-7 R-8 R-9 R-10 [KB-2HS3]
all   prepare: end of support: past: Windows Server 2012 R2: extended support ended 2023-10-10 (R-5) [KB-72OS]
all   no obstacle: end of support: later: Oracle Linux 8: Premier Support until July 2029, Extended Support until July 2032 (R-12); Red Hat Enterprise Linux 9: maintenance support until 2032-05-31 (R-1); SQL Server 2019: extended support until 2030-01-08 (R-3); Windows Server 2019: extended support until 2029-01-09 (R-2); Windows Server 2022: extended support until 2031-10-14 (R-3 R-6) [KB-XKLJ, KB-72OS, KB-5MET, KB-EFYB]
all   check: end of support: check: Oracle Database 19c Enterprise: the version is not known or no fact covers it (R-12); SUSE Linux Enterprise 15: SP7 has general support until 2031-07-31, the earlier ones have none, which service pack runs there? (R-11); Ubuntu Linux (64-bit): the version is not known or no fact covers it (R-4 R-7 R-8 R-9 R-10) [KB-P2TE]
all   ask the customer: passthrough devices: an RVTools export lists no PCI device or GPU a machine uses directly: is there one?
written: migration/obstacles.tsv; say in migration/discover.md what happens with each row
```

`awb migrate licences` (the machines and the questions, the answers per product stand before them in the file):

| row | product | the customer says | OS licence in the estimate |
|---|---|---|---|
| R-1 | Red Hat Enterprise Linux | own subscription | own |
| R-2 | Windows Server | nothing | open |
| R-3 | Windows Server, SQL Server | own licences with Software Assurance for Windows and SQL Server | own, dedicated host only |
| R-5 | Windows Server | nothing | open |
| R-6 | Windows Server | from the provider | in the price |
| R-11 | SUSE Linux Enterprise | nothing | open |
| R-12 | Oracle Linux, Oracle Database | own licences | open |

- Customer: does he bring own licences or take them from TCP? (R-2, R-5, R-11, R-12)
- Telekom: is the operator of TCP an Authorized Outsourcer of Microsoft, with no Listed Provider behind the service? No public source says so, a written statement is needed [KB-6F4P] (R-2, R-3, R-5)
- Microsoft: does the customer's own agreement (edition, purchase date, Software Assurance) match these general terms? (R-2, R-3, R-5)
- Red Hat or Telekom: does TCP take part in Cloud Access, the programme for own subscriptions? The catalogue of Red Hat does not say [KB-RC36] (R-1)
- SUSE: is TCP an eligible public cloud for own subscriptions? The page of SUSE does not name it [KB-NUMG] (R-11)
- Oracle: do the terms of the subscription allow its use at a cloud provider and what does the customer have to show? (R-12)
- Oracle: how many cores count for a database on a shared ECS and on a part of a dedicated host? The answer is needed in writing (R-12)
- Customer: do his own licences cover the operating system or the database only? (R-12)
- Telekom: at which price row is a Linux ECS with an own licence billed? The estimate takes the open Linux row. The user guide says that the customer does not pay for the OS licence, no document names the row [KB-TIGS] (R-1)
- Telekom: the Microsoft clause of the service description names Windows Server 2016, 2019 and 2022 only [KB-6EWX], what holds for the other versions? (R-5)

The example of the morning of 2026-12-23 had eleven questions too, but five of them asked a vendor for his general
rule: the two to Microsoft, one each to Red Hat and SUSE and the one on Oracle cores. The facts of that day answer
these five. What is left of them is narrower: is the operator an Authorized Outsourcer, does the customer's own
agreement match, does TCP take part in Cloud Access, is it on SUSE's list and how many cores count on an ECS. The
other six stay: three to the customer, two to Telekom and one on the terms of Oracle Linux, which nobody has
researched yet. The end of support, one open line before, has a date for every system except SUSE Linux Enterprise 15
(the service pack is missing), Ubuntu (the version is missing) and Oracle Database (no fact).

The rules of the vendors stand per product in the file, for example:

```text
- the vendor's rule for a dedicated host: Microsoft's terms say that it may run on servers of an Authorized Outsourcer that serve this customer only; this clause asks for no Software Assurance; your own agreement decides [KB-QEZP]
- own subscription at a cloud provider: Red Hat's terms say that it may run at a provider Red Hat has authorized for Cloud Access; your own agreement decides [KB-FHJT]
```

`awb migrate estimate`:

```text
estimate: 12 rows priced, 0 left out
total per month: 3974.92 EUR, calc:K-1
total when the open Linux rows bring their own licence: 3877.93 EUR, calc:K-2
OS licence still open or bound to a dedicated host: R-2, R-3, R-5, R-11, R-12; the file shows both prices (awb migrate licences)
```
