import math

import numpy as np
import pytest

from luotsi_world.heading import HeadingTracker, wrap


def test_no_heading_before_a_fix():
    assert HeadingTracker().heading(0.3) is None


def test_offset_settles_and_heading_follows_the_head_between_fixes():
    rng = np.random.default_rng(0)
    tracker = HeadingTracker()
    offset = 2.4
    for step in range(30):
        yaw = 0.05 * step
        # The keyframe's heading is the head's heading plus the looseness of image retrieval.
        tracker.observe(yaw, wrap(yaw + offset + rng.normal(0, math.radians(12))))
    assert tracker.offset == pytest.approx(wrap(offset), abs=math.radians(6))
    turned = tracker.heading(1.45 + math.pi / 2)
    assert turned is not None
    assert wrap(turned - (1.45 + math.pi / 2 + offset)) == pytest.approx(0, abs=math.radians(6))


def test_one_wrong_match_barely_moves_it_but_a_real_change_wins():
    tracker = HeadingTracker()
    for _ in range(10):
        tracker.observe(0.0, 1.0)
    tracker.observe(0.0, wrap(1.0 + math.pi))
    assert tracker.offset == pytest.approx(1.0, abs=math.radians(5))
    for _ in range(200):
        tracker.observe(0.0, -2.0)
    assert tracker.offset == pytest.approx(-2.0, abs=math.radians(5))


def test_clockwise_imu_and_wrap_around():
    tracker = HeadingTracker(sign=-1.0)
    tracker.observe(3.0, wrap(-3.0 + 3.1))
    heading = tracker.heading(3.2)
    assert heading is not None
    assert heading == pytest.approx(wrap(-3.2 + 3.1))
    assert -math.pi <= heading <= math.pi
