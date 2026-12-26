"""Version 12: the hotel's own small model gets the first try at simple questions – if it has passed, and never unchecked."""

import asyncio
import json

import pytest

from app.llm import small
from app.training import report
from tests.fake_model import answer, scripted
from tests.test_workflow import sse_events

FACTS = "Parken\nUnsere Tiefgarage kostet 22 EUR pro Tag."


class FakeSmall:
    ready = True

    def __init__(self, text):
        self.text, self.asked = text, []

    async def answer(self, facts, question, language):
        self.asked.append((facts, question, language))
        why = small.problem(self.text, facts, question, language)
        return (None, f"passed on: {why}") if why else (self.text, "ok")


@pytest.mark.parametrize("text, why", [
    ("Das Parken in der Tiefgarage kostet 22 EUR pro Tag.", None), ("Das Parken kostet 25 EUR pro Tag.", "invented_number"), ("Parking costs 22 EUR per day in our garage.", "language"),
    ("Leider liegen mir dazu keine Informationen vor. Die Rezeption hilft gern.", "does not know"), ("Unsere Tiefgarage steht Ihnen gern zur Verfügung.", "no number"), ("", "length")])
def test_what_the_code_catches(text, why):
    found = small.problem(text, FACTS, "Was kostet das Parken?", "de")
    assert found is None if why is None else why in found


def test_only_questions_that_need_nothing_but_the_facts():
    assert small.suitable("Was kostet das Parken?") and small.suitable("Is there a gym?")
    for q in ("Hat die Sauna heute offen?", "When does the bar close tomorrow?", "À quelle heure ouvre le spa dimanche ?", "Ist die Bar jetzt offen?"):
        assert not small.suitable(q), q


def test_one_or_two_passages():
    hits = [{"section": "A", "text": "a", "score": .7}, {"section": "B", "text": "b", "score": .65}, {"section": "C", "text": "c", "score": .64}]
    assert small.facts_of([{"results": hits}], .5) == "A\na\n\nB\nb"
    assert small.facts_of([{"results": [hits[0], {**hits[1], "score": .55}]}], .5) == "A\na"
    assert small.facts_of([{"results": [{**hits[0], "score": .4}]}], .5) == ""


@pytest.fixture
def parking(monkeypatch):
    """The search finds the parking section with a good score (the hashing embedding cannot)."""
    monkeypatch.setattr("app.agent.workflow.facts_found", lambda r: True)
    monkeypatch.setattr("app.agent.workflow.facts_of", lambda r, least: FACTS)


def test_a_good_answer_needs_no_large_model(make_client, parking, monkeypatch):
    own = FakeSmall("Das Parken in der Tiefgarage kostet 22 EUR pro Tag.")
    monkeypatch.setattr("app.services._small", lambda settings: lambda: own)
    client = make_client(scripted(intent="hotel_info"))  # the large model has nothing to say: a call would fail
    events = sse_events(client.post("/api/chat", json={"message": "Was kostet das Parken?", "room_number": "208"}))
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert events[-1]["answer"] == own.text and trace["served_from"] == "small" and trace["status"] == "ok"
    assert any(s["name"] == "small_model" and s["output"]["result"] == "ok" for s in trace["steps"])
    assert own.asked == [(FACTS, "Was kostet das Parken?", "de")]


def test_a_bad_answer_goes_to_the_large_model(make_client, parking, monkeypatch):
    own = FakeSmall("Das Parken kostet 99 EUR pro Tag.")
    monkeypatch.setattr("app.services._small", lambda settings: lambda: own)
    client = make_client(scripted(answer("Das Parken kostet 22 EUR pro Tag."), intent="hotel_info"))
    events = sse_events(client.post("/api/chat", json={"message": "Was kostet das Parken?", "room_number": "208"}))
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert events[-1]["answer"] == "Das Parken kostet 22 EUR pro Tag." and trace["served_from"] == "lookup"
    assert any("invented_number" in str(s["output"]) for s in trace["steps"] if s["name"] == "small_model")


def test_it_only_starts_with_the_weights_that_passed(settings, tmp_path, monkeypatch):
    on = settings.model_copy(update={"small_model": "auto", "small_model_dir": tmp_path})
    monkeypatch.setattr(small, "REPORT", tmp_path / "report.json")
    assert small.state(settings)[0] is False and "nicht bestanden" in small.state(on)[1]
    (tmp_path / "adapter").mkdir()
    (tmp_path / "adapter" / "adapters.safetensors").write_bytes(b"weights")
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    (tmp_path / "venv" / "bin" / "python").write_text("")
    gate = {"passed": True, "weights": small.fingerprint(tmp_path)}
    (tmp_path / "report.json").write_text(json.dumps({"gate": gate}))
    assert small.state(on) == (True, "")
    (tmp_path / "adapter" / "adapters.safetensors").write_bytes(b"other weights")
    assert "ein anderes" in small.state(on)[1]
    (tmp_path / "report.json").write_text(json.dumps({"gate": {**gate, "passed": False}}))
    assert asyncio.run(small.start(on)) is None


def test_the_exam_counts_what_gets_past_the_check(monkeypatch):
    monkeypatch.setattr(small, "fingerprint", lambda folder: "abc")
    case = {"facts": FACTS, "question": "Was kostet das Parken?", "language": "de", "key": "22 EUR", "answerable": True}
    good, caught, slipped = ({"answer": a, "ms": 400} for a in ("Es kostet 22 EUR pro Tag.", "Es kostet 99 EUR pro Tag.", "Die Garage kostet etwas."))

    def sit(own, question="Was kostet das Parken?"):
        cases = [{**case, "question": question}] * len(own)
        teacher = [good] * len(own)
        return report.exam(cases, {"tuned": own, "teacher": teacher}, {"tuned": [report.check(a["answer"], case) for a in own], "teacher": [[]] * len(own)})
    assert sit([good] * 40)["passed"]
    assert sit([good] * 30 + [caught] * 10)["passed"], "the large model takes over what the code catches"
    assert not sit([good] * 10 + [caught] * 30)["passed"], "too few answers of its own"
    failed = sit([good] * 30 + [slipped] * 10, "Erzählen Sie mir etwas über das Parken?")
    assert not failed["passed"] and len(failed["slipped"]) == 10
