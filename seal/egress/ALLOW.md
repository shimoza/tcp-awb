# The allow list of the work user

What the work user (`awb`, every working session, the console data and the project creation service)
may reach on the network. `awb egress load` (root) reads the rows in backticks from this file, resolves the host
names and puts their addresses into the sets of `work-egress.nft`. Every other new connection of the work user is
counted by class and, in the mode enforce, refused. Measured on 2026-10-11 on the sealed host; how is at the end.

A row here is a development commit. A host one project needs for a while is no row: the owner grants it with
`awb egress allow HOST --project CODE --until DATE --why TEXT` (at most 30 days, `awb/egressgrant.py`) and the load
adds it to the allowed set until its last day.

## Allowed: a new connection on tcp 443 passes

| destination | port | set | why |
|---|---|---|---|
| `api.anthropic.com` | `tcp 443` | `allow` | the model API of every session; the client also checks a WebFetch domain and fetches its feature flags here. Seen on every sample of the work user |
| `claude.ai` | `tcp 443` | `allow` | the client's account login (the work user signs in with a claude.ai account) |
| `platform.claude.com` | `tcp 443` | `allow` | the client's token exchange and refresh, also for claude.ai accounts (the nightly run renews the login) |
| `downloads.claude.ai` | `tcp 443` | `allow` | the nightly `claude update` of the work user (`awb-work-update.timer` 01:35 UTC, a root owned timer in place of its crontab since F2 G3): the client is the native install, its version check and download go here |
| `http-intake.logs.us5.datadoghq.com` | `tcp 443` | `allow` | the client's operational telemetry, on by default and not switched off in the work user's settings. Seen on the first sample |
| `browser-intake-us5-datadoghq.com` | `tcp 443` | `allow` | the client's error reports, same switch as the telemetry |
| `calculator.otc-service.com` | `tcp 443` | `allow` | the public price API of T Cloud Public: `awb price` and the skill tcp-price run in the sessions, no key |
| `status.otc-service.com` | `tcp 443` | `allow` | the public status dashboard of T Cloud Public: `awb platform-status pull` (`awb-platform-status.service`, every 15 minutes as the work user) reads `/v2/events` and `/v2/components` for the board, GET only, no key |

Allowed without a row, because they never leave the host:

