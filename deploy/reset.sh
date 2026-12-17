#!/usr/bin/env bash
set -euo pipefail

# Source: https://learn.microsoft.com/en-us/cli/azure/azure-cli-configuration?view=azure-cli-latest#cli-configuration-values-and-environment-variables
export AZURE_EXTENSION_USE_DYNAMIC_INSTALL=yes_without_prompt
export AZURE_EXTENSION_RUN_AFTER_DYNAMIC_INSTALL=true

GROUP="greenloop"
APP="greenloop"

FORGET=""
case "${1:-}" in
  "") ;;
  --forget-passkeys) FORGET="?forget_passkeys=true" ;;
  *) echo "Usage: ./deploy/reset.sh [--forget-passkeys]" >&2; exit 1 ;;
esac

step() { printf '\n==> %s\n' "$1"; }
stop() { printf '\nStopped: %s\n' "$1" >&2; exit 1; }

step "Checking the Azure CLI"
command -v az >/dev/null 2>&1 || stop "install the Azure CLI with 'brew install azure-cli'."
az account show >/dev/null 2>&1 || stop "sign in to the Azure CLI with 'az login'."

step "Finding the app and its reset key"
# Source: https://learn.microsoft.com/en-us/cli/azure/containerapp?view=azure-cli-latest#az-containerapp-show
host=$(az containerapp show --resource-group "$GROUP" --name "$APP" \
  --query properties.configuration.ingress.fqdn -o tsv) || host=""
[ -n "$host" ] || stop "the app $APP has no address yet. Deploy it first."
# Source: https://learn.microsoft.com/en-us/cli/azure/containerapp/secret?view=azure-cli-latest#az-containerapp-secret-show
key=$(az containerapp secret show --resource-group "$GROUP" --name "$APP" \
  --secret-name reset-key --query value -o tsv 2>/dev/null) || key=""
if [ -z "$key" ]; then
  # Source: https://learn.microsoft.com/en-us/cli/azure/containerapp/secret?view=azure-cli-latest#az-containerapp-secret-list
  key=$(az containerapp secret list --resource-group "$GROUP" --name "$APP" --show-values \
    --query "[?name=='reset-key'].value | [0]" -o tsv 2>/dev/null) || key=""
fi
[ -n "$key" ] || stop "the app has no reset key. Run ./deploy/bootstrap.sh, then deploy again."

step "Putting the demo data back to the start at https://$host"
curl -fsS -X POST "https://$host/api/demo/reset$FORGET" -H "X-Reset-Key: $key" >/dev/null \
  || stop "the app did not reset. See 'az containerapp logs show -g $GROUP -n $APP --tail 50'."
if [ -n "$FORGET" ]; then
  echo "Done. Devices stay signed in. Their passkeys are removed."
else
  echo "Done. Devices stay signed in and keep their passkeys and connections."
fi
