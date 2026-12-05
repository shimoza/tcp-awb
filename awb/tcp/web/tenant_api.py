"""Bounded read-only tenant inventory through the existing key-service socket.

It runs as its own service and system user (awb-console, F2): the key service lets that user alone read the test
tenants without a project. GET /api/tenants (the reader view) behind the gateway on 127.0.0.1:8183; GET
/api/owner/tenants (with the IAM domain names) only on the owner socket `--owner-socket` (root, group awb-web, 0660,
from systemd), which answers the gateway's uid alone (finding 14 of the review of 2026-10-10)."""
# Moved from the web adapters of 2026-10-02 into the repository on 2026-10-04, behaviour unchanged (tests/test_web_*.py).

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import os
import pwd
import re
import socket
import socketserver
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from awb import codes, config, handover, tenantname
from awb.tcp import keys, labadmin, tenants, sweep

SOURCES = (
 ('ecs','ecs','/v1/{project_id}/cloudservers/detail','servers','offset',{}),
 ('evs','evs','/v2/{project_id}/cloudvolumes/detail','volumes','offset',{}),
 ('eip','vpc','/v1/{project_id}/publicips','publicips','marker',{}),
 ('vpc','vpc','/v1/{project_id}/vpcs','vpcs','marker',{}),
 ('ims','ims','/v2/cloudimages','images','marker',{'__imagetype':'private'}),
)
CACHE = Path('/var/lib/awb-console-data/tenants.json')
COST_FILE = 'cost.json'
TTL = 300
MIN_REFRESH = 30

class InventoryError(Exception):
    pass


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def call(alias,region,service,path,query=None):
    try:
        reply = keys.request(keys.call_socket(), {'op':'call','tenant':alias,'role':'read','method':'GET',
                   'service':service,'path':path,'region':region,'query':query or {}}, timeout=70)
    except (keys.KeysError,OSError):
        raise InventoryError('The read connection is unavailable.') from None
    if not reply.get('ok') or not 200 <= (reply.get('status') or 0) < 300:
        status=reply.get('status')
        raise InventoryError('Read access unavailable'+(f' (HTTP {status}).' if isinstance(status,int) and status else '.'))
    if not isinstance(reply.get('data'),dict):
        raise InventoryError('The service returned no readable inventory.')
    return reply['data']


def listing(alias,region,source,caller=call):
    kind,service,path,key,paging,extra=source
    query={**extra,'limit':'100'};result=[];seen=set()
    for page_number in range(50):
        data=caller(alias,region,service,path,query)
        page=data.get(key)
        if not isinstance(page,list) or any(not isinstance(row,dict) or not isinstance(row.get('id'),str) for row in page):
            raise InventoryError('The service returned an incomplete inventory.')
        ids={row['id'] for row in page}
        if len(ids)!=len(page) or ids & seen:
            raise InventoryError('Inventory pagination repeated a resource.')
        result.extend(page);seen.update(ids)
        if len(page)<100:
            total=data.get('count')
            if isinstance(total,int) and total>len(result):
                raise InventoryError('The inventory is incomplete.')
            return result
        query=dict(query)
        query['offset' if paging=='offset' else 'marker']=str(len(result)) if paging=='offset' else page[-1]['id']
    raise InventoryError('The inventory exceeds the supported page limit.')


def safe_value(value,pattern,default=''):
    value=str(value or '')
    return value if re.fullmatch(pattern,value) else default


def project_tag(raw):
    tags=sweep.tags(raw.get('tags') or (raw.get('metadata') or {}).get('tags'))
    return safe_value(tags.get('awb-project'),codes.TCP_PROJECT_WIDE)


def project_from_name(raw):
    # Only an explicit AWB code is retained. Other resource names are not returned.
    matches=re.findall(r'(?<![a-z0-9])'+codes.TCP_PROJECT_WIDE+r'(?![a-z0-9])',str(raw.get('name') or ''))
    return matches[0] if len(set(matches))==1 else ''


def positive_number(value):
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and 0<=value<=10**9 else None


