import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"


def workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text())


def steps(name):
    return [s for job in workflow(name)["jobs"].values() for s in job["steps"]]


def step(name, title):
    [found] = [s for s in steps(name) if s.get("name") == title]
    return found


FILE = "AI_MODE=simulated\nPAYMENTS_MODE=simulated\nDEMO_CARELESS_SELLER=false\n"


def choose(tmp_path, ai, payments, careless="", file=FILE):
    env_file, summary = tmp_path / "env", tmp_path / "summary"
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "modes.env").write_text(file)
    env = {
        "AI": ai,
        "PAYMENTS": payments,
        "CARELESS": careless,
        "GITHUB_ENV": str(env_file),
        "GITHUB_STEP_SUMMARY": str(summary),
        "PATH": "/usr/bin:/bin",
    }
    script = step("deploy.yml", "Choose the AI and payments")["run"]
    done = subprocess.run(
        ["bash", "-e", "-c", script], env=env, cwd=tmp_path, capture_output=True, text=True
    )
    chosen = env_file.read_text().split() if env_file.exists() else []
    return done.returncode, chosen, done.stdout


def test_a_deployment_starts_on_a_push_to_the_deploy_branch_or_by_hand():
    starts = workflow("deploy.yml")[True]
    assert starts["push"] == {"branches": ["deploy"]}
    assert set(starts["workflow_dispatch"]["inputs"]) == {"ai", "payments"}


def test_the_choices_come_from_the_inputs_then_the_repository_variables():
    chosen = step("deploy.yml", "Choose the AI and payments")["env"]
    assert chosen == {
        "AI": "${{ inputs.ai || vars.AI_MODE }}",
        "PAYMENTS": "${{ inputs.payments || vars.PAYMENTS_MODE }}",
        "CARELESS": "${{ vars.DEMO_CARELESS_SELLER }}",
    }
    names = [s.get("name") or s.get("uses") for s in steps("deploy.yml")]
    assert names.index("actions/checkout@v4") < names.index("Choose the AI and payments")


@pytest.mark.parametrize(
    "ai, payments, expected",
    [
        ("simulated", "simulated", ["AI_MODE=simulated", "PAYMENTS_MODE=simulated"]),
        ("live", "live", ["AI_MODE=live", "PAYMENTS_MODE=stripe"]),
        ("live", "stripe", ["AI_MODE=live", "PAYMENTS_MODE=stripe"]),
    ],
)
def test_live_payments_from_the_form_or_a_variable_mean_stripe(tmp_path, ai, payments, expected):
    code, chosen, _ = choose(tmp_path, ai, payments)
    assert (code, chosen) == (0, [*expected, "DEMO_CARELESS_SELLER=false"])


def test_with_no_form_and_no_variable_the_file_in_the_repository_decides(tmp_path):
    file = "AI_MODE=live\nPAYMENTS_MODE=stripe\nDEMO_CARELESS_SELLER=true\n"
    code, chosen, _ = choose(tmp_path, "", "", file=file)
    assert (code, chosen) == (
        0,
        ["AI_MODE=live", "PAYMENTS_MODE=stripe", "DEMO_CARELESS_SELLER=true"],
    )


def test_a_repository_variable_wins_over_the_file(tmp_path):
    file = "AI_MODE=live\nPAYMENTS_MODE=stripe\nDEMO_CARELESS_SELLER=true\n"
    code, chosen, _ = choose(tmp_path, "simulated", "simulated", careless="false", file=file)
    assert (code, chosen) == (
        0,
        ["AI_MODE=simulated", "PAYMENTS_MODE=simulated", "DEMO_CARELESS_SELLER=false"],
    )


def test_the_file_in_the_repository_holds_three_known_choices():
    lines = dict(line.split("=") for line in (ROOT / "deploy/modes.env").read_text().split())
    assert set(lines) == {"AI_MODE", "PAYMENTS_MODE", "DEMO_CARELESS_SELLER"}
    assert lines["AI_MODE"] in ("simulated", "live")
    assert lines["PAYMENTS_MODE"] in ("simulated", "stripe")
    assert lines["DEMO_CARELESS_SELLER"] in ("true", "false")


@pytest.mark.parametrize("file", ["", "AI_MODE=simulated\nPAYMENTS_MODE=simulated\n"])
def test_a_file_with_a_choice_missing_stops_the_deployment(tmp_path, file):
    code, chosen, out = choose(tmp_path, "", "", file=file)
    assert code == 1 and chosen == [] and "::error::" in out


