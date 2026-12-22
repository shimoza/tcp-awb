# Test tenants, the key service and lab runs

How a session reaches a TCP test tenant and the public documentation through the key service. Back to the [README](../README.md).

## Live tenants through the key service

A project builds and checks on real TCP test tenants. The session never holds a key. The key service runs on
the owner's side. It keeps the keys, logins and passwords of every test tenant in memory and signs each call a
session sends: a call to OBS the OBS way, every other service the way of the API gateway. The read key allows
reads only. A write needs the lab key and the code of an active project. A write to the identity service is
always refused. Every answer comes back with every key and secret taken out. A key-signed call to the global
services IAM, EPS and TMS names the account in the signed header X-Domain-Id: without it IAM answers 403 to group
and user reads even for an admin's key and EPS answers 401 (KB-N66Y). The account is the domain id registered for a
read-only key tenant and, for a test tenant, the one IAM names for the key, read once.

A tenant the owner took out of the project grants (`NO_GRANT` of `awb/tcp/labadmin.py`, tcp-10498 by his word of
2026-11-30) answers no session, whatever its project: a call and a lease are refused with `refused: tcp-10498 takes
no part in the project grants ...` and the tenant list of a session (`awb keys status` as the work user) leaves it
out. The preflight of a project (`awb start`, `awb projects preflight`) does not probe or list it. The owner's own calls and the console's inventory keep it; his `awb keys status` and both console pages mark
it "out of the project grants" (`project_grants` false in `GET /api/tenants`).

A session's call and lease are bound to its own project by a key token, never by the code the request names (K4 of
the review of 2026-10-20). `awb spawn` writes the token into the project folder (`.git/awb-key-token`, mode 640, never
tracked by git); the owner's grant (`awb projects kind CODE project`) records it in `<vault>/key-tokens.json` (mode 600). The
awb client sends the token of the folder it works in with each call and lease and with each exchange op (obs,
take and find). The key service takes the session's project from it: a request that names another project or comes
with no token or a wrong one is refused before anything is signed. An exchange op whose token names one project
and whose request names another is refused. The service counts at most 240 calls a minute for each project token
and 120 a minute for each uid for the calls without one, so one looping session does not starve the others. The service reads only the request and the owner's files, never the caller's process, so it works
with the service as the owner and the sessions as the work user. The owner's own calls carry no binding. A project
spawned before the token gets one with its first `awb cloud` call; the key service then refuses with `the grant of
CODE holds no key token` until the owner runs `awb projects kind CODE project` once more. The sessions of other
projects share the work user, so the token is kept from them by the place guard, as the rest of the folder is. A side
session's worktree (`<project>/.side/NAME`, `awb side`) presents the token of its project: its `.git` is a file,
so the client follows it and its `commondir` to the project's own `.git`, and only when that project is active or
parked in the register and lies right under the projects root. A worktree never writes a token of its own.

Every resource a project creates carries the project code as a tag and a row in the project's `RESOURCES.md`. A
row says live only after a 2xx answer of the create. A create of `awb cloud call` that the key service refuses
(exit 2) or the platform answers with another status (exit 1) made nothing: the command says so in one line and,
in a project folder, writes the row itself in the state `not created` with the refusal in its note (tcp-ozho,
2026-11-28: a refused bucket create was believed made for a week). An OBS body of the key service whose only key is
`Tagging`, `LifecycleConfiguration` or another OBS configuration goes as XML with its Content-MD5; a policy stays
JSON. `awb lab obs status JOB` exits 2 when that job failed. A
daily snapshot tells what ran on which tenant on which day. `awb close` refuses while something is still running and while the project keeps a bucket (`awb lab kept drop NAME`
for each; `--force` closes anyway).
What a session learned live on the platform goes into the knowledge base with the grade `live`.

