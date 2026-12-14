"""The local model of `awb clean --llm` after the first measure on the owner's Mac (2026-12-14, a model of 3 billion
parameters): it found every name the rules missed, wiped terms in 22 of 85 transcripts and gave no valid JSON for 17 of 83
pieces. And the register of the laptop: a company typed with its legal form is found without it. Invented names only."""
from awb import cleanlm, laptop, register
from awb.clean import run

NAME = "Wrzlbrm"


def _run(tmp_path, monkeypatch, text, model=None, form="Zyxwo GmbH"):
    monkeypatch.setenv("AWB_LAPTOP_HOME", str(tmp_path / "home"))
    laptop.init()
    register.add(laptop.register_path(), "CUST-Q7M4", "CUST", form)
    source = tmp_path / "call.txt"
    source.write_text(text, encoding="utf-8")
    run([source], "tcp-q7m4", "docs", tmp_path / "out", say=lambda *a: None, llm=model)
    return (tmp_path / "out" / "call.clean.md").read_text(encoding="utf-8")


class _Model:
    """A model that answers `spans` for each piece, and nothing valid for a piece longer than `limit`."""

    def __init__(self, spans, limit=10 ** 6):
        self.spans, self.limit, self.sent, self.missed, self.asked = spans, limit, 0, 0, []

    def ask(self, piece):
        self.sent += 1
        self.asked.append(len(piece))
        if len(piece) > self.limit:
            self.missed += 1
            return None
        return [s for s in self.spans if s["text"] in piece]


def test_a_company_typed_with_its_legal_form_is_found_without_it(tmp_path, monkeypatch):
    clean = _run(tmp_path, monkeypatch, "peter said the vpn to zyxwo is not ready\n")
    assert "zyxwo" not in clean and "CUST-Q7M4" in clean
    assert laptop.short_name("Zyxwo GmbH & Co. KG") == "Zyxwo"
    assert laptop.short_name("Energie AG") is None, "a plain word alone is no name of a customer"
    assert len(register.load(laptop.register_path())) == 1, "the register holds what was typed"


def test_a_term_the_model_proposes_stays_and_a_name_goes(tmp_path, monkeypatch):
    spans = [{"text": t, "kind": "company"} for t in ("Datenbank", "Load Balancer", "ECS")]
    model = _Model(spans + [{"text": NAME.lower(), "kind": "person"}])
    clean = _run(tmp_path, monkeypatch, "die Datenbank hinter dem Load Balancer und die ECS baut wohl %s\n"
                 % NAME.lower(), model)
    assert "Datenbank" in clean and "Load Balancer" in clean and "ECS" in clean and NAME.lower() not in clean
    assert not cleanlm.is_term("Anna %s" % NAME) and not cleanlm.is_term(NAME) and cleanlm.is_term("Speaker 1")


def test_a_piece_without_a_valid_answer_is_asked_again_in_halves():
    model = _Model([], limit=300)
    text = "wir bauen die ecs und das vpn heute. " * 12
    _, _, stats = cleanlm.model_pass(None, text, "x", model, {}, public=frozenset())
    assert model.missed == 0 and stats["missed"] == 0 and stats["sent"] == 3 and max(model.asked[1:]) <= 300


def test_the_whole_objects_of_a_cut_answer_count():
    cut = '[{"text": "%s", "kind": "person"}, {"text": "Zyx' % NAME
    assert cleanlm.parse_spans(cut) == [{"text": NAME, "kind": "person"}]
    assert cleanlm.parse_spans('{"text": "%s", "kind": "person"}' % NAME) == [{"text": NAME, "kind": "person"}]
    assert cleanlm.parse_spans("there are no names") is None


def test_initials_of_a_speaker_go_also_when_they_are_a_unit_elsewhere(tmp_path, monkeypatch):
    model = _Model([{"text": "TB", "kind": "person"}])
    clean = _run(tmp_path, monkeypatch, "TB: the disk is full\nTQ: how full\nTB: all of it\n", model)
    assert "TB" not in clean
    model = _Model([{"text": "TB", "kind": "person"}])
    other = tmp_path / "second"
    other.mkdir()
    assert "2 TB" in _run(other, monkeypatch, "the disk has 2 TB and the copy has 4 TB\n", model)
    assert cleanlm._speaks("TB", "TB 00:12\nyes") and not cleanlm._speaks("TB", "a disk of 2 TB: full")


def test_the_measure_names_the_cases_that_leak_or_lose(monkeypatch):
    lines = []
    cleanlm.measure(only=["transcripts"], say=lines.append)
    assert any(x.strip().startswith("transcripts ") and x.endswith(": leak") for x in lines[4:]), lines
