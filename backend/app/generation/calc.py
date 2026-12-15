"""Arithmetic for reasoning answers, done in code instead of by the language model.

The model writes calculations as ``{{calc: 41.2 + 12.7}}``; the backend computes them
with a small parser (no ``eval``) and writes ``41.2 + 12.7 = 53.9`` in their place.
Every number in a calculation must come from the sources or the question, so a
calculation cannot introduce outside figures. Arithmetic the model writes out by hand
("41.2 + 12.7 = 54") is checked too, and a wrong result withholds the answer.
"""

import ast
import re
from dataclasses import dataclass
from decimal import Decimal, DivisionByZero, InvalidOperation, getcontext

getcontext().prec = 28

CALC_TAG = re.compile(r"\{\{\s*calc\s*:\s*([^{}]*?)\s*\}\}", re.IGNORECASE)
# A time written as minutes:seconds ("2:06.69", "14:26.79") or hours:minutes ("6:30").
# It counts as one number, in seconds (or minutes): 2:06.69 -> 126.69.
_TIME = r"(?<![\w.:])\d{1,2}:\d{2}(?:\.\d+)?(?![\d:])"
TIME_TOKEN = re.compile(_TIME)
# 44,579,000 / 69.8 / 7 — commas only as thousands separators.
NUMBER_TOKEN = _NUMBER = re.compile(
    _TIME + r"|(?<![\w.:])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)"  # 44,579,000
    r"|(?<![\w.,:])\d+(?:\.\d+)?(?![\d:])"  # 69.8, 7
)
_OPERATORS = {"×": "*", "·": "*", "÷": "/", "−": "-", "–": "-"}
# Constants any calculation may use: small counts, and scale factors.
_ALWAYS_ALLOWED = {Decimal(n) for n in range(0, 13)} | {
    Decimal(100),
    Decimal(1000),
    Decimal(1_000_000),
    Decimal(1_000_000_000),
}
# Arithmetic written out by the model: "41.2 + 12.7 = 54", "69.8 + (69.8 × 0.08) = 75.38".
# The left side is the run of numbers, operators and brackets just before "=".
_LEFT_SIDE = re.compile(r"[\d.,:()%+\-×*/÷− \t]+$")  # one line only
_OPERATOR = re.compile(r"\d\s*%?\s*\)?\s*[-+×*/÷−]\s*\(?\s*\d")
# The right side: a number, or more arithmetic ("= 32 + 15 + 24.5 = 71.5").
_RIGHT_SIDE = re.compile(
    r"[ \t]*(?:about[ \t]+|approximately[ \t]+|≈[ \t]*)?"
    r"(\(?[ \t]*\d[\d.,:()%+\-×*/÷− \t]*?)[ \t]*(?=[=\n]|[^\d.,:()%+\-×*/÷− \t]|$)",
    re.IGNORECASE,
)


class CalculationError(ValueError):
    def __init__(self, reason: str, detail: str):
        super().__init__(detail)
        self.reason = reason  # "invalid_calculation" or "ungrounded_number"


@dataclass(frozen=True)
class CalcResult:
    text: str
    calculations: int  # how many {{calc}} blocks were computed


def to_decimal(written: str) -> Decimal:
    """The value of a number as written: "44,579,000" -> 44579000, "2:06.69" -> 126.69."""
    if TIME_TOKEN.fullmatch(written):
        minutes, seconds = written.split(":")
        return Decimal(minutes) * 60 + Decimal(seconds)
    return Decimal(written.replace(",", ""))


def numbers_in(text: str) -> set[Decimal]:
    """Every number written in `text`, e.g. "44,579,000" -> 44579000. A time also gives
    its parts, so "1:52.69" allows 112.69 as well as 1 and 52.69."""
    found: set[Decimal] = set()
    for match in _NUMBER.finditer(text):
        written = match.group(0)
        found.add(to_decimal(written))
        if ":" in written:
            found |= {Decimal(part) for part in written.split(":")}
    return found


def _is_grounded(value: Decimal, grounded: set[Decimal]) -> bool:
    if value in grounded or value in _ALWAYS_ALLOWED:
        return True
    # Percentages turned into factors: 8 percent -> 0.08, 1.08 or 0.92.
    return any(value in (g / 100, 1 + g / 100, 1 - g / 100) for g in grounded if g < 1000)


def _normalise(expression: str) -> str:
    expression = TIME_TOKEN.sub(lambda m: str(to_decimal(m.group(0))), expression)
    for symbol, replacement in _OPERATORS.items():
        expression = expression.replace(symbol, replacement)
    expression = re.sub(r"(?<=\d),(?=\d{3}\b)", "", expression)
    # 7.3% -> (7.3/100)
    return re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", expression)


