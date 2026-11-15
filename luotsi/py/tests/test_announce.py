from luotsi_world.announce import Announcer


def frame(
    icon: str, remaining: float, hazards: list[str] | None = None, arrived: bool = False
) -> dict:
    return {
        "card": {
            "heading": "x" if not arrived else "Exit",
            "icon": icon,
            "image": None,
            "meta": f"{remaining:.0f} metres to Exit",
        },
        "say": "raw",
        "arrived": arrived,
        "remainingMetres": remaining,
        "relativeBearing": 0.1,
        "route": [],
        "hazards": hazards or [],
    }


def test_speaks_on_a_settled_change_not_on_a_flicker():
    voice = Announcer()
    first = voice.update(frame("arrow_up", 20), 0.0)
    assert first["speak"] and first["say"] == "Straight ahead. 20 metres to Exit."
    assert not voice.update(frame("arrow_up", 19), 1.0)["speak"]
    flicker = voice.update(frame("arrow_left", 18), 2.0)
    assert not flicker["speak"] and flicker["card"]["icon"] == "arrow_up"
    assert not voice.update(frame("arrow_up", 17), 3.0)["speak"]
    voice.update(frame("arrow_right", 16), 4.0)
    turn = voice.update(frame("arrow_right", 15), 5.0)
    assert turn["speak"] and turn["card"]["heading"] == "Turn right"
    assert turn["relativeBearing"] == 0.1


def test_reminds_after_a_while_and_warns_once():
    voice = Announcer()
    voice.update(frame("arrow_up", 30), 0.0)
    assert not voice.update(frame("arrow_up", 25), 5.0)["speak"]
    assert voice.update(frame("arrow_up", 20), 10.5)["speak"]
    warned = voice.update(frame("arrow_up", 19, ["stairs"]), 11.5)
    assert warned["speak"] and warned["say"].endswith("Careful: stairs ahead.")
    again = voice.update(frame("arrow_up", 18, ["stairs"]), 12.5)
    assert not again["speak"] and "Careful" not in again["say"]


def test_arrival_is_said_once_and_does_not_flicker():
    voice = Announcer()
    voice.update(frame("arrow_up", 3), 0.0)
    here = voice.update(frame("check", 1.0, arrived=True), 1.0)
    assert here["speak"] and here["say"] == "You have arrived: Exit."
    wobble = voice.update(frame("arrow_left", 3.0), 2.0)
    assert wobble["arrived"] and not wobble["speak"] and wobble["card"]["icon"] == "check"
    assert not voice.update(frame("check", 0.5, arrived=True), 3.0)["speak"]
    left = voice.update(frame("turn_around", 6.0), 4.0)
    assert not left["arrived"] and left["speak"]


def test_someone_in_the_way_is_said_once_and_cleared_once():
    voice = Announcer()
    voice.update(frame("arrow_up", 12), 0.0)
    wait = voice.update({**frame("arrow_up", 11), "blockedMetres": 1.4}, 1.0)
    assert wait["speak"] and wait["say"] == "Wait. Someone is in the way."
    assert wait["card"]["heading"] == "Wait"
    assert not voice.update({**frame("arrow_up", 11), "blockedMetres": 1.3}, 2.0)["speak"]
    clear = voice.update(frame("arrow_up", 11), 3.0)
    assert clear["speak"] and clear["say"].startswith("The way is clear. Straight ahead.")
    assert not voice.update(frame("arrow_up", 10), 4.0)["speak"]


def test_follow_the_stairs_is_its_own_instruction():
    voice = Announcer()
    voice.update(frame("arrow_up", 20), 0.0)
    voice.update({**frame("arrow_up", 19), "onStairs": True}, 1.0)
    stairs = voice.update({**frame("arrow_up", 18), "onStairs": True}, 2.0)
    assert stairs["speak"] and stairs["say"] == "Follow the stairs. 18 metres to Exit."
    assert stairs["card"]["icon"] == "arrow_up" and stairs["card"]["heading"] == "Follow the stairs"
    assert not voice.update({**frame("turn_around", 17), "onStairs": True}, 3.0)["speak"]
