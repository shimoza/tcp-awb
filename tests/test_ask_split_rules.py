"""The owner's decision of 2026-11-28: the project rules split the asks. Development gets what must be fixed or
changed in the Workbench; the desk gets data movement between projects, permissions on data of another project and
every web lookup. The help of both asks says the same and a web lookup by `awb dev ask` is still taken."""
from __future__ import annotations

from awb import cli, deskask, devask, projects
from tests.test_close_the_loops import asks  # noqa: F401 (fixture)


def _rules_line() -> str:
    (line,) = [x for x in projects.RULES_FILE.read_text(encoding="utf-8").splitlines() if "`awb desk ask" in x]
    return line


def test_the_project_rules_name_the_split_and_the_one_line_report():
    line = _rules_line()
    dev, _, desk = line.partition("`awb desk ask")
    assert "`awb dev ask` is for what must be fixed or changed in the Workbench" in dev
    assert "a tool permission (settings, hooks, tool guard)" in dev
    for part in ("data movement between projects", "permissions on data of another project", "every web lookup",
                 "DNS records, Cloudflare, EIPs between projects, tenant steps"):
        assert part in desk, part
    assert '"sent to the desk: ..."' in desk and '"sent to development: ..."' in desk
    assert "—" not in line


def _help(main, argv, capsys) -> str:
    try:
        main(argv)
    except SystemExit:
        pass
    return " ".join(capsys.readouterr().out.split())


def test_the_help_of_both_asks_says_the_split(capsys):
    dev = _help(devask.main, ["--help"], capsys)
    desk = _help(deskask.main, ["--help"], capsys)
    assert "fixed or changed in the Workbench" in dev and "tool permission" in dev
    assert "data movement between projects" in desk and "web lookups" in desk


def test_a_web_lookup_by_dev_ask_is_still_taken(asks):
    """Planted: a dev ask that refuses a web lookup now that the desk takes them."""
    home, pr = asks
    assert cli.main(["dev", "ask", "look up the vendor documentation of the backup agent"]) == 0
    (path,) = (home.shared / "notices/dev").glob("*-%s-*.md" % pr.code)
    assert "vendor documentation of the backup agent" in path.read_text(encoding="utf-8")
