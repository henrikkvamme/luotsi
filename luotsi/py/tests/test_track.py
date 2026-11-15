import numpy as np
import pytest

from luotsi_world.track import PoseFilter


def test_follows_a_walk_and_ignores_one_wrong_match():
    tracker = PoseFilter()
    out = None
    for step in range(10):
        out = tracker.update([step * 1.0, 0.0, 1.5], 0.0, float(step))
    assert out is not None and not out.held
    assert out.position[0] == pytest.approx(9.0, abs=0.7)
    wrong = tracker.update([40.0, 20.0, 1.5], 2.0, 10.0)
    assert wrong is not None and wrong.held
    assert wrong.position[0] == pytest.approx(out.position[0])
    back = tracker.update([11.0, 0.0, 1.5], 0.0, 11.0)
    assert back is not None and not back.held and back.position[0] > out.position[0]


def test_a_real_relocalization_wins_after_three_frames():
    tracker = PoseFilter()
    tracker.update([0.0, 0.0, 1.5], 0.0, 0.0)
    results = [tracker.update([30.0 + i * 0.5, 5.0, 1.5], 1.0, 1.0 + i) for i in range(3)]
    assert [r.held for r in results if r] == [True, True, False]
    assert results[-1] is not None and results[-1].position[0] == pytest.approx(31.0)


def test_scattered_wrong_matches_never_win_and_gaps_expire():
    tracker = PoseFilter()
    tracker.update([0.0, 0.0, 1.5], 0.0, 0.0)
    rng = np.random.default_rng(0)
    for i in range(3):
        held = tracker.update(list(rng.uniform(20, 60, 3)), 0.0, 0.5 + i * 0.5)
        assert held is not None and held.held and held.position[0] == pytest.approx(0.0)
    assert tracker.update(None, None, 2.0) is not None
    assert tracker.update(None, None, 9.0) is None
    fresh = tracker.update([50.0, 0.0, 1.5], 0.3, 9.5)
    assert fresh is not None and not fresh.held and fresh.position[0] == 50.0


def test_heading_blends_across_the_wrap():
    tracker = PoseFilter(blend=0.5)
    tracker.update([0.0, 0.0, 1.5], 3.1, 0.0)
    out = tracker.update([0.1, 0.0, 1.5], -3.1, 1.0)
    assert out is not None and abs(abs(out.heading) - np.pi) < 0.05
