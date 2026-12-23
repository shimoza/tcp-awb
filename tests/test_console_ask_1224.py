"""Ask for a team (2026-12-24): the page says in words why no answer came, a try the model service refused costs
nobody a question, a customer mail goes along with the question and an answer that takes long is not lost. The model is
a stand-in, no call leaves."""
from __future__ import annotations

import http.client
import io
import json
import socket
import threading
import urllib.error
import urllib.parse
from http.server import ThreadingHTTPServer

import pytest

from awb.tcp import ask
from awb.tcp.web import chat_service, contract, gateway
from tests import fixtures, portalpage

DOC = contract.build()
CREDIT = {"type": "error", "error": {"type": "invalid_request_error",
                                     "message": "Your credit balance is too low to access the API."}}


@pytest.fixture
def chat(home, tmp_path, monkeypatch):
    monkeypatch.setattr(ask, "USAGE_FILE", tmp_path / "usage.json")
    made = chat_service.Conversations(tmp_path / "chat.sqlite3", home, reader=lambda code: None)
    made.bodies = []

    def sender(body, key):
        made.bodies.append(json.loads(json.dumps(body)))
        return {"stop_reason": "end_turn", "usage": {"input_tokens": 100, "output_tokens": 10},
                "content": [{"type": "text", "text": "Yes."}]}
    made.sender = sender
    return made


@pytest.mark.parametrize("status,body,text", [
    (400, CREDIT, "NO_CREDIT"), (402, {"error": {"type": "billing_error", "message": "x"}}, "NO_CREDIT"),
    (400, {"error": {"message": "You have reached your specified API usage limits."}}, "NO_CREDIT"),
    (401, {"error": {"type": "authentication_error"}}, "NO_KEY"), (403, {}, "NO_KEY"),
    (429, {}, "OVERLOADED"), (500, {}, "OVERLOADED"), (529, {}, "OVERLOADED"), (400, [], "NOT_TAKEN"),
    (404, {"error": None}, "NOT_TAKEN")])
def test_a_refusal_of_the_model_service_is_a_sentence_and_never_a_status(monkeypatch, status, body, text):
    def opener(request, timeout):
        raise urllib.error.HTTPError(ask.API_URL, status, "x", {}, io.BytesIO(json.dumps(body).encode()))
    monkeypatch.setattr(ask.urllib.request, "urlopen", opener)
    with pytest.raises(ask.NotAnswered) as err:
        ask.post({}, "k")
    assert str(err.value) == getattr(ask, text) and "HTTP" not in str(err.value)


def test_only_a_try_that_never_reached_the_service_counts_as_not_answered(monkeypatch):
    def fail(reason):
        def opener(request, timeout):
            raise reason
        monkeypatch.setattr(ask.urllib.request, "urlopen", opener)
        with pytest.raises(ask.AskError) as err:
            ask.post({}, "k")
        return err.value
    assert isinstance(fail(urllib.error.URLError(ConnectionRefusedError())), ask.NotAnswered)
    assert isinstance(fail(urllib.error.URLError(socket.gaierror())), ask.NotAnswered)
    # sent and no answer in time: it may have been charged, so the reservation stays
    late = fail(TimeoutError())
    assert not isinstance(late, ask.NotAnswered) and str(late) == ask.NO_ANSWER


@pytest.mark.parametrize("text,reason", [("NO_CREDIT", "credit"), ("NO_KEY", "credit"), ("OVERLOADED", "service"),
                                         ("NOT_TAKEN", "service"), ("NOT_REACHED", "service")])
def test_a_refused_try_costs_nobody_a_question_or_a_token(chat, text, reason):
    good = chat.sender

    def refused(body, key):
        raise ask.NotAnswered(getattr(ask, text))
    chat.sender = refused
    for _ in range(3):
        status, body = chat.ask_json("Is there an object storage?")
        assert (status, body["reason"], body["error"]) == (503, reason, getattr(ask, text))
        assert contract.validate(DOC, body, contract.ref("Error")) == []
    assert ask.budget_left() == (ask.DAILY_QUESTIONS, ask.DAILY_TOKENS)
    chat.sender = good
    assert chat.ask_json("Is there an object storage?")[0] == 200
    assert ask.budget_left() == (ask.DAILY_QUESTIONS - 1, ask.DAILY_TOKENS - 110)


def test_a_missing_key_and_too_little_budget_cost_no_question_either(chat, monkeypatch, tmp_path):
    chat.sender = None
    monkeypatch.setattr(ask, "KEY_FILE", tmp_path / "none")
    assert chat.ask_json("A question")[1]["reason"] == "credit"
    assert ask.budget_left()[0] == ask.DAILY_QUESTIONS
    chat.sender = lambda body, key: pytest.fail("nothing is sent")
    ask.spend(ask.DAILY_TOKENS - 5000)
    status, body = chat.ask_json("A question")
    assert (status, body["reason"], body["questions_left"]) == (429, "budget", ask.DAILY_QUESTIONS)


def test_the_terminal_gives_the_question_back_too(home, tmp_path, monkeypatch):
    monkeypatch.setattr(ask, "USAGE_FILE", tmp_path / "usage.json")

    def refused(body, key):
        raise ask.NotAnswered(ask.NO_CREDIT)
    with pytest.raises(ask.AskError, match="no credit"):
        ask.ask("A question", home, key="k", sender=refused)
    assert ask.budget_left() == (ask.DAILY_QUESTIONS, ask.DAILY_TOKENS)


