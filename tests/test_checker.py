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
])
def test_bad_questions_are_caught(change, words):
    assert words in checker.find_problem({**GOOD, **change})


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
        assert [brain._solve_with_rules(q["text"]) for q in questions] == [q["answer"] for q in questions]


def test_result_is_plain_json():
    json.dumps(checker.check_questions({"count": 1}, {"questions": [GOOD]}))
