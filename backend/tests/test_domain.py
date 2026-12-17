import pytest

from tests.azure_fakes import calls, make_state, read, run

DNS = r"""#!/usr/bin/env bash
echo "${0##*/} $*" >> "$STATE/log"
case "${0##*/}" in
  dig) type="$2"; name="$3" ;;
  host) type="$2"; name="$3" ;;
  nslookup) type="${1#-type=}"; name="$2" ;;
esac
file="$STATE/dns/$type.$name"
if [ ! -f "$file" ]; then
  case "${0##*/}" in
    dig) exit 0 ;;
    host) echo "Host $name not found: 3(NXDOMAIN)"; exit 1 ;;
    nslookup) echo "** server can't find $name: NXDOMAIN"; exit 1 ;;
  esac
fi
value=$(cat "$file")
case "${0##*/} $type" in
  "dig TXT") echo "\"$value\"" ;;
  dig*) echo "$value" ;;
  "host A") echo "$name has address $value" ;;
  "host CNAME") echo "$name is an alias for $value" ;;
  "host TXT") echo "$name descriptive text \"$value\"" ;;
  nslookup*) printf 'Server:\t\t192.168.1.1\nAddress:\t192.168.1.1#53\n\n'
    case "$type" in
      A) printf 'Name:\t%s\nAddress: %s\n' "$name" "$value" ;;
      CNAME) printf '%s\tcanonical name = %s\n' "$name" "$value" ;;
      TXT) printf '%s\ttext = "%s"\n' "$name" "$value" ;;
    esac ;;
esac
"""

APP = "greenloop.example.azurecontainerapps.io"
BARE = [("A", "greenloop.ie", "20.1.2.3"), ("TXT", "asuid.greenloop.ie", "0A1B2C3D")]
SUB = [("CNAME", "app.greenloop.ie", APP + "."), ("TXT", "asuid.app.greenloop.ie", "0A1B2C3D")]


def with_dns(tmp_path, tool):
    state = make_state(tmp_path)
    (state / "dns").mkdir()
    (state / "made" / "containerapp-env.greenloop-env").write_text("northeurope")
    (state / "bin" / tool).write_text(DNS)
    (state / "bin" / tool).chmod(0o755)
    return state


@pytest.fixture(params=["dig", "host", "nslookup"])
def state(tmp_path, request):
    return with_dns(tmp_path, request.param)


def publish(state, records):
    for kind, name, value in records:
        (state / "dns" / f"{kind}.{name}").write_text(value)


def domain(state, *args):
    return run(state, "domain.sh", *args)


def hostname_calls(state):
    return [
        line
        for line in (state / "log").read_text().splitlines()
        if " hostname " in line and " list " not in line
    ]


@pytest.mark.parametrize(
    "args, rows",
    [
        ((), ["A      @                    20.1.2.3", "TXT    asuid                0A1B2C3D"]),
        (
            ("app.greenloop.ie",),
            [f"CNAME  app                  {APP}", "TXT    asuid.app            0A1B2C3D"],
        ),
    ],
)
def test_the_records_to_add_are_printed_for_a_bare_domain_and_a_subdomain(state, args, rows):
    done = domain(state, *args)
    assert "Type   Name                 Value\n" + "\n".join(rows) + "\n" in done.stdout


@pytest.mark.parametrize("args, records", [((), BARE), (("app.greenloop.ie",), SUB)])
@pytest.mark.parametrize("missing", [0, 1])
@pytest.mark.parametrize("wrong", [False, True])
def test_a_missing_or_wrong_record_is_named_and_nothing_is_bound(
    state, args, records, missing, wrong
):
    kind, name, value = records[missing]
    publish(
        state,
        [r if r != records[missing] else (kind, name, "9.9.9.9") for r in records]
        if wrong
        else [r for r in records if r != records[missing]],
    )
    done = domain(state, *args)
    assert done.returncode == 1
    seen = "DNS has 9.9.9.9." if wrong else "DNS has none yet."
    assert f"Missing: {kind} {name} should be {value.rstrip('.')}. {seen}" in done.stdout
    assert f"Found: {records[1 - missing][0]} {records[1 - missing][1]}" in done.stdout
    assert "Stopped: Add the records, wait a few minutes and run this again." in done.stderr
    assert hostname_calls(state) == [] and read(state, "vars") == {}


@pytest.mark.parametrize(
    "args, records, host, method",
    [
        ((), BARE, "greenloop.ie", "HTTP"),
        (("app.greenloop.ie",), SUB, "app.greenloop.ie", "CNAME"),
    ],
)
def test_with_both_records_the_host_is_added_bound_and_stored(state, args, records, host, method):
    publish(state, records)
    done = domain(state, *args)
    assert done.returncode == 0, done.stderr
    add, bind = hostname_calls(state)
    assert f"hostname add --resource-group greenloop --name greenloop --hostname {host}" in add
    assert f"--environment greenloop-env --validation-method {method} " in bind
    assert read(state, "made")[f"hostname.{host}"] == "SniEnabled"
    assert read(state, "vars") == {"APP_HOST": host}
    stored = f"gh variable set APP_HOST --repo owner/greenloop --body {host}"
    assert stored in (state / "log").read_text()
    assert f"change its address to https://{host}/api/payments/webhook" in done.stdout


