"""Version 9.1: a knowledge query with several questions is searched part by part."""

from types import SimpleNamespace

import pytest

from app.rag.decompose import merge_round_robin, split_query


@pytest.mark.parametrize("query,parts", [
    ("Wann muss ich auschecken, und darf ich meinen Hund mitbringen?",
     ["Wann muss ich auschecken", "darf ich meinen Hund mitbringen?"]),
    ("Wann ist Check-out? Darf ich einen Hund mitbringen?", ["Wann ist Check-out?", "Darf ich einen Hund mitbringen?"]),
    ("What time is breakfast and can I park in the garage?", ["What time is breakfast", "can I park in the garage?"]),
    ("Darf ich meinen Hund mitbringen?", ["Darf ich meinen Hund mitbringen?"]),
    ("Frühstück vom 10. bis 12. Dezember", ["Frühstück vom 10. bis 12. Dezember"]),  # dates are no sentence ends
    ("Hund und Katze erlaubt?", ["Hund und Katze erlaubt?"]),  # "und" without a second question
])
def test_split_query(query, parts):
    assert split_query(query) == parts


def test_round_robin_keeps_the_best_of_every_part():
    h = lambda i: SimpleNamespace(id=i)  # noqa: E731
    a, b = [h("a1"), h("a2"), h("a3"), h("x")], [h("b1"), h("x"), h("b3"), h("b4")]
    assert [r.id for r in merge_round_robin([a, b], 4)] == ["a1", "b1", "a2", "x"]
    assert [r.id for r in merge_round_robin([a], 2)] == ["a1", "a2"]
    assert merge_round_robin([[], []], 4) == []


def test_a_list_of_topics_is_searched_topic_by_topic():
    """Version 11: one question about three topics missed the breakfast passage."""
    assert split_query("Was sollte ich über das Frühstück, das Parken und den Spa wissen?") == ["das Frühstück", "das Parken", "den Spa"]
    assert split_query("What should I know about breakfast, parking and the pool?") == ["breakfast", "parking", "the pool"]
    for one in ("Gibt es Handtücher und einen Bademantel?", "Wann ist Check-in und Check-out?", "Ich reise am Montag, dem 28., mit zwei Kindern und einem Hund an, der sehr groß ist"):
        assert split_query(one) == [one]
