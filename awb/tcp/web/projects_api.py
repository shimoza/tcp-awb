"""Read-only projection of registered AWB projects for the authenticated console."""
# Moved from the web adapters of 2026-10-02 into the repository on 2026-10-04, behaviour unchanged (tests/test_web_*.py).

import argparse
import datetime
import json
import os
import re
import stat
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from awb import codes, config, projects, review
from awb import status as recorded
from awb.tcp.web import reader_api, readerview

FILES = ('SCOPE.md', 'STATE.md', 'OPEN.md', 'RESOURCES.md')
LIMIT = 256 * 1024
CODE = re.compile(codes.TCP_PROJECT_WIDE)

class Unavailable(Exception):
    pass


def read_text(root, name):
    """Only bounded, direct regular files from a verified project directory."""
    if name not in FILES:
        raise ValueError('Unsupported file')
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=root_fd)
        with os.fdopen(fd, 'rb') as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
                return {'status': 'unavailable', 'text': '', 'modified': None}
            data = f.read(LIMIT+1)
            if len(data) > LIMIT:
                return {'status': 'unavailable', 'text': '', 'modified': None}
            return {'status': 'available', 'text': data.decode('utf-8'), 'modified': datetime.datetime.fromtimestamp(info.st_mtime, datetime.timezone.utc).isoformat()}
    except FileNotFoundError:
        return {'status': 'missing', 'text': '', 'modified': None}
    except (OSError, UnicodeError):
        return {'status': 'unavailable', 'text': '', 'modified': None}
    finally:
        os.close(root_fd)


def checked(text, paths):
    """The text as written and the flag `redacted`, always false: the console runs no content check on the
    files of a project (DMZ 4). The pair keeps the shape of the JSON the pages read."""
    return text, False


def resource_rows(text):
    header=None;rows=[]
    for line in text.splitlines():
        if not line.strip().startswith('|'):
            continue
        cells=[x.strip() for x in line.strip().strip('|').split('|')]
        if header is None:
            header=[x.lower() for x in cells]
            continue
        if all(set(c)<=set('-: ') for c in cells):
            continue
        rows.append(dict(zip(header,cells)))
    return rows


def folder_for(record, paths):
    root=Path(record.path)
    if root.name != record.code or root.parent != paths.projects_root or root.is_symlink():
        raise Unavailable('The registered project folder cannot be opened safely.')
    if not root.is_dir():
        raise Unavailable('The registered project folder is unavailable.')
    return root


def entries(paths):
    return [r for r in projects.load(paths) if r.platform=='tcp' and r.state!='deleted' and CODE.fullmatch(r.code)]


def base_record(record,paths,reader=False):
    root=folder_for(record,paths)
    source={name:read_text(root,name) for name in FILES}
    if reader:
        # before anything is counted or listed: no owner item and no decision for a reader (readerview.py)
        source={name:dict(f,text=readerview.text_of(name,f['text'])) if f['status']=='available' else f for name,f in source.items()}
    scope=source['SCOPE.md']['text']
    goal=next((' '.join(line[7:].split()) for line in scope.splitlines() if line.startswith('- goal:')),'')
    goal,redacted=checked(goal,paths)
    open_source=source['OPEN.md']
    open_count=len(projects.unsettled_bullets(open_source['text'])) if open_source['status']=='available' else None
    resources=source['RESOURCES.md']
    live=sum(row.get('state','').lower() not in ('deleted','kept','not created') for row in resource_rows(resources['text'])) if resources['status']=='available' else None
    dates=[f['modified'] for f in source.values() if f['modified']]
    result={'code':record.code,'kind':record.kind,'customer':record.customer,'state':record.state,'created':record.created,'goal':goal,'goal_redacted':redacted,'open_items':open_count,'live_resources':live,'updated':max(dates) if dates else None,'status':status_of(source['STATE.md'],root,paths)}
    app=app_for(root,paths)
    if app is not None:
        result['app']=app
    held=holds_for(record.code,paths)
    if held is not None:
        result['holds']=held
    return result,source,root