@pytest.mark.parametrize("ai, payments", [("Live", "simulated"), ("simulated", "card")])
def test_an_unknown_choice_stops_the_deployment(tmp_path, ai, payments):
    code, chosen, out = choose(tmp_path, ai, payments)
    assert code == 1 and chosen == [] and "::error::" in out


def read_settings():
    return set(re.findall(r'e\.get\("([A-Z_]+)"', (ROOT / "backend/app/config.py").read_text()))


def readme_settings():
    text = (ROOT / "deploy/README.md").read_text()
    section = text.split("## Settings")[1].split("\n## ")[0]
    return set(re.findall(r"`([A-Z_]+)`", section))


def test_every_setting_the_app_reads_is_accounted_for_in_the_deployment_notes():
    assert read_settings() - readme_settings() == set()
    assert "AZURE_CLIENT_ID" in readme_settings()


def test_every_setting_the_notes_say_the_workflow_sets_reaches_the_container():
    script = step("deploy.yml", "Create or update the container app")["run"]
    image = (ROOT / "Dockerfile").read_text()
    for name in (
        "DEMO_MODE",
        "AI_MODE",
        "PAYMENTS_MODE",
        "DATABASE_URL",
        "JWT_SECRET",
        "DEVICE_KEY",
        "RESET_KEY",
        "PUBLIC_URL",
        "CORS_ORIGINS",
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_DEPLOYMENT",
        "AZURE_CLIENT_ID",
        "AI_READ_ORDER",
        "AI_MOVE_ORDER",
        "DEMO_CARELESS_SELLER",
        "PASSKEYS",
        "GEMINI_API_KEY",
        "STRIPE_SECRET_KEY",
        "STRIPE_WEBHOOK_SECRET",
    ):
        assert f"{name}=" in script, name
    for name in ("ENV", "WEB_DIR"):
        assert f" {name}=" in image, name


def test_square_settings_reach_the_container_when_they_are_there():
    script = step("deploy.yml", "Create or update the container app")
    assert workflow("deploy.yml")["env"]["SQUARE_MODE"] == "${{ vars.SQUARE_MODE }}"
    assert workflow("deploy.yml")["env"]["SQUARE_APP_ID"] == "${{ vars.SQUARE_APP_ID }}"
    assert script["env"]["SQUARE_APP_SECRET"] == "${{ secrets.SQUARE_APP_SECRET }}"
    assert 'settings+=(SQUARE_MODE="$SQUARE_MODE")' in script["run"]
    assert 'secrets+=(square-app-secret="$SQUARE_APP_SECRET")' in script["run"]
    assert "SQUARE_APP_SECRET=secretref:square-app-secret" in script["run"]
    assert 'if [ -n "$SQUARE_APP_ID" ] && [ -n "$SQUARE_APP_SECRET" ]' in script["run"]


def test_the_gophr_key_reaches_the_container_as_a_secret_when_it_is_there():
    script = step("deploy.yml", "Create or update the container app")
    assert script["env"]["GOPHR_API_KEY"] == "${{ secrets.GOPHR_API_KEY }}"
    assert 'if [ -n "$GOPHR_API_KEY" ]' in script["run"]
    assert 'secrets+=(gophr-api-key="$GOPHR_API_KEY")' in script["run"]
    assert "GOPHR_API_KEY=secretref:gophr-api-key" in script["run"]


def test_the_settings_check_reads_the_square_secret():
    check = step("deploy.yml", "Check the settings the way the app does")
    assert check["env"]["SQUARE_APP_SECRET"] == "${{ secrets.SQUARE_APP_SECRET }}"


def check_settings(**env):
    script = step("deploy.yml", "Check the settings the way the app does")["run"]
    base = {
        "PATH": "/usr/bin:/bin",
        "ENV": "production",
        "DEMO_MODE": "true",
        "JWT_SECRET": "x" * 64,
        "AI_READ_ORDER": "azure,gemini",
        "AI_MOVE_ORDER": "azure,gemini",
    }
    done = subprocess.run(
        ["bash", "-e", "-c", script],
        env=base | env,
        cwd=ROOT / "backend",
        capture_output=True,
        text=True,
    )
    return done.returncode, done.stdout


def test_live_ai_deploys_with_only_the_azure_deployment():
    azure = {
        "AI_MODE": "live",
        "AZURE_OPENAI_ENDPOINT": "https://greenloop-openai.test/",
        "AZURE_OPENAI_DEPLOYMENT": "gpt",
    }
    assert check_settings(**azure) == (0, "")


