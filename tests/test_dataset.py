"""awb/tcp/dataset.py: the dataset TCP Facts built from a throw-away knowledge base and price snapshots, its
how-to PDF, and the put into a stand-in bucket."""
from __future__ import annotations

import json
import re
import subprocess
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest

from types import SimpleNamespace

from awb import cli, kb
from awb.tcp import dataset, price
from tests import fixtures as fx
from tests.obs_fake import FakeOBS

TODAY = date(2026, 10, 8)
S_ECS = "ECS flavor s3.large.2 is offered in eu-de"
S_OBS = "OBS buckets in eu-de keep object versions when versioning is on"
S_IAM = "The IAM user quota is 500 per tenant in eu-de, read with GET on the OS-QUOTA endpoint"
RAW = {"id": "OTC_ECS_S3L2", "productIdParameter": "ecs", "productId": "Elastic Cloud Server", "opiFlavour": "s3.large.2",
       "productName": "s3.large.2 linux", "osUnit": "Linux", "vCpu": "2", "ram": "4 GiB", "unit": "h", "currency": "EUR",
       "priceAmount": "0.049000 EUR", "R12": "0.040000 EUR", "R24": "0.038000 EUR", "R36": "0.036000 EUR",
       "RU12": "0.030000 EUR", "RU24": "0.028000 EUR", "RU36": "0.026000 EUR", "region": "eu-de"}


def new(statement: str, **kw) -> kb.Entry:
    args = dict(scope="tcp", tags=["ecs"], grade="docs", cls="api", source="docs mirror, user guide", today=TODAY,
                checked=TODAY)
    args.update(kw)
    return kb.add(statement, **args)


def snapshot(home, region: str, day: str, records: list[dict]) -> Path:
    folder = price.snapshot_dir(home) / region
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (day + ".json")
    path.write_text(json.dumps({"source": "price API", "region": region, "fetched_at": day + " 06:00 UTC",
                                "cached_at": "", "count": len(records), "records": records}), encoding="utf-8")
    return path


@pytest.fixture
def live(monkeypatch):
    """The live price API answers with the records of the snapshot of 2026-10-07 (the same values)."""
    def fetch(service, region):
        rows = [dict(RAW, priceAmount="0.051000 EUR")]
        return SimpleNamespace(records=[price.Record.from_raw(r) for r in rows if r["productIdParameter"] == service])
    monkeypatch.setattr(price, "fetch", fetch)
    return fetch


@pytest.fixture
def facts(home, live):
    live = new(S_ECS, grade="live", source="live API call on test-00001, eu-de")
    new(S_OBS, grade="docs", tags=["obs", "storage"])
    new(S_IAM, grade="live", tags=["iam"], source="awb cloud call with the read key of test tenant test-00002 in eu-de")
    new("GPU flavor p2 needs a quota increase in eu-nl", grade="said", tags=["gpu"])
    snapshot(home, "eu-de", "2026-10-01", [RAW])
    bms = dict(RAW, id="OTC_BMS_EL_BLST_SAS", productIdParameter="bms", productId="BARE METAL", productName="EVS High I/O",
               opiFlavour="vss.sas", priceAmount="0.066000 EUR")
    snapshot(home, "eu-de", "2026-10-07", [dict(RAW, priceAmount="0.051000 EUR"), bms])
    return live


def test_the_rewrite_of_a_tenant_alias_is_proven_on_a_plant_and_covers_both_forms():
    assert dataset.tenant_free("a call on test-00001 in eu-de") == "a call on a TCP test tenant in eu-de"
    assert dataset.tenant_free("the key of test tenant test-00002 got 403") == "the key of a TCP test tenant got 403"
    assert dataset.tenant_free("the key of the test tenant test-00002") == "the key of a TCP test tenant"
    assert "test-0000" not in dataset.tenant_free(dataset._PLANT)
    assert dataset.tenant_free("awb cloud call against test-00001, a DELETE through the key service") == \
        "a scripted call against a TCP test tenant, a DELETE through a signed call"
    assert not dataset._TOOL_LEFT_RE.search(dataset.tenant_free(dataset._PLANT_TOOL))


def test_build_writes_every_file_with_the_rules_and_no_tenant_alias(home, facts, tmp_path, capsys):
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-10-08"]) == 0
    out = capsys.readouterr().out
    assert "3 facts (docs 1, live 2)" in out and "3 topics" in out and "prices eu-de 1" in out
    assert "best before 2026-11-07" in out and "left out: grade 1" in out
    assert "live price check eu-de: 1 rows of 1 services match the API" in out
    assert "operator named in prose: none" in out
    assert dataset.operator_named([{"id": "KB-X", "statement": "the host iam.eu-de.otc.t-systems.com answers", "source": "", "tried": []}]) == []
    assert dataset.operator_named([{"id": "KB-Y", "statement": "fine", "source": "a page of T-Systems", "tried": []}]) == ["KB-Y"]
    root = tmp_path / "ds" / "tcp-facts-2026-10-08"
    names = {str(x.relative_to(root)) for x in root.rglob("*") if x.is_file()}
    assert {"README.md", "PROMPT.md", "HOW-TO.pdf", "facts.md", "facts.jsonl", "services.md", "MANIFEST.json",
            "topics/ecs.md", "topics/obs.md", "topics/iam.md"} <= names
    facts_md = (root / "facts.md").read_text()
    assert facts_md.startswith("<!-- TCP Facts, dataset of 2026-10-08.")
    assert "Best before 2026-11-07" in facts_md and "holds no price list" in facts_md
    assert "- %s (%s, V3 live, checked 2026-10-08)" % (S_ECS, facts.id) in facts_md
    assert "## ecs (1)" in facts_md and "## obs (1)" in facts_md and "GPU flavor p2" not in facts_md
    for name in names:
        if name.endswith((".md", ".jsonl", ".csv")):
            assert "test-0000" not in (root / name).read_text(), name
    rows = [json.loads(l) for l in (root / "facts.jsonl").read_text().splitlines()]
    assert rows[0]["dataset"] == "TCP Facts" and rows[0]["count"] == 3
    assert next(r for r in rows[1:] if r["id"] == facts.id)["source"] == "live API call on a TCP test tenant, eu-de"
    assert not any(re.search(r"\bawb\b|key service", r["source"]) for r in rows[1:])
    topic = (root / "topics" / "iam.md").read_text()
    assert topic.startswith("<!-- TCP Facts") and S_IAM in topic and S_OBS not in topic
    assert dataset.not_offered(dataset.offered.load(), "2026-10-08", "bms", "BARE METAL")
    assert dataset.not_offered(dataset.offered.load(), "2026-10-08", "csbs", "CLOUD SERVER BACKUP SERVICE")
    assert not dataset.not_offered(dataset.offered.load(), "2026-10-08", "ecsflex", "ELASTIC CLOUD SERVER (Flexible)")
    services = (root / "services.md").read_text()
    assert "Elastic Cloud Server (ECS)" in services and "revision" in services
    manifest = json.loads((root / "MANIFEST.json").read_text())
    assert manifest["compiled_by"] == "TCP Facts, github.com/shimoza/tcp-facts" and "author" not in manifest
    readme = (root / "README.md").read_text()
    assert ("Compiled from public sources and live checks. Licence CC BY 4.0: name the dataset and its address when "
            "you reuse it. No warranty: the service description and the price list of the provider are the binding "
            "documents.") in readme and "Dataset: TCP Facts, github.com/shimoza/tcp-facts." in readme
    assert manifest["facts"] == 3 and manifest["grades"] == {"docs": 1, "live": 2} and manifest["best_before"] == "2026-11-07"
    assert manifest["built_at"].endswith(" UTC") and "Build of %s" % manifest["built_at"] in (root / "README.md").read_text()
    assert "built %s" % manifest["built_at"] in out
    assert manifest["files"]["facts.md"]["bytes"] == (root / "facts.md").stat().st_size
    assert len(manifest["files"]["HOW-TO.pdf"]["sha256"]) == 64 and "MANIFEST.json" not in manifest["files"]
    with zipfile.ZipFile(tmp_path / "ds" / "tcp-facts-2026-10-08.zip") as z:
        assert "tcp-facts-2026-10-08/facts.md" in z.namelist() and "tcp-facts-2026-10-08/MANIFEST.json" in z.namelist()
        assert z.read("tcp-facts-2026-10-08/PROMPT.md").decode() == (root / "PROMPT.md").read_text()
    prompt = (root / "PROMPT.md").read_text()
    assert dataset.ONE_LINER in prompt and dataset.LONG_PROMPT in prompt and "CC BY 4.0" in prompt