def holds_for(code,paths,now=None):
    """What blocks a close of the project and its open lab run (console gaps 6 and 9): the bucket grants it holds,
    its kept buckets and its lab run, from the summary the owner's timer writes into the shared side
    (awb/tcp/web/holds.py). None when the summary is missing or older than three hours: not measured."""
    from awb.tcp.web import holds
    return holds.of(code,paths,now)


def app_for(root,paths):
    """The configured work user's SSH alias (work_ssh_host, else work_host: the host `awb start` prints) and
    verified project folder; no guessed destination."""
    conf=config.host_conf()
    host=config.app_ssh_host(conf)
    parent=Path(conf.get('projects',''))
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,252}',host):
        return None
    if not parent.is_absolute() or parent!=paths.projects_root or root.parent!=parent:
        return None
    safe,redacted=checked(host,paths)
    if redacted:
        return None
    return {'host':safe,'folder':str(parent/root.name)}


def status_of(state,root,paths):
    """The Status: and Next: lines of STATE.md as written, its date and the commits newer than it."""
    if state['status']!='available':
        return {'summary':None,'next':None,'updated':None,'behind':None,'redacted':False}
    lines=recorded.lines(state['text'])
    summary,red_summary=checked(lines.summary,paths) if lines.summary else (None,False)
    nxt,red_next=checked(lines.next,paths) if lines.next else (None,False)
    return {'summary':summary,'next':nxt,'updated':state['modified'],'behind':recorded.behind(root),'redacted':red_summary or red_next}