def test_live_ai_with_no_model_stops_before_anything_is_built():
    code, out = check_settings(AI_MODE="live", AZURE_OPENAI_ENDPOINT="https://x.test/")
    assert code == 1 and out.startswith("::error::AI_MODE=live needs")


def test_a_deploy_with_no_till_setting_uses_the_simulated_till():
    assert check_settings(SQUARE_MODE="") == (0, "")


def test_a_live_till_with_no_square_app_stops_before_anything_is_built():
    code, _ = check_settings(SQUARE_MODE="live", SQUARE_APP_ID="sq0idp-test")
    assert code == 1
    code, _ = check_settings(
        SQUARE_MODE="live", SQUARE_APP_ID="sq0idp-test", SQUARE_APP_SECRET="sq0csp-test"
    )
    assert code == 0


def test_a_missing_jwt_secret_stops_the_deployment():
    code, out = check_settings(JWT_SECRET="")
    assert code == 1 and "JWT_SECRET" in out


@pytest.mark.parametrize("name", ["deploy.yml", "compare-models.yml", "checks.yml"])
def test_every_azure_workflow_signs_in_with_openid_connect_and_no_key(name):
    assert workflow(name)["permissions"] == {"id-token": "write", "contents": "read"}
    [login] = [s for s in steps(name) if s.get("uses") == "azure/login@v2"]
    assert set(login["with"]) == {"client-id", "tenant-id", "subscription-id"}
    assert "AZURE_OPENAI_KEY" not in (WORKFLOWS / name).read_text()


AZ = """#!/bin/bash
echo "az $*" >> "$LOG"
[ "$2" != create ] || touch "$LOG.app"
[ "$2" != show ] || { [ -f "$LOG.app" ] || exit 3; echo app.azure.test; }
"""