def item(alias,region,kind,raw):
    handle=kind+'-'+hashlib.sha256((alias+'\0'+region+'\0'+raw['id']).encode()).hexdigest()[:8]
    state=safe_value(raw.get('status'),r'[A-Za-z0-9 _-]{1,40}','Unknown')
    size='';amount=None
    if kind=='ecs':
        flavor=raw.get('flavor') or {}
        size=safe_value(flavor.get('id') or flavor.get('name'),r'[a-zA-Z0-9._-]{1,70}') if isinstance(flavor,dict) else ''
    elif kind=='evs':
        amount=positive_number(raw.get('size'));size=f'{amount:g} GiB' if amount is not None else ''
    elif kind=='eip':
        amount=positive_number(raw.get('bandwidth_size'));size=f'{amount:g} Mbit/s' if amount is not None else ''
    elif kind=='ims':
        amount=positive_number(raw.get('min_disk'));size=f'{amount:g} GiB minimum disk' if amount is not None else ''
    tags=sweep.tags(raw.get('tags') or (raw.get('metadata') or {}).get('tags'))
    project=project_tag(raw);name_project=project_from_name(raw)
    created=raw.get('created') or raw.get('created_at') or ''
    try:created=dt.datetime.fromisoformat(created.replace('Z','+00:00')).isoformat(timespec='seconds')
    except (ValueError,TypeError,AttributeError):created=None
    return {'handle':handle,'kind':kind,'region':region,'state':state,'size':size,'amount':amount,
            'project':project or name_project,'project_source':'tag' if project else 'name' if name_project else None,
            'expiry':safe_value(tags.get('awb-expiry'),r'\d{4}-\d{2}-\d{2}'),'created':created}


def key_roles(alias):
    """The key roles the key service holds for a tenant (names only, op tenants), [] when it cannot say."""
    try:
        reply=keys.request(keys.call_socket(),{'op':'tenants'},timeout=10)
    except Exception:
        return []
    t=(reply.get('tenants') or {}).get(alias) if reply.get('ok') else None
    roles=t.get('roles') if isinstance(t,dict) else None
    return [r for r in roles if isinstance(r,str)] if isinstance(roles,list) else []


def shared_of(roles):
    """The shared lab buckets a tenant carries, by the key roles it holds: never a key, only names (the SQL Server
    tests of awb tenant sqlserver, dev ask 2026-11-28-tcp-j5sy-1)."""
    from awb.tcp import sqlbackup
    if sqlbackup.FILL_ROLE not in roles:
        return []
    return [{'bucket':sqlbackup.BUCKET,'role':sqlbackup.FILL_ROLE,'user':'awb-sqlserver',
             'use':'SQL Server backup tests (recipe sql-backup-obs), one prefix per project, objects expire after 14 days'}]


def collect_tenant(tenant,caller=call,roles=key_roles):
    result={'alias':tenant.alias,'regions':list(tenant.regions),'domain_name':None,'domain_status':'unavailable',
            'scope':'accessible','scope_label':'All resources visible to the connected account',
            'ownership_verified':False,'collected_at':None,'coverage':[],'resources':[],'errors':[]}
    try:
        # Full IAM domain names were explicitly requested by the workspace owner.
        # Do not infer them from aliases, IDs or API hostnames.
        data=caller(tenant.alias,tenant.regions[0],'iam','/v3/auth/domains')
        domains=data.get('domains')
        if not isinstance(domains,list) or len(domains)!=1:
            raise InventoryError('A single IAM domain could not be identified.')
        name=domains[0].get('name','')
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,252}',name):
            raise InventoryError('The IAM domain name could not be displayed.')
        result.update(domain_name=name,domain_status='available')
    except (InventoryError,IndexError):
        result['errors'].append('The full IAM domain name is unavailable.')
    for region in tenant.regions:
        for source in SOURCES:
            kind=source[0]
            try:
                rows=listing(tenant.alias,region,source,caller)
                result['resources'].extend(item(tenant.alias,region,kind,row) for row in rows)
                result['coverage'].append({'region':region,'kind':kind,'status':'complete','count':len(rows)})
            except InventoryError as e:
                result['coverage'].append({'region':region,'kind':kind,'status':'unavailable','count':None,'error':str(e)})
    result['collected_at']=stamp()
    result['shared']=shared_of(roles(tenant.alias))
    resources=result['resources']
    def count(kind,predicate=lambda r:True):
        relevant=[c for c in result['coverage'] if c['kind']==kind]
        if not relevant or any(c['status']!='complete' for c in relevant):return None
        return sum(r['kind']==kind and predicate(r) for r in resources)
    result['counts']={s[0]:count(s[0]) for s in SOURCES}
    result['counts']['running']=count('ecs',lambda r:r['state'].upper()=='ACTIVE')
    result['counts']['stopped']=count('ecs',lambda r:r['state'].upper()=='SHUTOFF')
    result['counts']['attached_disks']=count('evs',lambda r:r['state'].lower()=='in-use')
    result['counts']['disk_gib']=sum(r['amount'] for r in resources if r['kind']=='evs') if result['counts']['evs'] is not None and all(r['amount'] is not None for r in resources if r['kind']=='evs') else None
    result['status']='complete' if all(c['status']=='complete' for c in result['coverage']) else 'partial'
    return result


