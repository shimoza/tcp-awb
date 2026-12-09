# The web side

The web console reaches the Workbench through one gateway. Its handlers live in `awb/tcp/web/`, its contract in
`docs/api/openapi.yaml` (`awb api check`). This folder holds the systemd templates that run them from
`/opt/tcp-awb`, the code that `setup.sh` installs. `setup.sh` does not install these units: the switch from the
copies in `/opt/awb-web` is a step of its own, done once, by the owner.

| unit | user | what it runs | listens on |
|---|---|---|---|
| `awb-web.service` | `awb-web` | `awb/tcp/web/gateway.py`: sign-in, sessions, the checks of every request | the two sockets below and no TCP port |
| `awb-web.socket` | root, group of the tunnel's user, 0660 | the front door: the gateway accepts a peer only when its uid is the tunnel's user (`SO_PEERCRED`) | `@FRONT_SOCKET@` (folder root 0750, same group) |
| `awb-web-status.socket` | root, 0666 | GET /health and nothing else, for `awb web status`, the publish code and the deploy | `/run/awb-web-status.sock` |
| `awb-owner-actions.socket` and `.service` | `awb-owner`, no network | `awb.tcp.web.owner_actions`: GET /api/owner/state, ui-runs and intake from the status file alone; it answers the gateway's uid only | `/run/awb-owner.sock` (root, group awb-web, 0660) |
| `awb-owner-status.service` and `.timer` | the owner, group awb-owner | `awb owner status --write` every minute: the codes-only status file; the deploy never restarts it, the timer runs the new code | `/var/lib/awb-owner-status/status.json` (0640) |
| `awb-web-publish.socket` and `.service` | root | `awb web publish --from-socket --newest`: one connection, one run id from owner-actions, one answer line; the page is read and checked as the owner and stays root owned (D-PUBLISH) | `/run/awb-web-publish.sock` (root, group awb-owner, 0660) |
| `tunnel/cloudflared.conf` | the tunnel's user | cloudflared's drop-in `cloudflared.service.d/50-awb-fence.conf`: its own user, root copies the token into its runtime folder (0700) and loads the fence first, metrics pinned to 127.0.0.1:20241 | |
| `tunnel/tunnel-fence.nft` | root | `/etc/awb/tunnel-fence.nft`: the tunnel's user opens no new loopback TCP connection but the resolver (53); nobody else reaches its metrics port | |
| `awb-console-data.service` | `awb` | `awb.tcp.web.projects_api`: the projects, read only | 127.0.0.1:8182 |
| `awb-console-tenants.service` | `awb-console` | `awb.tcp.web.tenant_api`: the test tenants, read only; the key service lets this user alone read without a project (F2) | 127.0.0.1:8183 for the reader view |
| `awb-console-tenants.socket` | root, group awb-web, 0660 | the owner view of the same service, GET /api/owner/tenants with the IAM domain names; it answers the gateway's uid alone | `/run/awb-owner-tenants.sock` |
| `awb-project-create.socket` and `.service` | `awb` | `awb.tcp.web.create_api projects`: new projects | `/run/awb-project-create.sock` |
| `awb-customers.socket` and `.service` | the owner | `awb.tcp.web.create_api customers`: new customers, the register | `/run/awb-customers.sock` |
| `awb-materials.socket` and `.service` | the owner | `awb.tcp.web.materials_api`: copy-only imports from the buckets, read through the key service, and the wipe review of the owner page (`awb/tcp/web/wipe_review.py`: the waiting rows, the value of one row for one answer, the decision with one run of the calibration pack in a child process); no network of its own | `/run/awb-materials.sock` |
| `awb-ask.service.d/95-project-chat.conf` | `awb-ask` | `awb.tcp.web.chat_service`: the project chat and the Ask page | 127.0.0.1:8181 |

Owner, work user and chat stay separate processes, each with its own user and only its own rights. The sockets
belong to `awb-web`, so only the gateway reaches them.

## Placeholders

| placeholder | value |
|---|---|
| `@OWNER@` | the owner user (`owner` of `/etc/awb/paths.conf`) |
| `@DOMAIN@` | the host name of the site, without scheme |
| `@VAULT@` | `vault` of `/etc/awb/paths.conf` |
| `@SHARED@` | `shared` of `/etc/awb/paths.conf` |
| `@WORK_HOME@` | the home folder of the work user |
| `@OWNER_HOST@` | `owner_host` of `/etc/awb/paths.conf`: the host name of the owner level, set once with `sudo awb web host HOST` |
| `@FRONT_SOCKET@` | `front_socket` of `/etc/awb/paths.conf` (default `/run/awb-web/front.sock`) |
| `@FRONT_DIR@` | the folder of the front socket |
| `@CLOUDFLARED_USER@` | `cloudflared_user` of `/etc/awb/paths.conf` (default `cloudflared`), a system user `install.sh` makes once |

A missing `owner_host`, `front_socket` or `cloudflared_user` stops `install.sh` before anything changes, so a deploy
never renders a unit without them (RT-04). `seal/setup.sh` keeps the three when it writes the host file again.

## The switch (production stays on `/opt/awb-web` until the owner runs it)

1. `sudo seal/setup.sh` installs the committed code into `/opt/tcp-awb/releases/<commit>` (`git archive HEAD`)
   and points `/opt/tcp-awb/src` at it.
2. Publish the reviewed page of the console to `/srv/awb-web/index.html`, the old one kept as
   `index.html.before-switch`.
3. `sudo seal/web/install.sh --domain <host name of the site>`, first with `--dry-run`. It creates the system user
   `awb-console` once, renders every template with the values of `/etc/awb/paths.conf`, keeps every unit it replaces
   as `<unit>.before-switch`, retires `awb-ask.service.d/90-awb-web.conf` and restarts the key service and the web
   units.
