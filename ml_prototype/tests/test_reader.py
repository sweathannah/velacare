"""Fast checks of the strip-reader pipeline on freshly generated synthetic photos."""
import random
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from make_synthetic_strips import pad_colour, simulate_photo  # noqa: E402
from strip_card import GRADES, render_card  # noqa: E402
from strip_reader import ReaderError, read_strip  # noqa: E402


def photo(grade, led=1.0, seed=0):
    rnd = random.Random(seed)
    card = np.array(render_card(pad_colour(grade, np.zeros(3), 60, rnd)))
    return simulate_photo(card, led, rnd)


@pytest.mark.parametrize("grade", GRADES)
def test_reads_each_grade(grade):
    result, steps = read_strip(photo(grade, seed=GRADES.index(grade)))
    assert result.grade == grade
    assert steps["residual"] < 4


@pytest.mark.parametrize("led", [0.7, 1.15])
def test_colour_correction_handles_led_levels(led):
    result, _ = read_strip(photo("1+", led=led, seed=3))
    assert result.grade == "1+"


def test_low_confidence_asks_for_confirmation():
    # a pad halfway between Trace and 1+ must not be auto-accepted
    rnd = random.Random(1)
    from strip_card import PROTEIN_CHART
    mid = (np.array(PROTEIN_CHART["Trace"]) + np.array(PROTEIN_CHART["1+"])) / 2
    img = simulate_photo(np.array(render_card(mid)), 1.0, rnd)
    result, _ = read_strip(img)
    assert result.needs_confirmation and "confirm" in result.message


def test_missing_card_is_rejected():
    with pytest.raises(ReaderError, match="Tray card not found"):
        read_strip(np.full((480, 640, 3), 200, np.uint8))
