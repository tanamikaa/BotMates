"""Checks finished work with exact fraction arithmetic.

The hub never asks an agent whether its work is right, and never runs text
from an agent as code. Numbers must match a strict pattern before use.
"""
import re
from fractions import Fraction

from hub import settings

NUMBER = re.compile(r"(?:(\d{1,3}) )?(\d{1,4})(?:/(\d{1,4}))?")
CONTACT = re.compile(r"https?:|www\.|@|\w\.(?:com|net|org|io|xyz)\b", re.IGNORECASE)
OPERATIONS = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a / b,
}


def read_number(value) -> Fraction | None:
    """Accepts 3, 5/6 and 1 1/2. Anything else is not a number."""
    match = NUMBER.fullmatch(str(value).strip())
    if not match:
        return None
    whole, top, bottom = match.groups()
    if (whole and not bottom) or (bottom and int(bottom) == 0):
        return None
    return int(whole or 0) + Fraction(int(top), int(bottom or 1))


def _appears_in(number: str, text: str) -> bool:
    return re.search(rf"(?<![\d/]){re.escape(number)}(?![\d/])", text) is not None


def _other_numbers(question: dict, text: str) -> bool:
    for number in sorted((str(question[k]).strip() for k in ("a", "b")), key=len, reverse=True):
        text = re.sub(rf"(?<![\d/]){re.escape(number)}(?![\d/])", " ", text)
    return re.search(r"\d", text) is not None


def find_problem(question) -> str | None:
    """Return what is wrong with one question, or None if it is fine."""
    if not isinstance(question, dict):
        return "not a question"
    text = question.get("text")
    if not isinstance(text, str) or not 10 <= len(text) <= 300:
        return "question text is missing, too short or too long"
    a, b = read_number(question.get("a")), read_number(question.get("b"))
    answer, operation = read_number(question.get("answer")), question.get("op")
    if a is None or b is None or answer is None or operation not in OPERATIONS:
        return "numbers or operation can't be read"
    if operation == "/" and b == 0:
        return "divides by zero"
    if max(a.denominator, b.denominator) > settings.MAX_DENOMINATOR:
        return "fractions are too hard for the class"
    correct = OPERATIONS[operation](a, b)
    if correct <= 0:
        return "answer is not a positive number"
    if answer != correct:
        return f"answer key says {answer}, correct answer is {correct}"
    if not all(_appears_in(str(question[k]).strip(), text) for k in ("a", "b")):
        return "numbers in the sum are not the numbers in the text"
    if CONTACT.search(text):
        return "the text contains a link or an address"
    if _other_numbers(question, text):
        return "the text contains other numbers, such as the answer or a phone number"
    return None


def story_fits_product(question) -> bool:
    """A story that multiplies must take a part of the other amount, as in "2/5 of a
    3/4 litre bottle" or "3/7 of the wall, which is 2/5 of the room". The solver can miss
    this, because it may multiply two unrelated fractions just as the writer did.
    Other operations are left to the solver."""
    if question["op"] != "*":
        return True
    text = question["text"].lower()
    a, b = (re.escape(str(question[k]).strip()) for k in ("a", "b"))
    return any(re.search(rf"(?<![\d/]){part} of (?:(?:an?|the|his|her|their) |[^.?]* is )?{whole}(?![\d/])", text)
               for part, whole in ((a, b), (b, a)))


def _same_sum(question) -> tuple:
    a, b = read_number(question["a"]), read_number(question["b"])
    if question["op"] in "+*":
        a, b = min(a, b), max(a, b)
    return a, question["op"], b


def _report(good: list[int], total: int, problems: list[str]) -> dict:
    share = len(good) / total
    return {"good": good, "right": len(good), "total": total, "share": round(share, 3),
            "passed": share >= settings.PASS_MARK, "problems": problems}


def check_questions(spec: dict, result: dict) -> dict:
    """Check a set of written questions. Missing questions count as wrong."""
    questions = result.get("questions")
    questions = questions if isinstance(questions, list) else []
    good, problems, seen = [], [], set()
    for i in range(spec["count"]):
        problem = find_problem(questions[i]) if i < len(questions) else "missing"
        if not problem:
            key = _same_sum(questions[i])
            problem = "repeats an earlier sum" if key in seen else None
            seen.add(key)
        if problem:
            problems.append(f"Q{i + 1}: {problem}")
        else:
            good.append(i)
    return _report(good, spec["count"], problems)


def check_answers(answer_key: list[str], result: dict) -> dict:
    """Compare a solver's answers with answers the hub already knows."""
    answers = result.get("answers")
    answers = answers if isinstance(answers, list) else []
    good, problems = [], []
    for i, known in enumerate(answer_key):
        given = read_number(answers[i]) if i < len(answers) else None
        if given is not None and given == read_number(known):
            good.append(i)
        else:
            problems.append(f"Q{i + 1}: solver got {given}, answer key says {known}")
    return _report(good, len(answer_key), problems)
