import importlib.util
import io
import json
import subprocess
import urllib.error
from pathlib import Path

import pytest

from app.config import settings

path = Path(__file__).resolve().parents[2] / "pi" / "sender.py"
spec = importlib.util.spec_from_file_location("sender", path)
sender = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sender)

ENV = {"GREENLOOP_API": "http://greenloop.test/", "DEVICE_KEY": "bin-key-1", "BUSINESS_ID": "b1"}


def grams_report(grams, status=4):
    return bytes([3, status, 2, 0, grams % 256, grams // 256])


def test_a_stable_report_in_grams_is_read_as_grams():
    assert sender.read_grams(bytes([3, 4, 2, 0, 0x14, 0x00])) == 20
    assert sender.read_grams(grams_report(2100)) == 2100


def test_a_report_in_ounces_with_one_decimal_is_turned_into_grams():
    assert sender.read_grams(bytes([3, 4, 0x0B, 0xFF, 0x34, 0x19])) == 18291.1


def test_an_empty_scale_reads_zero():
    assert sender.read_grams(bytes([3, 2, 2, 0, 0, 0])) == 0


@pytest.mark.parametrize(
    "report",
    [
        grams_report(2100, status=3),
        grams_report(2100, status=6),
        grams_report(2100, status=9),
        bytes([3, 4, 0x0C, 0, 5, 0]),
        bytes([3, 4, 0x63, 0, 5, 0]),
        bytes([4, 4, 2, 0, 5, 0]),
        bytes([3, 4, 2, 0, 5]),
    ],
)
def test_moving_faulty_or_unknown_reports_are_skipped(report):
    assert sender.read_grams(report) is None


def test_the_scale_is_found_by_its_vendor_id(tmp_path, monkeypatch):
    for name, hid in (("hidraw0", "0003:0000046D:0000C52B"), ("hidraw1", "0003:00000922:00008003")):
        (tmp_path / name / "device").mkdir(parents=True)
        (tmp_path / name / "device" / "uevent").write_text(f"DRIVER=hid-generic\nHID_ID={hid}\n")
    monkeypatch.setattr(sender, "SYS_HIDRAW", str(tmp_path))
    assert sender.find_scale() == "/dev/hidraw1"


def test_no_scale_is_found_when_none_is_plugged_in(tmp_path, monkeypatch):
    monkeypatch.setattr(sender, "SYS_HIDRAW", str(tmp_path))
    assert sender.find_scale() is None


class Answer:
    status = 202

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.fixture
def network(monkeypatch):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("BUSINESS_EMAIL", raising=False)
    monkeypatch.setattr(sender.time, "sleep", lambda seconds: None)
    sent, failures = [], []

    def urlopen(request, timeout):
        if failures:
            raise failures.pop(0)
        sent.append((request.full_url, dict(request.header_items()), json.loads(request.data)))
        return Answer()

    monkeypatch.setattr(sender.urllib.request, "urlopen", urlopen)
    return type("Network", (), {"sent": sent, "failures": failures})


def test_one_reading_by_hand_posts_with_the_device_key(network, capsys):
    assert sender.main(["--weight", "2.1"]) == 0
    [(url, headers, body)] = network.sent
    assert url == "http://greenloop.test/api/devices/readings"
    assert headers["X-device-key"] == "bin-key-1"
    assert body == {"business_id": "b1", "weight_kg": 2.1, "item": "Spent coffee grounds"}
    assert capsys.readouterr().out == "Sent 2.1 kg: 202\n"


def test_a_network_outage_is_retried_quietly(network, capsys):
    network.failures += [urllib.error.URLError("down"), ConnectionResetError()]
    assert sender.main(["--weight", "2.1"]) == 0
    assert len(network.sent) == 1
    assert capsys.readouterr().out == "Sent 2.1 kg: 202\n"


def test_a_reading_is_dropped_after_the_last_retry(network, capsys):
    network.failures += [urllib.error.URLError("down")] * (len(sender.RETRY_SECONDS) + 1)
    assert sender.main(["--weight", "2.1"]) == 1
    assert network.sent == []
    assert capsys.readouterr().out == "Not sent 2.1 kg: no network\n"


def test_a_refused_reading_is_not_retried(network, capsys):
    refused = urllib.error.HTTPError("http://greenloop.test", 401, "", {}, io.BytesIO())
    network.failures += [refused, urllib.error.URLError("never reached")]
    assert sender.main(["--weight", "2.1"]) == 1
    assert len(network.failures) == 1
    assert capsys.readouterr().out == "Refused 2.1 kg: 401\n"


def test_a_business_named_by_email_is_sent_by_email(network, monkeypatch):
    monkeypatch.setenv("BUSINESS_EMAIL", "aine@greenloop.example")
    sender.main(["--weight", "2.1"])
    [(_, _, body)] = network.sent
    assert body == {
        "business_email": "aine@greenloop.example",
        "weight_kg": 2.1,
        "item": "Spent coffee grounds",
    }


def test_the_business_must_be_named_by_email_or_id(network, monkeypatch):
    monkeypatch.delenv("BUSINESS_ID")
    with pytest.raises(SystemExit, match="BUSINESS_EMAIL"):
        sender.main(["--weight", "2.1"])


def test_the_unit_file_names_aines_cafe_by_email():
    unit = (path.parent / "greenloop-sender.service").read_text()
    assert "Environment=BUSINESS_EMAIL=aine@greenloop.example\n" in unit
    assert unit.index("Environment=") < unit.index("EnvironmentFile=")


def test_the_address_and_key_must_be_set(network, monkeypatch):
    monkeypatch.delenv("DEVICE_KEY")
    with pytest.raises(SystemExit, match="DEVICE_KEY"):
        sender.main(["--weight", "2.1"])


def test_only_a_settled_change_of_more_than_fifty_grams_is_sent(network):
    found = [
        *[grams_report(2000)] * 3,
        *[grams_report(2040)] * 3,
        grams_report(2400, status=3),
        bytes([3, 4, 0x63, 0, 5, 0]),
        *[grams_report(2100)] * 3,
        *[grams_report(0, status=2)] * 3,
    ]
    sender.watch(found, sender.settings(), show=False)
    assert [body["weight_kg"] for _, _, body in network.sent] == [2.0, 2.1, 0.0]


def test_a_weight_that_is_still_moving_is_not_sent(network):
    pressed = [5532, 5288, 5082, 4988, 5006, 6744, 9920]
    found = [grams_report(grams) for grams in pressed] + [grams_report(2100)] * 2
    sender.watch(found, sender.settings(), show=False)
    assert network.sent == []
    sender.watch([*found, grams_report(2104)], sender.settings(), show=False)
    assert [body["weight_kg"] for _, _, body in network.sent] == [2.104]


def test_a_reading_that_was_not_sent_is_tried_again_on_the_next_report(network):
    network.failures += [urllib.error.URLError("down")] * (len(sender.RETRY_SECONDS) + 1)
    sender.watch([grams_report(2100)] * 4, sender.settings(), show=False)
    assert [body["weight_kg"] for _, _, body in network.sent] == [2.1]


def test_print_shows_each_raw_report_and_its_weight_and_sends_nothing(network, capsys):
    sender.watch([grams_report(2100), grams_report(5, status=3)], None, show=True)
    assert capsys.readouterr().out == "03 04 02 00 34 08 2100 g\n03 03 02 00 05 00 unreadable\n"
    assert network.sent == []


def test_a_sent_reading_lists_the_grounds_in_the_api(client, signup, monkeypatch):
    aine = signup(bin_full_kg=2, auto_list_signals=True)
    monkeypatch.setattr(settings, "device_key", "bin-key-1")
    for name, value in {**ENV, "BUSINESS_ID": aine.id}.items():
        monkeypatch.setenv(name, value)

    def urlopen(request, timeout):
        url = request.full_url.removeprefix("http://greenloop.test")
        r = client.post(url, content=request.data, headers=dict(request.header_items()))
        answer = Answer()
        answer.status = r.status_code
        return answer

    monkeypatch.setattr(sender.urllib.request, "urlopen", urlopen)
    assert sender.main(["--weight", "2.1"]) == 0
    candles = signup("Liberties Candle Co", "The Liberties")
    [seen] = client.get("/api/listings", headers=candles.h).json()
    assert (seen["title"], seen["status"]) == ("Spent coffee grounds", "live")


def install(tmp_path, typed):
    tools = tmp_path / "bin"
    tools.mkdir(exist_ok=True)
    (tools / "systemctl").write_text(f'#!/bin/sh\necho "$*" >> {tmp_path / "calls"}\n')
    (tools / "systemctl").chmod(0o755)
    env = {"PATH": f"{tools}:/usr/bin:/bin", "DESTDIR": str(tmp_path / "pi")}
    return subprocess.run(
        ["sh", str(path.parent / "install.sh")],
        input=typed,
        env=env,
        capture_output=True,
        text=True,
    )


def test_the_installer_puts_the_sender_in_place_and_starts_it(tmp_path):
    done = install(tmp_path, "https://greenloop.ie\nbin-key-1\n")
    assert done.returncode == 0, done.stderr
    settings_file = tmp_path / "pi/etc/greenloop-sender.env"
    assert settings_file.read_text() == "GREENLOOP_API=https://greenloop.ie\nDEVICE_KEY=bin-key-1\n"
    assert settings_file.stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "pi/opt/greenloop/sender.py").read_text() == path.read_text()
    assert (tmp_path / "pi/etc/systemd/system/greenloop-sender.service").exists()
    assert (tmp_path / "calls").read_text().split("\n")[:3] == [
        "daemon-reload",
        "enable greenloop-sender",
        "restart greenloop-sender",
    ]
    assert "bin-key-1" not in done.stdout + done.stderr


def test_installing_again_keeps_the_address_and_key_and_restarts(tmp_path):
    install(tmp_path, "https://greenloop.ie\nbin-key-1\n")
    done = install(tmp_path, "")
    assert done.returncode == 0, done.stderr
    assert "bin-key-1" in (tmp_path / "pi/etc/greenloop-sender.env").read_text()
    assert (tmp_path / "calls").read_text().count("restart greenloop-sender") == 2


def test_the_installer_writes_nothing_without_an_address_and_a_key(tmp_path):
    done = install(tmp_path, "https://greenloop.ie\n\n")
    assert done.returncode == 1 and "Both are needed" in done.stderr
    assert not (tmp_path / "pi/etc/greenloop-sender.env").exists()
    assert not (tmp_path / "calls").exists()
