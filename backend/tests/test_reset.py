import pytest

from tests.azure_fakes import calls, make_state, run


@pytest.fixture
def state(tmp_path):
    return make_state(tmp_path)


@pytest.mark.parametrize(
    "args, query, said",
    [
        ((), "", "keep their passkeys"),
        (("--forget-passkeys",), "?forget_passkeys=true", "Their passkeys are removed."),
    ],
)
def test_a_reset_posts_once_with_the_key_in_its_header(state, args, query, said):
    done = run(state, "reset.sh", *args)
    assert done.returncode == 0, done.stderr
    assert calls(state, "-X") == [
        "curl -fsS -X POST https://greenloop.example.azurecontainerapps.io"
        f"/api/demo/reset{query} -H X-Reset-Key: the-reset-key"
    ]
    assert said in done.stdout and "the-reset-key" not in done.stdout + done.stderr


def test_a_reset_reads_the_key_from_the_list_when_show_prints_no_value(state):
    (state / "reset-key").write_text("")
    (state / "listed-key").write_text("the-listed-key\n")
    done = run(state, "reset.sh")
    assert done.returncode == 0, done.stderr
    assert calls(state, "-X")[0].endswith("-H X-Reset-Key: the-listed-key")


def test_a_reset_with_an_unknown_argument_prints_the_usage_and_calls_nothing(state):
    done = run(state, "reset.sh", "--everything")
    assert done.returncode == 1
    assert done.stderr == "Usage: ./deploy/reset.sh [--forget-passkeys]\n"
    assert (state / "log").read_text() == ""


@pytest.mark.parametrize(
    "change, message",
    [
        ("no-address", "the app greenloop has no address yet."),
        ("no-app", "the app greenloop has no address yet."),
        ("reset-key", "the app has no reset key."),
        ("curl-fail", "the app did not reset."),
        ("az-signed-out", "sign in to the Azure CLI with 'az login'."),
    ],
)
def test_a_reset_stops_with_a_plain_line(state, change, message):
    if change == "no-address":
        (state / "app").write_text("\n")
    elif change == "no-app":
        (state / "app").unlink()
    elif change == "reset-key":
        (state / "reset-key").unlink()
    else:
        (state / change).touch()
    done = run(state, "reset.sh")
    assert done.returncode == 1 and f"Stopped: {message}" in done.stderr
    if change != "curl-fail":
        assert calls(state, "-X") == []


@pytest.mark.parametrize("script", ["reset.sh", "domain.sh"])
def test_every_az_call_installs_a_missing_extension_without_asking(state, script):
    done = run(state, script)
    log = (state / "log").read_text()
    assert done.returncode in (0, 1) and "\naz " in "\n" + log
    assert "could ask" not in log
