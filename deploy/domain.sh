#!/usr/bin/env bash
set -euo pipefail

# Source: https://learn.microsoft.com/en-us/cli/azure/azure-cli-configuration?view=azure-cli-latest#cli-configuration-values-and-environment-variables
export AZURE_EXTENSION_USE_DYNAMIC_INSTALL=yes_without_prompt
export AZURE_EXTENSION_RUN_AFTER_DYNAMIC_INSTALL=true

GROUP="greenloop"
APP="greenloop"
ENVIRONMENT="greenloop-env"
case "$0" in
  */*) HERE="${0%/*}" ;;
  *) HERE="." ;;
esac

usage() { echo "Usage: ./deploy/domain.sh [--records] [host name]" >&2; exit 1; }
RECORDS=""
NAME=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --records) RECORDS=1 ;;
    -*) usage ;;
    *) [ -z "$NAME" ] || usage; NAME="$1" ;;
  esac
  shift
done
HOST=$(printf '%s' "${NAME:-greenloop.ie}" | tr 'A-Z' 'a-z')
case "$HOST" in
  *.*.*) SUBDOMAIN="${HOST%.*.*}" ;;
  *.*) SUBDOMAIN="" ;;
  *) usage ;;
esac
USE_GH=1
if [ -n "$RECORDS" ] || [ "${APP_HOST:-}" = "$HOST" ]; then
  USE_GH=""
fi

CURRENT="starting"
STOPPED=""
step() { CURRENT="$1"; printf '\n==> %s\n' "$1"; }
stop() { STOPPED=1; printf '\nStopped: %s\n' "$1" >&2; exit 1; }
finish() {
  if [ "$?" -ne 0 ] && [ -z "$STOPPED" ]; then
    printf '\nStopped while: %s\nThe message above says why. Running this again keeps what is already done.\n' "$CURRENT" >&2
  fi
}
trap finish EXIT

step "Checking the command line tools"
if [ -n "$USE_GH" ]; then
  command -v gh >/dev/null 2>&1 || stop "install the GitHub CLI with 'brew install gh', then run 'gh auth login'."
  gh auth status >/dev/null 2>&1 || stop "sign in to the GitHub CLI with 'gh auth login'."
fi
command -v az >/dev/null 2>&1 || stop "install the Azure CLI with 'brew install azure-cli', then run 'az login'."
az account show >/dev/null 2>&1 || stop "sign in to the Azure CLI with 'az login'."

step "Reading what the DNS records need from $ENVIRONMENT"
# Source: https://learn.microsoft.com/en-us/cli/azure/containerapp/env?view=azure-cli-latest#az-containerapp-env-show
az containerapp env show --resource-group "$GROUP" --name "$ENVIRONMENT" >/dev/null 2>&1 \
  || stop "there is no Container Apps environment $ENVIRONMENT yet. Run ./deploy/bootstrap.sh first."
# Source: https://learn.microsoft.com/en-us/javascript/api/@azure/arm-appcontainers/customdomainconfiguration
verification=$(az containerapp env show --resource-group "$GROUP" --name "$ENVIRONMENT" \
  --query properties.customDomainConfiguration.customDomainVerificationId -o tsv)
# Source: https://learn.microsoft.com/en-us/javascript/api/@azure/arm-appcontainers/managedenvironment
DEFAULT_DOMAIN=$(az containerapp env show --resource-group "$GROUP" --name "$ENVIRONMENT" \
  --query properties.defaultDomain -o tsv)
# Source: https://learn.microsoft.com/en-us/azure/container-apps/custom-domains-managed-certificates
STATIC_IP=$(az containerapp env show --resource-group "$GROUP" --name "$ENVIRONMENT" \
  --query properties.staticIp -o tsv)
# Source: https://learn.microsoft.com/en-us/cli/azure/containerapp?view=azure-cli-latest#az-containerapp-show
if address=$(az containerapp show --resource-group "$GROUP" --name "$APP" \
  --query properties.configuration.ingress.fqdn -o tsv 2>/dev/null); then
  APP_EXISTS=1
else
  APP_EXISTS=""
  address=""
fi
if [ -z "$verification" ] && [ -n "$APP_EXISTS" ]; then
  # Source: https://learn.microsoft.com/en-us/azure/container-apps/custom-domains-managed-certificates
  verification=$(az containerapp show --resource-group "$GROUP" --name "$APP" \
    --query properties.customDomainVerificationId -o tsv)
fi
[ -n "$verification" ] || stop "Azure gives no domain verification id yet. Deploy the app once, then run this again."

# Source: https://learn.microsoft.com/en-us/azure/container-apps/custom-domains-managed-certificates
if [ -z "$SUBDOMAIN" ]; then
  target="$STATIC_IP"
  kind="A"; record="@"; proof="asuid"; method="HTTP"
else
  target="${address:-$APP.$DEFAULT_DOMAIN}"
  kind="CNAME"; record="$SUBDOMAIN"; proof="asuid.$SUBDOMAIN"; method="CNAME"
fi

step "The two DNS records to add for $HOST at the registrar"
printf '%-6s %-20s %s\n' "Type" "Name" "Value" "$kind" "$record" "$target" "TXT" "$proof" "$verification"
[ -z "$RECORDS" ] || exit 0

lookup() {
  if command -v dig >/dev/null 2>&1; then
    dig +short "$1" "$2"
  elif command -v host >/dev/null 2>&1; then
    host -t "$1" "$2" | sed -n 's/.* has address //p; s/.* is an alias for //p; s/.* descriptive text //p'
  else
    nslookup -type="$1" "$2" | sed -n 's/.*canonical name = //p; s/.*text = //p; /^Name:/,$ s/^Address:[[:space:]]*//p'
  fi
}