def test_the_how_to_pdf_is_a_pdf_the_poppler_tools_read(home, facts, tmp_path):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    pdf = built.folder / "HOW-TO.pdf"
    assert pdf.read_bytes().startswith(b"%PDF-1.4")
    text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    assert "TCP Facts 2026-10-08: how to use it" in text
    assert "Use the attached TCP Facts. Answer: <your question>" in text
    assert "Best before 2026-11-07" in text and "CC BY 4.0" in text
    assert "Compiled from public sources and live checks. Licence CC BY 4.0" in text and "Author" not in text
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    assert re.search(r"^Author:\s+TCP Facts, github.com/shimoza/tcp-facts$", info, re.M)
    # a long how-to runs over several pages and stays readable
    long = dataset.pdf_bytes([("p", "a line of the how-to that is long enough to wrap %d" % i) for i in range(200)], "t")
    assert long.count(b"/Type /Page ") >= 3
    assert "wrap 199" in subprocess.run(["pdftotext", "-", "-"], input=long, capture_output=True, check=True).stdout.decode()


def test_the_warning_for_public_models_is_in_the_readme_the_prompt_the_pdf_and_the_rules(home, facts, tmp_path):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    heading, line = "Before you use it with a public model", "How you use it is your responsibility as the user."
    pdf = subprocess.run(["pdftotext", str(built.folder / "HOW-TO.pdf"), "-"], capture_output=True, text=True,
                         check=True).stdout
    for name in ("README.md", "PROMPT.md"):
        text = (built.folder / name).read_text()
        assert "## " + heading in text and line in text, name
    assert heading in pdf and line in pdf
    readme = (built.folder / "README.md").read_text()
    # server 1.3: the first screen has no heading "Use" any more, its first heading is "What this proves"
    assert readme.index("## What this proves") < readme.index("## " + heading) < readme.index("## Files")
    rule = "Technical questions only; no customer data in your prompts (see README)"
    for path in [built.folder / "facts.md", *(built.folder / "topics").glob("*.md")]:
        assert rule in path.read_text().split("-->")[0], path.name


def test_the_readme_carries_the_warning_and_the_mcp_clients_section_as_the_how_to_does(home, facts, tmp_path):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    readme = (built.folder / "README.md").read_text()
    prompt = (built.folder / "PROMPT.md").read_text()
    pdf = subprocess.run(["pdftotext", str(built.folder / "HOW-TO.pdf"), "-"], capture_output=True, text=True,
                         check=True).stdout
    warning, mcp = "## Before you use it with a public model", "## MCP clients"
    for name, text in (("README.md", readme), ("PROMPT.md", prompt)):
        assert text.index(warning) < text.index(mcp) < text.index("## Files"), name
        section = text[text.index(mcp):text.index("## Files")]
        for client in ("claude desktop", "claude_desktop_config.json", "claude code", "claude mcp add",
                       "vs code", "mcp.json"):                  # the client names, compared in lower case
            assert client in section.lower(), (name, client)
        assert section.count("/path/to/tcp-facts/tcp_facts_mcp.py") == 3, name
        assert "The full licence text is in LICENSE at github.com/shimoza/tcp-facts." in text, name
    assert readme[readme.index(mcp):] == prompt[prompt.index(mcp):]          # one text, not two
    for client in ("mcp clients", "claude desktop", "claude code", "vs code"):
        assert client in pdf.lower(), client
    # the configurations are what the server's own first lines say
    head = (built.folder / "tcp_facts_mcp.py").read_text().split('"""')[1]
    for block in ('{"mcpServers": {"tcp-facts": {"command": "python3", "args": ["/path/to/tcp-facts/tcp_facts_mcp.py"]}}}',
                  "claude mcp add tcp-facts -- python3 /path/to/tcp-facts/tcp_facts_mcp.py",
                  '{"servers": {"tcp-facts": {"type": "stdio", "command": "python3", "args": '
                  '["/path/to/tcp-facts/tcp_facts_mcp.py"]}}}'):
        assert block in head and re.search(r"```(json|bash)\n%s\n```" % re.escape(block), readme), block


def test_the_readme_the_prompt_and_the_pdf_name_the_sources_and_the_apache_attribution(home, facts, tmp_path):
    new("ECS flavors are listed by GET /v1/{project_id}/cloudservers/flavors", grade="docs",
        source="vendor documentation: a product page")                   # a docs fact from outside the mirror
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    assert dataset.DOCS_LICENCE.split() == ["Apache", "License", "2.0"]    # words apart: the run check of the tests
    sources = ("1 of the 2 documentation facts come from the open source repositories of the GitHub organisation "
               "opentelekomcloud-docs, published under the %s. The public source of each of the "
               "others is in facts.jsonl. The documentation website is not crawled, its robots.txt disallows all "
               "robots. Sources whose terms forbid automated analysis are not used, so the community portal and internal "
               "documentation are left out. The live checks ran on the compiler's own TCP test tenants."
               % dataset.DOCS_LICENCE)
    attribution = ("The documentation facts draw on the repositories of github.com/opentelekomcloud-docs, licensed "
                   "under the %s (www.apache.org/licenses/LICENSE-2.0)." % dataset.DOCS_LICENCE)
    readme, prompt = (built.folder / "README.md").read_text(), (built.folder / "PROMPT.md").read_text()
    # B-110: the README opens with its first screen, the sources follow it before the coverage
    for name, text, after in (("README.md", readme, "## What the facts cover"), ("PROMPT.md", prompt, "## Three steps")):
        assert sources in text and attribution in text, name
        assert text.index("come from the vendor documentation") < text.index(sources) < text.index(after), name
        assert text.index("## Dates and licence") < text.index(attribution) < text.index("The full licence text"), name
    pdf = " ".join(subprocess.run(["pdftotext", str(built.folder / "HOW-TO.pdf"), "-"], capture_output=True,
                                  text=True, check=True).stdout.split())
    assert sources in pdf and attribution in pdf


def test_no_setting_puts_a_person_into_the_dataset(home, facts, tmp_path, monkeypatch):
    """The old author setting is gone: a planted AWB_DATASET_AUTHOR and dataset_author reach no file of the build."""
    monkeypatch.setenv("AWB_DATASET_AUTHOR", fx.PLANTED_PERSON)
    monkeypatch.setattr(dataset.config, "host_conf", lambda: {"dataset_author": fx.PLANTED_PERSON})
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    files = [x for x in (tmp_path / "ds").rglob("*") if x.is_file()]
    assert any(x.name == "HOW-TO.pdf" for x in files) and any(x.suffix == ".zip" for x in files)
    planted = fx.PLANTED_PERSON.encode()
    for x in files:
        assert planted not in x.read_bytes(), x.name
    with zipfile.ZipFile(built.folder.parent / (built.folder.name + ".zip")) as z:
        for n in z.namelist():
            assert planted not in z.read(n), n
    text = subprocess.run(["pdftotext", str(built.folder / "HOW-TO.pdf"), "-"], capture_output=True, text=True,
                          check=True).stdout
    assert fx.PLANTED_PERSON not in text and not hasattr(dataset, "author")


def test_build_refuses_without_facts_over_an_existing_folder_and_with_an_alias_left(home, facts, tmp_path, capsys,
                                                                                    monkeypatch):
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-10-08"]) == 0
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-10-08"]) == 1
    assert "exists; give --force" in capsys.readouterr().err
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-10-08", "--force"]) == 0
    assert cli.main(["dataset", "build", "--date", "2026-10-8"]) == 1
    # a broken rewrite is caught before anything is written
    monkeypatch.setattr(dataset, "_TENANT_RE", dataset.re.compile(r"never-matches"))
    with pytest.raises(dataset.DatasetError, match="failed its own test"):
        dataset.build(home, out=tmp_path / "ds2", today=TODAY)
    assert not (tmp_path / "ds2").exists()
    # a rewrite that passes the plant but misses a form in the files: the folder is removed again
    monkeypatch.setattr(dataset, "_TENANT_RE", dataset.re.compile(r"test-0000[12]\b(?= and| in eu-de$)"))
    monkeypatch.setattr(dataset, "_PLANT", "test-00001 and test-00002 in eu-de")
    with pytest.raises(dataset.DatasetError, match="tenant alias was left"):
        dataset.build(home, out=tmp_path / "ds3", today=TODAY)
    assert not (tmp_path / "ds3" / "tcp-facts-2026-10-08").exists()


def test_build_refuses_an_empty_knowledge_base(home, tmp_path, capsys):
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds")]) == 1
    assert "nothing to build" in capsys.readouterr().err


