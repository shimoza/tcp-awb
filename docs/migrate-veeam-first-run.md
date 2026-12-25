# migrate-veeam: the first live run

The order of commands for the first run of `awb lab migrate-veeam` on a customer tenant in write mode (tcp-bytg,
tenant `bytg-key`), and what to watch at each step. The session runs every command in its project folder as the work
user. The owner's steps say so. The recipe itself: `awb/tcp/migrateveeam.py`, the helper protocol and the decisions
D1 to D3: `docs/tenants.md`.

What was proven before this run, on 2026-12-02:

- Offline: the request bodies against the ECS, EVS and VPC API reference, the user data as cloud-init splits it (a
  cloud-config part and a shell script part), the boot trim with `cloud-init schema`, the resume and clean-up paths
  with fakes (`tests/test_migrate_veeam_firstrun.py`).
- With read calls on test-10491: the nine read paths of step 1 and their field names (`vpcs[].routes`,
  `subnets[].dhcp_enable`, `primary_dns`, `routetable.routes[].type`, the `*_links` with `rel` previous only), the
  name filter of `cloudservers/detail` and `cloudvolumes/detail` (it matches in part, the run compares the names
  itself), the public images with `hw_firmware_type` and `min_disk`, the flavor `s3.xlarge.2` (normal in eu-de-01 to
  03) and the EVS types.

Not proven yet, so this run proves it: the read paths with the read key of `bytg-key` (its IAM policy may lack NAT
or EVS reads), the keyed helper create with `user_data_text`, the boot trim on the Ubuntu image, the `--kit`
transfer, the console output of the keyed helper and the timing of a real backup.

## 0. Before the day (once per tenant)

1. Step 1 alone, reads only:

   ```bash
   awb lab migrate-veeam check --tenant bytg-key
   ```

   Watch: one line `step 1 isolation: ok in N s; VPC migr-vpc, subnet migr-subnet, ...`. A refusal names the first
   thing that breaks the isolation. `answered HTTP 403` means the read key lacks that read: the owner widens the
   policy of the read user. `names no DNS server`: the owner sets primary_dns 100.125.4.25 and secondary_dns
   100.125.129.199 on `migr-subnet`.

2. The owner registers the kit bucket, in his own terminal: `awb tenant kit bytg-key BUCKET` (the name or its token).

3. The kit goes in, one put per file, then the status until each job is `done`:

   ```bash
   awb lab obs put FILE obs://<bucket:CUST-BYTG:kit>/kit/NAME --kit --tenant bytg-key
   ```

   ```bash
   awb lab obs status
   ```

   Watch: a job of several GB moves in 64 MB parts; an interrupted job resumes with the same command.

4. The helper script of the project: its `#!` line first, the places `${vm}`, `${kit}`, `${bucket}`, `${prefix}`,
   `${password}` and **`${run}`**, its report folder `reports/${vm}/${run}/` (docs/tenants.md, the helper protocol).
   Without `${run}` a second run of the same VM is refused at step 2 while the folder of the first holds its reports.

## 1. The analysis of one VM

```bash
awb lab migrate-veeam plan --vm app-01 --backup <bucket:CUST-BYTG:backup>/jobs/app-01/ --password veeam-enc --flavor s3.xlarge.2
```

```bash
awb lab migrate-veeam run --tenant bytg-key --vm app-01 --backup <bucket:CUST-BYTG:backup>/jobs/app-01/ --password veeam-enc --flavor s3.xlarge.2 --kit <bucket:CUST-BYTG:kit> --helper-script helper.sh --helper-image <Standard_Ubuntu_24.04_amd64_bios_latest id> --analysis-only --helper-disk-type GPSSD --helper-disk-gb 300
```

The ids of the images come from `awb cloud call GET ims /v2/images --tenant bytg-key --query __imagetype=gold
--query name=Standard_Ubuntu_24.04_amd64_bios_latest --json`.

| step | watch | when it stops |
|---|---|---|
| 1 isolation | as in 0.1 | fix the network, run again |
| 2 kit | `kit bucket readable, reports/app-01/run-.../ free` | `holds nothing under kit/`: put the kit; `an earlier run of app-01 left server ...`: see section 4 |
| 3 helper key | `write mode, helper key and the secret veeam-enc held` | the owner's step it names |
| 4 run start | `open` | the run line above says why |
| 6 helper | `migr-helper-app-01 ACTIVE` within about a minute | `went to ERROR`: quota or flavor; the console lines follow a timeout |
| 7 data volume | `300 GB GPSSD attached to the helper` | |
| 8 phase 1 | the analysis lines: windows, edition, language, boot, virtio, format, system_gb, data_disks_gb, domain joined or not | `phase1.failed` with the console lines; `not reached within 50 min`: section 3 |
| 14 run end | `ended: the helper, its data volume and its rules are gone` | `awb lab run status` names what is left |