- loopback (`lo`): the resolver `127.0.0.53` (the work user's only DNS), the console data and every other
  local service. The tunnel's fence keeps its own user off loopback; the work user keeps it.
- Unix sockets, which nftables does not see: the name check (`/run/awb/check.sock`), the key service
  (`/run/awb-keys/cloud.sock`), the console sockets of the web side.
- the established packets of a connection the allow rules accepted (they carry the conntrack mark `0xa0b001`), so an
  allowed connection goes on. An established packet without the mark (a connection opened outside the list while
  the filter counted or an answer of a listener of the work user to an inbound connection) passes uncounted in the
  mode count and is refused in the mode enforce. `sudo awb egress enforce` deletes the conntrack entries of the work
  user's connections outside the list (mark `0xa0b002`) when `conntrack` is installed; without it their packets are
  refused all the same until the entries time out.

## Watched: counted in a class of their own, never allowed

| destination | port | set | why |
|---|---|---|---|
| `iam.eu-de.otc.t-systems.com` | `any` | `tcp_api` | the TCP API: the work user reaches it through the key service only |
| `ecs.eu-de.otc.t-systems.com` | `any` | `tcp_api` | as above |
| `evs.eu-de.otc.t-systems.com` | `any` | `tcp_api` | as above |
| `vpc.eu-de.otc.t-systems.com` | `any` | `tcp_api` | as above |
| `elb.eu-de.otc.t-systems.com` | `any` | `tcp_api` | as above |
| `nat.eu-de.otc.t-systems.com` | `any` | `tcp_api` | as above |
| `dns.eu-de.otc.t-systems.com` | `any` | `tcp_api` | as above |
| `ims.eu-de.otc.t-systems.com` | `any` | `tcp_api` | as above |
| `obs.eu-de.otc.t-systems.com` | `any` | `tcp_api` | the buckets, as above (a bucket name resolves to the same addresses) |
| `iam.eu-nl.otc.t-systems.com` | `any` | `tcp_api` | the second region, as above |
| `ecs.eu-nl.otc.t-systems.com` | `any` | `tcp_api` | as above |
| `obs.eu-nl.otc.t-systems.com` | `any` | `tcp_api` | as above |
| `100.125.0.0/16` | `any` | `tcp_api` | the service network the eu-de API names resolve to from this host (measured), with the cloud's resolvers and NTP |
| `github.com` | `any` | `github` | the client refreshes its plugin marketplace from here; no project of the work user has a remote, so nothing pushes |
| `api.github.com` | `any` | `github` | as above |
| `codeload.github.com` | `any` | `github` | as above |
| `raw.githubusercontent.com` | `any` | `github` | the client's changelog feed after an update |
| `objects.githubusercontent.com` | `any` | `github` | as above |

The TCP API and the buckets are not on the allow list. The work user reaches a test tenant only through the key
service (`/run/awb-keys/cloud.sock`), which runs as the owner (`User=@OWNER@` in `seal/awb-keyd.service`), so its
connections carry the owner's uid and never enter the chain of the work user. `seal/verify.sh` proves it on the host
(the key service's process runs under another uid, and a planted connection of the owner's uid leaves the counters
alone); `tests/test_egress.py` proves it on the rendered rules (the base chain sends the work user's uid alone into
the chain work). One path is open by design: the key service's op `lease` hands a session a temporary key of a
granted project for at most 60 minutes (Variant B of `presentations/console-security/DESIGN-terraform.md`). Used
from the work user's uid, that key counts as `tcp_api` and is refused in the mode enforce. No command of the
Workbench uses a lease from a session. Terraform of a lab run does not run as the work user: it runs as the
Terraform uid of its own table (section The Terraform uid).

## The Ask uid

The Ask page and the project chat run as the Ask user (`ask_user` of `/etc/awb/paths.conf`, `awb-ask` without the
line). Its connections enter the chain `ask` of a table of its own, `inet awb_egress_ask` (`ask-egress.nft`), and no other
chain; the owner's uid and the work user's table are not touched by it. The list of the Ask uid is separate from the list above: an address that only the work
user's list names does not pass in the chain `ask`. The same holds the other way round.

| destination | port | set | why |
|---|---|---|---|
| `api.anthropic.com` | `tcp 443` | `ask` | the model endpoint of the Ask page and the project chat (`API_URL` of `awb/tcp/ask.py`) |
| `calculator.otc-service.com` | `tcp 443` | `ask` | the public price API of T Cloud Public, the price host (`awb price`), no key |

Allowed without a row: loopback, which carries the host's resolver `127.0.0.53`, so DNS to the host's resolver passes.
A new connection on `tcp 443` to the set `ask` passes with the conntrack mark `0xa0b003`; its established packets pass
with that mark alone, like the work user's.

Every other new connection of the Ask uid is counted under counters of its own and then goes to the chain
`ask_refused` (mark `0xa0b004`), which accepts it in the mode count and refuses it in the mode enforce. The mode is the
line `ask_mode` of the host file (count without the line), set with `sudo awb egress --ask-mode count|enforce`. It
does not depend on the mode of the work user. First match wins:

| counter | what |
|---|---|
| `ask_allowed` | a new connection to the set `ask` (shown, never counted as outside) |
| `ask_dns` | port 53 to any address but loopback: a resolver other than the host's own |
| `ask_web` | tcp 80 and 443, udp 443, to a host not in the set `ask` |
| `ask_other` | the rest |

`awb egress status` shows these counts as a block of their own. They never stop `sudo awb egress enforce` of the work
user. The limits below hold for the Ask uid too: an allowed host is a way out. DNS through the resolver stays open.

## The Terraform uid

`awb lab run terraform` runs Terraform as the Terraform user (`tf_user` of `/etc/awb/paths.conf`, `awb-tf`), in a
transient unit the work user starts through one fixed sudoers line (`awb/labtfexec.py`, dev ask 2026-12-09-tcp-bqxi-7).
Its connections enter the chain `tf` of a table of its own, `inet awb_egress_tf` (`tf-egress.nft`), loaded only when
the host file has the line and the user exists. The table has no mode: it always refuses what its list does not name.
DNS to the host's resolver on loopback passes and no other loopback port. A new connection on `tcp 443` to the set
`tf` passes with the conntrack mark `0xa0b005` (counter `tf_allowed`); every other one is counted (`tf_refused`) and
refused. The work user's uid stays in its own chain: these hosts count as `tcp_api` there and never pass.

The list follows the types a plan may make: `iam`, the service of each type of `labtf.TF_DELETES` and the service a data
source of `labtf.TF_DATA_SERVICES` reads (a test holds them equal). A host for a service with no such type is
not on it.

| destination | port | set | why |
|---|---|---|---|
| `iam.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | the provider's login and project lookup, IAM groups, role assignments and agencies |
| `ecs.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | servers and key pairs |
| `evs.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | volumes |
| `cce.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | CCE clusters and node pools |
| `vpc.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | VPCs, subnets, security groups, elastic IPs, route tables, peerings |
| `nat.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | NAT gateways and SNAT rules |
| `elb.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | load balancers |
| `dns.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | DNS zones |
| `er.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | the Enterprise Router |
| `kms.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | KMS keys |
| `cts.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | the CTS tracker |
| `obs.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | buckets (a bucket name resolves to the same addresses) |
| `vpn.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | the enterprise VPN |
| `eps.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | enterprise projects |
| `lts.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | LTS groups |
| `smn.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | SMN topics |
| `functiongraph.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | FunctionGraph functions and triggers |
| `rms.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | Config (RMS): policy assignments and the resource recorder |
| `ims.eu-de.otc.t-systems.com` | `tcp 443` | `tf` | the image lookup of the provider (data source opentelekomcloud_images_image_v2); nothing is written there |

## The classes of a connection outside the list

First match wins, in this order. `awb egress status` shows the counts of the last 24 hours per class.

| class | what |
|---|---|
| `probe` | 192.0.2.0/24 and 2001:db8::/32 (documentation blocks): the planted connection of `seal/verify.sh`; never stops `enforce` |
| `metadata` | 169.254.0.0/16 and fe80::/10: the cloud's metadata service and other link-local addresses |
| `dns` | port 53 to any address but loopback: a resolver other than the host's own |
| `ntp` | udp 123: the host's time comes from systemd-timesyncd under its own user, never from the work user |
| `tcp_api` | the watched TCP API rows above |
| `github` | the watched GitHub rows above |
| `ssh` | tcp 22 |
| `mail` | tcp 25, 465 and 587 |
| `web` | tcp 80 and 443, udp 443: WebFetch, curl, pip, npm and every web host not listed |
| `other_tcp`, `other_udp`, `icmp`, `other` | the rest |

## Not on the list, and why

- `registry.npmjs.org`: the client of the work user is the native install (`claude update` goes to
  `downloads.claude.ai`); no session installs npm packages, plugins or `npx` servers.
- `storage.googleapis.com`: the native updater of versions before 2.1.116 and the install counts of `/plugin`; the work
  user runs 2.1.296 and has no plugin.
- `mcp-proxy.anthropic.com`: the connectors of the account, denied to the work user (`mcp__*`). It resolves to the
  address of `api.anthropic.com` today, so it passes with it (see the limits).
- `code.claude.com`: the client's documentation lookups; optional. Counted as `web`.
- the owner's bucket, the exchange buckets and the mirrors of the documentation: reached by the owner and the key
  service, never by the work user.
- the documentation hosts of `rules/allow-domains.txt` (`learn.microsoft.com`, the LLM Hub hosts and the rest): a
  session could send data out to any of them, so none is opened. A session reads a page with `awb doc fetch URL`:
  the key service (the owner's uid) fetches it by GET with the op `doc_get` of the call socket, https only, the host
  exactly a line of the file, no query string, redirects only to listed hosts, at most 5 MB of text, 60 fetches a
  minute and 1000 a day per project, one line per fetch in `<vault>/log/doc-YYYY-MM.tsv` (awb/tcp/doc.py). What a
  session can still send out that way is the path of a URL (at most 300 URL-safe characters) to a listed host.

## How it was measured

- `ss -tunape` once and then every 2 seconds for 40 minutes (11:23 to 12:03 UTC) on 2026-10-11, the peers of uid `awb`
  and `awb-ask`: `api.anthropic.com` on every sample and `http-intake.logs.us5.datadoghq.com` on the first one;
  nothing else, no UDP but the resolver on loopback. The mode count is the longer measurement.
- The client's own list of the hosts it needs (code.claude.com/docs/en/network-config, read on 2026-10-11) against the
  work user's install: native, version 2.1.296, no plugin installed, the official marketplace known, `autoUpdates` off.
- The crontab of the work user: `claude update` at 01:35 and the commit of the knowledge base at 01:40 (no remote).
  Since F2 G3 both run from root owned timers as the work user (`seal/work-jobs/`) and the work user has no crontab.
- The projects of the work user: no git remote. The units that run as the work user (`awb-console-data`,
  `awb-project-create`): loopback and Unix sockets only.
- `/etc/resolv.conf`: the stub `127.0.0.53`. The time: systemd-timesyncd.

## Limits

- An allowed host is a way out. `api.anthropic.com` takes uploads under any account's key, the Datadog intake takes
  any text, and every Anthropic host that shares the address of `api.anthropic.com` passes with it. The filter bounds
  the ways out to a short list; it does not close them.
- DNS through the host's resolver stays open: a session can encode data in names it looks up.
- The filter sees the output alone. A packet from outside still reaches a listener of the work user (and, with SYN
  cookies under a flood, a handshake can complete since the SYN-ACK then carries no socket); in enforce nothing the
  listener sends back leaves the host. An input rule cannot tell the work user's listener from another before the
  socket lookup, so there is none.
- The sets hold addresses, not names. A listed host that moves to an address it never gave before is counted as
  `web` until the next refresh (5 minutes); addresses seen in the last 7 days stay in the set.
- A boot loads the table before the logins and the units of the work user; when that load fails the work user is not
  filtered until the next run of the timer, and `seal/verify.sh` and `awb seal check` say so.
