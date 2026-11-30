"""python3 -m pytest tests  (or: python3 tests/test_robolink.py) - runs against the mock server, no robot needed"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from Class_IgusRobolink import IgusRobolink, RobotError, decode_joint_error  # noqa: E402
from mock_cri import MockCRI  # noqa: E402


def robot(**kw):
    m = MockCRI(**kw)
    r = IgusRobolink("127.0.0.1", port=m.port)
    r.connect()
    return m, r


def test_parse_status_split_packets():
    m, r = robot()
    time.sleep(0.3)
    assert r.status['Joints'] == [10.0] * 5
    assert r.status['GlobalPosition'].split()[:3] == ["283.20", "0.00", "271.70"]
    assert r.status['JointErrors'] == [4] * 5 and not r.status['Enabled']
    assert m.alive >= 2                                             # heartbeat runs
    r.disconnect(disable=False)


def test_reference_and_move():
    m, r = robot()
    r.ReferenceAllJoints(timeout=10)
    assert r.status['ReferenceAllReached'] and r.status['Enabled']
    r.move(250, 10, 260, 180, 0, 180, 20, timeout=5)
    assert r.status['PositionReached']
    assert "Move Cart 250 10 260.0 180 0 180 0 0 0 20 #base" in m.cmds
    r.disconnect()
    assert m.cmds[-1] == "Disable"


def test_enable_fails_without_motor_power():
    m, r = robot(fail_enable=True)
    try:
        r.ReferenceAllJoints(timeout=5)
        raise AssertionError("should have raised")
    except RobotError as e:
        assert "MNE" in str(e) and "TEMP" in str(e)
    r.disconnect(disable=False)


def test_move_requires_reference():
    m, r = robot()
    try:
        r.move(250, 0, 250)
        raise AssertionError("should have raised")
    except RobotError:
        pass
    assert not any(c.startswith("Move") for c in m.cmds)
    r.disconnect(disable=False)


def test_single_joint_index_from_1():
    m, r = robot()
    r.enable()
    r.send_cmd("ReferenceSingleJoint A0")    # what ReferenceSingleJoint(1) sends
    assert "ReferenceSingleJoint A0" in m.cmds
    r.disconnect(disable=False)


def test_decode():
    assert decode_joint_error(5) == ["TEMP (Uebertemperatur)", "MNE (Motor nicht freigegeben)"]
    assert decode_joint_error(512)[0].startswith("code 512")


def test_refinfo_v14_format():
    m, r = robot()
    info = r.get_reference_info()
    assert info["joints"][:5] == [0] * 5 and info["mandatory"] == 1
    r.disconnect(disable=False)


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f(); print("ok", name)