def test_put_sends_the_zip_the_pdf_and_the_manifest_and_marks_the_latest(home, facts, tmp_path, capsys, monkeypatch):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    with FakeOBS() as fake:
        keys = dataset.put(fake.client(), built.folder)
        assert keys == ["datasets/tcp-facts/2026-10-08/tcp-facts-2026-10-08.zip",
                        "datasets/tcp-facts/2026-10-08/HOW-TO.pdf", "datasets/tcp-facts/2026-10-08/MANIFEST.json"]
        assert fake.objects["datasets/tcp-facts/LATEST"] == b"2026-10-08\n"
        assert fake.objects[keys[1]].startswith(b"%PDF")
        with pytest.raises(dataset.DatasetError, match="already; give --replace"):
            dataset.put(fake.client(), built.folder)
        assert dataset.put(fake.client(), built.folder, replace=True) == keys
        # the command finds the newest build and needs the key service (Z3 step 11, his word P31)
        monkeypatch.setenv("AWB_KEYS_ADMIN", "/nonexistent/awb-keys-admin.sock")  # short: a tmp_path socket is too long
        assert cli.main(["kb", "review", "--out", str(tmp_path / "ds")]) == 0          # the review gate (G6)
        assert cli.main(["dataset", "put", "--out", str(tmp_path / "ds")]) == 1
        assert "the key service is locked or not running" in capsys.readouterr().err
        assert cli.main(["dataset", "put", "--out", str(tmp_path / "none")]) == 1
        assert "no built dataset" in capsys.readouterr().err
    (built.folder / "HOW-TO.pdf").unlink()
    with FakeOBS() as fake:
        with pytest.raises(dataset.DatasetError, match="not a complete build"):
            dataset.put(fake.client(), built.folder)


def test_the_refresh_builds_the_dataset_after_a_clean_run_and_not_after_an_error(home, facts, monkeypatch):
    from awb.tcp import refresh

    parts, _ = refresh.run(home, parts=("knowledge", "dataset"), update=False, today=TODAY)
    ds = next(p for p in parts if p.name == "dataset")
    assert not ds.error and ds.lines[0].startswith("tcp-facts-2026-10-08: 3 facts")
    assert (dataset.datasets_dir(home) / "tcp-facts-2026-10-08.zip").exists()
    # the same day again: built over, not refused
    parts, _ = refresh.run(home, parts=("knowledge", "dataset"), update=False, today=TODAY)
    assert not next(p for p in parts if p.name == "dataset").error
    monkeypatch.setattr(refresh, "part_knowledge", lambda *a, **k: (_ for _ in ()).throw(kb.KBError("broken")))
    parts, _ = refresh.run(home, parts=("knowledge", "dataset"), update=False, today=TODAY + timedelta(days=1))
    ds = next(p for p in parts if p.name == "dataset")
    assert ds.lines == ["not built: knowledge ended in an error"]
    assert not (dataset.datasets_dir(home) / "tcp-facts-2026-10-09.zip").exists()


def test_a_fact_that_presents_a_service_not_offered_stays_out_and_a_negative_about_it_stays_in(home, facts, tmp_path, capsys):
    offered_bms = new("Bare Metal Server (BMS) is offered in eu-de with three flavors", grade="live", tags=["bms"],
                      source="live call on a test tenant, eu-de")
    gone_bms = new("Bare Metal Server (BMS) is ramped down on TCP and no longer orderable", grade="live", tags=["bms"],
                   source="live call on a test tenant, eu-de", tried=("flavor listing, eu-de", "console order form, eu-de"))
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-10-08"]) == 0
    out = capsys.readouterr().out
    assert "facts naming a service not offered: %s (Bare Metal Server)" % offered_bms.id in out
    facts_md = (tmp_path / "ds" / "tcp-facts-2026-10-08" / "facts.md").read_text()
    assert offered_bms.id not in facts_md and gone_bms.id in facts_md
    manifest = json.loads((tmp_path / "ds" / "tcp-facts-2026-10-08" / "MANIFEST.json").read_text())
    assert manifest["facts_left_out"] == [{"id": offered_bms.id, "names": ["Bare Metal Server"]}]
    assert manifest["facts"] == 4


def test_the_checks_of_a_build_prove_themselves_first(home, facts, tmp_path, monkeypatch):
    with pytest.MonkeyPatch.context() as m:
        m.setattr(dataset.offered, "mentions", lambda *a, **k: [])
        with pytest.raises(dataset.DatasetError, match="offered check over the facts failed its own test"):
            dataset.build(home, out=tmp_path / "a", today=TODAY)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(dataset, "not_offered", lambda *a, **k: False)
        with pytest.raises(dataset.DatasetError, match="price filter failed its own test"):
            dataset.build(home, out=tmp_path / "b", today=TODAY)
    with pytest.MonkeyPatch.context() as m:
        # the comparison that cannot tell a planted wrong price is refused
        m.setattr(price.Record, "price", lambda self, term: None)
        with pytest.raises(dataset.DatasetError, match="live price check failed its own test"):
            dataset.build(home, out=tmp_path / "c", today=TODAY)
    for name in ("a", "b", "c"):
        assert not (tmp_path / name / "tcp-facts-2026-10-08").exists()


def test_a_live_price_that_differs_from_the_snapshot_refuses_the_build(home, facts, tmp_path, monkeypatch, capsys):
    def fetch(service, region):
        return SimpleNamespace(records=[price.Record.from_raw(dict(RAW, priceAmount="0.052000 EUR"))])
    monkeypatch.setattr(price, "fetch", fetch)
    with pytest.raises(dataset.DatasetError, match="live price check of eu-de: OTC_ECS_S3L2 snapshot 0.051000 live 0.052000"):
        dataset.build(home, out=tmp_path / "ds", today=TODAY)
    monkeypatch.setattr(price, "fetch", lambda service, region: SimpleNamespace(records=[]))
    with pytest.raises(dataset.DatasetError, match="OTC_ECS_S3L2 not served live"):
        dataset.build(home, out=tmp_path / "ds", today=TODAY)
    # offline: the check is skipped and says so
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-10-08", "--no-live"]) == 0
    assert "live price check skipped" in capsys.readouterr().out


