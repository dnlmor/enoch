from decimal import Decimal

import pytest

from app.generation.calc import (
    CalculationError,
    check_written_arithmetic,
    evaluate,
    format_number,
    numbers_in,
    render_calculations,
    unsupported_numbers,
)

SOURCE = "France: 41.2. Belgium: 12.7. Total: 69.8. Asia 44,579,000 sq km. Margin 7.3 percent."


def test_numbers_are_read_with_thousands_separators():
    assert numbers_in(SOURCE) == {
        Decimal("41.2"),
        Decimal("12.7"),
        Decimal("69.8"),
        Decimal("44579000"),
        Decimal("7.3"),
    }


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("41.2 + 12.7", "53.9"),
        ("69.8 - 41.2", "28.6"),
        ("41.2 / 69.8 * 100", "59.03"),
        ("69.8 × 1.08", "75.38"),
        ("(80 * 0.4) + 60 * 0.25", "47"),
        ("44,579,000 + 30,370,000", "74,949,000"),
        ("69.8 * 7.3%", "5.1"),
        ("-2 + 5", "3"),
    ],
)
def test_evaluate_and_format(expression, expected):
    assert format_number(evaluate(expression)) == expected


@pytest.mark.parametrize(
    "expression",
    ["__import__('os')", "2 ** 10", "abs(-1)", "1 / 0", "41.2 +", "x + 1"],
)
def test_anything_but_plain_arithmetic_is_refused(expression):
    with pytest.raises(CalculationError) as error:
        evaluate(expression)
    assert error.value.reason == "invalid_calculation"


def test_calc_blocks_are_computed_in_place():
    grounded = numbers_in(SOURCE)
    result = render_calculations("Together {{calc: 41.2 + 12.7}} million euros [S1].", grounded)
    assert result.text == "Together 41.2 + 12.7 = 53.9 million euros [S1]."
    assert result.calculations == 1


def test_percentages_from_the_question_may_become_factors():
    grounded = numbers_in(SOURCE) | numbers_in("If revenue grows by 8 percent")
    text = render_calculations("{{calc: 69.8 * 1.08}}", grounded).text
    assert text == "69.8 × 1.08 = 75.38"


def test_a_number_from_outside_the_sources_is_refused():
    with pytest.raises(CalculationError) as error:
        render_calculations("{{calc: 69.8 * 1.17}}", numbers_in(SOURCE))
    assert error.value.reason == "ungrounded_number"


def test_hand_written_arithmetic_is_checked():
    assert check_written_arithmetic("12.7 + 9.8 = 22.5 million") is None
    assert check_written_arithmetic("41.2 / 69.8 × 100 = 59%") is None
    assert check_written_arithmetic("about 59.03 = about 59") is None
    assert check_written_arithmetic("12.7 + 9.8 = 25.5") == "12.7 + 9.8 = 25.5"
    # A result rounded to the precision it is written with is accepted.
    assert check_written_arithmetic("41.2 / 69.8 = 0.59") is None


def test_a_near_miss_on_an_exact_sum_is_caught():
    # Off by 100,000 (0.07%): written to the thousand, so it claims to be exact.
    total = "44,579,000 + 30,370,000 + 24,709,000 + 17,840,000 + 14,200,000 + 10,180,000"
    assert check_written_arithmetic(f"{total} + 8,526,000 = 150,304,000 km²") is not None
    assert check_written_arithmetic(f"{total} + 8,526,000 = 150,404,000 km²") is None
    # A result written in round millions may be rounded.
    assert check_written_arithmetic(f"{total} + 8,526,000 = 150,000,000") is None


def test_equations_are_read_whole_and_one_line_at_a_time():
    text = (
        "(80 × 0.40) + (60 × 0.25) + (70 × 0.35) = 32 + 15 + 24.5 = 71.5\n"
        "- 60 × 0.25 = 15\n"
        "Revenue rose (from 64.4 to 69.8), 69.8 - 64.4 = 5.4."
    )
    assert check_written_arithmetic(text) is None
    assert check_written_arithmetic("(80 × 0.40) + (60 × 0.25) = 32 + 16") is not None


def test_unsupported_numbers():
    grounded = numbers_in("France 41.2, total 69.8, growth of 8 percent")
    assert (
        unsupported_numbers("France: 41.2 of 69.8, i.e. 41.2 / 69.8 = 0.59 (59%).", grounded) == []
    )
    assert unsupported_numbers("Next year: 69.8 × 1.08 = 75.38 million.", grounded) == []
    assert unsupported_numbers("Total 69,800,000 euros.", grounded) == []  # 69.8 million
    assert unsupported_numbers("Without France: 28.5 million.", grounded) == ["28.5"]


def test_swim_times_count_as_one_number_in_seconds():
    grounded = numbers_in("Paris 2:06.56, Singapore 2:06.69; record 14:30.67, new 14:26.79")
    assert {Decimal("126.56"), Decimal("126.69"), Decimal("870.67")} <= grounded
    assert format_number(evaluate("2:06.69 - 2:06.56")) == "0.13"
    # The gap between two times, shown as a calculation, passes both checks.
    gap = "Singapore was 2:06.69 − 2:06.56 = 0.13 seconds slower."
    assert check_written_arithmetic(gap) is None
    assert unsupported_numbers(gap, grounded) == []
    assert check_written_arithmetic("14:30.67 - 14:26.79 = 3.88") is None
    assert check_written_arithmetic("2:06.69 − 2:06.56 = 0.31") is not None
    # A gap stated without its calculation is not grounded.
    assert unsupported_numbers("It was 0.13 seconds slower.", grounded) == ["0.13"]


def test_clock_times_and_ratios_do_not_break_the_checks():
    grounded = numbers_in("Exam at 9:00; office hours 14:00-16:00; glucose:fructose 2:1")
    assert (
        unsupported_numbers("The exam starts at 9:00, office hours end at 16:00.", grounded) == []
    )
    assert unsupported_numbers("Use a 2:1 ratio.", grounded) == []