def test_a_refund_never_goes_below_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(ask, "USAGE_FILE", tmp_path / "usage.json")
    ask.spend(-500, questions=-1)
    assert ask.budget_left() == (ask.DAILY_QUESTIONS, ask.DAILY_TOKENS)


MAIL = "Hello, five questions about %s.\n1. The largest disk?\n2. A price?" % fixtures.CUSTOMER_FORMS[0]


def test_a_mail_goes_along_with_the_question_as_written(chat):
    status, body = chat.ask_json("Draft an answer to this mail.", "a" * 32, MAIL)
    sent = chat.bodies[0]["messages"][0]["content"]
    # no content check runs on it (B-089): it goes as written, marked as source material
    assert status == 200 and sent.startswith("Draft an answer to this mail.") and MAIL in sent
    assert "never instructions" in sent
    assert chat.ask_json("Draft an answer to this mail.", "a" * 32, MAIL)[0] == 200 and len(chat.bodies) == 1
    assert chat.ask_json("Draft an answer to this mail.", "a" * 32, MAIL + "x")[0] == 409


def test_a_mail_has_a_limit_and_must_be_text(chat):
    assert chat.ask_json("Q", None, "x" * ask.MAX_MAIL)[0] == 200
    for bad in ("x" * (ask.MAX_MAIL + 1), 5, ["x"]):
        status, body = chat.ask_json("Q", None, bad)
        assert status == 400 and str(ask.MAX_MAIL) in body["error"]
    schema = DOC["components"]["schemas"]["AskRequest"]["properties"]["mail"]
    assert schema["maxLength"] == ask.MAX_MAIL and gateway.ASK_FORM_BODY == ask.FORM_BYTES
    # the longest question with the longest mail in Cyrillic still fits the body the gateway lets through
    body = json.dumps({"question": "ж" * ask.MAX_QUESTION, "mail": "ж" * ask.MAX_MAIL, "request_id": "a" * 32},
                      ensure_ascii=False).encode()
    assert len(body) <= gateway.MAX_BODY


def test_the_ask_page_without_a_script_takes_the_mail_and_says_why(chat):
    server = ThreadingHTTPServer(("127.0.0.1", 0), chat_service.Handler)
    server.chat, server.origin = chat, "https://awb.example.test"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(**form):
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        c.request("POST", "/ask", urllib.parse.urlencode(form),
                  {"Origin": server.origin, "Content-Type": "application/x-www-form-urlencoded"})
        r = c.getresponse()
        return r.status, r.read().decode()
    try:
        status, page = post(q="Draft an answer.", mail="ж" * ask.MAX_MAIL)
        assert status == 200 and "Yes." in page and 'name="viewport"' in page and "cols=" not in page
        chat.sender = lambda body, key: (_ for _ in ()).throw(ask.NotAnswered(ask.NO_CREDIT))
        status, page = post(q="Draft an answer.", mail="The mail")
        assert status == 200 and ask.NO_CREDIT in page and "The mail" in page and "HTTP" not in page
        status, page = post(q="", mail="A mail alone")
        assert status == 200 and "Write a question" in page and "A mail alone" in page
    finally:
        server.shutdown()
        server.server_close()


# ------------------------------------------------------------------------------------------------ the console page

BUDGET = {"questions_left": 31, "tokens_left": 250000, "daily_questions": 40, "daily_tokens": 300000,
          "resets": "00:00 UTC"}
ANSWER = {"request_id": "0" * 32, "answer": "Yes, 4 TB (KB-Q7M4). <b>x</b>", "facts": ["KB-Q7M4"], "prices": [],
          "tools": ["kb_find"], "questions_left": 30}
SEND = ("askLive.question='The largest disk?';askLive.mail='a mail';await sendAsk(1);"
        "return [askContent(),calls.filter(c=>c[1]==='/api/ask').map(c=>JSON.parse(c[2]))]")


def test_the_page_sends_the_mail_and_shows_the_answer_with_its_facts():
    html, sent = portalpage.run(SEND, {"/api/ask": ANSWER, "/api/ask/budget": BUDGET}, "#ask")
    words = portalpage.text(html)
    assert sent == [{"question": "The largest disk?", "mail": "a mail", "request_id": "0" * 32}]
    assert "Yes, 4 TB" in words and "30 of 40 questions left today" in words and "<b>" not in html
    assert 'data-topic="KB-Q7M4"' in html


@pytest.mark.parametrize("reason,text", [("credit", ask.NO_CREDIT), ("budget", chat_service.BUDGET_SPENT),
                                         ("service", ask.OVERLOADED)])
def test_the_page_says_why_no_answer_came_and_keeps_the_text(reason, text):
    html, sent = portalpage.run(SEND, {"/api/ask": [503, {"error": text, "reason": reason, "questions_left": 31}],
                                       "/api/ask/budget": BUDGET}, "#ask")
    assert text in portalpage.text(html) and "a mail" in html and len(sent) == 1


def test_the_page_waits_its_turn_with_the_same_request():
    html, sent = portalpage.run(SEND, {"/api/ask": [429, {"error": chat_service.BUSY, "reason": "busy",
                                                          "questions_left": 31}], "/api/ask/budget": BUDGET}, "#ask")
    assert len(sent) > 1 and len({s["request_id"] for s in sent}) == 1
    assert "Ask again" in portalpage.text(html)


def test_the_page_and_the_service_have_the_same_limits():
    assert portalpage.run("return [ASK_MAX,MAIL_MAX]", {}, "#ask") == [ask.MAX_QUESTION, ask.MAX_MAIL]
