import api


def test_create_returns_the_persisted_alarm_row():
    original = api.run_tool("alarm_set", {
        "time": "06:00", "tasks": ["find_emails"], "enabled": False,
        "dry_run": True,
    })["result"]["alarm"]
    response = api.run_tool("alarm_set", {
        "time": "9:5", "days": ["thu"], "tasks": ["find_emails"],
        "dry_run": True, "auto_apply": False, "label": "Fixture alarm",
    })
    assert not response["is_error"]
    saved = response["result"]["alarm"]
    listed = api.run_tool("alarm_list", {})["result"]["alarms"]
    assert len(listed) == 2
    assert saved["id"] != original["id"]
    assert saved["label"] == "Fixture alarm"
    assert saved["time"] == "09:05"
    assert saved["days"] == ["thu"]
    assert saved["dry_run"] is True
    assert saved["next"] == response["result"]["next"]
    assert saved == next(row for row in listed if row["id"] == saved["id"])
    assert next(row for row in listed if row["id"] == original["id"])["enabled"] is False

    failed = api.run_tool("alarm_set", {"time": "99:00", "tasks": ["find_emails"]})
    assert failed["is_error"]
    assert "HH:MM" in failed["result"]["error"]
    assert api.run_tool("alarm_list", {})["result"]["alarms"] == listed
