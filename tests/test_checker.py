import json

import pytest

from agents import brain
from hub import checker
from hub.secret_tests import KNOWN_QUESTIONS

GOOD = {"text": "Riya ate 1/4 of a cake and Dev ate 1/3 of it. How much altogether?",
        "a": "1/4", "op": "+", "b": "1/3", "answer": "7/12"}


def test_good_question_passes():
    assert checker.find_problem(GOOD) is None
    assert checker.find_problem({**GOOD, "answer": "14/24"}) is None


@pytest.mark.parametrize("change, words", [
    ({"answer": "2/7"}, "correct answer is 7/12"),
    ({"op": "-"}, "not a positive"),
    ({"text": "Riya ate 1/4 of a cake and Dev ate 1/2 of it."}, "not the numbers in the text"),
    ({"a": "1/99"}, "too hard"),
    ({"b": "1/0"}, "can't be read"),
    ({"op": "/", "b": "0"}, "divides by zero"),
    ({"op": "__import__('os')"}, "can't be read"),
    ({"a": "1e999999999"}, "can't be read"),
    ({"a": None}, "can't be read"),
    ({"a": ["1/4"]}, "can't be read"),
    ({"text": ""}, "too short"),
    ({"text": GOOD["text"] + " See http://spam.example"}, "link or an address"),
    ({"text": GOOD["text"] + " Write to me@spam.example"}, "link or an address"),
    ({"text": GOOD["text"] + " Go to spam.com now"}, "link or an address"),
    ({"text": GOOD["text"] + " (Answer: 7/12)"}, "other numbers"),
    ({"text": GOOD["text"] + " Call 98765"}, "other numbers"),
])
def test_bad_questions_are_caught(change, words):
    assert words in checker.find_problem({**GOOD, **change})


@pytest.mark.parametrize("text, a, b, fits", [
    ("Maya drank 2/5 of a 3/4 litre juice bottle. How much did she drink?", "2/5", "3/4", True),
    ("Sanjay ate 2/5 of a 3/8 kg cake. How much did he eat?", "3/8", "2/5", True),
    ("Kiran painted 3/7 of the wall, and the wall is 2/5 of the room. What part is that?", "3/7", "2/5", True),
    ("Arun paints 3/10 of a wall using 2/3 of a paint bucket. How much paint does he use?", "3/10", "2/3", False),
    ("Rohan ate 2/5 of a cake and his sister ate 3/8 of it. How much was eaten?", "2/5", "3/8", False),
])
def test_multiplication_stories_must_take_a_part_of_an_amount(text, a, b, fits):
    assert checker.story_fits_product({"text": text, "a": a, "op": "*", "b": b}) is fits


def test_repeats_and_missing_questions_count_as_wrong():
    swapped = {**GOOD, "a": "1/3", "b": "1/4"}
    report = checker.check_questions({"count": 4}, {"questions": [GOOD, swapped, "junk"]})
    assert report["right"] == 1
    assert not report["passed"]
    assert "repeats" in report["problems"][0]
    assert "missing" in report["problems"][2]


@pytest.mark.parametrize("result", [{}, {"questions": None}, {"questions": "abc"}, {"questions": {}}])
def test_strange_results_fail_without_crashing(result):
    assert checker.check_questions({"count": 3}, result)["right"] == 0


@pytest.mark.parametrize("value, expected", [("3", 3), ("1 1/2", 1.5), ("6/4", 1.5), ("-1/2", None),
                                             ("0.5", None), ("", None), (None, None), ("1 2", None)])
def test_reading_numbers(value, expected):
    assert checker.read_number(value) == expected


def test_solver_answers_are_compared_exactly():
    report = checker.check_answers(["1/2", "3", "5/6"], {"answers": ["2/4", "3", "4/6"]})
    assert report["good"] == [0, 1]


def test_our_prepared_questions_are_right():
    keys = ("text", "a", "op", "b", "answer")
    for row in KNOWN_QUESTIONS:
        question = dict(zip(keys, row))
        assert checker.find_problem(question) is None, question["text"]
        assert brain._solve_with_rules(question["text"]) == question["answer"]


def test_offline_writer_and_solver_agree():
    for _ in range(50):
        questions = brain.write_with_rules(12)
        assert checker.check_questions({"count": 12}, {"questions": questions})["right"] == 12
        assert all(checker.story_fits_product(q) for q in questions)
        assert [brain._solve_with_rules(q["text"]) for q in questions] == [q["answer"] for q in questions]


def test_result_is_plain_json():
    json.dumps(checker.check_questions({"count": 1}, {"questions": [GOOD]}))
