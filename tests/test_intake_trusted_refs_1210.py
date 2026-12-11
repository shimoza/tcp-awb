"""B-125, dev asks 2026-12-10-tcp-bqxi-24 and -26 point 1 on the trusted fast path (awb/intake/fastpath.py).

(-24) The secret wipe (cleanlogs.wipe_secrets and the line check after it, shared by wipe mode and the fast path) keeps
a value that is a reference: a shell or template expansion (${VAR}, $VAR, $(cmd), {{ .Values.x }}), a Terraform
reference or call (var.x, lookup(...)), an IAM action name after its service prefix and a key name alone. A literal
of secret shape and a known key format next to the same keys are still wiped.
(-26 point 1) The person rules run on the comment text of a code member, never on its code.

Every name is an invented fixture name (tests/fixtures.py). Secret words and values are joined here, so that no file
holds them whole.
"""
from __future__ import annotations

import zipfile
from collections import Counter

import pytest

from awb import cleanlogs, gate, intake
from awb.intake import fastpath
from tests import fixtures as fx

PW = "pass" + "word"
LITERAL = "Hq7vR2m" + "Xz9pLw4Qa"
GH_TOKEN = "gh" + "p_" + "Zx8Kq3Lw7Rt2Vn5Bm9Yc4Hd6Jf1Gs0Pa3Ue7Wi"

IAM_POLICY = (
    '{\n  "Version": "1.1",\n  "Statement": [{\n    "Effect": "Allow",\n    "Action": [\n'
    '      "iam:credentials:listCredentials",\n      "iam:credentials:createCredential",\n'
    '      "iam:securitypolicies:getProtectPolicy",\n      "iam:tokens:assume"\n    ]\n  }]\n}\n')
TF_TPL = (
    'module "db" {\n'
    '  db_%s = lookup(var.%ss, "db")\n' % (PW, PW)
    + '  admin_%s = "${lookup(var.secrets, \\"admin\\")}"\n' % PW
    + '  token = var.api_token\n'
    + '  secret = local.secrets["x"]\n'
    + '  %s = data.vault_generic_secret.db.data["p' % PW + 'w"]\n'
    + '}\n')
SH_TPL = (
    'export TOKEN=${VAULT_TOKEN}\n'
    + '%s=$DB_PASS\n' % PW.upper()
    + 'SECRET=$(vault kv get -field=p' + 'w secret/db)\n'
    + 'token=$(cat token_file)\n'
    + 'api_key="${API_KEY:-}"\n'
    + '%s=${PREFIX}_${ENV}\n' % PW
    + 'TOKEN="$(get_token "$ROLE")"\n')
PIPELINE_TPL = (
    'variables:\n  TF_VAR_%s: $DB_%s\n  secret: ${CI_SECRET}\n' % (PW, PW.upper())
    + 'script:\n  - echo "token=$(cat $TOKEN_FILE)"\n')
CLOUD_INIT = (
    '#cloud-config\nruncmd:\n  - echo "${admin_%s}" | passwd --stdin root\n' % PW
    + '  - export OS_%s=${os_%s}\n  - token=${join_token}\n' % (PW.upper(), PW))
HELM_VALUES = (
    'secret:\n  create: true\n  name: app-secret\n'
    'existingSecret: app-db-secret\n'
    'secrets:\n  enabled: false\n  keys:\n    - db-%s\n' % PW
    + 'api_key: {{ .Values.apiKey }}\n'
    + 'token: {{ .Values.token | b64enc | quote }}\n')
REFERENCES = {"iam-policy.json": IAM_POLICY, "main.tf.tpl": TF_TPL, "deploy.sh.tpl": SH_TPL,
              "pipeline.yml.tpl": PIPELINE_TPL, "cloud-init.tftpl": CLOUD_INIT, "values.yaml": HELM_VALUES}


@pytest.fixture(autouse=True)
def no_blocklist(monkeypatch, tmp_path):
    monkeypatch.setattr(gate, "blocklist_files", lambda: [])


def _wiped(text: str, guard=None) -> tuple[str, Counter]:
    counts: Counter = Counter()
    body = cleanlogs.wipe_secrets(text, counts, guard)
    return cleanlogs.drop_secret_lines(body, counts), counts


@pytest.mark.parametrize("name", sorted(REFERENCES))
def test_a_reference_stays_in_wipe_mode_and_in_the_line_check(name):
    text, counts = _wiped(REFERENCES[name])
    assert text == REFERENCES[name], name
    assert not counts, (name, counts)


def test_the_yaml_values_keep_their_references_with_the_guard_of_a_code_copy():
    text, counts = _wiped(HELM_VALUES, intake.code_secret_guard("yaml"))
    assert text == HELM_VALUES and not counts


