"""The lab findings of the attacker review of 2026-12-06 (presentations/review-2026-12-06/FINDINGS.md): L2 an IAM
grant made with PUT is recorded again. Every id
here is invented."""
from __future__ import annotations

from awb.tcp import labadmin
from tests.test_lab_creates_table import U1, U2
from tests.test_lr_lab_runs import P_DE


# --------------------------------------------------------------------------- L2


def test_l2_an_iam_grant_made_with_put_is_recorded_with_the_delete_that_takes_it_back():
    """c68dd58 made every PUT to a platform id no create (the rename of a subnet). IAM grants a role and adds a user
    to a group exactly so; the end no longer took the grant back and reported clean."""
    domain, group, role, user = "d" * 32, "1c" * 16, "2d" * 16, "3e" * 16
    for path, label in (("/v3/domains/%s/groups/%s/roles/%s" % (domain, group, role), "iam roles"),
                        ("/v3/projects/%s/groups/%s/roles/%s" % (P_DE, group, role), "iam roles"),
                        ("/v3/groups/%s/users/%s" % (group, user), "iam users")):
        made = labadmin.creates("PUT", "iam", path, {}, 204, None, "eu-de", absent=True)
        assert [(m["label"], m["delete"]["method"], m["delete"]["path"]) for m in made] == [(label, "DELETE", path)]
        # a grant that was there (the read before answered 204) is no create
        assert labadmin.creates("PUT", "iam", path, {}, 204, None, "eu-de", absent=False) == []
    # the rename of a subnet stays no create
    assert labadmin.creates("PUT", "vpc", "/v1/%s/vpcs/%s/subnets/%s" % (P_DE, U1, U2), {}, 200, {}, "eu-de",
                            absent=True) == []
