"""Run functions of the console page (awb/tcp/web/portal.html) under node, for the tests of what the page shows."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

PORTAL = Path(__file__).resolve().parents[1] / "awb" / "tcp" / "web" / "portal.html"

DOM = r"""
const elements={};
function element(id){return elements[id] ||= {id,innerHTML:'',value:'',textContent:'',disabled:false,open:false,attrs:{},style:{},dataset:{},
  classList:{toggle(){},remove(){},add(){}},addEventListener(){},setAttribute(k,v){this.attrs[k]=v},removeAttribute(){},
  showModal(){this.open=true},close(){this.open=false},focus(){},closest(){return null},querySelector(){return null}}}
const document={querySelector:s=>element(s),querySelectorAll:()=>[],getElementById:id=>element('#'+id),addEventListener(){},
  documentElement:element('html'),body:element('body'),visibilityState:'visible',title:''};
const window={addEventListener(){},scrollTo(){},print(){}};
const location={hash:INPUT.hash,search:''},history={replaceState(){}};
const localStorage={getItem:()=>null,setItem(){}},sessionStorage=localStorage;
const calls=[];
function fetch(path,opts){calls.push([(opts&&opts.method)||'GET',path,opts&&opts.body]);
  const a=INPUT.answers[path.split('?')[0]];const got=Array.isArray(a)?a:[a===undefined?404:200,a||{}];
  return Promise.resolve({status:got[0],ok:got[0]<400,headers:{get:()=>'application/json'},json:()=>Promise.resolve(got[1])})}
const setInterval=()=>0;
const crypto={randomUUID:()=>'0'.repeat(8)+'-0000-0000-0000-'+'0'.repeat(12)};
"""


def script() -> str:
    """The page's own script, whole."""
    return max(re.findall(r"<script>(.*?)</script>", PORTAL.read_text(encoding="utf-8"), re.S), key=len)


def run(code: str, answers: dict | None = None, hash_: str = "#knowledge"):
    """The value of `code` (the body of an async function) with the whole script of the page loaded over a tiny DOM
    and a fetch that gives `answers` (path -> data or [status, data]); `calls` holds what the page asked for."""
    folder = Path(tempfile.mkdtemp(prefix="portal-page-"))
    try:
        (folder / "input.json").write_text(json.dumps({"answers": answers or {}, "hash": hash_}), encoding="utf-8")
        (folder / "run.js").write_text(
            "const INPUT=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8'));\n(async()=>{" + DOM
            + script().replace("'use strict';", "", 1)
            + "\nconst wait=()=>new Promise(r=>setTimeout(r,5));await wait();\nconst out=await (async()=>{" + code
            + "})();\nprocess.stdout.write(JSON.stringify(out===undefined?null:out),()=>process.exit(0));\n"
            + "})().catch(e=>{console.error(e);process.exit(1)});\n", encoding="utf-8")
        got = subprocess.run(["node", str(folder / "run.js"), str(folder / "input.json")], capture_output=True,
                             text=True, timeout=30)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout)


def text(html: str) -> str:
    """The words of a piece of HTML."""
    return " ".join(re.sub(r"<[^>]+>", " ", html).replace("&#39;", "'").replace("&amp;", "&").split())
