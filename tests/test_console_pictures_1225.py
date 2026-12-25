"""The held pictures of an import on the owner console and the pictures of a letter (the owner's word of 2026-12-25):
he looks at the pictures, unticks what must stay and releases the rest at once; the materials service checks and marks,
the project adapter lands; a letter shows and mails the PNG or JPEG beside it. Every picture and text is invented."""
from __future__ import annotations

import base64
import email
import email.policy
import re
from pathlib import Path

import pytest

from awb import images, mdhtml, projects
from awb.tcp.web import contract, gateway, letter_pictures, picture_review as pr, texts
from awb.tcp.web.create_api import Problem, ProjectStore
from tests import fixtures as fx
from tests.test_console_texts_1225 import get
from tests.test_crosscheck_review_console import Service
from tests.test_images import deck, png
from tests.test_owner_console_rail import PAGE

RED, BLUE = png((200, 0, 0)), png((0, 0, 200), 5)


@pytest.fixture
def held(home, tmp_path, monkeypatch):
    """A project with the held pictures of one import (two and the thumbnail of the file) and the review whose send is the real project adapter."""
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    row = projects.spawn(home, "project", "Plan the landing zone", fx.CUSTOMER_CODE, home.register)
    images.hold(home, fx.CUSTOMER_CODE, "F-AB2C", deck(tmp_path / "a.docx", [RED, BLUE]), "docx")
    adapter = ProjectStore(home, tmp_path / "adapter")
    return home, row, pr.Review(home, adapter.land_picture)


def ask(row, numbers, **more):
    return {"customer": fx.CUSTOMER_CODE, "project": row.code, "file": "F-AB2C", "numbers": numbers, **more}


def states(home):
    m = images.load_manifest(images.folder(home, fx.CUSTOMER_CODE, "F-AB2C"))
    return {r["n"]: r["state"] for r in m["images"]}


def test_the_list_carries_codes_and_numbers_and_the_project_to_release_into(held):
    home, row, review = held
    data = review.rows()
    assert contract.validate(contract.build(), data, contract.ref("HeldPictures")) == []
    assert data["count"] == 3 and data["groups"][0]["projects"] == [row.code]
    assert [p["n"] for p in data["groups"][0]["files"][0]["pictures"]] == [1, 2, 3]


def test_one_picture_comes_as_it_will_be_released(held):
    _, _, review = held
    item = review.item(fx.CUSTOMER_CODE, "F-AB2C", "1")
    assert item["type"] == "image/png" and base64.b64decode(item["data"]) == images.scrubbed("png", RED)
    for args, status in ((("CUST-ZZZZ", "F-AB2C", "1"), 404), ((fx.CUSTOMER_CODE, "../x", "1"), 404),
                         ((fx.CUSTOMER_CODE, "F-AB2C", "9"), 404), ((fx.CUSTOMER_CODE, "F-AB2C", "-1"), 400)):
        with pytest.raises(pr.Refused) as err:
            review.item(*args)
        assert err.value.status == status


def test_the_ticked_pictures_land_in_the_project_and_the_others_stay_held(held):
    home, row, review = held
    out = review.release(ask(row, [2]))
    assert out["released"] == 1 and states(home) == {1: "held", 2: "released", 3: "held"}
    folder = Path(row.path) / "input" / "F-AB2C-img"
    assert [f.name for f in folder.iterdir()] == ["img-002.png"]
    record = (Path(row.path) / "input" / ".F-AB2C-img.json").read_text()
    assert "img-002.png" in record
    review.release(ask(row, [1, 3]))
    assert review.rows()["count"] == 0 and len(list(folder.iterdir())) == 3


def test_a_picture_that_did_not_land_is_not_marked_released(held):
    home, row, _ = held

    def refuse(code, body):
        raise Problem(409, "The project is unavailable.")
    with pytest.raises(Problem):
        pr.Review(home, refuse).release(ask(row, [1, 2]))
    assert states(home) == {1: "held", 2: "held", 3: "held"}


def test_a_release_is_refused_for_a_session_a_foreign_project_and_a_bad_request(held, monkeypatch):
    home, row, review = held
    other = projects.spawn(home, "query", "Compare storage options", None, home.register)
    with pytest.raises(pr.Refused):
        review.release(ask(other, [1]))
    for bad in ({}, ask(row, []), ask(row, ["1"]), ask(row, [True]), ask(row, [1], more=1)):
        with pytest.raises(pr.Refused) as err:
            review.release(bad)
        assert err.value.status == 400
    monkeypatch.setattr(pr, "owner_may_release", lambda: False)
    with pytest.raises(pr.Refused) as err:
        review.release(ask(row, [1]))
    assert err.value.status == 403 and states(home) == {1: "held", 2: "held", 3: "held"}