def read_cost(path=None):
    """The monthly estimate the owner's awb tenant cost keeps in cost.json of the shared tenants folder, None when
    there is none or it cannot be read (B-048)."""
    try:
        path=Path(path) if path else tenants.root(config.paths())/COST_FILE
        cost=json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return None
    return cost if isinstance(cost,dict) else None


class Inventory:
    def __init__(self,cache=CACHE,loader=None,collector=collect_tenant,cost=None):
        self.cache=Path(cache);self.loader=loader or (lambda:tenants.load(config.paths()));self.collector=collector
        self.cost=cost
        self.lock=threading.Lock();self.refreshing=False;self.last_attempt=0;self.error='';self.data=None
        try:
            saved=json.loads(self.cache.read_text())
            if isinstance(saved,dict) and isinstance(saved.get('tenants'),list):self.data=saved
        except (OSError,ValueError):pass
    def get(self,refresh=False):
        registered=self.loader();aliases={t.alias for t in registered}
        with self.lock:
            stale=not self.data or time.time()-self.data.get('timestamp',0)>TTL
            if not self.refreshing and (refresh or stale) and time.monotonic()-self.last_attempt>=MIN_REFRESH:
                self.refreshing=True;self.last_attempt=time.monotonic()
                threading.Thread(target=self.update,args=(registered,),daemon=True).start()
            data=dict(self.data or {'tenants':[],'collected_at':None})
            data['tenants']=[t for t in data['tenants'] if t['alias'] in aliases]
            data.update(refreshing=self.refreshing,stale=stale,error=self.error,registered_count=len(registered),refresh_interval_seconds=TTL,
                        cost=read_cost(self.cost),
                        scope_note='Counts cover resources visible to the connected account in the configured regions. They are not filtered by creator.',
                        coverage_note='Coverage: ECS servers, EVS disks, elastic IPs, VPCs and private images. Other services are not included.')
        return data
    def update(self,registered):
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                rows=list(pool.map(self.collector,registered))
            data={'tenants':rows,'collected_at':stamp(),'timestamp':time.time()}
            self.cache.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.cache.with_suffix('.next');tmp.write_text(json.dumps(data)+'\n');os.chmod(tmp,0o600);os.replace(tmp,self.cache)
            with self.lock:self.data=data;self.error=''
        except Exception:
            with self.lock:self.error='The inventory could not be refreshed. The previous snapshot is shown when available.'
        finally:
            with self.lock:self.refreshing=False


def domain_digits(name):
    """The digits that end an IAM domain name (its account number), None without them."""
    m = re.search(r'(\d{4,})$', name or '')
    return m.group(1) if m else None


def named(data):
    """Each tenant with `name`, the name the commands take (tcp-NNNNN for an alias the register still holds as
    test-NNNNN, B-097) and `old_alias`, that old alias or None. `alias` stays as the register holds it: the
    cost and the snapshot folders are keyed by it. `project_grants` is false for a tenant the owner took out of
    the project grants (labadmin.NO_GRANT): no session reaches it."""
    out = dict(data)
    out['tenants'] = [{**t, 'name': tenantname.stored(t.get('alias')),
                       'old_alias': t.get('alias') if tenantname.stored(t.get('alias')) != t.get('alias') else None,
                       'project_grants': not labadmin.no_grant(t.get('alias'))}
                      for t in data.get('tenants', [])]
    return out