While phase 1 runs, the console of the helper is the only window: a refusal prints its last 20 lines. If the boot
trim is not enough, the helper stays in `LOG - START OTC BOOTCMD` (KB-N5VW, 34 minutes without internet) and phase 1
runs out: the console lines show it. Then the owner decides D2 for this run (`--egress-owner-word "..."`, a window of
10 minutes by default; a longer `--egress-minutes` needs a shorter `--phase1-minutes` or `--phase2-minutes`, since all
waits together fit 105 minutes).

## 2. The whole run

The same command with `--target-image <id>` in place of `--analysis-only`. The image is the public Windows image of
the version and boot mode of the analysis (`Enterprise_Windows-Server_2019_STD_amd64_uefi_latest` for a Generation 2
VM, `_bios_` for Generation 1). `--target-disk-type` is the type the migrated VM keeps (SAS by default).

| step | watch |
|---|---|
| 9 target | `migr-vm-app-01, N GB system disk, M data disk(s), stopped and kept`; refused when the boot mode of image and backup differ, with more than 7 data disks or a size that is no number |
| 10 system volume | `the system volume of the target on the helper` |
| 11 phase 2 | `disk written, VirtIO and password step done` |
| 12 volume back | `migr-vm-app-01 started from its own disk` |
| 13 console | the owner logs in to `migr-vm-app-01` in the console of the tenant |
| 14 run end | the helper goes, the target and its volumes stay (`kept:` rows in RESOURCES.md) |

After any refusal from step 9 on, the line `step 12 volume back after a stop: ok` says the target holds its system
volume again. If that line is a refusal, the target is left without its disk: `awb lab run status`, then the owner
attaches `migr-vm-app-01-volume-0000` as `/dev/vda` in the console.

## 3. The keyed run limit (S5)

A run that holds a keyed helper is ended by the key service after the keyed run budget of its tenant, whatever it
does: 115 minutes on every tenant, 720 minutes on bytg-key since the owner's word of 2026-12-15 (1 TB disks; the
fixed table `KEYED_RUN_SECONDS_BY_TENANT` of `awb/tcp/labadmin.py`). The run checks before it starts that boot,
phase 1 and phase 2 waits fit into the budget less 10 minutes (105, on bytg-key 710) and stops every wait there, so
it gives the target its volumes back and ends itself first. The table below is for the 115-minute budget.

What fits, by the disk sizes of the VM (all disks together), with OBS at about 190 MB/s to one ECS (KB-UUKN), the
EVS limits of the documentation (SAS 300 GB: 145 MiB/s, GPSSD 300 GB: 250 MiB/s, a SAS target volume 110 to 145
MiB/s) and a backup of 60 percent of the disk size. Phase 1 writes the download and the restore on the same helper
volume, phase 2 reads it again and writes the target volume. The compression of the backup and the speed of the
extract tool are not known, so the numbers are a floor, not a promise:

| disks of the VM | phase 1, helper SAS | phase 1, helper GPSSD | phase 2, target SAS | fits 105 min |
|---|---|---|---|---|
| 60 GB | about 15 min | about 10 min | about 10 min | yes, with the defaults |
| 150 GB | about 40 min | about 25 min | about 20 min | yes, GPSSD advised |
| 250 GB | about 65 min | about 40 min | about 30 min | only with GPSSD and `--phase1-minutes 55 --phase2-minutes 35` |
| 400 GB and more | | | | no |

The waits are given per VM: boot 15 plus `--phase1-minutes` (default 50) plus `--phase2-minutes` (default 30) is at
most 105, else the run refuses before it starts.

The helper volume must hold the backup files and the restored disks together: `--helper-disk-gb` at least the
backup size plus the disk sizes, with 10 percent to spare (a 300 GB VM needs about 600 GB).

A VM that does not fit needs the owner's decision S5 (see the end).

## 4. A second try

- Reports: with `${run}` in the script every run has its own folder. Nothing to clean.
- A refusal at step 2 `an earlier run of app-01 left server migr-vm-app-01`: the target of the earlier run is kept.
  Either the owner deletes it with its volumes (`migr-vm-app-01-volume-0000`, `migr-vm-app-01-data-N`) in the
  console, or the VM gets another label (`--vm app-01b`, the target is then `migr-vm-app-01b`).
- A refusal naming `migr-helper-app-01`: a run is still open. `awb lab run status`, then `awb lab run end`.

## Decisions that stay with the owner

- S5: decided on 2026-12-15, the keyed run limit of bytg-key is 720 minutes (the helper key lives that much longer
  in a server). A VM whose disks do not fit into 710 minutes waits for a prepared helper image and a faster path.
- D2 for a run where the boot trim is not enough (section 1). Default: no internet.
- The disk type the target keeps (`--target-disk-type`, a cost per month for the customer). Default: SAS.