def project_list(paths,reader=False):
    result=[]
    for record in entries(paths):
        try:row,_,_=base_record(record,paths,reader)
        except Unavailable:
            raise
        result.append(row)
    result.sort(key=lambda r:r['updated'] or r['created'],reverse=True)
    return {'source':'AWB project register','fetched_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'projects':result}


def review_rows(root):
    """The review states of the deliverables, or None when the folders cannot be read safely."""
    # The existing reviewer hashes deliverables. Refuse symlinks before calling it.
    for name in ('deliverables','reviews'):
        base=root/name
        if base.is_symlink():
            return None
        if not base.exists():
            continue
        count=0
        for folder,dirs,files in os.walk(base,followlinks=False):
            for leaf in dirs+files:
                count+=1
                f=Path(folder)/leaf
                if count>2000 or f.is_symlink():
                    return None
    try:
        return review.status(root)
    except (OSError,ValueError):
        return None


def safe_review_status(root,paths):
    found=review_rows(root)
    if found is None:
        return {'status':'unavailable','items':[]}
    try:
        items=[]
        for row in found[:300]:
            name,masked=checked(row['file'],paths)
            items.append({'file':name,'state':row['state'],'tier':row['tier'],'redacted':masked})
        return {'status':'available','items':items,'truncated':len(found)>300}
    except (OSError,ValueError):
        return {'status':'unavailable','items':[]}


BOARD_ITEMS = 5
"""The most waiting-on and open items the board shows for one project."""
WITHHELD = '[Content withheld by the data check.]'


def open_items(text):
    """The open items of OPEN.md: the dash items outside any section whose heading marks it closed or done, less
    every item that starts with "[x]" (`projects.unsettled_bullets`, the reader of the owner's list)."""
    return [' '.join(line[2:].split()) for line in projects.unsettled_bullets(text)]


def bullets(text,heading=None):
    """The dash items of a Markdown text, or only those under the ## heading named."""
    out,inside=[],heading is None
    for line in text.splitlines():
        if heading is not None and line.startswith('## '):
            inside=line[3:].strip().lower()==heading.lower()
            continue
        if inside and line.startswith('- '):
            out.append(' '.join(line[2:].split()))
    return out


def waiting_items(texts,total):
    """Structured companions to the legacy strings, classified as written."""
    from awb import ownerwait

    def where(text):
        # The same command recognizer as ownerwait.open_items, including UX3's run/type rule.
        if projects.item_command(text):
            return ownerwait.WHERE_TERMINAL
        label=re.sub(r'^owner:\s*','',text,flags=re.I)
        if re.match(r'^(tooling|development):',label,re.I):
            return 'development'
        if re.match(r'^here:',label,re.I) or text==WITHHELD:
            return 'here'
        return ownerwait.WHERE_SESSION

    return {'items':[{'text':text,'where':where(text)} for text in texts],'total':total}


def checked_items(texts,paths):
    """Keep the item count even when `checked` withholds a whole block (it never does since B-088)."""
    if not texts:
        return [],False
    joined,redacted=checked('\n'.join(texts),paths)
    parts=joined.split('\n')
    return (parts if len(parts)==len(texts) else [WITHHELD]*len(texts)),redacted


def board(paths,reader=False):
    """Every active project for management: the recorded status with its time and lag, what the project waits on,
    its first open items, its deliverables by review state and its live resources. Codes only; the texts of one
    project are shown as written (no content check inside, DMZ 4). The open items leave out the sections of OPEN.md under a heading with
    closed, done, erledigt or abgeschlossen in it (projects.open_bullets). A parked project (awb projects park) is
    not in `projects` and in no count: it has its own short list `parked` (code, customer, kind, reason, since). With `reader` the owner items, the decisions,
    the wait hours and the steps of the owner's terminal are left out and `view` says so."""
    rows=[];parked=[]
    from awb import ownerwaits
    try:
        # UX review 2026-12-18: how long the oldest open item of a project has waited on the owner, from the wait
        # history of the owner's timer (None when the summary is missing or stale)
        wait_hours={} if reader else ownerwaits.read_summary(paths).get('hours') or {}
    except Exception:
        wait_hours={}
    for record in entries(paths):
        if record.state=='parked':
            since,reason=projects.park_info(paths,record.code) or ('','')
            reason,redacted=checked(reason,paths) if reason else ('',False)
            parked.append({'code':record.code,'kind':record.kind,'customer':record.customer,
                           'reason':reason,'since':since or None,'board_redacted':redacted})
            continue
        if record.state!='active':
            continue
        row,source,root=base_record(record,paths,reader)
        state=source['STATE.md']['text'] if source['STATE.md']['status']=='available' else ''
        opened=source['OPEN.md']['text'] if source['OPEN.md']['status']=='available' else ''
        waiting,items=bullets(state,'Waiting on'),open_items(opened)
        texts=waiting[:BOARD_ITEMS]+items[:BOARD_ITEMS]
        texts,redacted=checked_items(texts,paths)
        found=review_rows(root)
        counts={}
        for r in found or []:
            counts[r['state']]=counts.get(r['state'],0)+1
        n=min(len(waiting),BOARD_ITEMS)
        rows.append(dict(row,waiting_on={'items':texts[:n],'total':len(waiting)},
                         waiting=waiting_items(texts[:n],len(waiting)),
                         open={'items':texts[n:],'total':len(items)},
                         deliverables={'status':'unavailable' if found is None else 'available','counts':counts},
                         wait_hours=round(wait_hours[record.code],1) if record.code in wait_hours else None,
                         board_redacted=redacted))
    rows.sort(key=lambda r:r['updated'] or r['created'],reverse=True)
    summary={'projects':len(rows),
             'current':sum(1 for r in rows if r['status']['summary'] and r['status']['behind']==0),
             'lagging':sum(1 for r in rows if r['status']['behind']),
             'without_status':sum(1 for r in rows if not r['status']['summary'])}
    from awb.tcp import board as board_file
    build=board_file.build_line(paths)
    steps=board_steps(build,rows)
    data={'source':'AWB project register','generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
          'summary':summary,'projects':rows,'parked':sorted(parked,key=lambda r:r['code']),'build':build,
          'steps':readerview.steps_of(steps) if reader else steps,'platform':platform(paths)}
    return dict(data,view='reader') if reader else data


def board_steps(build,rows):
    """Whose step a line of the board is and its command (awb/statusstep.py, item 6 of the UX review of 2026-11-28):
    a red check of the build line with the path of its result and the deliverables of a project without a review
    record. `about` is `build` or the project code."""
    from awb import statusstep
    from awb.tcp import board as board_file

    out=[{'about':'build','who':who,'what':what} for who,what in statusstep.of(build)]
    for row in rows:
        line='Deliverables: %s' % board_file._deliverables(row)
        out+=[{'about':row['code'],'who':who,'what':what} for who,what in statusstep.of(line)]
    return out


def platform(paths):
    """The open incidents and the planned maintenances of the TCP platform for the board (awb/tcp/board.py,
    platform_data): the rows of the platform-status state file of the shared side, each cell matched again, the
    titles as written. Without a file or a pull it is an empty list with `pulled` null."""
    from awb.tcp import board as board_file
    return board_file.platform_data(paths)


REQUEST_DAYS = 90
REQUEST_ROWS = 100


def requests_inside(code,paths,today=None):
    """The request items done inside the project (awb ledger request) of the last REQUEST_DAYS days, newest first:
    side tasks recorded as their own items, never counted as the project's work. unavailable when the ledger
    cannot be read here."""
    from awb import ledger
    day=today or ledger.today()
    try:
        found=[e for e in ledger.requests_of(ledger.load(paths,day-datetime.timedelta(days=REQUEST_DAYS-1),day)) if e.inside==code]
    except (ledger.LedgerError,OSError):
        return {'status':'unavailable','items':[],'minutes':0}
    found.reverse()
    items=[{'date':e.date,'start':e.start,'end':e.end,'kind':e.kind,'tags':list(e.tags),'minutes':e.minutes,'done':e.done} for e in found[:REQUEST_ROWS]]
    return {'status':'available','items':items,'minutes':sum(e.minutes for e in found)}


def project_detail(code,paths,reader=False):
    if not CODE.fullmatch(code):
        return None
    record=next((r for r in entries(paths) if r.code==code),None)
    if record is None:
        return None
    result,source,root=base_record(record,paths,reader)
    documents={}
    for name,f in source.items():
        text,redacted=checked(f['text'],paths) if f['status']=='available' else ('',False)
        documents[name]={'text':text,'status':f['status'],'redacted':redacted,'modified':f['modified']}
    result['documents']=documents
    waiting=bullets(source['STATE.md']['text'],'Waiting on')
    texts,_=checked_items(waiting[:BOARD_ITEMS],paths)
    result['waiting']=waiting_items(texts,len(waiting))
    result['deliverables']=safe_review_status(root,paths)
    result['requests']=requests_inside(record.code,paths)
    result['fetched_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    return result


class Handler(BaseHTTPRequestHandler):
    def reply(self,status,data):
        raw=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        if self.command!='HEAD':self.wfile.write(raw)
    def do_GET(self):
        url=urlsplit(self.path)
        path=url.path
        if path in reader_api.ROUTES:
            query={k:v[0] for k,v in parse_qs(url.query,keep_blank_values=True).items()}
            try:status,data=reader_api.ROUTES[path](config.paths(),query)
            except Exception:status,data=503,{'error':'The answer could not be built. Try again shortly.'}
            self.reply(status,data);return
        if path=='/api/health':
            # Q-0026: the health strip and Now of both pages; answers while the vault is locked, that is a tile
            from awb.tcp.web import nowhealth
            try:self.reply(200,nowhealth.cached_health(config.paths()))
            except Exception:self.reply(503,{'error':'The health of the Workbench could not be read. Try again shortly.'})
            return
        if path!='/api/board' and not re.fullmatch(r'/api/projects(?:/'+codes.TCP_PROJECT_WIDE+r')?',path):
            self.reply(404,{'error':'No such project endpoint.'});return
        try:
            paths=config.paths()
            # the gateway sets the level of the session; whoever names none (the chat of the portal) gets the reader's view
            reader=self.headers.get('X-AWB-Level')!='owner'
            if path=='/api/projects':data=project_list(paths,reader)
            elif path=='/api/board':data=board(paths,reader)
            else:data=project_detail(path.rsplit('/',1)[1],paths,reader)
            self.reply(200,data) if data is not None else self.reply(404,{'error':'This project is not registered or has been deleted.'})
        except Unavailable as e:self.reply(503,{'error':str(e)})
        except Exception:self.reply(503,{'error':'Project data could not be read. Try again shortly.'})
    do_HEAD=do_GET
    def do_POST(self):self.reply(405,{'error':'Projects are read only.'})
    do_PUT=do_PATCH=do_DELETE=do_POST
    def log_message(self,fmt,*args):
        print(self.command,str(args[1]) if len(args)>1 else '-',flush=True)


def main():
    # the tenants moved to their own service and user (awb.tcp.web.tenant_api, F2)
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8182);args=parser.parse_args()
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    server.serve_forever()

if __name__=='__main__':main()