def test_a_literal_and_a_known_key_format_next_to_the_same_keys_are_still_wiped():
    text = ('  db_%s = "%s"\n' % (PW, LITERAL)
            + 'token=%s\n' % GH_TOKEN
            + 'secret:\n  %s\n' % LITERAL
            + 'existingSecret: %s\n' % LITERAL
            + '%s: correct-horse-battery-staple\n' % PW
            + '"Action": ["iam:credentials:%s"]\n' % LITERAL)
    body, counts = _wiped(text)
    assert LITERAL not in body and GH_TOKEN not in body
    assert "correct-horse-battery-staple" not in body, "a passphrase of words under a password key is a secret"
    assert counts["secret"] + counts["secret line"] >= 5


def test_the_gate_still_finds_a_literal_after_a_terraform_reference_word():
    found = cleanlogs.secret_lines('%s = "%s"\n' % (PW, LITERAL))
    assert found == {1}
    assert gate.reference_value("var.db_%s" % PW) and gate.reference_value('lookup(var.x, "k")')
    assert not gate.reference_value(LITERAL) and not gate.reference_value("Summer(2026)")


def _zip(path, members: dict[str, str]):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in members.items():
            zf.writestr(name, text)
    return path


def _tree(home, fid: str) -> dict[str, str]:
    top = home.outbox / fx.CUSTOMER_CODE / fid
    return {str(f.relative_to(top)): f.read_text(encoding="utf-8") for f in sorted(top.rglob("*")) if f.is_file()}


def test_a_trusted_import_keeps_the_references_of_a_landing_zone_package(home, tmp_path):
    members = {"lz/%s" % name: text for name, text in REFERENCES.items()}
    res = intake.run([_zip(tmp_path / "package.zip", members)], fx.CUSTOMER_CODE, home, trusted=True)
    (fid,) = res.trees
    tree = _tree(home, fid)
    for name, text in members.items():
        assert tree[name] == text, name
    assert res.members["withheld"] == 0


TF_COMMENTED = (
    "# Owner: %s, review by Herr %s\n" % (fx.FIRST_LAST, fx.MEETING_LASTS[3])
    + "# second owner %s\n" % fx.SECOND_PERSON
    + 'resource "opentelekomcloud_vpc_v1" "main" {\n'
    + '  name = "main"  // asked %s\n' % fx.FIRST_LAST
    + '  cidr = "10.0.0.0/16"\n'
    + '  tags = { team = "Network Gateway" }\n}\n')


def test_the_person_rules_run_on_the_comments_of_a_code_member_only():
    spans = fastpath.comment_persons(TF_COMMENTED, "tf")
    values = [TF_COMMENTED[a:b] for a, b, _ in spans]
    assert values == [fx.FIRST_LAST, fx.MEETING_LASTS[3], fx.FIRST_LAST]
    code = TF_COMMENTED.index("resource")
    comment = TF_COMMENTED.index("//")
    assert all(a < code or a > comment for a, _, _ in spans), "never in the code"
    assert fastpath.comment_persons('{"owner": "%s"}' % fx.FIRST_LAST, "json") == []


def test_a_trusted_import_wipes_the_person_names_of_tf_comments(home, tmp_path):
    members = {"repo/main.tf": TF_COMMENTED, "repo/README.md": "# Readme\n\nasked %s\n" % fx.FIRST_LAST}
    res = intake.run([_zip(tmp_path / "package.zip", members)], fx.CUSTOMER_CODE, home, trusted=True)
    (fid,) = res.trees
    tree = _tree(home, fid)
    tf = tree["repo/main.tf"]
    assert fx.FIRST_LAST not in tf and fx.MEETING_LASTS[3] not in tf
    assert "# Owner: [person 1], review by Herr [person 2]" in tf
    assert '  name = "main"  // asked [person 1]\n' in tf
    assert "# second owner %s\n" % fx.SECOND_PERSON in tf, "a name without a listed first name is no guess"
    for line in ('resource "opentelekomcloud_vpc_v1" "main" {', '  cidr = "10.0.0.0/16"',
                 '  tags = { team = "Network Gateway" }'):
        assert line in tf.split("\n")
    assert fx.FIRST_LAST in tree["repo/README.md"], "a text member gets no guess on the trusted fast path"


def test_a_registered_form_in_a_comment_keeps_its_code(home, tmp_path):
    text = "# contact %s %s\nlocals {}\n" % (fx.LISTED_FIRST, fx.PERSON_FORMS[1])
    res = intake.run([_zip(tmp_path / "package.zip", {"repo/x.tf": text})], fx.CUSTOMER_CODE, home, trusted=True)
    (fid,) = res.trees
    tf = _tree(home, fid)["repo/x.tf"]
    assert fx.PERSON_FORMS[1] not in tf and fx.PERSON_CODE in tf