def deploy_app(tmp_path, exists, **env):
    (tmp_path / "az").write_text(AZ)
    (tmp_path / "az").chmod(0o755)
    if exists:
        (tmp_path / "log.app").touch()
    script = step("deploy.yml", "Create or update the container app")["run"]
    base = {
        "PATH": f"{tmp_path}:/usr/bin:/bin",
        "LOG": str(tmp_path / "log"),
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "REGISTRY": "r.azurecr.io",
    }
    done = subprocess.run(
        ["bash", "-e", "-c", script], env=base | env, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    urls = re.findall(r"PUBLIC_URL=(\S+) CORS_ORIGINS=(\S+)", (tmp_path / "log").read_text())
    return urls, (tmp_path / "output").read_text()


@pytest.mark.parametrize("exists", [True, False])
@pytest.mark.parametrize(
    "host, address", [("", "https://app.azure.test"), ("greenloop.ie", "https://greenloop.ie")]
)
def test_the_app_takes_its_own_domain_as_its_address_when_app_host_is_set(
    tmp_path, exists, host, address
):
    urls, output = deploy_app(tmp_path, exists, APP_HOST=host)
    assert urls == [(address, address)] and output == f"address={address}\n"


def test_the_wait_and_the_summary_use_the_address_of_the_app_step():
    assert "APP_HOST" not in step("deploy.yml", "Create or update the container app")["env"]
    assert step("deploy.yml", "Wait for the app to answer")["env"] == {
        "ADDRESS": "${{ steps.app.outputs.address }}"
    }


def readme_steps():
    text = (ROOT / "deploy/README.md").read_text()
    return {int(n): title for n, title in re.findall(r"^(\d+)\. (.*)$", text, re.M)}


def test_the_domain_comes_after_the_first_deployment_and_before_the_live_models():
    steps_ = readme_steps()
    assert list(steps_) == list(range(1, len(steps_) + 1))
    assert steps_[4].startswith("Deploy,") and steps_[5] == "Put the app on greenloop.ie."
    assert steps_[6].startswith("Turn on the live models")


def test_every_step_named_by_number_is_the_step_meant():
    text = (ROOT / "deploy/README.md").read_text() + (ROOT / "deploy/bootstrap.sh").read_text()
    steps_ = readme_steps()
    assert "deploy them with step 4 instead" in text and steps_[4].startswith("Deploy,")
    assert "picks up steps 5, 6 and 7" in text and steps_[7].startswith("Turn on Stripe")
    assert "back to the start (step 9)" in text and steps_[9].startswith("Put the demo data back")
    assert "Do this after step 8" in text and steps_[8].startswith("Deploy again")
    assert "Steps 6 and 7 turn on the live models and Stripe." in text
    assert set(map(int, re.findall(r"[Ss]teps? (\d+)", text))) <= set(steps_)


def journey_steps():
    return workflow("checks.yml")["jobs"]["journey"]["steps"]


def test_the_checks_start_on_a_push_to_the_checks_branch_or_by_hand():
    starts = workflow("checks.yml")[True]
    assert starts["push"] == {"branches": ["checks"]}
    assert "workflow_dispatch" in starts


def test_the_model_comparison_also_runs_on_a_push_to_the_checks_branch_with_its_default_models():
    starts = workflow("compare-models.yml")[True]
    assert starts["push"] == {"branches": ["checks"]}
    default = starts["workflow_dispatch"]["inputs"]["models"]["default"]
    [compare] = [s for s in steps("compare-models.yml") if "MODELS" in s.get("env", {})]
    assert compare["env"]["MODELS"] == f"${{{{ inputs.models || '{default}' }}}}"


def test_the_check_jobs_do_not_wait_for_each_other():
    jobs = workflow("checks.yml")["jobs"]
    assert set(jobs) == {"payments", "journey"}
    assert not any("needs" in job for job in jobs.values())


def test_the_payments_job_takes_its_key_from_the_stripe_secret_and_needs_it_for_every_step():
    job = workflow("checks.yml")["jobs"]["payments"]
    assert job["env"] == {"STRIPE_CHECK_KEY": "${{ secrets.STRIPE_SECRET_KEY }}"}
    [say, *rest] = job["steps"]
    assert say["if"] == "env.STRIPE_CHECK_KEY == ''" and "GITHUB_STEP_SUMMARY" in say["run"]
    assert all(s["if"] == "env.STRIPE_CHECK_KEY != ''" for s in rest)
    assert "tests/test_stripe_test_mode.py" in rest[-1]["run"]


@pytest.mark.parametrize("code", [0, 1])
def test_the_payments_job_ends_as_its_tests_did_and_says_so(tmp_path, code):
    script = step("checks.yml", "Check the payments against Stripe's test mode")["run"]
    pytest_stand_in = tmp_path / ".venv" / "bin" / "pytest"
    pytest_stand_in.parent.mkdir(parents=True)
    pytest_stand_in.write_text(f"#!/bin/sh\necho '=== 15 done ==='\nexit {code}\n")
    pytest_stand_in.chmod(0o755)
    summary = tmp_path / "summary"
    env = {"GITHUB_STEP_SUMMARY": str(summary), "PATH": "/usr/bin:/bin"}
    done = subprocess.run(["bash", "-e", "-c", script], env=env, cwd=tmp_path, capture_output=True)
    assert done.returncode == code
    assert summary.read_text().startswith("Payments:  15 done")


def test_without_a_reset_key_the_journey_stops_with_one_line():
    script = journey_steps()[0]["run"]
    env = {"RESET_KEY": "", "PATH": "/usr/bin:/bin"}
    done = subprocess.run(["bash", "-e", "-c", script], env=env, capture_output=True, text=True)
    assert done.returncode == 1 and done.stdout.count("\n") == 1
    assert done.stdout.startswith("::error::") and "RESET_KEY" in done.stdout


def test_the_journey_resets_before_the_browser_checks_and_always_leaves_a_thursday_morning():
    names = [s.get("name") for s in journey_steps()]
    before = names.index("Put the demo data back to the start")
    checks = names.index("Run the browser checks")
    after = names.index("Leave the app on a Thursday morning")
    assert before < checks < after == len(names) - 2
    assert names[-1] == "Show the app's recent log"
    assert journey_steps()[-1]["if"].startswith("failure()")
    assert journey_steps()[after]["if"] == "always() && steps.before.outcome == 'success'"
    assert journey_steps()[before]["id"] == "before"
    assert "/api/demo/reset" in journey_steps()[before]["run"]
    run = journey_steps()[after]["run"]
    assert run.startswith("set -o pipefail") and "scripts.morning" in run
    assert run.index("scripts.morning") < run.index("/api/demo/reset")
    for index in (before, after):
        assert journey_steps()[index]["env"] == {"RESET_KEY": "${{ secrets.RESET_KEY }}"}


def test_the_journey_runs_the_browser_checks_against_the_address_it_found():
    step = [s for s in journey_steps() if s.get("name") == "Run the browser checks"][0]
    assert step["env"] == {"E2E_URL": "${{ env.ADDRESS }}"}
    found = [s for s in journey_steps() if s.get("name") == "Find the app's address"][0]
    assert "PUBLIC_URL" in found["run"]
    job = workflow("checks.yml")["jobs"]["journey"]
    assert "APP_HOST" not in job["env"]
    assert job["concurrency"] == workflow("deploy.yml")["concurrency"] == "deploy"


DOMAIN = "Put the app on its domain when the DNS records are in place"


def put_on_domain(tmp_path, wanted, code):
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "domain.sh").write_text(
        f'echo "Stopped: or bound $* with APP_HOST=$APP_HOST" >&2\nexit {code}\n'
    )
    env = {
        "PATH": "/usr/bin:/bin",
        "WANTED": wanted,
        "GITHUB_ENV": str(tmp_path / "env"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }
    done = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step("deploy.yml", DOMAIN)["run"]],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    files = [
        (tmp_path / name).read_text() if (tmp_path / name).exists() else ""
        for name in ("env", "summary")
    ]
    return done, *files


