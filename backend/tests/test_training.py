"""Version 11: the check that decides what the small model learns and how it is graded."""

from app.training.report import sign_test
from app.training.task import check, numbers

CASE = {"language": "en", "facts": "quiet hours: 22:00-07:00\nprice: 18.00 EUR", "question": "How much is it?", "key": "18.00 EUR", "answerable": True}


def test_numbers_compare_across_spellings():
    assert numbers("18,00 €") == numbers("18.00 EUR") == {"18"}
    assert "22:00" in numbers("10:00 PM") and "7:00" in numbers("7 a.m.") and "7:30" in numbers("7h30")


def test_check_finds_each_kind_of_mistake():
    assert check("It costs 18 EUR, and we are happy to help you.", CASE) == []
    assert "invented_number" in check("It costs 18 EUR or 25 EUR with fries.", CASE)
    assert "missing_fact" in check("We are happy to help you with the price.", CASE)
    assert "language" in check("Das kostet 18 EUR und wir helfen Ihnen gern.", CASE)
    assert "format" in check("It costs **18 EUR** for you.", CASE)


def test_not_knowing_must_be_said():
    unknown = {**CASE, "key": "", "answerable": False}
    assert check("I'm sorry, I do not have that information. Shall I ask the front desk team?", unknown) == []
    assert check("The price is not listed in the facts, please ask the front desk team for it.", unknown) == []
    assert "claimed" in check("We do not offer that.", unknown)


def test_round_the_clock_is_no_invented_number():
    desk = {**CASE, "facts": "Check-in ab 15:00 Uhr. Die Rezeption ist rund um die Uhr besetzt.", "key": "15:00 Uhr"}
    assert check("Check-in starts at 3 PM and our front desk is open 24/7 for you.", desk) == []
    assert "invented_number" in check("Check-in starts at 3 PM and it takes 24 minutes for you.", CASE | {"key": ""})


def test_sign_test():
    assert sign_test(0, 0) == 1.0 and sign_test(0, 10) < 0.01 < sign_test(4, 6)
