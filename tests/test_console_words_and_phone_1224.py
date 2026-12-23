"""The console at phone size and in words a stranger knows (2026-12-24): wide tables turn into cards that name their
columns, the menu offers nothing the site does not serve and the tiles say what they mean. Invented projects."""
from __future__ import annotations

import re

from awb.tcp.web import gateway
from tests import portalpage

PROJECT = {"code": "tcp-q7m4", "kind": "query", "customer": "none", "state": "active", "created": "2026-12-01",
           "goal": "Compare storage", "goal_redacted": False, "open_items": 1, "live_resources": 0,
           "updated": "2026-12-23T10:00:00+00:00", "status": None}


def test_the_project_and_resource_tables_name_every_column_on_a_phone():
    html = portalpage.run("await refreshProjects();return projectTable(projects)",
                          {"/api/projects": {"projects": [PROJECT], "source": "x", "fetched_at": "x"}}, "#projects")
    assert 'class="table-wrap cards"' in html
    for label in ("Kind", "Customer", "Status", "Open items", "Resources", "Updated"):
        assert 'data-label="%s"' % label in html, label
    page = portalpage.PORTAL.read_text(encoding="utf-8")
    assert 'class="table-wrap cards tenant-resource-table"' in page and 'data-label="AWB project"' in page
    # the cards are as tall as they are: a height limit let them run over the footer of the panel
    assert ".cards.tenant-resource-table{max-height:none}" in page


def test_the_menu_has_customers_only_where_the_site_serves_them():
    reader, owner = ({"can_create": x, "can_request": not x, "requests": [], "kinds": ["query"]} for x in (False, True))
    code = "await loadRequests();return [$('#nav').innerHTML,availableSections().map(s=>s[0])]"
    nav, ids = portalpage.run(code, {"/api/project-requests": reader}, "#projects")
    assert "customers" not in ids and "#customers" not in nav and {"ask", "availability"} <= set(ids)
    nav, ids = portalpage.run(code, {"/api/project-requests": owner}, "#projects")
    assert "customers" in ids and "#customers" in nav


def test_the_health_tiles_say_what_they_are():
    tiles = [{"id": i, "label": label, "state": "ok", "value": "v", "detail": None} for i, label in (
        ("vault", "Vault"), ("keys", "Key service"), ("runner", "Build runner"), ("release", "Live release"),
        ("disk", "Disk free"), ("web", "awb-web"), ("new", "A new tile"))]
    words = portalpage.text(portalpage.run(
        "await refreshHealth();return healthBlock()",
        {"/api/health": {"health": tiles, "now": [], "generated_at": "2026-12-23T10:00:00Z"}}, "#overview"))
    for need in ("Customer names", "Cloud access", "Software builds", "Installed version", "Free disk", "Web server",
                 "A new tile"):
        assert need in words, need
    assert "awb-web" not in words


def test_the_sign_out_page_looks_like_the_sign_in_page_and_fits_a_phone():
    page = gateway.sign_out_page().decode()
    assert 'name="viewport"' in page and "<style>" in page and 'action="/logout"' in page
    assert not re.search(r"https?://", page)