def test_the_wanted_host_is_app_host_or_else_greenloop_ie():
    assert step("deploy.yml", DOMAIN)["env"] == {"WANTED": "${{ vars.APP_HOST || 'greenloop.ie' }}"}
    names = [s.get("name", s.get("uses")) for s in steps("deploy.yml")]
    assert (
        names.index("azure/login@v2")
        < names.index(DOMAIN)
        < names.index("Create or update the container app")
    )


@pytest.mark.parametrize("code, exported", [(0, "APP_HOST=greenloop.ie\n"), (1, "")])
def test_a_bound_domain_becomes_app_host_and_a_missing_one_lets_the_deployment_go_on(
    tmp_path, code, exported
):
    done, env, summary = put_on_domain(tmp_path, "greenloop.ie", code)
    said = "bound greenloop.ie with APP_HOST=greenloop.ie\n"
    assert done.returncode == 0 and env == exported
    assert said in done.stdout and summary == f"```\nStopped: or {said}```\n"


def test_app_host_none_skips_the_domain(tmp_path):
    done, env, summary = put_on_domain(tmp_path, "none", 0)
    assert done.returncode == 0 and "bound" not in done.stdout and env == summary == ""


CHECKS_AZ = """#!/bin/bash
echo "$ADDRESS_SET"
"""


@pytest.mark.parametrize("address, code", [("https://greenloop.ie", 0), ("", 1)])
def test_the_checks_use_the_address_the_app_was_deployed_with(tmp_path, address, code):
    (tmp_path / "az").write_text(CHECKS_AZ)
    (tmp_path / "az").chmod(0o755)
    found = [s for s in journey_steps() if s.get("name") == "Find the app's address"][0]
    env = {
        "PATH": f"{tmp_path}:/usr/bin:/bin",
        "ADDRESS_SET": address,
        "GROUP": "greenloop",
        "APP": "greenloop",
        "GITHUB_ENV": str(tmp_path / "env"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }
    done = subprocess.run(
        ["bash", "-e", "-c", found["run"]], env=env, capture_output=True, text=True
    )
    assert done.returncode == code, done.stderr
    if address:
        assert (tmp_path / "env").read_text() == f"ADDRESS={address}\n"
    assert "env[?name=='PUBLIC_URL'].value | [0]" in found["run"]


def test_the_domain_step_says_the_deployment_binds_it_and_how_to_choose_or_turn_it_off():
    text = (ROOT / "deploy/README.md").read_text()
    section = text.split("5. Put the app on greenloop.ie.")[1].split("\n6. ")[0]
    for words in (
        "The bootstrap ends by printing two DNS records",
        "Every deployment looks",
        "./deploy/domain.sh",
        "`APP_HOST`",
        "`none` turns the domain off",
        "Add passkeys on the devices and the Stripe webhook only once",
    ):
        assert words in section, words


@pytest.mark.parametrize("name", ["deploy.yml", "checks.yml", "compare-models.yml"])
def test_every_job_that_signs_in_to_azure_installs_a_missing_extension_without_asking(name):
    flow = workflow(name)
    for job in flow["jobs"].values():
        if any(s.get("uses") == "azure/login@v2" for s in job["steps"]):
            env = flow.get("env", {}) | job.get("env", {})
            assert env["AZURE_EXTENSION_USE_DYNAMIC_INSTALL"] == "yes_without_prompt"
            assert env["AZURE_EXTENSION_RUN_AFTER_DYNAMIC_INSTALL"] == "true"