4. As the owner: `awb keys unlock`. The restarted key service holds no key until then.
5. Check: every unit is active, the console signs in, the projects, the tenants and the create form (Query, Project)
   load.

To go back: `sudo seal/web/install.sh --rollback`, and `sudo awb web publish --rollback index.html.before-switch`.

A new page of the console goes live with `sudo awb web publish --from-queue ID` (or `FILE`): checked, the old page
kept as `index.html.before-ID`. `awb web status` shows the page, the last backup and the gateway.

The logins of the console live in `/etc/awb-web/users.json` (`sudo awb web user add LOGIN [--level owner]`, `reset`,
`remove`, F4 and T9). A reader entry may carry a project list (`sudo awb web user projects LOGIN CODE...`, the key
`projects`, G10 of the threat model): the gateway answers a route of any other project with 404 and cuts the other
codes out of `/api/projects` and `/api/board`; an empty or missing list opens every project, as before the list, and
an entry whose list is not a list of codes stays out until it is fixed. A project created from a reader's request
(`/var/lib/awb-web/project-requests.json`, `sudo awb web requests`, docs/console.md) joins that login's list without
a change of `users.json`. Until that file exists the single login of `auth.json` works. On the main host a login waits
15 minutes after 5 failures within 15 minutes, doubled for each further series up to 24 hours; 30 failures within an
hour pause every sign-in there. An owner entry is a login like any other on the main host, so its name answers
exactly like an unknown one; the owner host has its own sign-in, which is never locked: each failure moves the next
try of that name from that address 1, 2, 4 ... 60 seconds ahead, so a stranger delays only his own address, and a
wrong code after the right password does the same for the name from every address (whoever holds the password
guesses at most 60 codes an hour; `sudo awb web user reset` ends it). A try inside a delay moves nothing. One address (the /64 of an IPv6 address) gets 8 failures a minute and one sign-in
at a time; the failure is counted before the PBKDF2 runs, for the address and for the login, so tries sent at once
from many addresses stop at the fifth. A sign-in waits up to 3 seconds for one of four PBKDF2 slots and answers "busy" (503, not
counted) when none came free; at most 64 requests without a session are open at once; a login form is taken once;
a login keeps at most 5 sessions and a full table of 128 refuses a new one. The gateway logs every attempt (time,
login, result) to `/var/lib/awb-web/signin.log`; a try refused without a PBKDF2 (limited, cooldown, delayed) writes
the first line of its address and minute, and the rest of that minute goes out as one line with a `count`. The
waits also live in `/var/lib/awb-web/waits.json`, written on every change, so a restart keeps them even when the
log rotated them out; `sudo awb web status` reads both.

## The owner host (T9 step 2)

The gateway serves a second host name, `owner_host`, with its own exact Origin: the sign-in there takes an owner
entry's password and a TOTP code, the cookie `__Host-awb-owner` is Strict, without Max-Age, ends after 15 idle
minutes and after one hour, and GET / is `awb/tcp/web/owner.html` of the release. The main host is the same site, so
a Strict cookie still goes with a request its page makes: the owner host refuses with 403 every request whose
`Sec-Fetch-Site` is there and not `same-origin` or `none`, GETs too. The tenant view with the IAM domain names comes
from the owner socket of the tenant service, never from its TCP port. On the main host the owner routes,
the customers, the customer and project operations, POST /api/projects and every materials route answer 404. In the
Cloudflare dashboard the owner host needs its DNS name and one ingress line to the front socket.

Publish (T9 step 3): the owner page offers the newest PASS run of the UI queue; the gateway checks the session, its
CSRF and a fresh TOTP code, owner-actions checks the code again against `/etc/awb/owner-publish.json` (its own copy,
written by `sudo awb web user add|reset|remove` for an owner entry, awb-owner 600) and hands the run id alone to
the root unit. A rollback stays `sudo awb web publish --rollback` in the terminal.

## The front door (T9 step 1)

The gateway takes the site on the front socket only. Only the tunnel's own user may open it: the socket is root's
with that user's group, and the gateway checks the peer's uid before it reads a byte. cloudflared runs as that user
(the drop-in of `tunnel/`); before it starts, root loads the fence, so that user opens no new loopback TCP
connection and a changed ingress reaches nothing but the front socket. `install.sh` restarts cloudflared when the
drop-in or the fence changed.

The front socket is the only way in. Every ingress rule of the tunnel (the site, the `/ask` path and the owner host)
points at `unix:<front_socket>`, the gateway opens no TCP listener and the fence lets the tunnel's user reach no
loopback port but the resolver. The gateway takes `CF-Connecting-IP` only from a listener whose one peer is the
tunnel's user, so no local process chooses its address key (finding 12 of the review of 2026-10-10). The gateway's
`--ports` remains for the tests alone; no installed file uses it.

After the switch `--domain` may be left out: the script reads the host name from the installed `awb-web.service`.
`sudo awb deploy` runs `releases/<commit>/seal/web/install.sh --only UNIT...` from the release it extracted, once an
installed web unit points at `/opt/tcp-awb`: the script renders every template as before and restarts the named
units only, in its own order.

The web adapters in `/opt/awb-web` keep working against a newer `/opt/tcp-awb` until the switch: the private
names they call (`register._check`, `projects._known_tags`, `projects._locked`, `obs._text`, `obs._child`,
`obs._local`, `obs.Client._sign`, `obs.Client._url`, `sweep._tags`) stay as aliases of the public ones. After the
switch these aliases can go.
