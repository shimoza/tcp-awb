"""Security review of 2026-12-22, I6 (awb/labnames.py): the list of resource names finds a recorded name also when it
is written another way. Each rule was counted on the knowledge base before it was built and only the ones that hold
no fact of today are in. Every name here is invented (tests/fixtures.py)."""
from __future__ import annotations

import pytest

from awb import labnames
from tests import fixtures as fx

ACR = fx.LAB_ACRONYM
SERVER = fx.LAB_SERVER                      # ACR-Summit-Test
HOST = fx.LAB_HOST                          # acrweb01
WORD = fx.LAB_SERIES_WORD
SERIES = fx.LAB_SERIES_SERVER               # WORD-Edge-Front


@pytest.fixture
def names(home):
    return labnames.Names([SERVER, HOST, SERIES, "deny-all-in"])


def test_the_invented_names_are_what_the_rules_need(home):
    assert labnames.is_resource_name(SERVER) and labnames.is_resource_name(HOST)
    assert not labnames._known(WORD.casefold()) and len(WORD) >= labnames.SERIES_MIN
    assert labnames._known("edge") and labnames._known("front")


@pytest.mark.parametrize("text", [
    "the name %s answered 200" % SERVER,
    "the name %s answered 200" % SERVER.replace("-", " "),
    "host %s answered" % HOST,
])
def test_a_name_as_it_was_recorded_is_found_as_before(names, text):
    assert names.count(text) == 1


@pytest.mark.parametrize("dash", ["\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212"])
def test_a_name_with_another_dash_as_its_hyphen_is_found(names, dash):
    assert names.count("the name %s answered 200" % SERVER.replace("-", dash)) == 1


def test_a_name_with_its_parts_written_together_is_found(names):
    assert names.count("the name %s answered 200" % SERVER.replace("-", "")) == 1
    assert names.count("the name %s2 answered 200" % SERVER.replace("-", "").lower()) == 1


@pytest.mark.parametrize("text", [
    "the name %s2 answered 200" % SERVER,
    "the name %s-02 answered" % SERVER.rsplit("-", 1)[0] + " and %s-7 too" % SERIES.rsplit("-", 1)[0],
    "the names %s1 and %s2" % (SERIES, SERIES),
])
def test_the_same_name_with_another_number_at_its_end_is_found(names, text):
    assert names.count(text) >= 1


def test_a_name_recorded_with_a_number_is_found_without_it(home):
    names = labnames.Names([SERVER + "3"])
    assert names.count("the name %s answered 200" % SERVER) == 1
    assert names.count("the name %s4 answered 200" % SERVER) == 1


@pytest.mark.parametrize("text", [
    "host %s answered" % HOST.replace("01", "02"),
    "host %s answered" % HOST.replace("01", "117"),
    "host %s.example.internal answered" % HOST.upper(),
    "host %s.example.internal answered" % HOST,
])
def test_a_host_beside_a_recorded_one_and_a_host_with_its_domain_are_found(names, text):
    assert names.count(text) == 1


@pytest.mark.parametrize("text", [
    "servers named %s-Edge-* are listed" % WORD,
    "the servers %s-Edge-01 and %s-Edge-02" % (WORD, WORD),
    "the %s edge servers" % WORD.lower(),
])
def test_the_first_parts_of_a_name_up_to_its_long_unknown_part_are_a_series(names, text):
    assert names.count(text) >= 1


@pytest.mark.parametrize("text", [
    "we deny all in the group",
    "the policy deny-all-in-2 is not ours",                 # a name of known words only has no variants
    "a test of the edge front",
    "web01 and web02 answered, node-1 and node-2 did not",
    "the flavor s3.large.2 and the image Standard_Ubuntu_24.04_amd64_bios_latest",
    "the test2 run and the summit-test of the week",
])
def test_known_words_stay_free(names, text):
    assert names.count(text) == 0


def test_a_short_unknown_part_opens_no_series(names):
    """Counted on the knowledge base: a part of three or four letters as a series of its own holds hundreds of facts
    that name no resource, so only a part of SERIES_MIN letters or more does."""
    assert len(ACR) < labnames.SERIES_MIN
    assert names.count("the %s-Summit servers of the week" % ACR) == 0


def test_a_key_pair_and_a_key_alias_of_a_call_are_recorded(home):
    got = labnames.call_names("POST", "ecs", "/v2.1/{project_id}/os-keypairs",
                              {"keypair": {"key_name": ACR + "-ops-key"}}, None)
    assert got == {ACR + "-ops-key"}
    got = labnames.call_names("POST", "kms", "/v1.0/{project_id}/kms/create-key", {"key_alias": ACR + "-disk-key"}, None)
    assert got == {ACR + "-disk-key"}