def reader_view(data):
    """GET /api/tenants for every signed-in reader: the IAM domain name stays on the owner level (RT-17, T9 step 2),
    the reader sees its digits."""
    out = dict(data)
    out['tenants'] = [{**{k: v for k, v in t.items() if k != 'domain_name'},
                       'domain_digits': domain_digits(t.get('domain_name'))} for t in data.get('tenants', [])]
    return out


class Handler(BaseHTTPRequestHandler):
    """GET /api/tenants (the reader view) on the TCP port, GET /api/owner/tenants (with the IAM domain names) on the
    owner socket alone, refresh=1 starts a refresh in the background. Read only."""

    def reply(self, status, data):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(raw)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != ('/api/owner/tenants' if getattr(self.server, 'owner_view', False) else '/api/tenants'):
            self.reply(404, {'error': 'Not found.'})
            return
        try:
            data = named(self.server.inventory.get(refresh=parse_qs(url.query).get('refresh') == ['1']))
            if url.path == '/api/tenants':
                data = reader_view(data)
            else:
                data = dict(data, tenants=[{**t, 'domain_digits': domain_digits(t.get('domain_name'))}
                                           for t in data.get('tenants', [])])
            self.reply(200, data)
        except Exception:
            self.reply(503, {'error': 'The tenant inventory is unavailable.'})
    do_HEAD = do_GET

    def do_POST(self):
        self.reply(405, {'error': 'Method not allowed.'})
    do_PUT = do_PATCH = do_DELETE = do_POST

    def log_message(self, fmt, *args):
        print(self.command, str(args[1]) if len(args) > 1 else '-', flush=True)


def make_server(port=8183, inventory=None):
    """The reader view on 127.0.0.1; the owner view is never served here."""
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.inventory = inventory or Inventory()
    server.owner_view = False
    return server


def _refuse(request):
    """A refused peer finishes its write and sees a clean end (awb.handover.end_later, a thread of its own so that
    the accept loop goes on). The server closes its own copy of the socket as before."""
    try:
        handover.end_later(request.dup())
    except OSError:
        pass


class OwnerServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """The owner view on a listening Unix socket: a connection whose peer uid (SO_PEERCRED) is not `peer`, the
    gateway's, is closed before a byte is read."""
    daemon_threads = True

    def __init__(self, sock, peer, inventory):
        socketserver.BaseServer.__init__(self, sock.getsockname(), Handler)
        self.socket, self.peer, self.inventory, self.owner_view = sock, peer, inventory, True

    def verify_request(self, request, client_address):
        try:
            uid = struct.unpack('3i', request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                                         struct.calcsize('3i')))[1]
        except OSError:
            uid = -1
        if uid != self.peer:
            print('- - peer', flush=True)
            _refuse(request)
            return False
        return True


def owner_listener(path, environ=os.environ):
    """The owner socket systemd handed over (LISTEN_FDS), else one bound at `path` with mode 0660."""
    if environ.get('LISTEN_PID') == str(os.getpid()) and environ.get('LISTEN_FDS') == '1':
        return socket.socket(fileno=3)
    if os.path.exists(path):
        os.unlink(path)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o117)
    try:
        sock.bind(path)
    finally:
        os.umask(old)
    sock.listen(16)
    return sock


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8183)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--owner-socket', help='the Unix socket of the owner view (from systemd, else bound here)')
    parser.add_argument('--owner-peer', help='the one user whose processes may use the owner socket (the gateway)')
    args = parser.parse_args()
    if bool(args.owner_socket) != bool(args.owner_peer):
        parser.error('--owner-socket and --owner-peer go together')
    inventory = Inventory(args.cache)
    if args.owner_socket:
        try:
            peer = pwd.getpwnam(args.owner_peer).pw_uid
        except KeyError:
            parser.error('the user of --owner-peer does not exist')
        owner = OwnerServer(owner_listener(args.owner_socket), peer, inventory)
        threading.Thread(target=owner.serve_forever, daemon=True).start()
    make_server(args.port, inventory).serve_forever()


if __name__ == '__main__':
    main()