def test_a_picture_the_page_cannot_show_is_not_released_from_it(held, monkeypatch):
    home, row, review = held
    monkeypatch.setattr(pr, "SHOWN_MAX", 1)
    for call in (lambda: review.item(fx.CUSTOMER_CODE, "F-AB2C", "1"), lambda: review.release(ask(row, [1]))):
        with pytest.raises(pr.Refused) as err:
            call()
        assert err.value.status == 422
    assert states(home) == {1: "held", 2: "held", 3: "held"}


def test_the_adapter_takes_a_picture_by_its_hash_and_a_plain_name_only(held, tmp_path):
    home, row, _ = held
    store = ProjectStore(home, tmp_path / "second")
    import hashlib
    good = {"customer": fx.CUSTOMER_CODE, "file": "F-AB2C", "name": "img-001.png", "day": "2026-12-25",
            "sha256": hashlib.sha256(RED).hexdigest(), "data": base64.b64encode(RED).decode()}
    assert store.land_picture(row.code, good) == {"name": "img-001.png"}
    for change in ({"sha256": "0" * 64}, {"name": "../img-001.png"}, {"name": "/etc/x.png"}, {"customer": "CUST-ZZZZ"},
                   {"data": "no base64"}, {"day": "today"}, {"file": "../F"}):
        with pytest.raises(Problem):
            store.land_picture(row.code, {**good, **change})


def test_the_routes_are_the_owners_alone(home, tmp_path):
    service = Service(home, tmp_path)
    try:
        assert get(service, pr.ROWS, schema="HeldPictures") == (200, {"groups": [], "damaged": 0, "count": 0})
        for path in (pr.ROWS, pr.ITEM + "?customer=CUST-ZZZZ&file=F-AB2C&n=1"):
            assert get(service, path, "reader")[0] == 403
        assert get(service, pr.ITEM + "?customer=CUST-ZZZZ&file=F-AB2C&n=1")[0] == 404
    finally:
        service.close()
    for method, path in (("GET", pr.ROWS), ("GET", pr.ITEM), ("POST", pr.RELEASE), ("GET", texts.OWNER_MAIL)):
        assert gateway.owner_route_of(method, path) == ("materials_socket", path in (pr.ITEM, texts.OWNER_MAIL))


