import numpy as np

from luotsi_world.objects import Detection
from luotsi_world.obstacle import nearest_person_ahead


def scene() -> np.ndarray:
    depth = np.full((240, 320), 8.0)
    depth[60:240, 130:190] = 1.6  # someone close, in the middle
    depth[80:200, 10:50] = 1.2  # someone closer, at the left edge
    depth[100:180, 200:230] = 5.0  # someone far, ahead
    return depth


def test_a_near_person_in_the_middle_blocks():
    people = [
        Detection("person", 0.8, (130 / 320, 60 / 240, 190 / 320, 1.0)),
        Detection("person", 0.7, (10 / 320, 80 / 240, 50 / 320, 200 / 240)),
        Detection("person", 0.6, (200 / 320, 100 / 240, 230 / 320, 180 / 240)),
    ]
    assert nearest_person_ahead(people, scene()) == 1.6


def test_people_at_the_side_or_far_away_do_not():
    side = [Detection("person", 0.7, (10 / 320, 80 / 240, 50 / 320, 200 / 240))]
    far = [Detection("person", 0.6, (200 / 320, 100 / 240, 230 / 320, 180 / 240))]
    assert nearest_person_ahead(side, scene()) is None
    assert nearest_person_ahead(far, scene()) is None
    assert nearest_person_ahead([], scene()) is None


def test_the_wearers_own_arm_does_not_block():
    depth = np.full((240, 320), 6.0)
    depth[120:240, 120:200] = 0.45
    arm = [Detection("person", 0.3, (120 / 320, 0.5, 200 / 320, 1.0))]
    assert nearest_person_ahead(arm, depth) is None