check() {
  local seen wanted others
  seen=$(lookup "$1" "$2" 2>/dev/null | tr -d '"' | sed 's/\.$//' | tr 'A-Z' 'a-z') || seen=""
  wanted=$(printf '%s' "$3" | tr 'A-Z' 'a-z')
  if printf '%s\n' "$seen" | grep -xF "$wanted" >/dev/null; then
    others=$(printf '%s\n' "$seen" | grep -vxF "$wanted" | paste -s -d ' ' -) || others=""
    if [ "$1" = "A" ] && [ -n "$others" ]; then
      echo "Extra: A $2 also points at $others. Remove that record and leave only $3."
      return 1
    fi
    echo "Found: $1 $2"
    return 0
  fi
  if [ -z "$seen" ]; then
    echo "Missing: $1 $2 should be $3. DNS has none yet."
  else
    echo "Missing: $1 $2 should be $3. DNS has $(printf '%s\n' "$seen" | paste -s -d ' ' -)."
  fi
  return 1
}

step "Looking for both records in DNS"
ready=1
check "$kind" "$HOST" "$target" || ready=""
check TXT "asuid.$HOST" "$verification" || ready=""
[ -n "$ready" ] || stop "Add the records, wait a few minutes and run this again."
[ -n "$APP_EXISTS" ] || stop "both records are in place. The app takes $HOST at its next deployment."

# Source: https://learn.microsoft.com/en-us/cli/azure/containerapp/hostname?view=azure-cli-latest#az-containerapp-hostname-list
# Source: https://learn.microsoft.com/en-us/rest/api/resource-manager/containerapps/container-apps/get#bindingtype
binding=$(az containerapp hostname list --resource-group "$GROUP" --name "$APP" \
  --query "[?name=='$HOST'].bindingType | [0]" -o tsv)

step "Adding $HOST to the app"
if [ -z "$binding" ]; then
  # Source: https://learn.microsoft.com/en-us/cli/azure/containerapp/hostname?view=azure-cli-latest#az-containerapp-hostname-add
  az containerapp hostname add --resource-group "$GROUP" --name "$APP" --hostname "$HOST" -o none
fi

step "Binding $HOST with a free managed certificate (can take several minutes)"
if [ "$binding" != "SniEnabled" ]; then
  # Source: https://learn.microsoft.com/en-us/cli/azure/containerapp/hostname?view=azure-cli-latest#az-containerapp-hostname-bind
  # Source: https://learn.microsoft.com/en-us/azure/container-apps/custom-domains-managed-certificates
  az containerapp hostname bind --resource-group "$GROUP" --name "$APP" --hostname "$HOST" \
    --environment "$ENVIRONMENT" --validation-method "$method" -o none
fi

if [ -n "$USE_GH" ]; then
  step "Storing $HOST as the GitHub variable APP_HOST"
  # Source: https://cli.github.com/manual/gh_repo_view
  REPO=$(cd "$HERE" && gh repo view --json nameWithOwner --jq .nameWithOwner)
  # Source: https://cli.github.com/manual/gh_variable_get
  if [ "$(gh variable get APP_HOST --repo "$REPO" 2>/dev/null || true)" != "$HOST" ]; then
    # Source: https://cli.github.com/manual/gh_variable_set
    gh variable set APP_HOST --repo "$REPO" --body "$HOST"
  fi
fi

step "Done"
echo "https://$HOST reaches the app."
if [ -n "$USE_GH" ]; then
  echo "Two things are left:"
  echo "  1. Deploy again, so the app takes https://$HOST as its own address."
  echo "  2. If a Stripe webhook was already added, change its address to https://$HOST/api/payments/webhook."
fi