@pytest.fixture
def letter(home, tmp_path, monkeypatch):
    monkeypatch.setenv(texts.FOLDER_ENV, str(tmp_path / "console"))
    out = home.projects_root / "tcp-q7m4" / "deliverables"
    (out / "img").mkdir(parents=True)
    (out / "img" / "switch.png").write_bytes(RED)
    (out / "img" / "plan.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (out / "img" / "link.png").symlink_to(out / "img" / "switch.png")
    (out / "answer-mail.md").write_text(
        "Subject: The answer\n\nHello,\n\n![The menu \"A\"](img/switch.png)\n\n![Plan](img/plan.svg)\n\n"
        "![Link](img/link.png)\n\n![Out](../STATE.png)\n\n![Web](https://example.com/x.png)\n")
    service = Service(home, tmp_path)
    ident = get(service, texts.OWNER_ROWS)[1]["rows"][0]["versions"][0]["id"]
    yield service, ident
    service.close()


def test_a_letter_shows_its_pictures_and_names_what_it_cannot_show(letter):
    service, ident = letter
    status, item = get(service, texts.OWNER_ITEM + "?id=" + ident, schema="FinishedText")
    assert status == 200 and item["pictures"] == 1 and len(item["missing"]) == 4
    assert re.findall(r'<img src="data:image/png;base64,[A-Za-z0-9+/=]+" alt="The menu &quot;A&quot;" width="4">',
                      item["html"])
    assert "example.com" not in item["html"]


def test_the_mail_file_is_an_unsent_mail_with_the_picture_inside(letter):
    service, ident = letter
    status, out = get(service, texts.OWNER_MAIL + "?id=" + ident, schema="FinishedMail")
    assert status == 200 and out["pictures"] == 1
    msg = email.message_from_string(out["mail"], policy=email.policy.default)
    assert msg["Subject"] == "The answer" and msg["X-Unsent"] == "1" and msg["To"] is None
    html = msg.get_body(("html",)).get_content()
    cid = re.search(r'src="cid:([^"]+)"', html)[1]
    parts = [x for x in msg.walk() if x["Content-ID"] == "<%s>" % cid]
    assert len(parts) == 1 and parts[0].get_content() == images.scrubbed("png", RED)
    assert "Hello" in msg.get_body(("plain",)).get_content()
    assert get(service, texts.OWNER_MAIL + "?id=" + ident, "reader")[0] == 403


def test_the_size_of_a_picture_and_the_words_for_a_reader():
    assert letter_pictures.size(png((1, 2, 3), 5)) == (5, 5)
    jpeg = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x0b\x08\x00\x10\x00\x20\x01\x01\x11\x00"
    assert letter_pictures.size(jpeg) == (32, 16)
    assert mdhtml.md_body("![A <b>](img/x.png)", letter_pictures.alt_only) == "<p><em>[Picture: A &lt;b&gt;]</em></p>"
    assert mdhtml.md_body("`![A](x.png)`", letter_pictures.alt_only) == "<p><code>![A](x.png)</code></p>"


def test_the_page_takes_a_picture_from_the_answer_alone():
    page = PAGE.read_text(encoding="utf-8")
    pattern = re.search(r"var PICTURE=/(.+)/;", page)[1].replace("\\/", "/")
    assert re.search(pattern, "data:image/png;base64,iVBORw0KGgo=")
    for src in ("https://example.com/x.png", "data:image/svg+xml;base64,PHN2Zz4=", "data:text/html;base64,PGI+",
                "javascript:x", "cid:x"):
        assert not re.search(pattern, src)


def test_the_page_releases_what_is_ticked_file_by_file():
    """The script of the page under node: one group with two files, one picture unticked."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    page = PAGE.read_text(encoding="utf-8")
    start, end = page.index("var PICS={"), page.index("/* the project requests of the readers: Create runs")
    script = r'''
const assert=require("assert");
class E{constructor(t){this.tagName=t;this.children=[];this.listeners={};this.textContent="";this.className="";this.value="";this.attrs={};}
 appendChild(c){this.children.push(c);if(this.tagName==="select"&&!this.value){this.value=c.value;}return c;}
 replaceChild(a,b){this.children[this.children.indexOf(b)]=a;return b;}
 addEventListener(k,f){this.listeners[k]=f;} setAttribute(k,v){this.attrs[k]=v;}
 set src(v){this._src=v;setImmediate(()=>this.onload());} get src(){return this._src;}
 querySelectorAll(t){return this.children.flatMap(c=>(c.tagName===t?[c]:[]).concat(c.querySelectorAll?c.querySelectorAll(t):[]));}}
const nodes={"pic-code":new E("select"),"pic-project":new E("select")};
const el=id=>nodes[id]||(nodes[id]=new E("div"));
const clear=n=>{n.children=[];n.value="";};
const document={createElement:t=>new E(t),createTextNode:t=>({textContent:t})};
const posts=[];
const list={count:4,damaged:0,groups:[{customer:"CUST-Q7M4",projects:["tcp-q7m4"],files:["F-AB2C","F-AB2D"].map(f=>({file:f,kind:"docx",date:"2026-12-25",
 pictures:[{n:1,ext:"png",bytes:9,shown:true},{n:2,ext:f==="F-AB2C"?"png":"emf",bytes:9,shown:f==="F-AB2C"}]}))}]};
function api(path,opts){
  if(opts){posts.push(opts.body);return Promise.resolve({released:opts.body.numbers.length,warnings:[]});}
  return Promise.resolve(path.includes("/item")?{type:"image/png",data:"AAAA"}:list);
}
PAGE_SCRIPT
(async()=>{
  await loadPictures();await showPictures();
  const boxes=el("pics").querySelectorAll("input");
  assert.equal(boxes.length,3);assert.equal(el("pic-release").textContent,"Release 3 into tcp-q7m4");
  boxes[1].checked=false;boxes[1].listeners.change();
  await releasePictures();
  assert.deepEqual(posts.map(p=>[p.file,p.numbers]),[["F-AB2C",[1]],["F-AB2D",[1]]]);
  assert.ok(el("pic-note").textContent.startsWith("2 picture(s) released"));
})().catch(e=>{console.error(e);process.exit(1);});
'''.replace("PAGE_SCRIPT", page[start:end])
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
