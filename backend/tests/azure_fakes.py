import shutil
import subprocess
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
SUBSCRIPTION = "12345678-90ab-cdef-1234-567890abcdef"

AZ = r"""#!/usr/bin/env bash
s="$STATE"; echo "az $*" >> "$s/log"
[ "${AZURE_EXTENSION_USE_DYNAMIC_INSTALL:-}${AZURE_EXTENSION_RUN_AFTER_DYNAMIC_INSTALL:-}" = \
  yes_without_prompttrue ] || echo "az could ask to install an extension" >> "$s/log"
if [ -f "$s/fail" ] && [[ "az $*" == *"$(cat "$s/fail")"* ]]; then
  rm "$s/fail"; echo "ERROR: (Conflict) The request failed." >&2; exit 1
fi
words=""; name=""; query=""; loc=""; scope=""; role=""; who=""; subject=""; help=""; hostname=""
while [ $# -gt 0 ]; do
  case "$1" in
    --name) name="$2"; shift 2 ;;
    --query) query="$2"; shift 2 ;;
    --location) loc="$2"; shift 2 ;;
    --scope) scope="$2"; shift 2 ;;
    --role) role="$2"; shift 2 ;;
    --assignee-object-id) who="$2"; shift 2 ;;
    --subject) subject="$2"; shift 2 ;;
    --hostname) hostname="$2"; shift 2 ;;
    --help) help=1; shift ;;
    -*) case "${2:-}" in -*|"") shift ;; *) shift 2 ;; esac ;;
    *) words="$words $1"; shift ;;
  esac
done
verb="${words##* }"; thing=$(echo ${words% *} | tr ' ' -); file="$s/made/$thing.$name"
case "$thing $verb" in
  "account show")
    [ ! -f "$s/az-signed-out" ] || { echo "Please run 'az login' to setup account." >&2; exit 1; }
    case "$query" in id) echo "$SUBSCRIPTION" ;; tenantId) echo tenant-1 ;; name) echo VS ;; esac ;;
  "cognitiveservices-account list")
    [ -f "$s/no-openai" ] || case "$query" in
      *endpoint*) echo https://greenloop-openai.openai.azure.com/ ;;
      *resourceGroup*) echo greenloop ;;
      *) echo /id/greenloop-openai ;;
    esac ;;
  "cognitiveservices-account-deployment list") cat "$s/deployments" ;;
  "postgres-flexible-server list-skus")
    answer="$s/skus/$loc"; [ -f "$answer" ] || answer="$s/skus/default"
    [ "$(cat "$answer")" != FAIL ] || { echo "ERROR: (AuthorizationFailed)" >&2; exit 1; }
    cat "$answer" ;;
  "role-assignment list")
    p=$(sed -n "s/.*principalId=='\([^']*\)'.*/\1/p" <<< "$query")
    r=$(sed -n "s/.*roleDefinitionName=='\([^']*\)'.*/\1/p" <<< "$query")
    grep -cxF "$p|$r|$scope" "$s/roles" || true ;;
  "role-assignment create") echo "$who|$role|$scope" >> "$s/roles" ;;
  "acr create")
    if [ -z "$help" ]; then printf '%s' "$loc" > "$file"
    elif [ -f "$s/acr-old" ]; then echo "    --sku : The SKU of the container registry."
    else echo "    --role-assignment-mode : Accepted values: rbac, rbac-abac"; sleep 0.2
      head -c 200000 /dev/zero | tr '\0' ' '
    fi ;;
  "containerapp show")
    [ -f "$s/app" ] || { echo "ERROR: (ResourceNotFound) greenloop" >&2; exit 3; }
    [ "$query" != properties.customDomainVerificationId ] || { echo APPID99; exit; }
    cat "$s/app" ;;
  "containerapp-hostname list")
    h=$(sed -n "s/.*name=='\([^']*\)'.*/\1/p" <<< "$query")
    [ ! -f "$s/made/hostname.$h" ] || cat "$s/made/hostname.$h" ;;
  "containerapp-hostname add") printf Disabled > "$s/made/hostname.$hostname" ;;
  "containerapp-hostname bind") printf SniEnabled > "$s/made/hostname.$hostname" ;;
  "containerapp-secret show")
    [ -f "$s/reset-key" ] || { echo "ERROR: secret not found" >&2; exit 1; }
    cat "$s/reset-key" ;;
  "containerapp-secret list") [ ! -f "$s/listed-key" ] || cat "$s/listed-key" ;;
  *" create") printf '%s' "${subject:-$loc}" > "$file" ;;
  *" show")
    [ -f "$file" ] || { echo "ERROR: (ResourceNotFound) $name was not found." >&2; exit 3; }
    case "$query" in
      location) cat "$file" ;;
      fullyQualifiedDomainName) echo "$name.postgres.database.azure.com" ;;
      id) echo "/id/$thing/$name" ;;
      clientId) echo "client-$name" ;;
      principalId) echo "principal-$name" ;;
      properties.staticIp) echo 20.1.2.3 ;;
      properties.defaultDomain) echo example.azurecontainerapps.io ;;
      *VerificationId) [ -f "$s/no-env-id" ] || echo 0A1B2C3D ;;
    esac ;;
esac
"""