def test_a_second_address_on_a_bare_domain_is_named_and_nothing_is_bound(tmp_path):
    state = with_dns(tmp_path, "dig")
    publish(state, [("A", "greenloop.ie", "20.1.2.3\n34.102.136.180"), BARE[1]])
    done = domain(state)
    assert done.returncode == 1
    assert (
        "Extra: A greenloop.ie also points at 34.102.136.180. Remove that record and "
        "leave only 20.1.2.3."
    ) in done.stdout
    assert hostname_calls(state) == [] and read(state, "vars") == {}


def test_a_second_run_changes_nothing(state):
    publish(state, BARE)
    domain(state)
    done = domain(state)
    assert done.returncode == 0, done.stderr
    assert hostname_calls(state) == [] and calls(state, "set") == []


def test_a_failed_bind_stops_by_name_and_a_second_run_binds_without_adding_again(state):
    publish(state, BARE)
    (state / "fail").write_text("az containerapp hostname bind")
    done = domain(state)
    assert done.returncode == 1 and "Stopped while: Binding greenloop.ie" in done.stderr
    assert read(state, "vars") == {}
    done = domain(state)
    assert done.returncode == 0, done.stderr
    assert [line.split()[3] for line in hostname_calls(state)] == ["bind"]
    assert read(state, "vars") == {"APP_HOST": "greenloop.ie"}


@pytest.mark.parametrize(
    "change, message",
    [
        ("no-app", "both records are in place. The app takes greenloop.ie at its next deployment."),
        ("no-env", "there is no Container Apps environment greenloop-env yet. Run ./deploy/"),
        ("no-id", "Azure gives no domain verification id yet. Deploy the app once"),
        ("az-signed-out", "sign in to the Azure CLI with 'az login'."),
        ("gh-signed-out", "sign in to the GitHub CLI with 'gh auth login'."),
    ],
)
def test_domain_stops_with_a_plain_line_and_does_nothing(state, change, message):
    publish(state, BARE)
    if change in ("no-app", "no-id"):
        (state / "app").unlink()
    if change == "no-env":
        (state / "made" / "containerapp-env.greenloop-env").unlink()
    elif change == "no-id":
        (state / "no-env-id").touch()
    elif change != "no-app":
        (state / change).touch()
    done = domain(state)
    assert done.returncode == 1 and f"Stopped: {message}" in done.stderr
    assert "Stopped while" not in done.stderr
    assert hostname_calls(state) == [] and read(state, "vars") == {}


def test_more_than_one_argument_prints_the_usage(state):
    done = domain(state, "greenloop.ie", "app.greenloop.ie")
    assert done.returncode == 1 and done.stderr.startswith("Usage: ./deploy/domain.sh")
    assert (state / "log").read_text() == ""


@pytest.mark.parametrize(
    "args, row",
    [
        ((), "A      @                    20.1.2.3"),
        (("app.greenloop.ie",), f"CNAME  app                  {APP}"),
    ],
)
def test_the_records_are_printed_before_the_app_exists(state, args, row):
    (state / "app").unlink()
    done = domain(state, *args)
    assert f"{row}\n" in done.stdout and "0A1B2C3D\n" in done.stdout


def test_the_app_s_own_verification_id_is_used_when_the_environment_has_none(state):
    (state / "no-env-id").touch()
    done = domain(state, "--records")
    assert "TXT    asuid                APPID99\n" in done.stdout


@pytest.mark.parametrize("args", [("--records",), ("--records", "app.greenloop.ie")])
def test_records_prints_the_two_records_and_changes_and_looks_up_nothing(state, args):
    (state / "no-gh").touch()
    done = domain(state, *args)
    assert done.returncode == 0, done.stderr
    assert done.stdout.count("0A1B2C3D") == 1 and "Looking for" not in done.stdout
    log = (state / "log").read_text()
    assert [line for line in log.splitlines() if not line.startswith("az ")] == []
    assert hostname_calls(state) == []


def test_the_host_already_in_app_host_is_bound_without_github(state):
    (state / "no-gh").touch()
    publish(state, BARE)
    done = run(state, "domain.sh", "greenloop.ie", APP_HOST="greenloop.ie")
    assert done.returncode == 0, done.stderr
    assert len(hostname_calls(state)) == 2 and read(state, "vars") == {}
    assert "gh " not in (state / "log").read_text() and "Deploy again" not in done.stdout