The most frequent live check (raise a few resources, check one thing, tear down) is a lab recipe: `awb lab run
ecs-boot-ssh --project tcp-q7m4 --tenant test-1` does it in one command (inside the project's folder both flags are optional: the code comes from SCOPE.md and the tenant from its `tenant:` line, which `awb spawn --tenant test-1` writes). The recipe (a JSON file under `recipes/`)
names the question, the calls, the checks, the teardown, a time budget and a cost guard. The run tags every resource
and writes its row in `RESOURCES.md` before the create call. When the answer of a create is lost it looks the
resource up by its name and records it or proves it not created. It always tears down, also on a failed check, an
error, the time budget or Ctrl-C, proves each resource gone and writes the evidence with a ready `awb kb add` line.
A recipe that fills a password from a tenant secret asks the key service for the names of the tenant's secrets
first and stops before any create when one is missing. A refused call keeps its error code and the start of its
error message in the evidence. A create whose refusal a check expects (the 500 of an RDS collation it does not take)
goes on when the find proves nothing was made; the recipes `ecs-flavor-boot`, `smn-http-confirm` and
`rds-create-refusal` are the write-tier checks of the fact-check service. A recipe may read before its first create
(`preflight`): `rds-create-refusal` reads the RDS storage types and stops with one line unless its `volume_type`
(default CLOUDSSD) is normal in the AZ. A create step may name a `shape_error`: a 400 with an error code DBS.28xxxx
stops the run as a recipe error and is never taken as the answer a check looks for.
Five more recipes (`eip-bandwidth-adjust`, `evs-snapshot-restore`, `nat-snat-egress`, `obs-lifecycle-rule` and
`dns-private-zone`) are tested on fake answers only; `recipes/README.md` lists the shapes still to confirm live.
The recipe `disk-reader` (tcp-bytg ask 2026-11-21-tcp-bytg-10) reads Windows state of a stopped server (setupapi.dev.log,
the event logs System.evtx and Application.evtx, the registry hives SYSTEM and SOFTWARE and the files of its parameter
`files`): `awb lab run disk-reader --param server_id=ID [--param az=eu-de-02] [--param files=PATH:PATH]`. It refuses a
server that is not stopped or not in its AZ before it makes anything. It makes a bucket named after the project, a
security group with no inbound rule and a small Linux reader ECS (no EIP) in the subnet and AZ of the server, detaches
the system volume of the server, attaches it to the reader, which mounts it read-only with ntfs-3g and puts the files
into the bucket (the script is `awb/tcp/diskreader.py`, the user_data; it fetches nothing from a public bucket and signs its puts with
the key of the tenant: the run names the script and its parameters as `user_data_script` and the key service renders
it itself and fills `{{secret:obs-ak}}` and `{{secret:obs-sk}}`, no IAM agency and no extra key), then attaches the
volume back to the server with the same device name and deletes the reader. The teardown always gives the volume back
first, also after a failed step or a signal (`restore` in the recipe), proves it back with a read and only then deletes
the reader; a volume that is not proven back keeps the reader alive and the command exits 4 with the line to put it
back by hand. The bucket stays (a create step with `keep`: its row says kept, its expiry tag ends it) because it holds
the files. The engine gained a wait on the status of an answer, `keep`, `restore`, a preflight on one object and
`${script:diskreader}`; `recipes/README.md` describes them.
`awb lab list` shows the recipes and `awb lab dry-run` the calls a run would make. A resource it cannot delete stays
in `RESOURCES.md` as live with the line to delete it.

### Tenant aliases: tcp-NNNNN and the old test-NNNNN (B-097)

A tenant alias is `tcp-` and the five or six digits of the tenant (`tcp-10491`); it is never a project code, which is
`tcp-` and four characters (`tcp-q7m4`). A project code is never a tenant. The old name `test-NNNNN` (the same
digits) stays a synonym for 30 days from the date in `rules/tenant-alias-window.txt` (`window-from DATE`; until
2026-12-27 now): every command that takes an alias (`--tenant ALIAS` of `awb cloud call`, `awb lab run`, `awb lab obs`,
`awb lab`, `awb kb recheck-run`, `awb kb recheck-watch` and `awb spawn`; `awb tenant now|history|at|snapshot|tags`)
takes either name for the same tenant, the old one with one warning line "test-NNNNN is the old name of tcp-NNNNN, until
DATE" on standard error. After that day it refuses the old one with "use tcp-NNNNN". The key service maps a request to
the alias `keys.conf` and the register hold, so the host keeps its entries, keys and the line `lab_admin` as they are
until the owner renames them. An alias of another shape (`test-1`) is not touched. Customer tenant numbers stay in the
vault only.

### A bucket of the owner granted to one project

On a test tenant a session reaches only the buckets named after its project (`tcp-q7m4-...`). A bucket the owner made
before under another name and gave to one project alone gets a grant, written by the owner in his own terminal (never an assistant session, never the
work user):

```bash
awb tenant bucket-grant tcp-10491 shared-images tcp-q7m4 --owner-word "the bucket shared-images belongs only to tcp-q7m4" --day 2026-11-27
awb tenant bucket-grants                         # every grant with his word and the day
awb tenant bucket-revoke tcp-10491 shared-images
```

The grant is one entry tenant, bucket, project, his words and the day in `<vault>/bucket-grants.json` (mode 600); the
old tenant name `test-NNNNN` is taken and written as `tcp-NNNNN`. The key service then lets that project read the
bucket (`awb cloud call GET obs /BUCKET`) and move files with `awb lab obs` get and put (an object a put writes is a
leftover of the run, as always), and refuses the bucket for every other project, its tags included. A grant opens no
OBS write of `awb cloud call` and does not widen a leased key (its IAM policy keeps `tcp-q7m4-*`). One bucket goes to one
project: a second grant is refused until the first is revoked. A bucket named after a project and the exchange
buckets take no grant. A missing file or one that does not parse grants nothing, and the command never overwrites a
broken file.

### Lab runs of a project's own scripts (LR)

A project session may test its own scripts on the lab tenants tcp-10491, tcp-10497 and tcp-10503 (since
2026-11-20) with their admin login, only on his word in the session. The owner sets it up once: the logins in pass as
`awb/admin/<alias>/domain`, `user` and `password`, the line `lab_admin = tcp-10491 tcp-10497 tcp-10503` in
keys.conf, then `awb keys unlock`. Any other alias in the line refuses the unlock; tcp-10498, a customer tenant and a read-only
tenant are refused there. A customer tenant you switched to write (`awb tenant mode`, below) takes lab runs too,
for the projects granted it, with its write credential in place of an admin login. The session runs `awb lab run start --tenant tcp-10491 [--note TEXT]`, its scripts call
through the key service with

    /opt/tcp-awb/venv/bin/python3 evidence/<folder>/poc.py      # the script: from awb import labclient
    status, headers, body = labclient.call("POST", "iam", "/v3/users", body={...})

and `awb lab run end` deletes what the run made, newest first, and reports created, removed and failed (`awb lab
run status` lists the open runs and their leftovers). The id of a create is taken from the answer; [lab-creates.md](lab-creates.md) is the
table of every create a run records, its id field and its delete (ECS, EVS, IMS, the VPC family, ELB, WAF, CCE with
the Kubernetes objects sent with `X-Cluster-ID`, RDS, OBS, LTS, SMN, CES, DNS and DCS). A create that answers a job
alone is read from its job at the end, a route added to a table that is there is taken out again and a create
whose id cannot be found is listed as "not recorded", never silent. Such a leftover that was deleted in another run
is taken off with `awb lab run clear N ID --run RUN` (N from `awb lab run status`, ID from the answer in the run
log): a read of the id must answer 404, nothing is deleted. The same takes off a stale Terraform record (below). The end itself settles such a row first: it reads the
class list of the service once, closes the row as "gone (no item of the run found)" when no item carries the
project's mark and was made in the run's window, deletes the one item that does and never touches an item it cannot
prove the run's; an action such as an RDS startup is listed as an action and never as a leftover. Every refusal of the key service and of the lab
client is one line that says why and what to do; for a one-word answer of the call socket (`rate`, `refused`) the
lab client and `awb cloud call` print that line. A create of a dedicated load balancer answered `ELB.8950` (a subnet that went ACTIVE seconds ago) is
sent again by `labclient.call`, four times 20 seconds apart. After each delete the end reads the resource again and only a 404 counts as removed: one
that still answers is "still there after delete", and an IAM project, which the platform keeps, is named as left
behind. After the delete of an RDS instance the end reads the RDS recycle bin of the project once
(`GET /v3/{project_id}/recycle-instances?offset=0&limit=50`): an instance there is reported as "in the RDS recycle
bin until DATE" (its retained_until, 7 days by default), next to removed, failed and kept, and its RESOURCES.md row
is set to deleted with the note "in recycle bin until DATE"; a recycle bin that cannot be read leaves removed with the
note "the recycle bin could not be read". The end never purges the recycle bin. A PUT, PATCH or tag call on a
resource that was there before the run is no create: the end never deletes it and reports it as "changed N (not
removed by the end, existed before)". Every call needs the open run of its project and tenant. The
key service takes the token itself (domain scoped for iam, project scoped for the other services, a temporary key
for obs; `scope="domain"` gives a GET to eps a domain token made for that call and never kept, and on a lab tenant
the enterprise project writes of `awb/tcp/labdomain.py` (docs/lab-creates.md); any other method or service with it is
refused; eu-nl is closed on the test tenants by the owner's rule), answers in full and never hands over the password, the login or a whole token: tokens, temporary keys and
security tokens come shortened to 8 characters, "..." and the length, and such a shortened value of the run works
again as `X-Auth-Token` or `credential=` (a call with `credential=`, also the temporary key of an agency, is signed with its security token and names its project in X-Project-Id; `{project_id}` of a key from an assume_role is the project of the delegating account). Every create is recorded with its delete (a POST whose answer names a new
id or name, a PUT or PATCH of a path a read before did not find; not the upload of an image's data and not a PUT
below a resource the run made). A delete that answers 2xx or 404 removes the record it names, also when it names the
resource by another API version (`/v1.1/images/ID` or `/v1/cloudimages/ID` for `/v2/images/ID`), what was recorded below it and a leftover
of an earlier run of the project on the tenant. After a 404 the record is read once in its own region: while
that read still answers, the record counts as "unproven", the status lists it and the end deletes it (a delete sent
to another region or project scope answers 404 for a resource that is there). The call log is
`notes/lab-runs/<run>.log` of the project; a boot script (user_data) is written there only as a placeholder with its
length, a password the image prints on its serial console (the `user:password` lines after cloud-init's "Set the
following 'random' passwords", a chpasswd line and its list, `password for USER: x`, `Initial login with USER:x`)
as [secret] in the answer of the service and in the log. Every text a lab log takes (answers, console output, user
data, errors, the OBS job lines of the key service, a Windows lab log) passes the same masking on its way in
(`awb/lablog.py` mask): password keys of any JSON (`adminPass`, `admin_pass`, `passwd`), private keys and access key
pairs too, and the user field of an MRS job (`"user"`, `"submit_user"`) as [login]. Before that, the key service
replaces every user and domain name of the logins it holds for the tenant by [login] wherever it stands as a value
(an MRS job user, the Owner of a Spark DESCRIBE line, a YARN user in a path), in any letter case, so the platform's
own spelling of a login is masked too; the list never leaves the service. `python3 -m awb.lablogscan` lists the lines of older logs that still hold one, as `file:line kind` and
never the value; the commit gate checks no content of a project (DMZ 3). A log that grows over 2 MiB (a run log or a Windows
lab log under `notes/winlab/`) moves to `full/` beside it (the writer adds it to the project's `.gitignore`) and
git keeps `<run>.summary.md`: start, end, calls, errors, created resources, the path of the full log and its
SHA-256 (`awb/lablog.py`, written again at the end of the run). After the move the full log is the run log: every
append and `awb lab obs put` or `get` writes there. The commit gate (also inside a project) refuses any text file over 8 MiB at
once as `too-large` and names this rule. A run open for more than two hours or ended with failed deletes shows in
`awb owner status` and the 08:00 mail. The module docs are in `awb/tcp/labadmin.py` and `awb/labclient.py`.

A project that holds a stand (a taken-over or long-lived one, listed live in its RESOURCES.md) changes it in a run
too (LK). `labclient.call(..., keep="why")` keeps what the call creates, `awb lab run keep N --reason TEXT` keeps a
create the run recorded already (N from `awb lab run status`). The key service allows it on a lab tenant only, for a
project whose RESOURCES.md lists a live row naming that tenant or a live resource the create names (the security
group of a new rule). The end skips a kept create and reports it as kept, the client writes its row in RESOURCES.md
as live and `awb owner status` shows it for seven days. A PUT, PATCH or tag action on an existing resource records
nothing, so the end never undoes it. A delete of a resource listed live in RESOURCES.md is refused unless the call
says `delete_listed=True`; when it succeeds (2xx or 404) the run records it as removed, the end lists it and the
client sets its row to deleted. `awb lab run start` prints the python that runs a lab script.

A run that made a tools bucket the project guide links to ends with `awb lab run end --keep NAME[,NAME...]`: it
deletes everything else and the named OBS buckets (by bucket name, no other kind) stay. A name that is not a bucket of
the run is refused before anything is deleted. A kept bucket leaves the run's record and goes into the kept list of the
project (tenant, region, kind, name, run, date); it keeps the run's tags. `awb lab run status` and `awb owner status`
show the list, and `awb lab kept drop NAME` deletes a kept bucket later with the same delete and proof as a run end.

An old resource the project lists but did not name after itself (a bucket an earlier project made, dev ask
2026-12-09-tcp-j5sy-1) is reached only when the run was opened for it on the owner's word: `awb lab run start --tenant
T --listed NAME[,NAME...] --owner-word "his words"`. Each NAME must be the id of a live row of the project's
RESOURCES.md (on that tenant when the row names a tenant), at most five, and the two flags go together; otherwise the
start is refused with one line. In that run an OBS call on such a bucket may list and read it (GET, HEAD), empty it
(DELETE of an object, the multi-object delete `POST /BUCKET?delete`, the abort of an upload) and delete it (`DELETE
/BUCKET` with `delete_listed=True`, since the row is live); a PUT, any other POST and a copy from it are refused. After
the delete of the bucket the key service reads it again (HEAD must answer 404) and keeps the result with the names,
the row and the owner's words in the run record; the run log has the start lines (`listed old: NAME (row obs-1 of
RESOURCES.md)`, the owner's word), every call and `listed old NAME: gone (the read after the delete answered 404)`, and
the row of RESOURCES.md is set to deleted.

Terraform runs inside an open run on a lab tenant (dev ask 2026-12-09-tcp-bqxi-4, not on a customer tenant):

    awb lab run terraform plan DIR       plan with the run's credential and the check below; `-- -lock=false`,
                                         `-- -refresh-only` and `-- -refresh=false` (a plan only, never with
                                         -refresh-only) are passed on; the masked JSON of the plan stays in
                                         DIR/.awb-plan.json
    awb lab run terraform apply DIR      plan, check, apply that plan; the run records what the state holds;
                                         `-- -refresh-only` applies a plan that changes the state alone
    awb lab run terraform destroy DIR    plan -destroy, check, apply that plan; the run proves it gone
    awb lab run terraform init DIR [-- -migrate-state|-upgrade] init with the state in an S3 backend on OBS
    awb lab run terraform output DIR     the outputs of DIR as JSON on standard output, nothing else there
    awb lab run terraform record DIR     report the state of DIR again, no plan (a credential only for a state on
                                         OBS): what a report missed is recorded now
    awb lab run terraform import DIR ADDRESS ID   terraform import of one resource the run made (the rule of an
                                         import in a plan below), then the state is reported
    awb lab run terraform state-rm DIR ADDRESS   terraform state rm of one resource the run recorded from
                                         Terraform, no cloud call; the run keeps it as a live create

Every plan of the run leaves `terraform show -json` of itself in DIR/.awb-plan.json (ask 2026-12-15-tcp-bqxi-18) for a
script of the project: each value Terraform marks sensitive (a change, a state value, an output, a variable) is
`[sensitive]`, the credential is masked and the lab screen runs over it as over the printed output. The project's
`.gitignore` gets the line `.awb-plan.json` and the Terraform unit never gets the file. `apply DIR -- -refresh-only`
(ask -13 point 4) plans with `-refresh-only` and applies that plan only when it has no resource change: the state
takes what the cloud holds, the cloud is not changed. Any other flag of an apply and every flag of a destroy stay
refused; `-refresh=false` goes with a plan alone (ask -20), also in the argument check of the Terraform unit.

When an apply or a record finds a resource the run recorded from Terraform no longer in the state of DIR (a test
apply against a deleted state object, ask 2026-12-15-tcp-bqxi-22), the key service reads it once: a 404 sets it
removed, any other answer keeps it live and recorded for DIR (`still there` in the output), so a restored state and
its destroy pass. A state that holds a removed and unproven record again makes that record live, never a second one.
`awb lab run clear N ID` takes a Terraform record that is live or removed unproven off the run once a read of ID (the
id its state held) answers 404, for a resource deleted by its id outside Terraform; one that still answers is
refused, nothing is deleted and the end neither deletes nor reads it again.

A state on OBS (dev ask 2026-12-14-tcp-bqxi-6): a folder with a `backend "s3"` block is prepared once with
`terraform init -backend=false` (the provider, no credential). `init DIR` then runs inside the run with the object
rights of a state alone. With `-- -upgrade` it takes the newest provider the folder allows from the mirror. With `-- -migrate-state` it moves the local state into the bucket, or back out of it when the
backend block is gone; the question of the move is answered with yes. The bucket carries the project code in front. A
script of the project that calls `terraform output -json` reads `output DIR` in its place; a sensitive output keeps its
name and loses its value. An enterprise project that the same run recorded may be imported, so a rebuild after a removal
runs (ask -4). A group (`opentelekomcloud_identity_group_v3`), an identity provider
(`opentelekomcloud_identity_provider`), a VPC, a subnet, a security group (`opentelekomcloud_vpc_secgroup_v3` or
`opentelekomcloud_networking_secgroup_v2`), a security group rule (`opentelekomcloud_vpc_secgroup_rule_v3`) and an OBS
bucket (by its name) may be imported too (asks 2026-12-15-tcp-bqxi-13 and -16), each only by the id of a live create
of the open run, made by a call or by Terraform (also one a state-rm took out of a state); the key service lists those
ids with the credential (`labtf.importable`). A security group a call made by the v1, v3 or neutron path counts for
both group types. The plan may update the imported resource in place (a description, mapping rules), never delete or
replace it. The report after the apply
moves the record of the call over to Terraform (same number, the folder, the delete of its type), so the end deletes
it once. An import of any other id is refused. `import DIR ADDRESS ID` (ask -13 point 2) does the same without a plan:
ADDRESS is one managed resource of a type above, ID a live create of the run of that type; the client asks the
credential, checks the id against the list of the key service before Terraform runs, runs
`terraform import -input=false -no-color ADDRESS ID` (the unit takes that form alone) and reports the state. `state-rm DIR ADDRESS` runs `terraform state rm` on the state of DIR
for a resource the run recorded from Terraform as a live create and refuses any other address before Terraform
runs. The record stays live outside the folder, so the destroy of the folder leaves it alone and the end deletes it
by its REST delete and proves it gone. An import into another folder later gives it that folder. The end of a run
destroys the folder that was built last first.

DIR is a folder of the project where `terraform init` ran (without a backend block it needs no credential; the provider comes from the
mirror `/srv/terraform-mirror`). The key service makes a temporary AK/SK and security token of the tenant from IAM
for each command, valid one hour at most, and the client hands it to the Terraform process alone through its
environment (`OS_ACCESS_KEY`, `OS_SECRET_KEY`, `OS_SECURITY_TOKEN`, `OS_AUTH_URL`, `OS_REGION_NAME`,
`OS_PROJECT_NAME`, `OS_DOMAIN_ID`). Without the domain id the provider signs its IAM calls for the project (`X-Project-Id`)
and IAM refuses every IAM action at project scope, policy or not (live probe 2026-12-10 on tcp-10503, dev ask
2026-12-10-tcp-bqxi-21, KB-36DN; KB-N66Y: with X-Domain-Id an IAM write passes). It is never written to a file and never printed: Terraform's output passes a mask of the three
values and the lab screen before it reaches the session and the run log, and the process is killed when the credential
runs out. The environment is built from nothing (no `TF_LOG`, no proxy, no CA file, a HOME and a CLI config of its own
that installs from the mirror only).

The credential holds only the rights of the folder's types (dev ask 2026-12-10-tcp-bqxi-1): the client sends the
resource and data source types its `.tf` files and modules name, and the key service asks IAM for the security token
with a policy built from them (`labtf.rights`). A type of the end's table gets the actions of its service, IAM and
enterprise projects get single actions (groups, grants to a group, agencies, roles, identity providers), a data
source gets get and list of its service. A Deny comes first: users, access keys, MFA, tokens, group membership and
projects are never allowed, whatever the admin login could do. A type the end cannot delete or a data source with no
known read is refused before IAM is asked. The plan check adds what a policy cannot say: a role assignment goes only
to a group this plan makes, the run recorded or the run made by a call (also one this plan imports), never to a user,
and never grants an administrator role (read by
name with the data source `opentelekomcloud_identity_role_v3`); an agency names no such role; a custom role allows
no IAM action and no wildcard service.

How much the policy holds (KB-TLN2, live on 2026-10-26): an inline policy on a token credential narrows OBS only.
Outside OBS the credential keeps the rights of the admin login whatever the policy says, so there the policy only
documents the folder's types and the plan check is what holds the line. The policy stays within IAM's limits: at
most 8 statements of 100 actions and, for a security token, about 2048 characters of compact JSON whatever the
actions (live probe of 2026-12-10 on tcp-10503, KB-6LKM: 2041 taken, 2082 refused with "Policy size exceed limit or
format error." and no code; the 6144 of the docs holds for a custom policy only). The key service keeps it under
2000: while it is longer, the resource type with the most single actions is named as a whole (`iam:permissions:*`
for a landing zone), never a whole service, and the Deny is never shortened, so what it names stays out. A folder
still over the limit is refused with a line to split it. IAM
answers 400 IAM.1036 for an action it has not registered (dev asks 2026-12-10-tcp-bqxi-14 and -15): the key service
leaves out exactly the action IAM names and asks again, and a 400 that names none drops the Deny statement once. The
credential is never asked for without a policy. The run log and the key service log name the shape IAM took and
what it left out, and a refusal names IAM's code and its short message (at most 200 characters, through the secret
mask).

On a sealed host Terraform never runs as the session's user (dev ask 2026-12-09-tcp-bqxi-7): the egress filter keeps
that user off the TCP API. With `tf_user` in `/etc/awb/paths.conf` (`awb-tf`, made by the seal) each command runs in
a transient unit of that user, started through one fixed sudoers line (`awb/labtfexec.py`): no home, a private
/tmp, its processes hidden. The unit's own nftables table (`inet awb_egress_tf`) lets it reach the eu-de API hosts
of `seal/egress/ALLOW.md` on 443 and the host's resolver, and nothing else. The client sends the folder (the .tf
files, the lock file, the state, the plan file and the local modules, never `.terraform`) on standard input; the
unit runs `terraform init` from the mirror without the credential, then the one command with it, and gives back the
files the command made or changed (the state, the plan file). The session cannot read the environment of a process
of another user, so the credential stays out of its reach while Terraform runs.

Before a credential is asked for, the folder must pass: the lock file names the OpenTelekomCloud provider only, the
installed provider package is the one of the mirror (each file, the binary, README.md, LICENSE and CHANGELOG.md,
equal by SHA-256 to the file of the same name in the mirror's zip), a provider block sets only `region`, `alias`,
`project_name`, `tenant_name` or `max_retries` (no `auth_url`, key, token or endpoint) and there is no `.tf.json`.
Before an apply the plan must pass: only resources and data sources of the OpenTelekomCloud provider, no provisioner
and no import, every create of a type the end can delete (the Terraform table of [lab-creates.md](lab-creates.md))
with the tags `awb-project` (the project code) and `awb-expiry` when its type takes tags and a name with the project
code (a bucket starts with `<code>-`), and an update or delete only of a resource the run recorded from Terraform. A
plan that fails is never applied; the findings are printed and logged. A key pair, a CCE cluster and a node pool have
rules of their own ([lab-creates.md](lab-creates.md), section Terraform). After an apply (also a failed one) the client
reads the state and the run records each managed resource with its REST delete; `notes/lab-runs/<run>.terraform` keeps
the folder. `awb lab run end` asks the key service whether the end is held, runs the destroy of each such folder, and
then the end of the key service deletes what Terraform left and proves every create gone with a read (404). By the
owner's word of 2026-12-09 a KMS key pending deletion, a disabled enterprise project and a WORM bucket stay: the end
names them kept with that reason, never as leftovers.

A Windows server made with `key_name` in a run has an Administrator password only the key pair opens. `awb lab winpass
SERVER --key FILE` hands the private key to the key service, which reads the encrypted password from ECS, opens it with
`openssl` and writes it to the owner's password store under `awb/lab/<project>/<server-id>/administrator`; the session
sees the entry, never the value, and the owner reads it with `pass show`. Only a server a run of the project made is
taken, and a server with the tenant key in its user data is refused.

A run says where it stands with `awb lab run progress STEP OF [--next MINUTES]` (from a script
`labclient.progress(3, 7, 20)`): the key service keeps the two counts and the times in the run record, and the owner
reads "step 3 of 7, next check 14:20 MEZ" in `awb owner status`, on the console and on the project page. STATE.md is
not touched. The first end of a run that reported progress, was open 15 minutes or longer or leaves something
mails him its verdict once: clean or red, with counts and kinds, never a resource name.

A run that backs a customer answer stays until the owner has checked the answer (mail or deliverable) and says so
(his rule of 2026-12-02). `awb lab run answer deliverables/FILE` links the open run to the answer; a file under
`deliverables/` or `reviews/` of the project that cites the run id links it too (the key service reads both at the
end and keeps them in the run record). While such an answer is not checked a session's `awb lab run end` is refused
with one line: end it after his check with `awb lab run end --owner-word "his words"`, which go into the run record
and the run log. The keyed run budget of the key service still ends a run that holds the tenant key, the owner's own
end is not held and after 15 days (`labruns.ANSWER_HOLD_DAYS`, the stop limit of RDS) the hold lapses. `awb owner
status` and the console mark the run as kept for an answer (`for_answer` of the lab run).

A large file (an IMS image of 10 to 128 GB and more) does not fit a lab call, which takes 256 KB of JSON or text, and
the egress filter keeps the session away from OBS. Inside the open run the key service moves it itself, as a
background job:

    awb lab obs put FILE obs://BUCKET/KEY [--tenant T]     labclient.obs_put(file, url)
    awb lab obs get obs://BUCKET/KEY FILE [--tenant T]     labclient.obs_get(url, file)
    awb lab obs fetch URL FILE [--sha256 H|--sha1 H]       labclient.obs_fetch(url, file, sha1=...)
    awb lab obs hosts                                      labclient.obs_hosts()
    awb lab obs status [JOB]                               labclient.obs_status(job), obs_wait(job)
    awb lab obs abort JOB                                  labclient.obs_abort(job)
    awb lab obs link BUCKET KEY [--minutes N]              labclient.obs_link(bucket, key, minutes=60)

put and get answer a job id at once; status shows bytes done, total, rate and state. The rules are those of a lab
call: the open run of the project on tcp-10491, tcp-10497, tcp-10503 or a customer tenant in write mode (never a read-only
tenant), a bucket named after the
project (`<code>-...`), never an exchange bucket, signed with the run's temporary credential. The session holds no
key. The file reaches the service as an open descriptor over the socket, never as a path, so a file the session
cannot read is refused; a get writes only inside the project folder or the session scratch folder and checks the
free disk first. A put is a multipart upload (within 10000 parts of 100 KB to 5 GB) whose parts are tried again
after a broken connection. The same put or get once more resumes an interrupted job, also one a reload of the key
service interrupted. At the end the object's size equals the file's and it carries the SHA-256 of the file as
`x-obs-meta-sha256`; the job result has the hash and the run log gets bucket, key, size, hash, duration and state. A
file or object over `lab_obs_max_gb` of keys.conf (default 200) is refused with the limit named. `awb lab run end`
stops the run's jobs and aborts the open multipart uploads of its buckets before it deletes the object and the
bucket. A reader without a key, such as an ECS of the run, gets a link instead of a public ACL, which the key
service refuses (the owner's decision of 2026-11-24): `awb lab obs link` prints a GET URL of one object, signed in its
query string with a temporary credential made for that link, valid 60 minutes by default and 12 hours at most, for a
bucket the open run made only and never on a customer tenant. A link is an exit (B-094): before it signs, the service
runs the exit check on the object (a registered name or a secret; an id is no finding) and refuses with one line when
it finds one; an object over 8 MiB (an image) is not read, and what the run's own disk reader wrote under `files/` and
`manifest.json` is signed as before. The secret key stays in the service; the URL is
printed once and the logs keep only the bucket, the key's hash and the minutes. The module doc is in
`awb/tcp/labobs.py`.

### Entra ID test directories through Microsoft Graph

A project session does the Entra side of an OIDC test by API itself (dev ask 2026-12-11-tcp-bqxi-10): app
registrations (redirect URIs, ID token issuance, homePageUrl, groupMembershipClaims), test users and groups, service
principals with appRoleAssignmentRequired and app role assignments. The key service holds one client credential per
test directory, takes an app token by the client credentials flow, keeps it in memory and signs the call with it; the
secret and the token never reach the session and every answer passes the secret mask:

    awb cloud call GET graph /v1.0/applications --tenant entra-test --query '$select=id,appId,displayName'
    awb cloud call PATCH graph /v1.0/applications/<object id> --tenant entra-test --role lab --body app.json

The read role sends GET only, the lab role every method; a write needs the code of an active project and a session
calls from the folder of a granted project, like a call to a test tenant. Every call is a line of
`<vault>/log/cloud-YYYY-MM.tsv` (service graph, region `-`). Refused for every call: a credential made, removed or
read back (addPassword, addKey, federatedIdentityCredentials, passwordCredentials and keyCredentials in a body, the
authentication methods of a user), delegated grants, directory roles and `$batch`, a write that names its object
in the `(appId='...')` form, any change of the key service's own app registration or service principal, a change of
a service principal of another organisation's app (Microsoft Graph among them) and an app role assignment whose
resource is not an app of the test directory itself. The module doc is in `awb/tcp/graph.py`.

Your steps, once per test directory (the first alias is entra-test):

1. In the Entra admin center of the test directory: App registrations, New registration, a name such as
   awb-key-service, single tenant, no redirect URI.
2. API permissions, Add a permission, Microsoft Graph, Application permissions: Application.ReadWrite.All,
   AppRoleAssignment.ReadWrite.All, User.ReadWrite.All and Group.ReadWrite.All. Then Grant admin consent for the
   directory.
3. Certificates & secrets, New client secret, at most 12 months. Copy its value at once (it is shown once).
4. In your own terminal on the host, as your user (not awb), load the three values into pass:

       pass insert awb/entra/entra-test/tenant_id        # the Directory (tenant) ID of the Overview page
       pass insert awb/entra/entra-test/client_id        # the Application (client) ID of the Overview page
       pass insert awb/entra/entra-test/client_secret    # the secret value of step 3

5. Add the line `entra_test = entra-test` to keys.conf (more directories: `entra_test = entra-test entra-two`, each
   alias reads entra-<name>). Without the line no Graph call is made.
6. `awb keys unlock`. It prints `entra_test: client credentials of entra-test` and `awb keys status` shows the alias
   with `Entra test directory: graph calls`. A new secret later: `pass edit awb/entra/entra-test/client_secret`, then
   `awb keys unlock` again.

### The oneclick admin API, reads for tcp-6edq

The customer of tcp-6edq gave you an admin access to its instance of the vendor VDI platform oneclick and a written
notice that you read it. Your word of 2026-12-15: "Делай для них исключение. у меня есть письменное уведомление, они
знают, что я делаю, и это они сделали мне туда доступ." So tcp-6edq, and no other project, reads the admin data there
(users, groups, destination pools, app configurations, policies, event profiles) through the key service:

    awb cloud call GET oneclick /users --tenant oneclick-6edq --project tcp-6edq
    awb cloud call GET oneclick /destination-pools/12 --tenant oneclick-6edq --project tcp-6edq

What the public pages say (read 2026-12-15). The admin documentation (https://help.oneclick-cloud.com/docs/admin-documentation,
https://help.oneclick-cloud.com/functions-overview) names a documented API and API clients as an object of the admin;
its changelog (https://help.oneclick-cloud.com/docs/admin-documentation/changelog/, 2611.03.011 and 2611.03.030) points
to the reference https://developers.oneclick.services. That page carries the OpenAPI document "one2 API" in its
`specs.js`: REST on `https://api.oneclick.services/api`, the OTC Core (DE) region on `https://de-api.oneclick.services/api`
(one multi-tenant host per region, a token acts in its own customer), JSON in the envelope `{status, data}`, every route
behind a Laravel Passport bearer token (`Authorization: Bearer <token>`). The Passport token route `/oauth/token` exists
on both hosts (a GET answers 405); the reference does not say which grant an API client uses. The read routes: `/users`,
`/groups`, `/divisions`, `/roles`, `/policies`, `/activities` (the event profiles), `/app-profiles` (the app
configurations), `/app-instances`, `/destination-pools` (with `/{id}/autoscaling-logs`), `/destinations`,
`/system-images`, `/tags`, `/licenses`, `/versions`, each with `/{id}`, `/list` and `/filter`.

The service sends GET and HEAD only, whatever the role, and only for tcp-6edq while it is active (a session from its
folder). Refused: every other method, a path outside those areas, sign-in, session, password and token routes, app
start links and gateways, the events and actions of an object and the settings of an app instance or a division (they
may carry a stored credential). The token, the client secret and a held access token never reach the session; every
answer passes the secret mask and every field named like a password, secret or token is masked as well. Every call is a
line of `<vault>/log/cloud-YYYY-MM.tsv` (service oneclick, region `-`, project tcp-6edq). The module doc is in
`awb/tcp/oneclick.py`.

Your steps, once:

1. In the oneclick admin of the customer, create an API client or a token of a user with a read-only admin role (the
   least rights the admin offers) and copy the token.
2. In your own terminal on the host, as your user (not awb), load the values into pass:

       pass insert awb/oneclick/oneclick-6edq/base_url   # https://de-api.oneclick.services/api (or the address they name)
       pass insert awb/oneclick/oneclick-6edq/token      # the bearer token of step 1

   If the admin gives an API client id and secret instead of a token, insert
   `awb/oneclick/oneclick-6edq/client_id` and `awb/oneclick/oneclick-6edq/client_secret` and leave `token` out: the
   service then takes a token by the client credentials grant at `https://<host>/oauth/token` itself.
3. Add the line `oneclick_read = oneclick-6edq` to keys.conf. Without the line nothing is read and no call is made.
4. `awb keys unlock`. It prints `oneclick_read: credentials of oneclick-6edq` and `awb keys status` shows the alias with
   `oneclick instance: oneclick reads`. At the end of the project remove the line and its entries
   (`pass rm -r awb/oneclick/oneclick-6edq`) and run `awb keys unlock` again.

## The internal MCP server (awb mcp serve)

`awb mcp serve` is a second MCP server next to the public TCP Facts server, and the two stay apart. TCP Facts is
offline, keyless and read-only and knows nothing of a tenant. `awb-mcp` is internal and never public: it answers what
only this host knows, so that Claude Desktop on a laptop, Claude Code and the desk can ask without a shell. The code is
`awb/tcp/awb_mcp.py`.

| tool | what it answers | the command it stands for |
|---|---|---|
| `awb_tenants` | every test tenant: last snapshot, counts by kind, resources without a project, the billed month so far, the state of the hourly pull | `awb tenant list` |
| `awb_tenant_now` | what runs now, oldest first: age, the tags `awb-project` and `awb-expiry`, the flags no project, expired and idle | `awb tenant now` |
| `awb_tenant_history` | what appeared, changed and went, per tenant or per project | `awb tenant history`, `awb tenant project` |
| `awb_tenant_tags` | resources per project tag and the creates of the month without the tag | `awb tenant tags` (without its live quotas) |
| `awb_project_resources` | one project on every tenant: what runs, its events, its estimate, its billed month | `awb tenant project` |
| `awb_cost_billed` | billed cost of a month per tenant, project or resource, by day, product or resource | `awb cost billed` |
| `awb_cost_hours` | the hourly rows of one day for a project or one resource, with a time window | `awb cost billed --hourly` |
| `awb_cost_estimate` | the monthly estimate from the price list, as last written | `awb tenant cost` |
| `awb_cost_compare` | billed cost of a project against the price list, product by product | new |
| `awb_projects` | the project register: code, kind, customer code, state, goal | `awb projects list` |
| `awb_board` | status, next step, waits and open items of every active project | `awb board show` |

What it reads and what it never does. It reads the files the Workbench already keeps on the shared side: the
snapshots and events of `awb tenant snapshot`, `cost.json` of `awb tenant cost`, the caches of the owner's hourly
pull of the Financial Dashboard, the list of untagged creates, the project register and the STATE.md, OPEN.md and
RESOURCES.md of each project. It opens no network connection, asks no key service, reads no password store and no
vault, holds no key and writes no file. A number is as old as its file, and every answer says the date of the
snapshot or the age of the cache. A month or a day without a cache is said so and never shown as 0.

What an answer carries: tenant aliases, handles (`ecs-3`), project codes, customer codes, product codes, dates and
amounts in EUR net. A billed resource is named by its handle; one the snapshots do not know gets a short label
(`unmapped-1a2b3c4d`) with its products, and a part of a known one its suffix (`ecs-3.cbr`). The id of a resource,
of a tenant, of a region project and of the contract never leaves: a last pass masks whatever still reads like one
as `[id]`.

`awb_cost_compare` puts each billed product of a project's resources next to the PAYG list rate the estimate used
for the same resource and the same record code: `at_list` is that rate times the billed quantity and `difference`
is billed minus `at_list`. What is billed and has no record in the estimate (a NAT gateway, a load balancer, a
backup, traffic) is listed as not compared and summed apart as `billed_not_compared`.

Who runs it. On the sealed host the owner user and the work user, nobody else; the build user, the ask user and root
are refused with one line. The owner sees every project. The work user started inside a project folder is the
session of that project: the server answers for that project alone, a question about another project is an error
answer and the tenant tools show only what carries its tag (no tenant total, no list of resources without a
project). The work user outside a project folder, the desk, sees every project. `--project CODE` narrows the server
for anyone and never widens a project session. This is a rule of the server and no wall: the files stay readable by
the group of the work user as before, and the server gives nobody a right he did not have.

```bash
claude mcp add awb -- awb mcp serve                      # Claude Code on the host, as the owner or in a project
awb mcp tools                                            # the names of the tools
```

Claude Desktop on a laptop reaches it over the SSH alias of the host, in `claude_desktop_config.json`:

```json
{"mcpServers": {"awb": {"command": "ssh", "args": ["-T", "awb-host", "awb", "mcp", "serve"]}}}
```

The owner's name of the host goes in place of `awb-host`. Nothing listens on a port: the server lives as long as the
SSH session of the client and speaks over its standard input and output.

## Public documentation through the key service

A session cannot reach a documentation host: the egress filter of the work user lets it reach the model API, the
client's hosts and the public price API only, and opening it to the hosts of `rules/allow-domains.txt` would give a
session a way to send data out. So the key service, which runs as the owner and has internet, reads the page for it.
`awb doc fetch URL [--out FILE]` sends the op `doc_get` on the call socket and prints the text with the first line
`source: URL, fetched YYYY-MM-DD HH:MM UTC` (or writes it to FILE inside the project folder). With `--links` the text ends
with the links of the page (absolute, each once, a host off the list marked), so a session can walk from page to page.
A help built with MadCap Flare draws its contents with JavaScript and its pages do not link each other: `awb doc find
URL WORDS` makes the service read the help index the page names (Data/HelpSystem.xml, the Toc file and its chunks)
and prints every page whose title or path holds all the words, with its URL; the script itself never reaches the
session and a plain fetch still takes no script. Each file of a find counts in the rate and the ledger. The service fetches by
GET only, https only, the host exactly a line of `rules/allow-domains.txt` or of the owner-side file that the line
`doc_hosts = /ABSOLUTE/FILE` of `paths.conf` names (`seal/setup.sh` keeps that line when it rewrites the host file; `awb doc hosts` lists them with their source; `awb doc hosts add
HOST [--why TEXT]` on the owner side appends a host after the checks of the list, read at the next fetch, and
`awb owner status` counts the hosts not yet in the repository), no port, no
user info, no query string, no fragment and a path of at most 300 URL-safe characters. It follows at most 3
redirects and only to a URL that passes the same checks (a redirect target may carry a query string, the first URL may not), takes at most 5 MB of HTML, Markdown, plain text or JSON
and turns HTML into text (headings, paragraphs, lists, code, tables). It also reads a PDF of up to 32 MB (a service
description, a price list): `pdftotext -layout` of the poppler tools on a private temporary file, each page after a
line `--- page N ---`, and the first line then ends with `, pdf, N pages`; an encrypted PDF, a broken one and a scan
without a text layer are refused with the reason. A gzip body (the docs host sends one although the reader asks
for identity) is unpacked under the same cap; a broken one and any other encoding are refused. It sends no cookie
and no auth header, and
its User-Agent names the Workbench. A project gets at most 60 fetches a minute and 1000 a day (doubled 2026-12-21, U4; from 00:00 UTC; the line
`doc_per_day = N` of `/etc/awb/paths.conf` sets another count, at most 5000, without a restart). Of
`raw.githubusercontent.com` only the pages under `/opentelekomcloud-docs/` are read. Each fetch writes one
line to `<vault>/log/doc-YYYY-MM.tsv`: time, project, host, path, size and status, never page content. The page itself
runs no content check (B-089): a sample password or a name of a public page is shown as written; only a control character
is refused. The work rules
say to quote such a page with its source and date and never to state it from memory when it can be fetched. A host
off the list is refused with one line that tells the session to leave one owner item in OPEN.md under the owner
heading, `Steering: allow documentation host HOST (vendor, why)`, instead of asking. `rules/allow-domains.txt` now
also lists the official documentation hosts of Red Hat, Ubuntu, Cisco, Broadcom, VMware, NVIDIA and TCP
(`docs.otc.t-systems.com`, `docs-beta.otc.t-systems.com`); no forum, blog or Q&A site. Development adds the official
documentation host of a vendor, a project or a standards body that a project session was refused without asking the
owner (his word 2026-12-21, U4); a forum, blog, community site, mirror, download host, package registry, API endpoint,
search site or customer host stays off. The rule stands at the head of `rules/allow-domains.txt`.

## Test tenants and keys

A working session never sees a key. The key service (`awb keys serve`, a systemd service of the owner) holds the
keys and secrets of every test tenant in memory and signs the calls the sessions send it. The owner keeps them in
the password store (`pass`), one folder per tenant alias:

| entry | what it is | what it allows |
|---|---|---|
| `awb/tenant/<alias>/ak`, `sk` | the read key, best an IAM user with a read-only role | GET and HEAD |
| `awb/tenant/<alias>/lab/ak`, `lab/sk` | the lab key | every method; a write needs the code of an active project |
| `awb/tenant/<alias>/secret/<name>` | a login or a password | fills a password field of a request, never shown; on a customer tenant only the `user_data_text` of its keyed helper, only in write mode |
| `awb/tenant/<alias>/write/ak`, `write/sk` (or `write/login/...`) | the write credential of a customer tenant; without it write mode uses `ak`, `sk` or `login/...` above | every method, only in write mode (`awb tenant mode`) |
| `awb/tenant/<alias>/helper/ak`, `helper/sk` | the helper key of a customer tenant: a separate IAM user of the customer with OBS read and write on named buckets | signs no call; only filled into the user data of a keyed server of a lab run, only in write mode |

The lab key signs a write (POST, PUT, PATCH, DELETE) only when the `lab_writes = METHOD service path[,...]` line in
`keys.conf` names it: method, service and path are one triple, a `{name}` segment stands for exactly one segment
(never a prefix) and the query keys are the ones after `?` (`PUT obs /{name}?policy`; none without `?`). Any other
write is refused with one fixed line that names the service and never the path. Without the line the lab key signs
no write; with the old `service:path-prefix` line the unlock goes on, reads work and it signs no write until the new
line is in (one line in the journal and in `awb keys unlock` says so). `awb keys unlock` prints the count of
triples. `awb keys lab-writes --from-recipes` prints the line for
every write of the recipes in `recipes/` and of the recheck watch, so the owner can paste it (each `${name}` becomes
`{name}`).

A new tenant needs its admin login in the store once; one command does the rest (the read group and user, the
key, the register, the key service and the first snapshot) and a second run changes nothing:

```bash
pass insert awb/admin/test-1/domain     # and user, password
awb tenant setup test-1 [--domain-id ID] [--lab-key | --lab-user] [--alerts]
awb keys unlock                  # after every start of the service
```

With `--lab-user` the group awb-lab also holds the custom policy `awb-lab-notify` on the region's project:
`smn:topic:publish`, `smn:topic:list` and `cts:notification:list`, nothing else. The key service sends every mail
to the owner with the lab key of `bucket_tenant` (the daily list, the build runner, the weekly channel test) and
checks the subscriptions and the CTS alert with it. Without the policy SMN answers 403 (SMN.00308) and no mail goes
out. A second run says `policy awb-lab-notify: present`; a policy widened in the console is set back to these three
actions.

After changing a lab tenant's admin password, run `awb tenant password ALIAS` in your own terminal.
The alias must be enabled by `lab_admin` in keys.conf and loaded in the running key service. The command asks
for the new password hidden, replaces `awb/admin/ALIAS/password` through standard input to pass, and reloads
only that alias. It then asks `test with one login now? [y/N]`; only yes makes one login with the loaded value.
This updates the stored login after a password change in the tenant. If loading fails, the new store entry stays
and the command points to `awb keys unlock` without offering a login.

`awb keys status` in the owner's terminal compares each store file's modification time with the time captured
when its value was loaded. It marks `store newer than loaded` per field handle, without decrypting or logging in;
a successful password command leaves that alias clean. Missing files and unknown load times are shown explicitly.
A lab run receiving HTTP 401 stops with `the stored login may be stale: awb keys status` and makes no second try.

Without `--domain-id` setup takes the domain of the admin token and names it (the first 6 characters of its id).
A tenant connected before setup existed keeps its read key: setup finds the user of that key with the admin login,
puts it into awb-read (`read key: its user adopted into awb-read`) instead of making a new user and key, then takes
a snapshot and the cost estimate. It deletes nothing.

By hand the same is `pass insert awb/tenant/test-1/ak` and `sk`, then `awb tenant add test-1 --keys
pass:awb/tenant/test-1 --region eu-de`.

A tenant of a customer or partner where nothing may change is a read-only tenant. It holds a read key or only a
console login, which you put into pass yourself; the key service then allows GET and HEAD alone there, for every
role and caller, and only a project you granted it reaches it:

```bash
pass insert awb/tenant/cust-1/login/domain   # and user, password (or awb/tenant/cust-1/ak and sk)
awb tenant add-readonly cust-1 --domain-id ID --login   # asks account, user and password when pass lacks them
awb tenant grant cust-1 tcp-xxxx
awb cloud call GET ecs "/v1/{project_id}/cloudservers" --tenant cust-1     # in that project's session
awb tenant projects cust-1                                                 # the projects it can read there
awb cloud call GET ecs "/v1/{project_id}/cloudservers" --tenant cust-1 --scope eu-de_lab
```

A read-only tenant reads eu-de and eu-nl unless `--region` names others; `awb tenant regions ALIAS --region eu-de
--region eu-nl` changes the regions of one that is registered without asking for its login again (an old keys.conf
line of one region still works). `--scope` names a region project or a sub-project (eu-de_<suffix>) by name or id:
the key service checks it against GET /v3/auth/projects (the tenant's domain, one of its regions), takes a token
for that project and calls the endpoints of its region. `awb tenant projects ALIAS` lists them, GET only.
`{domain_id}` in the path or in a query value (`awb cloud call GET iam "/v3/domains/{domain_id}/..."`, `--query
domain_id={domain_id}`) is filled with the domain id the tenant was registered with; on a test tenant it is the
account IAM names for its key, and a call whose account is not known is refused before it is sent.

In a terminal `awb tenant add-readonly ALIAS --domain-id ID --login` asks for what pass lacks (account name, user, password; the password is hidden and never echoed or logged), writes the entries under `awb/tenant/ALIAS/login/` itself, registers the tenant, makes one test GET through the key service before any grant and says what failed (403: no programmatic access; 401: password wrong or change pending; MFA needed). It ends with a short text for the customer's admin in German and English: a read-only role, "Programmatic access" ticked, no access key, login protection by virtual MFA off. With the entries in pass already, or without a terminal, it works as before.

For a login the key service takes a token from IAM, keeps it in memory only and renews it before it expires. A
login with MFA is refused with one line: ask for a read-only AK/SK. `awb cloud tenants` shows the kind and whether
a key or a login reads it, never a value. `awb tenant revoke` and `awb tenant remove` take it back.

A customer tenant stays read-only until the customer gives you a written OK to work in it directly. Then you put a
write credential of the customer into pass beside the read one and switch the tenant to write in your own terminal
(task TW):

```bash
pass insert awb/tenant/cust-1/write/ak       # and write/sk (or write/login/domain, user, password)
awb tenant mode cust-1 write --note "mail OK of 2026-11-02"
awb tenant mode cust-1 readonly              # back, at once
```

A tenant registered with an ordinary key or login of the customer's admin needs no second credential: with nothing
under `write/` write mode uses the registered one (`awb/tenant/cust-1/ak` and `sk`, or `login/domain`, `user` and
`password`, as the readonly line names it), so a tenant and grants made before task TW get write mode with `awb
tenant mode cust-1 write` alone. The command checks the entries by name only; a partial write credential, or a write
key and a write login both, is refused with one line that names what is missing. It prints which credential write
mode uses (the write one or the registered one) by the names of its entries, never a value. A registered login takes
its tokens as the read path does. It keeps the day and the note in the `tenant_write` line of keys.conf and runs `awb keys unlock`, so the
mode travels to the key service like every other setting; a tenant the line does not name is read-only. In write
mode the key service signs every method for the projects granted the tenant, with the write credential: `awb cloud
call` (a write names an active project, any bucket of the customer for OBS, IAM only in a lab run) and a
lab run (`awb lab run start --tenant cust-1`, `labclient.call`, `awb lab obs`) with the same run log, never a key in
it. The session holds no key and gets no lease. The end of a run on a customer tenant deletes only what the run made:
a PUT or PATCH outside OBS records nothing and the delete of a server keeps its elastic IP and its data disks. The
switch back takes effect at once in the running key service: it forgets the write credential, refuses the next write
and aborts an open lab obs job of the tenant with the reason in its state. `awb owner status` lists every tenant in
write mode with its day and note for as long as it stays there; there is no expiry. `awb tenant list` shows the mode
of each customer tenant. The command is refused for the work user and in an assistant session.

The key service signs a call to `obs` the OBS way (`Authorization: OBS AK:SIGNATURE`, the code of `awb/obs.py`): the
path is `/BUCKET[/KEY]`, the bucket is reached by its own host and `GET /` lists the buckets. Every other service is
signed the way of the API gateway (SDK-HMAC-SHA256). An OBS call never reaches the two exchange buckets (they are
`awb xchg`'s) and an OBS write or read of a session reaches only a bucket named after its project (`tcp-xxxx-...`); the list of the buckets and the tags of a bucket (the sweep) stay open, and the owner's own calls are not limited. The code and
message of an OBS error, which comes in XML, are read like those of a JSON error. An OBS list in XML comes whole as
data: `GET /` gives the buckets (name, creation date, location when given), `GET /BUCKET` the keys of one page and
`GET /BUCKET?tagging` the tags. An answer that declares a DOCTYPE or an entity is never parsed. Any other answer that is not JSON is cut to its first 300 bytes; the command says so
with the size of the whole answer. An answer is read up to 16 MiB, a larger one is cut the same way. `awb cloud sweep --buckets` adds the OBS buckets of the region to the sweep
under the rules of the other types (untagged, expired or not in RESOURCES.md), with one call per bucket for its tags.

A request body may name a secret only as the whole value of a password field, `{"admin_pass": "{{secret:NAME}}"}`.
Two names are reserved for every tenant and role, `{{secret:obs-ak}}` and `{{secret:obs-sk}}`: the service fills them with
the key the call itself uses (the lab key of a test tenant) and only into a script the service renders itself: a POST
on ECS `cloudservers` (v1 and v1.1) names it in `server.user_data_script`, `{"name": "diskreader", "params":
{"bucket": ..., "region": ..., "volume": ..., "files": ...}}` (the reader of `awb/tcp/diskreader.py`, the only script
so far). Each parameter must match its pattern, the bucket must be one of the project (`<code>-...`) and the region the
one of the call. The service renders the script, fills the two names, base64-encodes the text into `server.user_data`
and sends it; the log line of that call says "user data with the tenant key". The service never fills a text the
caller wrote: `server.user_data_text` (sent as base64 `user_data`) takes no reference, a `user_data` that carries one
of the two names, plain or in base64, is refused and so are the names anywhere else (findings F1 and F2 of the
attacker review of 2026-11-26). An answer never carries the user data of a server (`user_data`,
`OS-EXT-SRV-ATTR:user_data`), so a session cannot read the script back with the key in it; a lab run (`lab_call`)
fills the same two names with the lab key of the tenant (the helper key of a customer tenant, below) and shows a note
of the length of the data in its place. A leased key reads servers past the service, so a lease of a tenant (the lease
operation of the key service, the temporary key of Terraform and `awb cloud lease-check`) is refused while a server
made this way may still be there: the service notes each such create and asks the platform at the lease whether it is
gone (404 or `DELETED`). The answer comes back with every key and secret of the tenant taken out, also in base64 and JSON form. Every call is
logged on the owner's side without its path or body.

### A customer bucket by its token

A customer bucket may carry the customer's name in its own name (a backup bucket of tcp-bytg on its customer tenant).
Such a name is a registered name everywhere: a paste with it is refused and a session may not write it. Since the
owner's word of 2026-11-30 the owner registers it once, in his own terminal, with the real name on standard input:
`awb register bucket CUST-XXXX backup -`. The token `<bucket:CUST-XXXX:backup>` stands for it from then on. A session
writes the token in a path, a query or a body of `awb cloud call`, of a lab call or lab run and of `awb lab obs put`,
`get` or `link`; the key service fills the real name when the project of the call belongs to that customer and refuses
the token for every other project (it never reaches the platform). Every answer of the service and every line it writes
into a run log (`notes/lab-runs/*.log`) carries the token, never the name. The real name lives in the vault
(`handles.tsv`) and in the memory of the vault daemon and the key service; the service reads it again at most once a
minute, so a new handle works within a minute.

### The helper key of a customer tenant

A helper server on a customer tenant (for example one that reads the customer's backup bucket in an isolated subnet)
needs a key in its user data. The main write key of the customer never goes there: instance metadata can be read
from the server. Since the owner's word of 2026-11-30 a keyed server create (`server.user_data_script` in a lab run,
`awb lab run start --tenant cust-1`, then `lab_call POST ecs /v1/{project_id}/cloudservers`) on a customer tenant in
write mode is served only when the tenant holds a helper key, and the two names are filled with that key. Without it
the create is refused with one line that names this step. `awb cloud call` refuses user data on every tenant and names
the lab run path. The guards of every keyed server stay: the hold of the server and its system disk while it lives,
no `keep` past the run, a name it is followed by, and the helper key masked in every answer of the run, plain, in
base64 and in JSON form, like the lab key. The key service holds the helper key only while the tenant is in write
mode; `awb cloud tenants` lists the role `helper`, never a value.

A helper of a customer tenant may also run its own script (the owner's word of 2026-11-30): in the same lab run, on a
customer tenant in write mode that holds a helper key, `server.user_data_text` may carry `{{secret:obs-ak}}` and
`{{secret:obs-sk}}`. The service fills them with the helper key only, never the write key, base64-encodes the text into
`server.user_data` and treats the server as a keyed server: the fields of a keyed server only (no key pair, metadata,
public IP or data volume at create; attach a volume afterwards), a public image, a name, the hold while it lives, no
`keep` and the masking above. Any other reference in the text is refused. Without a helper key, on `awb cloud call`
and on a test tenant the two names in a text stay refused: a test tenant gets the key only in a script of the service.
A text without the two names goes out unfilled as before.

The body of a keyed server create (one with `user_data_script` or `user_data_text`) may carry these fields of
`server` and no other (`KEYED_SERVER_FIELDS` in `awb/tcp/keys.py`); any other field is refused with one line that
lists the allowed ones:

<!-- keyed-server-fields -->
- `name` (required, a text: the service follows the server by it), `imageRef` (a public image), `flavorRef`,
  `vpcid`, `availability_zone`
- `nics`: a list of rows with `subnet_id` and optionally `ip_address`
- `security_groups`: a list of rows with `id`
- `root_volume`: `volumetype` and `size`
- `adminPass`: only `{{random:password}}`, the drawn password nobody knows
- `count`: only 1
- `server_tags` and `tags` (the service sets the neutral tags of a customer tenant itself)
- the user data itself: `user_data_script` or `user_data_text`
<!-- /keyed-server-fields -->

So no `key_name`, `metadata`, `personality`, `publicip`, `data_volumes` or `extendparam` at create. A data volume
is created on its own and attached after the server is ACTIVE (`POST /v1/{project_id}/cloudservers/ID/attachvolume`).

The same text may also name a secret of that customer tenant as `{{secret:NAME}}` (pass
`awb/tenant/cust-1/secret/NAME`, for example the encryption password of a backup the helper restores; the owner's word
of 2026-11-30). The service fills it there and nowhere else: a secret of a customer tenant fills no password field of
any request. A name the tenant does not hold is refused, and so is a value with a line break. The key service holds
the secrets of a customer tenant only while the tenant is in write mode. Every secret of the tenant is masked, plain,
in base64 and in JSON form, in every answer of every call of the run (the console output of the helper and the end of
the run included), so the run log the client writes from those answers never holds it either. A test tenant keeps the
rule above: a secret fills a password field only, never user data.

The owner creates the helper user in the customer tenant himself, in the IAM console of the customer's account:

1. A user group (for example `migr-helper`, never a name with the tool or a project code) with one custom policy, scope global services (OBS is a global service in
   IAM). The policy gives read and write (with multipart upload) on the buckets the helper uses and nothing else:

   ```json
   {
     "Version": "1.1",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": ["obs:bucket:HeadBucket", "obs:bucket:ListBucket",
                    "obs:bucket:ListBucketMultipartUploads"],
         "Resource": ["obs:*:*:bucket:BUCKET-A", "obs:*:*:bucket:BUCKET-B"]
       },
       {
         "Effect": "Allow",
         "Action": ["obs:object:GetObject", "obs:object:PutObject", "obs:object:DeleteObject",
                    "obs:object:AbortMultipartUpload", "obs:object:ListMultipartUploadParts"],
         "Resource": ["obs:*:*:object:BUCKET-A/*", "obs:*:*:object:BUCKET-B/*"]
       }
     ]
   }
   ```

2. A user (for example `migr-helper`, never a name with the tool or a project code) with programmatic access only (no console login), in that group and no other.
3. One access key of that user. Then, as ubuntu in his own terminal:

```bash
pass insert awb/tenant/cust-1/helper/ak       # and helper/sk, the secret key
awb keys unlock
```

The helper key reaches only the buckets its policy names; the write key of the customer never leaves the key service.
The role is just a pair: the key service does not check what the IAM user may do, so the owner may register another
key of the tenant under it (pass entries as above). To take it back, delete
the access key in the customer's IAM, `pass rm -r awb/tenant/cust-1/helper` and `awb keys unlock`.

`awb tenant snapshot` records what runs on each tenant every day, so that `awb tenant at test-1 2026-09-30` tells
what ran on a given day and `awb tenant project tcp-xxxx` what a project created. Calls keep a pause between them and
wait when the API gateway says so (HTTP 429).

`awb tenant billed` pulls real billed costs from Financial Dashboard API v2 into the shared tenant cache.
The owner stores a Grafana service account token at `pass awb/fd/ALIAS` and runs the first pull with a
contract-scoped token: its first row pins the contract per alias. Other contracts are dropped and counted.
As ubuntu, schedule `awb tenant billed` daily after 03:30 UTC in ubuntu's cron, for example
`45 3 * * * /usr/local/bin/awb tenant billed` on a host whose cron timezone is UTC. The first three days of a
month also refresh the previous month. `awb tenant billed --hourly` pulls today and yesterday in Europe/Berlin
and retains at most 62 days. `--month YYYY-MM` or `--hourly --date YYYY-MM-DD` selects a historical period.
`awb cost billed [--tenant ALIAS] [--month YYYY-MM] [--project CODE] [--json]` reads only those caches.
Project totals include live and deleted resource ids in RESOURCES.md plus resources tagged in the latest
snapshot; the rest is one excluded total. `awb cost billed --resource ID --date YYYY-MM-DD --from 17:55 --to 18:05`
shows hourly product intervals, quantities, amounts and missing rows, including attached disks known at pull time.
Use `--project CODE --hourly` for every project resource. Times are Europe/Berlin; ambiguous clock-change times
are refused. Compute quantities determine runtime to the nearest second. GB and pc rows cover an hourly slot;
window amounts and quantities are prorated within each row. Missing rows are unknown usage, not proof of a stop:
the hourly dashboard is about 1.5 hours behind and daily rows arrive after the nightly run. Pull time is shown as
cache age; the API can reuse a daily response for one hour. Decimal money is rounded only for reports and the
month total is the sum of its rounded days. Cache files have mode 664 and contain no row names or tags.

`awb tenant cost` tells where the money on the test tenants goes: it prices the latest snapshot of each tenant with
one fetch of the live price API per region, PAYG and 730 hours a month (a stopped server counts its disks only, an
item without a price record is listed as no price and left out of the total, which says so), sums it per tenant,
kind and project and lists the top items and the waste (disks of stopped servers, disks not attached, elastic IPs
not bound). `awb tenant cost note test-1/ecs-3 "kept by the owner: an old-world project to move"` keeps an item out
of the waste. A tenant whose read key cannot list a kind is named as unknown, never priced as empty. The snapshot
runs the estimate after it and the console gets it as `cost` of GET /api/tenants.

Every create a project sends through the key service (`awb cloud call --role lab`, a recipe, a script of a lab run)
carries the tag `awb-project` with the project code. A service whose create body takes tags gets it there (ECS,
EVS, ELB, CCE nodes and the others in awb/tcp/projecttags.py); a VPC, a subnet and an elastic IP get one tag call right
after the create, and so does an ECS of the native API (`/v2.1/{project_id}/servers`, the ECS tag call). Any other
create passes and lands as one line in `<shared>/tenants/untagged-YYYY-MM.tsv`; the answer says `project tag
inline|after|untagged`. A lab run is stricter: a create whose body carries `awb-project` of another project is
refused, and so is an ECS create whose body cannot take the tag (no `{"server": {...}}`); nothing is sent. `awb tenant tags [ALIAS]` lists the servers, disks and elastic IPs
per project tag from the latest snapshot, the creates without the tag this month and the quotas now (ECS limits and
VPC quotas, read with the read key), each at 80 % marked near and at 100 % full.

On a customer tenant (a tenant the owner granted a project, in write mode) nothing shows the tool or a project code
(the owner's word of 2026-11-30). A create there, from a lab run or from `awb cloud call`, gets the tags
`purpose=migration` and `expiry=<ISO date>` instead: the `expiry` (or `awb-expiry`) date the body carries when it is
today or later, else today plus 14 days. Every `awb-*` tag in the tag field of the body is taken out, in the older ECS
field `server.tags` too. A create whose body still holds `awb` or a project code (tcp-xxxx, hcs-xxxx) anywhere else (a
name, a description, a metadata or tag value) is refused before it is sent, and so is an OBS bucket made or an object
written under such a name; the user data of a server is not read. Names there are neutral, `migr-helper`,
`migr-kit-2`. A bucket that is there already (one made before this rule) keeps taking objects with neutral names. The
project of a resource there is the one project the tenant is granted to and the records of the lab run: the snapshot
and the sweep give a resource with `purpose=migration` to that project. A test tenant keeps `awb-project` and
`awb-expiry` and its names as before.

To move the objects of such an old bucket to a neutral one in a lab run: make the new bucket (`PUT /migr-kit-2`), copy
each object (`PUT /migr-kit-2/KEY` with the header `x-obs-copy-source: /OLD/KEY`), delete each old object and then the
old bucket (`DELETE /OLD/KEY`, `DELETE /OLD`; a bucket listed live in RESOURCES.md needs `delete_listed=True`), and
end the run with `awb lab run end --keep migr-kit-2`. Without `--keep` the end deletes the new bucket the run made, with
what it holds; `keep` on a single call stays a lab tenant's only.

### A Veeam backup to a customer tenant (migrate-veeam)

`awb lab migrate-veeam` holds the procedure that moved a VM from a Veeam backup into a customer tenant in write mode
(tcp-bytg, 2026-11-30). It is a recipe of its own, not a JSON file under `recipes/`: the JSON recipes tear down
everything within two hours on a test tenant, while this one keeps the target on a customer tenant.

```bash
awb lab migrate-veeam plan --vm app-01 --backup "<bucket:CUST-XXXX:backup>/jobs/app-01/" --password veeam-enc --flavor s3.xlarge.2
awb lab migrate-veeam check --tenant cust-1          # step 1, reads only
awb lab migrate-veeam run --vm app-01 --backup "<bucket:CUST-XXXX:backup>/jobs/app-01/" --password veeam-enc \
    --flavor s3.xlarge.2 --kit "<bucket:CUST-XXXX:kit>" --helper-script notes/helper.sh --helper-image ID --analysis-only
awb lab migrate-veeam run ... --target-image ID      # the whole run once the boot mode is known
```

The parameters of a VM: `--vm` a short label, `--backup` the bucket (its token when the name is registered) and the
object prefix of the backup, `--password` the name of the tenant secret with the encryption password (never the
password), `--flavor` the target flavor (the deny list of `recipes/DENY.txt` holds) and `--boot bios|uefi` (left out,
the analysis of phase 1 decides). `plan` lists the fourteen steps; `check` runs step 1 alone; `run` runs them all in
one lab run and writes one line per step, `step 6 helper: ok in 2 min 10 s; ...` or `refused: step 9 target after
4 s: REASON`. A refusal stops the steps; the volumes of the target go back to it and the run end always follows.

Step 1 reads, with the read key, before any create: the VPC `migr-vpc` and its subnet `migr-subnet` by name, no
peering, no NAT gateway, no EIP into the subnet, only the local route in each route table and no VPC route, the group
`migr-target-sg` without any rule and the group `migr-helper-sg` with exactly the standing egress rules (TCP 80, 443
and 53 and UDP 53 to 100.125.0.0/16, TCP 80 to 169.254.169.254/32) and no ingress rule. A list that answers with more
pages is refused rather than read in part. Step 1 also refuses a VPC that lists routes, a subnet with DHCP off and a
subnet without DNS servers (the helper would never resolve the OBS endpoint). Step 2 reads the kit bucket (something
under `kit/`), refuses a report folder that already holds objects of the protocol (an earlier run of the same VM) and,
in `awb lab migrate-veeam run`, any server or volume named `migr-vm-<vm>`, `migr-helper-<vm>` or after them (a target
or helper an earlier run left). Step 3 checks write mode, the helper key and the password secret by name. Steps 1 to 3
only read: a refusal there costs nothing.

The kit bucket (the owner's word of 2026-11-30, D1): the owner registers one bucket per customer tenant in his own
terminal, `awb tenant kit cust-1 BUCKET` (the name or its token; `awb tenant kit cust-1 --remove`, `awb tenant kit`
lists them). `awb lab obs put FILE obs://BUCKET/kit/NAME --kit --tenant cust-1` and `get --kit` then reach its `kit/`
and `reports/` without a lab run, in write mode only; the job belongs to no run, its log is
`notes/lab-runs/kit-cust-1.log` and nothing deletes the object. Any other key, a fetch or a link is refused. A lab
obs job of a run on the kit bucket is refused (use `--kit`), and a lab call of a run reaches it with GET and HEAD only:
no object delete, no bucket, policy or ACL call.

The target (D3): a run on a customer tenant may keep only a server named `migr-vm-<label>` from a public image (IMS
visibility public), with no user data, key pair, injected file, metadata or public IP, in the group `migr-target-sg`
alone, and the volumes named after it (`migr-vm-<label>-...`, new and empty). The service records such a create as a
target, so `keep` at the create or `awb lab run keep` later holds for it and for nothing else; a keyed server is never
kept.

The egress of the helper (D2): the helper reaches the platform services only. The run sends a cloud-config before
the helper script that switches off the boot steps of the image that wait on the internet (`--no-boot-trim` leaves
it out). When the owner decides that a run needs the internet (a package the helper image lacks), the run takes his
words: `--egress-owner-word "..." [--egress-minutes N]` (default 10, so the waits of the defaults fit 105 minutes) opens TCP 80, 443 and UDP 123 to 0.0.0.0/0 on
`migr-helper-sg` for that run, waits for `reports/<vm>/boot.json` and deletes the rules before phase 1. The key
service refuses such a rule on `migr-helper-sg` without his words (`owner_word` of `labclient.call`), keeps the words
in the run record and the call log, and deletes the rule itself when the window (1 to 60 minutes) is over; the run
end and the end of a keyed run delete it too. Step 1 of the next run refuses while such a rule stands.

The helper protocol: the helper script (the project's own file, `--helper-script`, its `#!` line first) carries the
places `${vm}`, `${kit}`, `${bucket}`, `${prefix}` and optionally `${region}`, `${password}` (filled as
`{{secret:NAME}}`) and `${run}`, and reads OBS with `{{secret:obs-ak}}` and `{{secret:obs-sk}}`. With `${run}` its
report folder is `reports/<vm>/${run}/` (the run fills a label like `run-20261202-140000`), so the reports and
triggers of an earlier run of the VM are never taken for this run's; without it the folder is `reports/<vm>/` and a
run refuses at step 2 while that folder holds a protocol object. Under its report folder of the kit bucket it writes `boot.json`
when booted, waits for `go/phase1.txt`, writes `phase1.json` (the analysis: `windows`, `edition`, `language`, `boot`,
`virtio`, `format`, `system_gb`, `data_disks_gb` and `domain`) or `phase1.failed`, waits for `go/phase2.txt` (JSON with
the volume ids of the system and data disks of the target, attached to it) and writes `phase2.json` or
`phase2.failed`. The run prints the analysis (the domain only as joined or not) and the last console lines of the
helper on a refusal; the body of a report never goes into the run log. A run with a keyed helper ends by itself
after the keyed run budget of its tenant (S5): 115 minutes, 720 on bytg-key (the owner's word of 2026-12-15). The run
checks before it starts that its waits fit (`--phase1-minutes`, `--phase2-minutes`) and no wait runs past the budget
less 10 minutes (105 or 710) after the run start, so the run gives the target its volumes back and ends itself
first. The helper data volume is `--helper-disk-gb` (default 300) of `--helper-disk-type` (default SAS; GPSSD or SSD
move a large backup faster), the target's volumes are `--target-disk-type` (default SAS). The first live run, step by
step: `docs/migrate-veeam-first-run.md`.

### Windows lab machines (WL)

Your own Windows laptop serves as a lab (Hyper-V, an evaluation VM of Windows Server, no customer data). Part 1 is
the bookkeeping on your side: which machines exist and when a project may use one. Part 2 prints the scripts that
connect the laptop to the host and take it off again. Part 3 gives a project session its commands there. Part 4 is
the lab broker, which holds the key and is the one way to the laptop.

The lab is for tests with a Windows machine, that is for a Windows migration. A project spawned with Windows and a
migration in its tags or goal (the tags `windows` and `migration`, or the words of the goal) gets one sentence about
the lab machines in its CLAUDE.md. Every other project may use them on your word but is never offered them: its
CLAUDE.md names no winlab and the work rules say "winlab: only for a Windows migration test; do not offer it
otherwise."

```bash
awb winlab add lab-1 --port 2201 --fingerprint SHA256:... --no-customer-data
awb winlab open lab-1 --minutes 60 --project tcp-xxxx
awb winlab open lab-1 --until 18:30 --project tcp-xxxx   # the same project again: extends its open window to 18:30 German time
awb winlab extend lab-1 --minutes 120        # the open window now ends 120 minutes from now (never earlier than it did)
awb winlab close lab-1                       # before its end
awb winlab remove lab-1
awb winlab list                              # machines, their window, its end (in a project session: the windows open for it, from the broker)
```

A machine has a name, a loopback port (1024 to 65535), the pinned fingerprint of its host key (`SHA256:` and 43
base64 characters, as `ssh-keygen -l` prints it), the day of its registration and your statement that it holds no
customer data; add refuses a machine without `--no-customer-data`. A window gives one project one machine for 1 to
1440 minutes and ends by itself at its end. A machine has at most one open window. `open` for the project that
holds it extends that window: the new end is now plus `--minutes`, or `--until HH:MM` (German time, Europe/Berlin, today, or
tomorrow when that time has passed), never earlier than the end it had. The window of another project is still refused until you close it. An hour before the end the
project session is told once at its next prompt, with the open command to ask you for, and `awb owner status`
shows the window as "ends in N min" with `awb winlab open NAME --minutes 60 --project CODE`. The registry is `winlab.json`
beside keys.conf, mode 600. add, open, close and remove are refused for the work user; add and remove
are refused in an assistant session too, while open and close run there (UX10); list is for
anyone. The later parts ask `winlab.allowed(NAME, CODE)`, which returns the machine or refuses with one
line: an unregistered machine, no window, an expired window or another project. `awb owner status` lists every open
window with its project, its end and `awb winlab close NAME`, and every registered machine that is online (its
tunnel answers on its loopback port). `--account NAME` on add names the laptop's account when bootstrap made another
one than `awblab`.

Part 2 connects the laptop to the host. You print a setup script on the host, copy it to the laptop and run it there
once as administrator, sitting at the laptop; the removal script takes everything away again.

```bash
awb winlab bootstrap lab-1 --host-key host.pub --port 2201 > setup.ps1     # tunnel: awb-winlab@ the winlab_host line
awb winlab remove lab-1 > remove.ps1         # forgets lab-1; --script-only keeps it registered
```

The tunnel target is the DNS name of the Workbench host, never an address: `--tunnel awb-winlab@HOST`, or without
it the line `winlab_host = HOST` of `/etc/awb/paths.conf`; an address is refused, because it stays in the laptop's
task after the host moves (on 2026-12-09 a laptop dialled the retired elastic IP of the old host).

On the laptop: `powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1`. It installs the OpenSSH server
and lets it listen on 127.0.0.1 port 22 only (stopped before its first start, the listen addresses read back after
it), creates a local account (`awblab` unless `--account` names another) in Administrators and Hyper-V Administrators with a random
password nobody keeps, writes the key of `--host-key` to `%ProgramData%\ssh\administrators_authorized_keys`
(inheritance off, Administrators and SYSTEM) and allows key logon only. It generates the laptop's own tunnel key and
the visible scheduled task `awb-winlab-tunnel`: from boot on it holds `ssh -N -R 127.0.0.1:PORT:127.0.0.1:22
USER@HOST` (ServerAliveInterval 30, ServerAliveCountMax 3, ExitOnForwardFailure yes, the host's server key of
`--server-key` pinned) and starts it again 30 seconds after it ends. Every step checks its own result and stops with
one line naming the step. At the end it prints the fingerprint for `awb winlab add` and the tunnel public key with
the line for the tunnel account's authorized_keys on the host. A machine already registered needs no `--port`.
Everything lives under the name awb-winlab; `%ProgramData%\awb-winlab\state.txt` records what was there before, so
`remove.ps1` removes the task, the service (or puts back the OpenSSH server as it was), the keys, the account and its
profile folder and `%ProgramData%\awb-winlab`. It removes nothing setup did not make.

Part 3 is the session side. A project session that holds the open window of a machine runs commands, long jobs and
file transfers there; each command asks `winlab.allowed(NAME, CODE)` first.

```bash
awb winlab run lab-1 -- Get-VM                    # prints the output; exit 3 when the command failed there
awb winlab run lab-1 --vm lab-vm -- hostname      # inside the VM, with PowerShell Direct
awb winlab start lab-1 -- .\build-lab.ps1         # a long job; prints its id wl-<date>-<time>-xxxx
awb winlab status JOB                             # running, ended with exit code N, stopped, lost, machine offline
awb winlab log JOB                                # the new part of its log
awb winlab wait JOB [--timeout 3600]               # blocks (asks after 2 s, 4 s, up to 60 s) and prints the end state
awb winlab stop JOB
awb winlab put winlab-out/setup-lab.ps1 C:\lab\setup-lab.ps1
awb winlab put winlab-out/setup-lab.ps1 C:\lab\setup-lab.ps1 --overwrite   # replaces the file there
awb winlab get C:\lab\export.csv results/export.csv --overwrite            # replaces results/export.csv
awb winlab get C:\lab\export.csv results/export.csv
awb winlab get C:\lab\disk.vhdx results/disk.vhdx           # an image, a program, a backup: the same get, no check
awb winlab get C:\lab\disk.vhdx results/disk.vhdx --recheck   # the SHA-256 compare and the publication of a kept part, no transfer
```

A refusal sends nothing. A command goes out only after three guards: it is not empty, it has no `{{secret:NAME}}`
reference (nothing is filled in for a lab machine) and nothing in it names the machine's own state (`awb-winlab`, the
ssh keys). No name check and no secret check runs on a command, a put or a get (the owner's word of 2026-11-25: WinLab
is used only from his lab laptop and only with images downloaded from the internet, so no customer data can be there;
the checks of the main work laptop, `awb intake`, `awb doc fetch` and the exit check of the push, stay). A VM guest password never passes through the session:
`--vm VM` names the VM and the laptop reads the credential from `%ProgramData%\awb-winlab\vm\<VM>.txt`, which you
write there yourself (first line the user, second the password; the command refuses a file anyone but
Administrators and SYSTEM may read). The CLIXML progress records of powershell.exe are stripped, the output lands
by the rules of `awb paste --own` and the command, its output, every job and every transfer go into
`notes/winlab/` of the project. A job is a scheduled task of the laptop's account with its log on the laptop, so it
goes on while the tunnel is down: status then says machine offline and running again once the tunnel is back.

When a machine is offline (every command answers "the connection to the lab machine dropped", the broker log says
"does not answer on its port PORT: its tunnel is down"), look on the host in this order: a listener on
127.0.0.1:PORT (`sudo ss -tlnp`), a login of the tunnel user in the journal (`journalctl | grep 'sshd.*awb-winlab'`),
then fail2ban and nftables for the laptop's public address. No login at all means the laptop never reaches the host:
its `tunnel.log` and its `ssh.exe` state (SynSent) show where it dials. After a move of the host (2026-12-09) the
laptop's `%ProgramData%\awb-winlab\tunnel.ps1` still named the old address and its `known_hosts` the old host:
rewrite both for the host's DNS name and its new ed25519 host key and start the task awb-winlab-tunnel again, or run
setup.ps1 of `awb winlab bootstrap` again (it now names the host by its DNS name, so the next move needs neither).
status, log, wait and stop keep working for a job that started inside a window after the window ended; a new
command, put and get do not. A command with no Format or Out command gets `| Out-String -Width 200` after it
(several statements go in a script block first), so a bare `Get-VM` prints its table. Output over 2000 lines is
printed as the first 1000 and the last 1000 lines with one line that says how many were cut; the log of the project
keeps all of it. A VM whose credential file is missing gives one plain line. put and get never replace a file unless
you give `--overwrite` (get replaces it only once the SHA-256 matched). A run, a transfer and a job record their start
and their end time.
put takes files of the project's `winlab-out/` only and sends them as they are; get writes into
the project, never into `input/`. Both go in chunks, resume when you run the same command again after a break,
compare the SHA-256 of both sides at the end and never overwrite a file. They are built for 12 GB; a large file
belongs in a folder git ignores. Disk images (.vhdx, .vhd, .qcow2, .vmdk, .img, .iso, .raw, .ova in any case) and
the `.awb-part` of a transfer are ignored in every project by its `.git/info/exclude` (spawn and `awb projects sync`).
A received file is published once its SHA-256 matches the one of the machine; a part that does not match is deleted.
A complete transfer is never deleted for a SHA-256 the machine did not give: a SIGTERM or SIGHUP after the transfer
(a tool call that ran out of time) ends the get with one state line ("kept unpublished as FILE.awb-part ...
--recheck compares it without a transfer"), a get killed outright leaves its file under the private name its record
names; the next get or `awb winlab get WINPATH FILE --recheck` gives it its part name back, compares its SHA-256
with the one the get recorded and publishes it, without a transfer and without an open window; a part changed since
the get is deleted. A machine that gave no SHA-256 keeps the part for the same get again, without a transfer.
A large image is published right after the SHA-256 compare: no request goes to a check and no progress line is
printed. A get or put writes a start (events kind `transfer`, id `MACHINE@PID`) when it begins and an end with its
outcome (`ok`, `red` or `stopped`): "Running now" of `awb owner status` shows it and `sudo awb deploy` refuses while
it runs (see "Deploy" in [operations.md](operations.md#deploy)). A transfer that is killed outright leaves its start; once its process is gone the deploy calls
it stale and goes on.

Part 4 is the lab broker (`awb winlab serve`, `awb/tcp/winbroker.py`), the same pattern as the key service: a
project session never holds a key. Root runs it under its unit (the seal part of the steering session: the system
user `awb-winlab` without a shell that the laptop's tunnel logs on to, the sshd Match block that lets it forward its
ports and nothing else, the unit and the nftables rule that keeps the work user off the ports). It holds the host's
private key for the lab machines (`/etc/awb/winlab/id_ed25519`, mode 600; give its `.pub` to `bootstrap --host-key`)
and serves the session commands on `/run/awb-winlab/broker.sock`. Before every call it checks, from your registry
(`AWB_KEYS_CONF` of the unit), the key token of the session's project folder, the machine, the window and its end,
and then the laptop's host key: ssh-keyscan reads it on the port, only the key with the pinned fingerprint goes into
the broker's own known_hosts and ssh connects with `StrictHostKeyChecking=yes` against it alone. No window, an
expired window, another project, an unregistered machine and a host key that does not match the pin are refused
with one line each, and nothing is sent. Each call is one ssh connection to the laptop's account; powershell.exe
reads the script from its standard input. The bytes of a put go with sftp (the same key, known_hosts and options)
to `PART.awb-chunk` next to the part, as `/C:/dir/file`; then one ssh run checks the offset, appends that file to the
part once and deletes it. Windows sshd stops passing standard input to powershell.exe after about 2 KB, so no data
goes that way. A get still comes back on standard output. A session on a sealed host reads no registry of
its own, so its window check and the machine of a put or get come from the broker too. Without the broker's socket
the commands refuse with "no transport".

The broker is also where the exit check of WinLab runs (F5, `awb/winlabexit.py`; your word of 2026-11-28, "журнал и
проверка"). A lab laptop has the public internet, so what a session sends there leaves the host. The text of every
run, the path of every put, get and stat and the first 8 MiB of a put are checked like a public exit (a registered
name, a secret, a private key, a token; an id is free) and refused with one line that names the class, never the
text. A put is judged by its bytes alone: a UTF-16 text is decoded first, a binary put and what lies after 8 MiB are
not read, the content of a get is never checked. The journal of the unit (`journalctl -u awb-winlab`) and the file
`/var/lib/awb-winlab/sent.log` (root only) show what went out: a line `out` with the length and the SHA-256 of each
run text, the size, the SHA-256 and `exit=checked`, `opaque` or `large` of each chunk and the SHA-256 of the whole
file at the end of a put; a refused call is a line `tried` with its length alone and the refusal. You do not have to
read either: `awb owner status` prints one line per machine and project (commands, puts, bytes, bytes not read,
refusals of the last 7 days) and the owner page shows the same under "Lab sends" with the last refusals. A payload
that is encoded, packed or padded past 8 MiB is not stopped by this check.

For that there is the egress rule (F5 variant C1, your word of 2026-11-28). `setup.ps1` puts one outbound block rule
of Windows Defender Firewall on the SID of the lab account (`awb-winlab-egress`, every profile, every remote
address, no allow exception), turns on the success audit of firewall rule changes and proves the rule with a task
that runs as the account and must not reach the internet while your own window does. Every command and job of a
session runs as that account, so a session has no route out of the laptop, whatever the file holds. Your own
account, the tunnel (SYSTEM), sshd, Windows Update and the lab VMs keep their network. A session can no longer
download on the laptop: a file from the internet comes by `awb lab obs fetch` and then `awb winlab put`, a file
behind a login is your own download. The rule is a latch, not a wall: the lab account is an administrator and can
delete the rule, start a task as SYSTEM or send through a VM guest. So `awb winlab open` and `close` read the rule
through the broker and print `lab-1 egress rule: on`, `MISSING` (a warning) or `CHANGED since setup`, which refuses
the next open until `setup.ps1` ran on the laptop again; `awb owner status` and the owner page show the same, and
the command that removed the rule is in the file of what went out with its hash and time.

A lab machine that may hold customer data needs more than this latch: the lab work inside a guest VM that has no
network at all (variant C3 of the design: an internal switch, no NAT, the session an administrator of the guest
only). That is not built. Until it is, `awb winlab add` takes a machine only with `--no-customer-data`.