def evaluate(expression: str) -> Decimal:
    """Computes + - * / and parentheses on decimal numbers; anything else is refused."""
    try:
        tree = ast.parse(_normalise(expression), mode="eval")
    except SyntaxError as exc:
        raise CalculationError("invalid_calculation", f"cannot read {expression!r}") from exc

    def walk(node: ast.AST) -> Decimal:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return Decimal(str(node.value))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
            value = walk(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and isinstance(
            node.op, ast.Add | ast.Sub | ast.Mult | ast.Div
        ):
            left, right = walk(node.left), walk(node.right)
            try:
                if isinstance(node.op, ast.Add):
                    return left + right
                if isinstance(node.op, ast.Sub):
                    return left - right
                if isinstance(node.op, ast.Mult):
                    return left * right
                return left / right
            except (DivisionByZero, InvalidOperation) as exc:
                raise CalculationError("invalid_calculation", "division by zero") from exc
        raise CalculationError("invalid_calculation", f"unsupported in {expression!r}")

    return walk(tree)


def format_number(value: Decimal) -> str:
    """53.9, 150,404,000, 59.03 — at most two decimals, thousands separated."""
    rounded = value.quantize(Decimal("0.01")) if value != value.to_integral() else value
    text = f"{rounded:,f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _display(expression: str) -> str:
    shown = re.sub(r"\s*([-+*/])\s*", r" \1 ", expression.strip())
    shown = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", shown))
    return shown.replace("*", "×").replace(" - ", " − ")


def render_calculations(text: str, grounded: set[Decimal]) -> CalcResult:
    """Replaces each {{calc: ...}} with "expression = result"; raises on a bad one."""
    count = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal count
        expression = match.group(1)
        for literal in _NUMBER.finditer(expression):
            value = to_decimal(literal.group(0))
            if not _is_grounded(value, grounded):
                raise CalculationError(
                    "ungrounded_number", f"{literal.group(0)} is not in the sources or question"
                )
        result = evaluate(expression)
        count += 1
        return f"{_display(expression)} = {format_number(result)}"

    return CalcResult(CALC_TAG.sub(replace, text), count)


def _rounding_allowance(written: str) -> Decimal:
    """Half a unit of the last digit the result is written to: "59.03" -> 0.005,
    "150,304,000" -> 500 (exact to the thousand), "150,000,000" -> 5,000,000."""
    digits = written.replace(",", "").split(":")[-1]
    if "." in digits:
        return Decimal(5) / (10 ** (len(digits.split(".")[1]) + 1))
    trailing_zeros = len(digits) - len(digits.rstrip("0"))
    if trailing_zeros == len(digits):  # "0"
        return Decimal("0.5")
    return Decimal(5) * Decimal(10) ** (trailing_zeros - 1)


def _written_equations(text: str) -> list[tuple[str, Decimal, str]]:
    """(equation as written, value of its left side, its right side) for each "=" with
    arithmetic on its left and a number or more arithmetic on its right."""
    found = []
    for eq in re.finditer("=", text):
        left_match = _LEFT_SIDE.search(text[max(0, eq.start() - 200) : eq.start()])
        right_match = _RIGHT_SIDE.match(text, eq.end())
        if not left_match or not right_match:
            continue
        # Only the last clause: "(from 64.4 to 69.8), 69.8 - 64.4 = 5.4". Thousands
        # separators have no space after the comma, so they are not split.
        left = re.split(r"[,;]\s+", left_match.group(0))[-1].strip()
        left = re.sub(r"^[^\d(]+", "", left)  # a stray ")", "," or ":" before the numbers
        left = re.sub(r"^[-−–]\s+", "", left)  # a list bullet or dash, not a minus sign
        # Drop an unmatched "(" at the start, e.g. "(roughly 12.7 + 9.8".
        while left.count("(") > left.count(")") and left.startswith("("):
            left = left[1:].strip()
        right = right_match.group(1).strip().rstrip(",.").strip()
        while right.count(")") > right.count("(") and right.endswith(")"):
            right = right[:-1].strip()
        if not _OPERATOR.search(left) or not right:
            continue
        try:
            value = evaluate(left)
        except CalculationError:
            continue
        found.append((f"{left} = {right}", value, right))
    return found


def _matches(value: Decimal, right: str) -> bool:
    """Does the right side of a written equation equal `value`? A single number may be
    rounded to the precision it is written with; an expression must match exactly."""
    if _OPERATOR.search(right):
        try:
            other = evaluate(right)
        except CalculationError:
            return True  # not arithmetic we can read: no verdict
        return abs(value - other) <= max(abs(value), Decimal(1)) * Decimal("1e-9")
    try:
        stated = to_decimal(right)
    except InvalidOperation:
        return True
    return abs(value - stated) <= _rounding_allowance(right)


def check_written_arithmetic(text: str) -> str | None:
    """Returns the first wrong hand-written equation, or None if all are right."""
    for equation, value, right in _written_equations(text):
        if not _matches(value, right):
            return equation
    return None


_SCALES = [Decimal(10) ** e for e in (-9, -6, -3, -2, 0, 2, 3, 6, 9)]


def unsupported_numbers(text: str, grounded: set[Decimal]) -> list[str]:
    """Numbers in an answer that come from neither the sources, the question nor a
    calculation written in the answer (also as a percentage, in thousands or millions,
    or rounded to the precision it is written with). Years, counts and the like from
    the sources are grounded too."""
    allowed = set(grounded) | _ALWAYS_ALLOWED
    # Percentages used as factors: 8 percent -> 1.08, 0.92, 0.08.
    allowed |= {f for g in grounded if g < 1000 for f in (g / 100, 1 + g / 100, 1 - g / 100)}
    for _equation, value, right in _written_equations(text):
        allowed.add(value)
        allowed |= numbers_in(right)
    # Thousand/million/billion scaling is for large figures ("69,800,000" for 69.8 million);
    # scaling a number down below 1 would let small values match by coincidence.
    scaled = {
        a * f for a in allowed for f in _SCALES if f in (1, 100, Decimal("0.01")) or a * f >= 1
    }
    unsupported = []
    for match in _NUMBER.finditer(text):
        written = match.group(0)
        value = to_decimal(written)
        if value in scaled:
            continue
        allowance = _rounding_allowance(written)
        if any(abs(value - a) <= allowance for a in scaled):
            continue
        unsupported.append(written)
    return unsupported