GH = r"""#!/usr/bin/env bash
s="$STATE"; echo "gh $*" >> "$s/log"
[ ! -f "$s/no-gh" ] || { echo "gh was called" >&2; exit 99; }
if [ -f "$s/fail" ] && [[ "gh $*" == *"$(cat "$s/fail")"* ]]; then
  rm "$s/fail"; echo "HTTP 502: Bad Gateway" >&2; exit 1
fi
case "$1 $2" in
  "auth status") [ ! -f "$s/gh-signed-out" ] || { echo "You are not logged in." >&2; exit 1; } ;;
  "repo view") echo "owner/greenloop" ;;
  "api repos/"*) [ "$4" = .id ] && echo 2002 || echo 1001 ;;
  "secret list") ls "$s/secrets" ;;
  "secret set") cat > "$s/secrets/$3" ;;
  "variable set") printf '%s' "$7" > "$s/vars/$3" ;;
  "variable get") cat "$s/vars/$3" 2>/dev/null || { echo "not found" >&2; exit 1; } ;;
esac
"""

OPENSSL = r"""#!/usr/bin/env bash
value="made$(wc -l < "$STATE/generated" | tr -d ' ')secret$3"
echo "$value" >> "$STATE/generated"; echo "$value"
"""

CURL = r"""#!/usr/bin/env bash
echo "curl $*" >> "$STATE/log"
[ ! -f "$STATE/curl-fail" ] || { echo "curl: (22) The requested URL returned error" >&2; exit 22; }
"""

OPEN = '[{"name": "FlexibleServerCapabilities", "restricted": "Disabled",\n'
OPEN += ' "supportedServerEditions": [{"supportedServerSkus": [{"name": "Standard_B1ms"}]}]}]\n'


TOOLS = "bash env cat sed grep tr cut wc head sleep ls rm paste"


def make_state(tmp_path):
    for name in ("bin", "made", "secrets", "vars", "skus"):
        (tmp_path / name).mkdir()
    for name in TOOLS.split():
        (tmp_path / "bin" / name).symlink_to(shutil.which(name, path="/usr/bin:/bin"))
    for name, text in (("az", AZ), ("gh", GH), ("openssl", OPENSSL), ("curl", CURL)):
        (tmp_path / "bin" / name).write_text(text)
        (tmp_path / "bin" / name).chmod(0o755)
    for name in ("log", "roles", "generated"):
        (tmp_path / name).touch()
    (tmp_path / "made" / "group.greenloop").write_text("northeurope")
    (tmp_path / "deployments").write_text("gpt-4.1-mini\n")
    (tmp_path / "skus" / "default").write_text(OPEN)
    (tmp_path / "app").write_text("greenloop.example.azurecontainerapps.io\n")
    (tmp_path / "reset-key").write_text("the-reset-key\n")
    return tmp_path


def run(state, script="bootstrap.sh", *args, **env):
    (state / "log").write_text("")
    return subprocess.run(
        ["bash", str(DEPLOY / script), *args],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            "PATH": str(state / "bin"),
            "STATE": str(state),
            "SUBSCRIPTION": SUBSCRIPTION,
            "HOME": str(state),
            **env,
        },
    )


def calls(state, word="create"):
    return [
        line
        for line in (state / "log").read_text().splitlines()
        if f" {word} " in line and "--help" not in line
    ]


def read(state, folder):
    return {p.name: p.read_text() for p in (state / folder).iterdir()}
