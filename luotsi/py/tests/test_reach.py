from luotsi_world.reach import describe


def test_without_a_hand_the_direction_is_from_the_middle_of_the_view():
    seen = describe("can", (0.1, 0.6, 0.2, 0.8), None)
    assert seen["found"] and seen["say"] == "The can is left and a little down."
    assert seen["dx"] == -0.35 and seen["dy"] == 0.2 and not seen["onTarget"]
    assert (
        describe("can", (0.45, 0.45, 0.55, 0.55), None)["say"]
        == "The can is straight ahead. Reach out."
    )


def test_with_a_hand_the_direction_is_for_the_hand():
    move = describe("can", (0.6, 0.2, 0.7, 0.4), (0.3, 0.6, 0.5, 0.9))
    assert move["say"] == "Move your hand up and right."
    assert move["hand"] == [0.3, 0.6, 0.5, 0.9]
    close = describe("can", (0.5, 0.4, 0.6, 0.6), (0.46, 0.42, 0.58, 0.62))
    assert close["onTarget"] and close["say"] == "Your hand is on the can."
    nudge = describe("can", (0.5, 0.4, 0.6, 0.6), (0.4, 0.4, 0.5, 0.6))
    assert nudge["say"] == "Move your hand a little right."


def test_nothing_in_view():
    gone = describe("can", None, (0.3, 0.6, 0.5, 0.9))
    assert not gone["found"] and gone["box"] is None
    assert gone["say"] == "I do not see the can. Look around slowly."