FAKE_GH = '''#!%s
import json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")
remote = os.environ["FAKE_GH_REMOTE"]
if args[:2] == ["api", "user"]:
    print({".login": "shimoza", ".id": "42"}[args[3]])
    sys.exit(0)
if args[:2] == ["repo", "clone"]:
    sys.exit(subprocess.run(["git", "clone", "-q", remote, args[3]]).returncode)
if args[:2] == ["release", "create"]:
    tagged = subprocess.run(["git", "ls-remote", "--tags", remote, args[2]], capture_output=True, text=True).stdout
    sys.exit(0 if tagged.strip() and all(os.path.isfile(a) for a in args[3:6]) else 1)
sys.exit(0)
'''


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A fake gh on the PATH whose clone comes from a bare repository with the hand-written README and LICENSE,
    and a commit identity that is a person: the scan must keep it out of every file."""
    import sys
    gitconf = tmp_path / "gitconfig"
    gitconf.write_text("[user]\n\tname = %s\n\temail = xqarv@example.invalid\n[init]\n\tdefaultBranch = main\n"
                       % fx.PLANTED_PERSON)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconf))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    remote, seed = tmp_path / "remote.git", tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(["git", "init", "-q", str(seed)], check=True)
    (seed / "README.md").write_text("# TCP Facts\n")
    (seed / "LICENSE").write_text("Attribution 4.0 International\n")
    for cmd in (["add", "-A"], ["commit", "-q", "-m", "start"], ["push", "-q", str(remote), "HEAD:main"]):
        subprocess.run(["git", *cmd], cwd=seed, check=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "gh").write_text(FAKE_GH % sys.executable)
    (bindir / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (bindir, __import__("os").environ["PATH"]))
    monkeypatch.setenv("FAKE_GH_LOG", str(tmp_path / "gh.log"))
    monkeypatch.setenv("FAKE_GH_REMOTE", str(remote))
    return SimpleNamespace(remote=remote, clone=tmp_path / "clone.git",
                           log=lambda: [json.loads(l) for l in (tmp_path / "gh.log").read_text().splitlines()])


def _remote_files(remote: Path, ref: str) -> list[str]:
    return subprocess.run(["git", "ls-tree", "-r", "--name-only", ref], cwd=remote, capture_output=True, text=True,
                          check=True).stdout.split()


def test_github_put_lands_the_files_and_the_build_readme_in_the_root_tags_the_date_and_releases_the_assets(
        home, facts, tmp_path, github, monkeypatch):
    monkeypatch.setenv("AWB_DATASET_AUTHOR", fx.PLANTED_PERSON)
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    lines = dataset.github_put(home, built.folder, clone=github.clone)
    assert lines[-1].startswith("github.com/shimoza/tcp-facts/releases/tag/2026-10-08 with tcp-facts-2026-10-08.zip")
    files = _remote_files(github.remote, "refs/tags/2026-10-08")
    assert {"README.md", "LICENSE", "facts.md", "facts.jsonl", "services.md",
            "topics/ecs.md"} <= set(files) and "prices/eu-de.csv" not in files
    assert subprocess.run(["git", "show", "main:facts.md"], cwd=github.remote, capture_output=True,
                          check=True).stdout == (built.folder / "facts.md").read_bytes()
    assert subprocess.run(["git", "show", "main:README.md"], cwd=github.remote, capture_output=True,
                          check=True).stdout == (built.folder / "README.md").read_bytes()   # the build's README
    assert subprocess.run(["git", "show", "main:LICENSE"], cwd=github.remote, capture_output=True,
                          check=True).stdout == b"Attribution 4.0 International\n"   # the repository's own, untouched
    subject = subprocess.run(["git", "log", "-1", "--format=%s", "main"], cwd=github.remote, capture_output=True,
                             text=True, check=True).stdout.strip()
    assert subject == "TCP Facts 2026-10-08"
    author = subprocess.run(["git", "log", "-1", "--format=%an <%ae>", "main"], cwd=github.remote, capture_output=True,
                            text=True, check=True).stdout.strip()
    assert author == "shimoza <42+shimoza@users.noreply.github.com>"     # the account, never the person of the identity
    assert fx.PLANTED_PERSON in dataset.person_values()
    for x in github.clone.rglob("*"):
        if x.is_file() and ".git" not in x.relative_to(github.clone).parts:
            assert fx.PLANTED_PERSON.encode() not in x.read_bytes(), x.name
    create = [a for a in github.log() if a[:2] == ["release", "create"]]
    assert len(create) == 1 and create[0][2] == "2026-10-08"
    assert [Path(a).name for a in create[0][3:6]] == ["tcp-facts-2026-10-08.zip", "HOW-TO.pdf", "MANIFEST.json"]
    assert create[0][create[0].index("--title") + 1] == "TCP Facts 2026-10-08"
    notes = create[0][create[0].index("--notes") + 1]
    assert notes.startswith("TCP Facts 2026-10-08: 3 facts (live 2, docs 1, contract 0), 0 left out") and "CC BY 4.0" in notes
    assert fx.PLANTED_PERSON not in notes
    # the same date again needs --replace, which moves the tag and makes the release again
    with pytest.raises(dataset.DatasetError, match="already; give --replace"):
        dataset.github_put(home, built.folder, clone=github.clone)
    dataset.github_put(home, built.folder, replace=True, clone=github.clone)
    log = github.log()
    assert ["release", "delete", "2026-10-08", "--repo", "shimoza/tcp-facts", "--yes"] in log
    assert len([a for a in log if a[:2] == ["release", "create"]]) == 2
    assert [a[:2] for a in log].count(["repo", "clone"]) == 1


def test_the_release_notes_carry_the_sha256_of_the_three_assets(home, facts, tmp_path, github):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    dataset.github_put(home, built.folder, clone=github.clone)
    create = [a for a in github.log() if a[:2] == ["release", "create"]][0]
    notes = create[create.index("--notes") + 1]
    manifest = json.loads((built.folder / "MANIFEST.json").read_text())
    sha = lambda x: __import__("hashlib").sha256(x.read_bytes()).hexdigest()
    pdf = manifest["files"]["HOW-TO.pdf"]["sha256"]
    assert pdf == sha(built.folder / "HOW-TO.pdf")
    lines = [l for l in notes.splitlines() if re.fullmatch(r"[0-9a-f]{64}  \S+", l)]
    assert lines == ["%s  %s" % (sha(built.zip), built.zip.name), "%s  HOW-TO.pdf" % pdf,
                     "%s  MANIFEST.json" % sha(built.folder / "MANIFEST.json")]
    # a PDF changed after the build no longer matches its manifest: refused before any release
    (built.folder / "HOW-TO.pdf").write_bytes(b"%PDF-1.4 changed")
    with pytest.raises(dataset.DatasetError, match="differs from its sum in MANIFEST.json"):
        dataset.github_put(home, built.folder, replace=True, clone=github.clone)


@pytest.mark.parametrize("plant,why", [(fx.PLANTED_PERSON, "a person"), ("xqarv@example.invalid", "a person"),
                                       (fx.PERSON_FORMS[0], "facts.md: name"),
                                       (fx.PLANTED_PERSON, "README.md: a person"),
                                       (fx.PERSON_FORMS[0], "README.md: name")])
def test_github_put_refuses_a_planted_name_and_publishes_nothing(home, facts, tmp_path, github, plant, why):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    target = built.folder / (why.split(":")[0] if ":" in why else "facts.md")
    target.write_text(target.read_text() + "- a note by %s (KB-0000, docs, checked 2026-10-08)\n" % plant)
    with pytest.raises(dataset.DatasetError, match="refused, nothing was published: .*%s" % why) as err:
        dataset.github_put(home, built.folder, clone=github.clone)
    assert plant not in str(err.value)
    assert not subprocess.run(["git", "tag", "--list"], cwd=github.remote, capture_output=True, text=True,
                              check=True).stdout.strip()
    assert _remote_files(github.remote, "main") == ["LICENSE", "README.md"]
    assert not any(a[:2] == ["release", "create"] for a in github.log())
    assert not subprocess.run(["git", "status", "--porcelain"], cwd=github.clone, capture_output=True, text=True,
                              check=True).stdout.strip()


# --------------------------------------------------------------------------- what the facts cover, what is new

S_ECS_PLAIN = "Elastic Cloud Server (ECS) provides virtual servers made of vCPUs, memory and disks in eu-de and eu-nl"
S_OBS_PLAIN = "Object Storage Service (OBS) is an object storage service for files of any kind, reached over HTTPS"
S_AREA_DB = ("T Cloud Public (TCP) offers managed relational databases: Relational Database Service (RDS) for MySQL "
             "and PostgreSQL as single or primary/standby instances")
S_AREA_LOG = ("T Cloud Public (TCP) collects logs centrally in Log Tank Service (LTS): logs of hosts and services are "
              "kept in log groups")


def _orderable(day: str = "2026-10-08") -> list:
    return [s for s in dataset.offered.load().services if not s.ends or s.ends > day]


def test_the_area_and_the_service_of_a_statement_are_read_from_its_opening_words():
    services = _orderable()
    assert dataset.area_of(S_AREA_DB) == "offers managed relational databases"
    assert dataset.area_of(S_AREA_LOG) == "collects logs centrally"
    assert dataset.area_of("T Cloud Public (TCP) manages users, user groups and federation in Identity and Access "
                           "Management (IAM).") == "manages users, user groups and federation"
    assert dataset.area_of("T Cloud Public (TCP) does not offer FreeBSD images") == ""      # a negative is no area
    assert dataset.area_of("TCP DNS rejects DNSKEY record sets") == ""
    assert dataset.service_named(S_ECS_PLAIN, services).number == "3.1.1"
    assert dataset.service_named("VPC Endpoint (VPCEP) provides private connections", services).name == "VPC Endpoint"
    assert dataset.service_named("FunctionGraph is a managed serverless service", services).name == "FunctionGraph"
    assert dataset.service_named("Image Management Service (IMS) manages images", services).number == "3.1.4"
    assert dataset.service_named(S_AREA_DB, services) is None


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    return text[start:text.index("\n## ", start + len(heading))]


def test_the_how_to_says_what_the_facts_cover_counted_from_the_facts(home, facts, tmp_path):
    ecs = new(S_ECS_PLAIN, grade="contract", cls="stable", tags=["ecs"], source="service description section 3.1.1")
    obs = new(S_OBS_PLAIN, grade="contract", cls="stable", tags=["obs", "storage"],
              source="service description section 3.3.1")
    db = new(S_AREA_DB, grade="contract", cls="stable", tags=["rds", "database"], source="service description 3.2.1")
    log = new(S_AREA_LOG, grade="docs", cls="stable", tags=["lts", "logging"], source="docs mirror, log tank service")
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    services = _orderable()
    readme, prompt = (built.folder / "README.md").read_text(), (built.folder / "PROMPT.md").read_text()
    pdf = subprocess.run(["pdftotext", str(built.folder / "HOW-TO.pdf"), "-"], capture_output=True, text=True,
                         check=True).stdout
    cover = _section(readme, "## What the facts cover")
    assert cover == _section(prompt, "## What the facts cover")                           # one text, not two
    # server 1.3: the first screen has no heading "Use" any more, its first heading is "What this proves"
    assert readme.index("## What this proves") < readme.index(cover) < readme.index("## Before you use it with a public model")
    n = len(services)
    label = dataset.offered.revision_label(dataset.offered.load())     # the revision rules/services.tsv names
    assert "2 of the %d services orderable per the service description of %s" % (n, label) in cover
    for area in dict.fromkeys(s.area for s in services):
        members = [s for s in services if s.area == area]
        got = {"Computing": 1, "Storage": 1}.get(area, 0)
        assert "- %s: %d of %d\n" % (area, got, len(members)) in cover, area
    assert "Without such a fact: Dedicated host (3.1.2)," in cover and "Elastic Cloud Server (3.1.1)" not in cover
    assert "2 facts state what the platform covers for a requirement area" in cover
    assert "- collects logs centrally (%s)\n" % log.id in cover
    assert "- offers managed relational databases (%s)\n" % db.id in cover
    assert 'is this requirement covered: "TCP collects logs centrally"?' in cover and "(%s) for this one" % log.id in cover
    assert ("What the dataset does not hold and never will: commitments on certificates and attestations, SLA values, "
            "support hours and response times, prices and subcontractors. These are contract matters: check them in "
            "the contract.") in cover
    assert ecs.id not in cover and obs.id not in cover          # counted, not listed
    assert not re.search(r"tender|\bawb\b|customer code|CUST-|\btcp-[a-z0-9]{4}\b", cover, re.I)
    assert "What the facts cover" in pdf and "2 of the %d services orderable" % n in " ".join(pdf.split())
    assert "coverage: 2 of %d services have a plain fact, 2 requirement area facts" % n in built.lines


def test_without_area_facts_the_section_counts_the_services_and_lists_no_area(home, facts, tmp_path):
    ecs = new(S_ECS_PLAIN, grade="contract", cls="stable", tags=["ecs"], source="service description section 3.1.1")
    new("T Cloud Public (TCP) does not offer FreeBSD public images in eu-de", grade="live", cls="stable",
        tags=["ecs"], source="image listing, eu-de")
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    cover = _section((built.folder / "README.md").read_text(), "## What the facts cover")
    assert "1 of the %d services orderable" % len(_orderable()) in cover and "- Computing: 1 of 5\n" in cover
    assert "requirement area" not in cover and "FreeBSD" not in cover
    assert 'is this requirement covered: "TCP offers Elastic Cloud Server"?' in cover and ecs.id in cover
    assert "never will" in cover


def test_without_any_plain_fact_the_section_says_none_and_lists_nothing_missing(home, facts, tmp_path):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    cover = _section((built.folder / "PROMPT.md").read_text(), "## What the facts cover")
    assert cover.count("0 of ") == 1 + len(set(s.area for s in _orderable()))
    assert "Without such a fact" not in cover and "requirement area" not in cover and "<the requirement>" in cover


def _plant_release(remote: Path, tmp_path: Path, tag: str, rows: list[dict]) -> None:
    work = tmp_path / ("plant-" + tag)
    subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True)
    (work / "facts.jsonl").write_text("\n".join(json.dumps(r) for r in [{"dataset": "TCP Facts", "date": tag}] + rows)
                                      + "\n")
    for cmd in (["add", "-A"], ["commit", "-q", "-m", "TCP Facts " + tag], ["tag", tag],
                ["push", "-q", "origin", "HEAD:main", "refs/tags/" + tag]):
        subprocess.run(["git", *cmd], cwd=work, check=True)


def test_the_release_notes_say_what_is_new_since_the_previous_release(home, facts, tmp_path, github):
    db = new(S_AREA_DB, grade="contract", cls="stable", tags=["rds", "database"], source="service description 3.2.1")
    ecs = new(S_ECS_PLAIN, grade="contract", cls="stable", tags=["ecs"], source="service description section 3.1.1")
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    rows = {r["id"]: r for r in dataset.read_facts(built.folder / "facts.jsonl")}
    obs_id = next(i for i, r in rows.items() if r["statement"] == S_OBS)
    iam_id = next(i for i, r in rows.items() if r["statement"] == S_IAM)
    same = rows[facts.id]                                                       # unchanged
    changed = dict(rows[obs_id], source="docs mirror, an older page")           # amended: same id, other source
    reworded = dict(rows[iam_id], statement="The IAM user quota is 400 per tenant")     # amended: other statement
    gone = {"id": "KB-GONE", "statement": "A fact that was retired", "source": "docs mirror"}
    _plant_release(github.remote, tmp_path, "2026-10-01", [same, changed, reworded, gone])
    _plant_release(github.remote, tmp_path, "2026-10-09", [])                   # later than the build: not the previous
    dataset.github_put(home, built.folder, clone=github.clone)
    create = [a for a in github.log() if a[:2] == ["release", "create"]][0]
    notes = create[create.index("--notes") + 1]
    assert notes.startswith("TCP Facts 2026-10-08: 5 facts")
    new_part = notes[notes.index("## What is new since 2026-10-01"):notes.index(dataset.CREDIT)]
    assert "2 facts added, 2 amended (same id, changed statement or source), 1 retired." in new_part
    assert "Requirement areas of the added facts: offers managed relational databases." in new_part
    assert "Service sections of the added facts: Computing (1)." in new_part
    assert notes.index("## What is new") < notes.index(dataset.CREDIT) < notes.index("sha256 of the assets")
    assert db.id not in new_part and ecs.id not in new_part                 # counts and areas, no list of ids


def test_the_first_release_has_no_what_is_new(home, facts, tmp_path, github):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    _plant_release(github.remote, tmp_path, "2026-10-09", [])                   # only a later tag
    dataset.github_put(home, built.folder, clone=github.clone)
    notes = [a for a in github.log() if a[:2] == ["release", "create"]][0]
    assert "What is new" not in notes[notes.index("--notes") + 1]
    added = [{"id": "KB-0001", "statement": "x", "source": "y"}]
    assert dataset.whats_new([], added, _orderable(), "2026-10-01").startswith(
        "## What is new since 2026-10-01\n\n1 facts added, 0 amended")


def test_put_github_only_publishes_without_the_bucket_and_asks_for_no_key(home, facts, tmp_path, github, capsys,
                                                                           monkeypatch):
    dataset.build(home, out=tmp_path / "ds", today=TODAY)
    monkeypatch.setenv("AWB_BUCKET_KEYS", "")
    client = dataset.bucket.client
    monkeypatch.setattr(dataset.bucket, "client", lambda: (_ for _ in ()).throw(AssertionError("bucket asked")))
    assert cli.main(["kb", "review", "--out", str(tmp_path / "ds")]) == 0              # the review gate (G6)
    assert cli.main(["dataset", "put", "--out", str(tmp_path / "ds"), "--github-only"]) == 0
    out = capsys.readouterr().out
    assert "releases/tag/2026-10-08" in out and "datasets/tcp-facts/" not in out
    assert any(a[:3] == ["release", "create", "2026-10-08"] for a in github.log())
    assert "TCP Facts 2026-10-08" in subprocess.run(["git", "log", "-1", "--format=%s", "main"], cwd=github.remote,
                                                    capture_output=True, text=True, check=True).stdout
    # --github keeps its meaning: the bucket first, so without a key it stops before GitHub; after the release the
    # review mark is stale and the put stops on the review line first (G6)
    monkeypatch.setattr(dataset.bucket, "client", client)
    n = len(github.log())
    assert cli.main(["dataset", "put", "--out", str(tmp_path / "ds"), "--github", "--replace"]) == 1
    assert "run awb kb review again" in capsys.readouterr().err and len(github.log()) == n
    assert cli.main(["dataset", "put", "--out", str(tmp_path / "ds"), "--github", "--github-only"]) == 1
    assert "not both" in capsys.readouterr().err


def test_the_build_packs_an_mcp_bundle_with_the_manifest_the_specification_requires(home, facts, tmp_path):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    bundle = built.folder.parent / "tcp-facts-2026-10-08.mcpb"
    assert bundle.is_file() and any("tcp-facts-2026-10-08.mcpb" in l for l in built.lines)
    with zipfile.ZipFile(bundle) as z:
        assert z.testzip() is None
        names = set(z.namelist())
        m = json.loads(z.read("manifest.json"))
        assert {"manifest.json", "tcp_facts_mcp.py", "facts.jsonl", "facts.md", "services.md"} <= names and "prices/eu-de.csv" not in names
        assert "MANIFEST.json" not in names and "HOW-TO.pdf" not in names     # no clash with manifest.json
        assert z.read("tcp_facts_mcp.py") == (built.folder / "tcp_facts_mcp.py").read_bytes()
        assert z.read("facts.jsonl") == (built.folder / "facts.jsonl").read_bytes()
    for key in ("manifest_version", "name", "version", "description", "author", "server"):     # the required fields
        assert key in m, key
    assert m["manifest_version"] == "0.3" and m["name"] == "tcp-facts" and m["version"] == "2026.10.8"
    assert re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", m["version"])
    assert m["author"]["name"]
    server = m["server"]
    assert server["type"] == "python" and server["entry_point"] == "tcp_facts_mcp.py"
    assert server["mcp_config"]["command"] == "python3"
    assert server["mcp_config"]["args"] == ["${__dirname}/tcp_facts_mcp.py"]
    assert server["mcp_config"]["platform_overrides"]["win32"]["command"] == "python"
    ten = ["tcp_facts_search", "tcp_fact_get", "tcp_service_check", "tcp_facts_changes", "tcp_flavor_find",
           "tcp_flavor_compare", "tcp_availability", "tcp_service_map", "tcp_price_find", "tcp_calculate"]
    assert [t["name"] for t in m["tools"] if t["name"] in ten] == ten
    assert [t["name"] for t in m["tools"]] == [n for n, _ in dataset.MCPB_TOOLS]
    # tcp_fact_get: server 1.3, tcp_facts_changes: server 1.4, the four table tools: server 1.5; tcp_conflicts
    # (server 1.6) and the pin of the whole list are in tests/test_facts_mcp_16.py
    assert m["compatibility"]["runtimes"]["python"] == ">=3.10"


def test_github_put_uploads_the_bundle_as_a_release_asset_after_the_other_assets(home, facts, tmp_path, github):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    lines = dataset.github_put(home, built.folder, clone=github.clone)
    create = [a for a in github.log() if a[:2] == ["release", "create"]][0]
    assert [Path(a).name for a in create[3:7]] == ["tcp-facts-2026-10-08.zip", "HOW-TO.pdf", "MANIFEST.json",
                                                   "tcp-facts-2026-10-08.mcpb"]
    assert lines[-1].endswith("MANIFEST.json, tcp-facts-2026-10-08.mcpb")
    built.folder.parent.joinpath("tcp-facts-2026-10-08.mcpb").unlink()
    with pytest.raises(dataset.DatasetError, match="has no tcp-facts-2026-10-08.mcpb"):
        dataset.github_put(home, built.folder, replace=True, clone=github.clone)


def test_every_git_call_on_the_clone_names_only_the_clone_as_a_safe_directory(home, facts, tmp_path, github,
                                                                              monkeypatch):
    """The owner runs the put on a clone the work user owns: git refuses it as dubious ownership unless each call
    names the clone in safe.directory. Only that path, never `*` and no global setting."""
    calls = []
    real = dataset._run

    def spy(args, cwd=None, check=True):
        calls.append((list(args), cwd))
        return real(args, cwd=cwd, check=check)

    monkeypatch.setattr(dataset, "_run", spy)
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    dataset.github_put(home, built.folder, clone=github.clone)
    dataset.github_put(home, built.folder, replace=True, clone=github.clone)       # the sync of an existing clone
    on_clone = [a for a, cwd in calls if a[0] == "git" and cwd == github.clone]
    assert {a[3] for a in on_clone} >= {"fetch", "config", "tag", "add", "diff", "commit", "push"}
    for args in on_clone:
        assert args[1:3] == ["-c", "safe.directory=%s" % github.clone.resolve()], args
    assert not any("safe.directory=*" in a for args, _ in calls for a in args)
    gitconf = Path(__import__("os").environ["GIT_CONFIG_GLOBAL"]).read_text()
    assert "safe" not in gitconf


def test_a_failed_git_call_on_the_clone_names_the_command_and_not_the_path(tmp_path):
    clone = tmp_path / "clone.git"
    clone.mkdir()
    with pytest.raises(dataset.DatasetError) as err:
        dataset._run(dataset._git(clone, "tag", "--list"), cwd=clone)
    assert str(err.value).startswith("git tag --list failed (exit")
    assert str(tmp_path) not in str(err.value)


# --------------------------------------------------------------------------- n19: signing the release

FAKE_GIT = '''#!%s
import json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["FAKE_GIT_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")
if "-s" in args:         # the signed tag: the same tag without the signature, which needs a real key
    args = [a for a in args if a != "-s"]
sys.exit(subprocess.run([os.environ["REAL_GIT"], *args]).returncode)
'''
FAKE_KEYGEN = '''#!%s
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_KEYGEN_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")
open(args[-1] + ".sig", "w").write("fake signature\\n")
'''


@pytest.fixture
def signing(github, tmp_path, monkeypatch):
    """Fake git and ssh-keygen in front of the fake gh, each recording its argv; the host file asks for signing."""
    import os
    import shutil
    import sys
    bindir = tmp_path / "bin"
    monkeypatch.setenv("REAL_GIT", shutil.which("git"))
    for name, text in (("git", FAKE_GIT), ("ssh-keygen", FAKE_KEYGEN)):
        (bindir / name).write_text(text % sys.executable)
        (bindir / name).chmod(0o755)
    monkeypatch.setenv("FAKE_GIT_LOG", str(tmp_path / "git.log"))
    monkeypatch.setenv("FAKE_KEYGEN_LOG", str(tmp_path / "keygen.log"))
    conf = {"dataset_sign": "yes", "dataset_sign_key": "/keys/signing", "dataset_sign_identity": "facts-signer"}
    monkeypatch.setattr(dataset.config, "host_conf", lambda: conf)

    def calls(name):
        log = tmp_path / (name + ".log")
        return [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []
    return SimpleNamespace(conf=conf, git=lambda: calls("git"), keygen=lambda: calls("keygen"), github=github)


def test_a_signed_put_tags_with_s_and_the_key_and_signs_the_sums_file(home, facts, tmp_path, signing):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    dataset.github_put(home, built.folder, clone=signing.github.clone)
    tag = [a for a in signing.git() if "tag" in a and "-s" in a][0]
    assert "-s" in tag and "gpg.format=ssh" in tag and "user.signingkey=/keys/signing" in tag
    assert tag.index("-c") < tag.index("tag")
    assert signing.keygen() == [["-Y", "sign", "-f", "/keys/signing", "-n", "file", "SHA256SUMS"]]


def test_the_sums_file_lists_every_asset_with_its_sum_and_the_sig_is_uploaded(home, facts, tmp_path, signing):
    import hashlib
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    dataset.github_put(home, built.folder, clone=signing.github.clone)
    names = ["tcp-facts-2026-10-08.zip", "HOW-TO.pdf", "MANIFEST.json", "tcp-facts-2026-10-08.mcpb", "tcp-facts.mcpb"]
    inside = ("HOW-TO.pdf", "MANIFEST.json", "tcp-facts.mcpb")
    where = {n: (built.folder if n in inside else built.folder.parent) / n for n in names}
    want = "".join("%s  %s\n" % (hashlib.sha256(where[n].read_bytes()).hexdigest(), n) for n in names)
    assert (built.folder / "SHA256SUMS").read_text() == want
    create = [a for a in signing.github.log() if a[:2] == ["release", "create"]][0]
    assert [Path(a).name for a in create[3:10]] == names + ["SHA256SUMS", "SHA256SUMS.sig"]


def test_the_how_to_the_readme_and_the_release_notes_carry_the_verify_block(home, facts, tmp_path, signing):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    verify = "ssh-keygen -Y verify -f allowed_signers -I facts-signer -n file -s SHA256SUMS.sig < SHA256SUMS"
    for name in ("PROMPT.md", "README.md"):
        text = (built.folder / name).read_text()
        assert "sha256sum -c SHA256SUMS" in text and verify in text
    dataset.github_put(home, built.folder, clone=signing.github.clone)
    notes = [a for a in signing.github.log() if a[:2] == ["release", "create"]][0]
    notes = notes[notes.index("--notes") + 1]
    assert "sha256sum -c SHA256SUMS" in notes and verify in notes


def test_a_put_with_signing_and_no_key_path_is_refused(home, facts, tmp_path, signing):
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    del signing.conf["dataset_sign_key"]
    with pytest.raises(dataset.DatasetError, match="dataset_sign_key"):
        dataset.github_put(home, built.folder, clone=signing.github.clone)
    assert signing.keygen() == []


def test_without_the_setting_nothing_of_the_signing_runs(home, facts, tmp_path, signing):
    signing.conf.clear()
    built = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    for name in ("PROMPT.md", "README.md"):
        assert "SHA256SUMS" not in (built.folder / name).read_text()
    dataset.github_put(home, built.folder, clone=signing.github.clone)
    assert signing.keygen() == []
    assert not any("-s" in a for a in signing.git())
    assert not (built.folder / "SHA256SUMS").exists()
    create = [a for a in signing.github.log() if a[:2] == ["release", "create"]][0]
    assert "SHA256SUMS" not in " ".join(create)


# Dataset hardening: all inputs and repositories belong to the test's temporary home.

def _hardening_secret():
    return 'db_pass' + 'word = "' + 't7Kq2Zp9' + 'Lw4Rx8Vn3Bm6Yc' + '"'


def _hardening_artifacts(base):
    return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob('*') if p.is_file()}


def test_hardening_linked_archive_destinations_leave_external_files_intact(home, facts, tmp_path):
    for suffix in ('.zip', '.mcpb'):
        base = tmp_path / ('out' + suffix)
        base.mkdir()
        victim = tmp_path / ('outside' + suffix)
        victim.write_bytes(b'keep these bytes')
        (base / ('tcp-facts-2026-10-08' + suffix)).symlink_to(victim)
        with pytest.raises(dataset.DatasetError):
            dataset.build(home, out=base, today=TODAY, force=True)
        assert victim.read_bytes() == b'keep these bytes'
        assert not (base / 'tcp-facts-2026-10-08').exists()


def test_hardening_linked_output_ancestors_are_refused(home, facts, tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    link = tmp_path / 'link'
    link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=link / 'nested', today=TODAY)
    assert list(outside.iterdir()) == []


def test_hardening_linked_build_folder_is_refused_without_removing_target(home, facts, tmp_path):
    base = tmp_path / 'out'
    base.mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'keep').write_text('intact')
    (base / 'tcp-facts-2026-10-08').symlink_to(outside, target_is_directory=True)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=base, today=TODAY, force=True)
    assert (outside / 'keep').read_text() == 'intact'


def test_hardening_dangling_archive_link_is_refused(home, facts, tmp_path):
    base = tmp_path / 'out'
    base.mkdir()
    outside = tmp_path / 'absent'
    (base / 'tcp-facts-2026-10-08.zip').symlink_to(outside)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=base, today=TODAY)
    assert not outside.exists()


def test_hardening_failed_forced_build_preserves_all_previous_bytes(home, facts, tmp_path, monkeypatch):
    base = tmp_path / 'out'
    dataset.build(home, out=base, today=TODAY)
    before = _hardening_artifacts(base)
    def fail(*args, **kwargs):
        raise dataset.DatasetError('planted bundle failure')
    monkeypatch.setattr(dataset, 'pack_mcpb', fail)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=base, today=TODAY, force=True)
    assert _hardening_artifacts(base) == before
    assert not any(p.name.startswith('.dataset-') for p in base.iterdir())


def test_hardening_failed_first_build_leaves_no_release_assets(home, facts, tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError(_hardening_secret())
    monkeypatch.setattr(dataset, 'pack_mcpb', fail)
    base = tmp_path / 'out'
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, out=base, today=TODAY)
    assert _hardening_secret() not in str(err.value)
    assert list(base.iterdir()) == []


def test_hardening_concurrent_build_cannot_delete_active_staging(home, facts, tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    entered, resume = threading.Event(), threading.Event()
    real = dataset._write
    def paused(*args, **kwargs):
        entered.set()
        assert resume.wait(20)
        return real(*args, **kwargs)
    monkeypatch.setattr(dataset, '_write', paused)
    base = tmp_path / 'out'
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(dataset.build, home, out=base, today=TODAY)
        try:
            assert entered.wait(20)
            with pytest.raises(dataset.DatasetError, match='running'):
                dataset.build(home, out=base, today=TODAY, force=True)
        finally:
            resume.set()
        built = first.result(timeout=30)
    assert built.zip.is_file()
    with zipfile.ZipFile(built.zip) as archive:
        assert archive.read(built.folder.name + '/facts.jsonl') == (built.folder / 'facts.jsonl').read_bytes()


def test_hardening_failed_publication_rolls_back_previous_artifacts(home, facts, tmp_path, monkeypatch):
    base = tmp_path / 'out'
    dataset.build(home, out=base, today=TODAY)
    before = _hardening_artifacts(base)
    real = dataset.os.replace
    triggered = []
    def fail_once(src, dst, *args, **kwargs):
        if Path(src).name.endswith('.mcpb') and Path(dst).name.endswith('.mcpb') and not triggered:
            triggered.append(True)
            raise OSError('planted rename failure')
        return real(src, dst, *args, **kwargs)
    monkeypatch.setattr(dataset.os, 'replace', fail_once)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=base, today=TODAY, force=True)
    assert triggered and _hardening_artifacts(base) == before


def test_hardening_knowledge_links_are_refused(home, facts, tmp_path):
    entry = home.kb / kb.ENTRIES / (facts.id + '.md')
    outside = tmp_path / 'outside.md'
    entry.rename(outside)
    entry.symlink_to(outside)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=tmp_path / 'out', today=TODAY)


def test_hardening_template_requires_readable_regular_file(home, facts, tmp_path, monkeypatch):
    for kind in ('missing', 'directory', 'link', 'pipe'):
        source = tmp_path / kind
        if kind == 'directory':
            source.mkdir()
        elif kind == 'link':
            source.symlink_to(dataset.MCP_TEMPLATE)
        elif kind == 'pipe':
            dataset.os.mkfifo(source)
        monkeypatch.setattr(dataset, 'MCP_TEMPLATE', source)
        with pytest.raises(dataset.DatasetError):
            dataset.build(home, out=tmp_path / ('out-' + kind), today=TODAY)


def test_hardening_template_read_error_hides_path_and_value(home, facts, tmp_path, monkeypatch):
    real = dataset.os.open
    def fail(path, *args, **kwargs):
        if Path(path).name == dataset.MCP_FILE:
            raise PermissionError(_hardening_secret())
        return real(path, *args, **kwargs)
    monkeypatch.setattr(dataset.os, 'open', fail)
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert _hardening_secret() not in str(err.value) and str(tmp_path) not in str(err.value)


def test_hardening_snapshot_links_are_refused(home, facts, tmp_path):
    path = price.latest_snapshot(home, 'eu-de')
    outside = tmp_path / 'outside.json'
    path.rename(outside)
    path.symlink_to(outside)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=tmp_path / 'out', today=TODAY)


def test_hardening_malformed_snapshot_shapes_fail_closed(home, facts, tmp_path):
    path = price.latest_snapshot(home, 'eu-de')
    for i, data in enumerate(([], {'records': []}, {'records': ['bad']}, {'records': [dict(RAW, id={})]})):
        path.write_text(json.dumps(data))
        with pytest.raises(dataset.DatasetError) as err:
            dataset.build(home, out=tmp_path / str(i), today=TODAY)
        assert str(tmp_path) not in str(err.value)


def test_hardening_oversized_input_is_rejected_before_parsing(home, facts, tmp_path):
    path = price.latest_snapshot(home, 'eu-de')
    with path.open('wb') as stream:
        stream.write(b'{"records":[' + json.dumps(RAW).encode() + b']}')
        stream.seek(33 * 1024 * 1024)
        stream.write(b' ')
    with pytest.raises(dataset.DatasetError, match='bounded|large'):
        dataset.build(home, out=tmp_path / 'out', today=TODAY)


def test_hardening_recheck_corruption_does_not_restore_refuted_facts(home, facts, tmp_path):
    for name, columns in (('refuted.tsv', 2), ('requested.tsv', 3)):
        path = home.shared / 'recheck' / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'\xff')
        with pytest.raises(dataset.DatasetError):
            dataset.build(home, out=tmp_path / name, today=TODAY)
        path.write_text(facts.id + '\t2026-99-99' + ('\trecheck' if columns == 3 else '') + '\n')
        with pytest.raises(dataset.DatasetError):
            dataset.build(home, out=tmp_path / name, today=TODAY)
        path.unlink()


def test_hardening_recheck_links_and_unreadable_files_fail_closed(home, facts, tmp_path, monkeypatch):
    path = home.shared / 'recheck' / 'refuted.tsv'
    path.parent.mkdir(exist_ok=True)
    outside = tmp_path / 'external.tsv'
    outside.write_text(facts.id + '\t2026-10-08\n')
    path.symlink_to(outside)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    path.unlink()
    path.write_text(outside.read_text())
    real = dataset.os.open
    def fail(name, *args, **kwargs):
        if Path(name).name == 'refuted.tsv':
            raise PermissionError(_hardening_secret())
        return real(name, *args, **kwargs)
    monkeypatch.setattr(dataset.os, 'open', fail)
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert _hardening_secret() not in str(err.value)


def test_hardening_registered_name_in_tag_is_not_published_or_echoed(home, facts, tmp_path):
    entry = home.kb / kb.ENTRIES / (facts.id + '.md')
    name = fx.PERSON_FORMS[0].split()[-1].lower()
    entry.write_text(entry.read_text().replace('tags: ecs', 'tags: ' + name))
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert name not in str(err.value).lower()
    assert not _hardening_artifacts(tmp_path / 'out')


def test_hardening_generated_template_is_screened_for_secrets(home, facts, tmp_path, monkeypatch):
    template = tmp_path / 'template.py'
    template.write_text('# ' + _hardening_secret() + '\n')
    monkeypatch.setattr(dataset, 'MCP_TEMPLATE', template)
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert _hardening_secret() not in str(err.value)
    assert not _hardening_artifacts(tmp_path / 'out')


def test_hardening_generated_service_text_is_screened_for_names(home, facts, tmp_path, monkeypatch):
    real = dataset.service_line
    monkeypatch.setattr(dataset, 'service_line', lambda service: real(service) + ' ' + fx.PERSON_FORMS[0])
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert fx.PERSON_FORMS[0] not in str(err.value)
    assert not _hardening_artifacts(tmp_path / 'out')


def test_hardening_person_in_pdf_text_is_detected(home, tmp_path):
    path = tmp_path / 'HOW-TO.pdf'
    # A compressed page keeps the identity out of the raw bytes.
    import zlib
    stream = zlib.compress(('BT /F1 12 Tf 40 700 Td (' + fx.PLANTED_PERSON
                            + ' compiled these public facts for a private review.) Tj ET').encode())
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
               b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Length ' + str(len(stream)).encode() + b' /Filter /FlateDecode >>\nstream\n'
               + stream + b'\nendstream']
    data, offsets = b'%PDF-1.4\n', [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += str(i).encode() + b' 0 obj\n' + obj + b'\nendobj\n'
    xref = len(data)
    data += b'xref\n0 6\n0000000000 65535 f \n'
    data += b''.join(('%010d 00000 n \n' % n).encode() for n in offsets[1:])
    data += b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n' + str(xref).encode() + b'\n%%EOF\n'
    assert fx.PLANTED_PERSON.encode() not in data
    path.write_bytes(data)
    problems = dataset.scan_people([path], [fx.PLANTED_PERSON], home.register)
    assert any('a person' in problem for problem in problems)
    assert fx.PLANTED_PERSON not in ' '.join(problems)


def test_hardening_privacy_scan_refuses_unreadable_and_secret_files(home, tmp_path, monkeypatch):
    path = tmp_path / 'facts.md'
    path.write_text(_hardening_secret())
    assert any('secret' in p for p in dataset.scan_people([path], [], home.register))
    path.write_bytes(b'\x00\x01')
    assert any('opaque' in p for p in dataset.scan_people([path], [], home.register))


def test_hardening_price_diagnostic_withholds_secret_identifiers(home, facts, tmp_path, monkeypatch):
    path = price.latest_snapshot(home, 'eu-de')
    data = json.loads(path.read_text())
    data['records'][0]['id'] = _hardening_secret()
    path.write_text(json.dumps(data))
    monkeypatch.setattr(price, 'fetch', lambda *a: SimpleNamespace(records=[]))
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert _hardening_secret() not in str(err.value)


def test_hardening_zero_price_sample_cannot_bypass_validation(home, facts, tmp_path):
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=tmp_path / 'out', today=TODAY, sample=0)


def test_hardening_command_failures_do_not_echo_positional_values(tmp_path, monkeypatch):
    private = _hardening_secret()
    monkeypatch.setattr(dataset.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a[0], 1))
    with pytest.raises(dataset.DatasetError) as err:
        dataset._run(['git', 'show', private], cwd=tmp_path)
    assert private not in str(err.value) and 'git show' in str(err.value)


def test_hardening_command_os_errors_are_value_free(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise PermissionError(_hardening_secret())
    monkeypatch.setattr(dataset.subprocess, 'run', fail)
    with pytest.raises(dataset.DatasetError) as err:
        dataset._run(['git', 'status'], cwd=tmp_path)
    assert _hardening_secret() not in str(err.value) and str(tmp_path) not in str(err.value)


def test_hardening_existing_tag_parser_blocks_project_escape(home, facts, tmp_path):
    entry = home.kb / kb.ENTRIES / (facts.id + '.md')
    entry.write_text(entry.read_text().replace('tags: ecs', 'tags: ../../../outside'))
    with pytest.raises((kb.KBError, dataset.DatasetError)):
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert not (tmp_path / 'outside.md').exists()


def test_hardening_existing_export_withholds_secret_fact(home, facts, tmp_path):
    entry = home.kb / kb.ENTRIES / (facts.id + '.md')
    entry.write_text(entry.read_text() + '\n' + _hardening_secret() + '\n')
    built = dataset.build(home, out=tmp_path / 'out', today=TODAY)
    rows = dataset.read_facts(built.folder / 'facts.jsonl')
    assert facts.id not in {row['id'] for row in rows}
    assert _hardening_secret() not in (built.folder / 'facts.jsonl').read_text()


def test_hardening_service_catalog_links_and_malformed_rows_are_refused(home, facts, tmp_path, monkeypatch):
    catalog = tmp_path / 'catalog.tsv'
    original = dataset.offered.CATALOG
    catalog.symlink_to(original)
    monkeypatch.setattr(dataset.offered, 'CATALOG', catalog)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    catalog.unlink()
    catalog.write_text(original.read_text() + '\ninvalid row\n')
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=tmp_path / 'out', today=TODAY)


def test_hardening_price_self_check_cannot_collide_with_real_price(home, facts, tmp_path, monkeypatch):
    raw = dict(RAW, priceAmount='9.999999 EUR')
    snapshot(home, 'eu-de', '2026-10-07', [raw])
    monkeypatch.setattr(price, 'fetch', lambda *a: SimpleNamespace(records=[price.Record.from_raw(raw)]))
    built = dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert 'live price check eu-de: 1 rows of 1 services match the API' in built.lines


def test_hardening_export_and_levels_share_one_knowledge_snapshot(home, facts, tmp_path, monkeypatch):
    real = kb.export
    entry = home.kb / kb.ENTRIES / (facts.id + '.md')
    def export_then_update(*args, **kwargs):
        result = real(*args, **kwargs)
        entry.write_text(entry.read_text() + '--- check\ntier: read\nneeds: none\n')
        return result
    monkeypatch.setattr(kb, 'export', export_then_update)
    built = dataset.build(home, out=tmp_path / 'out', today=TODAY)
    row = next(row for row in dataset.read_facts(built.folder / 'facts.jsonl') if row['id'] == facts.id)
    assert row['level'] == 'V3'


def test_hardening_open_snapshot_remains_pinned_after_path_swap(home, facts, tmp_path, monkeypatch):
    path = price.latest_snapshot(home, 'eu-de')
    outside = tmp_path / 'external.json'
    outside.write_text(_hardening_secret())
    real, swapped = dataset.os.open, []
    def swap(name, *args, **kwargs):
        fd = real(name, *args, **kwargs)
        if Path(name).name == path.name and not swapped:
            path.unlink()
            path.symlink_to(outside)
            swapped.append(True)
        return fd
    monkeypatch.setattr(dataset.os, 'open', swap)
    built = dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert swapped and built.facts == 3
    assert outside.read_text() == _hardening_secret()


def test_hardening_hardlinked_archive_is_replaced_without_changing_other_link(home, facts, tmp_path):
    base = tmp_path / 'out'
    base.mkdir()
    outside = tmp_path / 'external.zip'
    outside.write_bytes(b'keep these bytes')
    dataset.os.link(outside, base / 'tcp-facts-2026-10-08.zip')
    built = dataset.build(home, out=base, today=TODAY)
    assert outside.read_bytes() == b'keep these bytes'
    assert built.zip.read_bytes().startswith(b'PK')


def test_hardening_missing_prices_do_not_count_as_a_live_match(home, facts, tmp_path, monkeypatch):
    raw = {key: value for key, value in RAW.items() if key != 'priceAmount'}
    snapshot(home, 'eu-de', '2026-10-07', [raw])
    monkeypatch.setattr(price, 'fetch', lambda *a: SimpleNamespace(records=[price.Record.from_raw(raw)]))
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=tmp_path / 'out', today=TODAY)


def test_hardening_privacy_check_fails_closed_without_register_or_file(home, tmp_path):
    path = tmp_path / 'facts.md'
    path.write_text(fx.PERSON_FORMS[0])
    home.register.unlink()
    with pytest.raises(dataset.DatasetError):
        dataset.scan_people([path], [], home.register)
    path.unlink()
    with pytest.raises(dataset.DatasetError) as err:
        dataset.scan_people([path], [], None)
    assert str(tmp_path) not in str(err.value)


def test_hardening_download_instructions_quote_shell_metacharacters():
    import shlex
    identity = 'facts; printf planted'
    signers = '$(printf planted)/allowed signers'
    line = dataset.check_text({'identity': identity, 'signers': signers}).splitlines()[1]
    assert shlex.quote(identity) in line and shlex.quote(signers) in line
    args = shlex.split(line)
    assert args[args.index('-I') + 1] == identity and args[args.index('-f') + 1] == signers


def test_hardening_unreadable_snapshot_directory_cannot_skip_live_check(home, facts, tmp_path, monkeypatch):
    folder = price.snapshot_dir(home) / 'eu-de'
    def guard(real):
        def checked(path):
            name = dataset.os.readlink('/proc/self/fd/%d' % path) if isinstance(path, int) else str(path)
            if Path(name) == folder:
                raise PermissionError(_hardening_secret())
            return real(path)
        return checked
    monkeypatch.setattr(dataset.os, 'scandir', guard(dataset.os.scandir))
    monkeypatch.setattr(dataset.os, 'listdir', guard(dataset.os.listdir))
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert _hardening_secret() not in str(err.value)


def test_hardening_empty_linked_snapshot_directory_is_refused(home, facts, tmp_path):
    folder = price.snapshot_dir(home) / 'eu-de'
    dataset.shutil.rmtree(folder)
    outside = tmp_path / 'external-snapshots'
    outside.mkdir()
    folder.symlink_to(outside, target_is_directory=True)
    with pytest.raises(dataset.DatasetError):
        dataset.build(home, out=tmp_path / 'out', today=TODAY)
    assert list(outside.iterdir()) == []
