#!/usr/bin/env bash
set -euo pipefail

# Source: https://learn.microsoft.com/en-us/cli/azure/azure-cli-configuration?view=azure-cli-latest#cli-configuration-values-and-environment-variables
export AZURE_EXTENSION_USE_DYNAMIC_INSTALL=yes_without_prompt
export AZURE_EXTENSION_RUN_AFTER_DYNAMIC_INSTALL=true

MAIN_BRANCH="main"
DEPLOY_BRANCH="deploy"
CHECK_BRANCH="checks"
LOCATION="${LOCATION:-northeurope}"
OTHER_LOCATIONS="swedencentral uksouth westeurope francecentral germanywestcentral switzerlandnorth norwayeast italynorth polandcentral"
GROUP="greenloop"
ENVIRONMENT="greenloop-env"
APP_IDENTITY="greenloop-app"
GITHUB_IDENTITY="greenloop-github"
OPENAI_NAME="greenloop-openai"
DB_USER="greenloop"
DB_NAME="greenloop"
case "$0" in
  */*) HERE="${0%/*}" ;;
  *) HERE="." ;;
esac

CURRENT="starting"
STOPPED=""
step() { CURRENT="$1"; printf '\n==> %s\n' "$1"; }
stop() { STOPPED=1; printf '\nStopped: %s\n' "$1" >&2; exit 1; }
finish() {
  if [ "$?" -ne 0 ] && [ -z "$STOPPED" ]; then
    printf '\nStopped while: %s\nThe message above says why. Running this again keeps what is already made.\n' "$CURRENT" >&2
  fi
}
trap finish EXIT

step "Checking the GitHub CLI"
command -v gh >/dev/null 2>&1 || stop "install the GitHub CLI with 'brew install gh', then run 'gh auth login'."
gh auth status >/dev/null 2>&1 || stop "sign in to the GitHub CLI with 'gh auth login'."
# Source: https://cli.github.com/manual/gh_repo_view
REPO=$(cd "$HERE" && gh repo view --json nameWithOwner --jq .nameWithOwner) \
  || stop "run this inside a clone of the repo, signed in to a GitHub account that can open it."

step "Checking the Azure CLI"
command -v az >/dev/null 2>&1 || stop "install the Azure CLI with 'brew install azure-cli', then run 'az login'."
az account show >/dev/null 2>&1 || stop "sign in to the Azure CLI with 'az login'."
command -v openssl >/dev/null 2>&1 || stop "openssl is needed to make passwords."
SUBSCRIPTION_ID=$(az account show --query id -o tsv)
TENANT_ID=$(az account show --query tenantId -o tsv)
echo "Subscription: $(az account show --query name -o tsv)"
SUFFIX=$(printf '%s' "$SUBSCRIPTION_ID" | tr -d '-' | cut -c1-8)
DB_SERVER="greenloop-db-$SUFFIX"
REGISTRY="greenloop$SUFFIX"

step "Finding the Azure OpenAI resource $OPENAI_NAME"
# Source: https://learn.microsoft.com/en-us/cli/azure/cognitiveservices/account?view=azure-cli-latest#az-cognitiveservices-account-list
OPENAI_ID=$(az cognitiveservices account list --query "[?name=='$OPENAI_NAME'].id | [0]" -o tsv)
[ -n "$OPENAI_ID" ] || stop "no Azure OpenAI resource called $OPENAI_NAME in this subscription."
OPENAI_ENDPOINT=$(az cognitiveservices account list --query "[?name=='$OPENAI_NAME'].properties.endpoint | [0]" -o tsv)
OPENAI_GROUP=$(az cognitiveservices account list --query "[?name=='$OPENAI_NAME'].resourceGroup | [0]" -o tsv)

step "Finding the model deployment on $OPENAI_NAME"
# Source: https://learn.microsoft.com/en-us/cli/azure/cognitiveservices/account/deployment?view=azure-cli-latest#az-cognitiveservices-account-deployment-list
OPENAI_DEPLOYMENTS=$(az cognitiveservices account deployment list --resource-group "$OPENAI_GROUP" \
  --name "$OPENAI_NAME" --query "[].name" -o tsv)
if [ -n "${AZURE_OPENAI_DEPLOYMENT:-}" ]; then
  echo "$OPENAI_DEPLOYMENTS" | grep -qxF "$AZURE_OPENAI_DEPLOYMENT" \
    || stop "$OPENAI_NAME has no deployment called $AZURE_OPENAI_DEPLOYMENT."
  OPENAI_DEPLOYMENT="$AZURE_OPENAI_DEPLOYMENT"
else
  OPENAI_DEPLOYMENT=$(echo "$OPENAI_DEPLOYMENTS" | sed -n 1p)
fi
[ -n "$OPENAI_DEPLOYMENT" ] || stop "$OPENAI_NAME has no model deployment. Deploy a model on it in the Azure portal, then run this again."
echo "Deployment: $OPENAI_DEPLOYMENT"
if [ "$(echo "$OPENAI_DEPLOYMENTS" | wc -l)" -gt 1 ] && [ -z "${AZURE_OPENAI_DEPLOYMENT:-}" ]; then
  echo "$OPENAI_NAME has more than one. To choose another: AZURE_OPENAI_DEPLOYMENT=<name> ./deploy/bootstrap.sh"
fi

for namespace in Microsoft.App Microsoft.ContainerRegistry Microsoft.DBforPostgreSQL \
  Microsoft.ManagedIdentity Microsoft.OperationalInsights; do
  step "Registering the resource provider $namespace (can take a few minutes)"
  # Source: https://learn.microsoft.com/en-us/cli/azure/provider?view=azure-cli-latest#az-provider-register
  az provider register --namespace "$namespace" --wait
done

step "Creating the resource group $GROUP"
# Source: https://learn.microsoft.com/en-us/cli/azure/group?view=azure-cli-latest#az-group-show
if ! az group show --name "$GROUP" >/dev/null 2>&1; then
  # Source: https://learn.microsoft.com/en-us/cli/azure/group?view=azure-cli-latest#az-group-create
  az group create --name "$GROUP" --location "$LOCATION" -o none
fi
GROUP_ID=$(az group show --name "$GROUP" --query id -o tsv)

open_for_postgres() {
  local found
  # Source: https://learn.microsoft.com/en-us/cli/azure/postgres/flexible-server?view=azure-cli-latest#az-postgres-flexible-server-list-skus
  found=$(az postgres flexible-server list-skus --location "$1" -o json 2>/dev/null | tr -d ' \n') || return 1
  # Source: https://learn.microsoft.com/en-us/javascript/api/@azure/arm-postgresql-flexible/flexibleservercapability
  # Source: https://learn.microsoft.com/en-us/answers/questions/5960953/postgresql-flexible-server-persistent-capacitynota
  case "$found" in
    *'"restricted":"Enabled"'*) return 1 ;;
    *'Restricted","status":"Enabled"'*) return 1 ;;
    *'"status":"Enabled","name":"Restricted"'*) return 1 ;;
    *'"status":"Enabled","name":"OfferRestricted"'*) return 1 ;;
  esac
  case "$found" in
    *'"Standard_B1ms"'*) return 0 ;;
  esac
  return 1
}

step "Choosing a region where this subscription can create PostgreSQL B1ms"
# Source: https://learn.microsoft.com/azure/postgresql/troubleshoot/how-to-resolve-capacity-errors
if az postgres flexible-server show --resource-group "$GROUP" --name "$DB_SERVER" >/dev/null 2>&1; then
  LOCATION=$(az postgres flexible-server show --resource-group "$GROUP" --name "$DB_SERVER" --query location -o tsv | tr 'A-Z' 'a-z' | tr -d ' ')
else
  open=""
  for place in $LOCATION $OTHER_LOCATIONS; do
    if open_for_postgres "$place"; then
      open="$place"
      break
    fi
  done
  if [ -z "$open" ]; then
    echo "No region could be checked, so $LOCATION is tried."
  elif [ "$open" != "$LOCATION" ]; then
    echo "$LOCATION is closed to this subscription for PostgreSQL B1ms."
    LOCATION="$open"
  fi
fi
echo "Region: $LOCATION"

make_identity() {
  if ! az identity show --resource-group "$GROUP" --name "$1" >/dev/null 2>&1; then
    # Source: https://learn.microsoft.com/en-us/cli/azure/identity?view=azure-cli-latest#az-identity-create
    az identity create --resource-group "$GROUP" --name "$1" --location "$LOCATION" -o none
  fi
}

grant() {
  local found
  # Source: https://learn.microsoft.com/en-us/cli/azure/role/assignment?view=azure-cli-latest#az-role-assignment-list
  found=$(az role assignment list --scope "$3" \
    --query "length([?principalId=='$1' && roleDefinitionName=='$2'])" -o tsv)
  if [ "$found" = "0" ]; then
    # Source: https://learn.microsoft.com/en-us/cli/azure/role/assignment?view=azure-cli-latest#az-role-assignment-create
    az role assignment create --assignee-object-id "$1" --assignee-principal-type ServicePrincipal \
      --role "$2" --scope "$3" -o none
  fi
}

trust() {
  local found
  # Source: https://learn.microsoft.com/en-us/cli/azure/identity/federated-credential?view=azure-cli-latest#az-identity-federated-credential-list
  found=$(az identity federated-credential list --resource-group "$GROUP" \
    --identity-name "$GITHUB_IDENTITY" --query "length([?subject=='$2'])" -o tsv)
  if [ "${found:-0}" = "0" ]; then
    # Source: https://learn.microsoft.com/en-us/cli/azure/identity/federated-credential?view=azure-cli-latest#az-identity-federated-credential-create
    # Source: https://docs.github.com/en/actions/reference/security/oidc#immutable-subject-claims
    az identity federated-credential create --resource-group "$GROUP" \
      --identity-name "$GITHUB_IDENTITY" --name "$1" \
      --issuer "https://token.actions.githubusercontent.com" --subject "$2" \
      --audiences "api://AzureADTokenExchange" -o none
  fi
}

subject() {
  local owner_id repo_id
  owner_id=$(gh api "repos/$1" --jq '.owner.id') || return 1
  repo_id=$(gh api "repos/$1" --jq '.id') || return 1
  echo "repo:$1:ref:refs/heads/$2"
  echo "repo:${1%%/*}@$owner_id/${1#*/}@$repo_id:ref:refs/heads/$2"
}

step "Creating the identity GitHub Actions signs in as ($GITHUB_IDENTITY)"
make_identity "$GITHUB_IDENTITY"
GITHUB_CLIENT_ID=$(az identity show --resource-group "$GROUP" --name "$GITHUB_IDENTITY" --query clientId -o tsv)
GITHUB_PRINCIPAL_ID=$(az identity show --resource-group "$GROUP" --name "$GITHUB_IDENTITY" --query principalId -o tsv)

step "Trusting $REPO on $MAIN_BRANCH, $DEPLOY_BRANCH and $CHECK_BRANCH, with no password"
for branch in "$MAIN_BRANCH" "$DEPLOY_BRANCH" "$CHECK_BRANCH"; do
  subjects=$(subject "$REPO" "$branch")
  trust "${REPO//[^A-Za-z0-9_-]/-}-$branch" "$(echo "$subjects" | sed -n 1p)"
  trust "${REPO//[^A-Za-z0-9_-]/-}-$branch-ids" "$(echo "$subjects" | sed -n 2p)"
done

step "Letting GitHub Actions manage the resource group $GROUP and nothing else"
grant "$GITHUB_PRINCIPAL_ID" "Contributor" "$GROUP_ID"

step "Letting GitHub Actions call $OPENAI_NAME for the model comparison"
# Source: https://learn.microsoft.com/en-us/azure/ai-foundry/openai/how-to/role-based-access-control#cognitive-services-openai-user
grant "$GITHUB_PRINCIPAL_ID" "Cognitive Services OpenAI User" "$OPENAI_ID"

existing_secrets=$(gh secret list --repo "$REPO" --json name --jq '.[].name')
has_secret() { echo "$existing_secrets" | grep -qx "$1"; }
put_secret() { printf '%s' "$2" | gh secret set "$1" --repo "$REPO"; }

step "Creating the PostgreSQL server $DB_SERVER (B1ms, about ten minutes the first time)"
DB_PASSWORD=""
# Source: https://learn.microsoft.com/en-us/cli/azure/postgres/flexible-server?view=azure-cli-latest#az-postgres-flexible-server-show
if ! az postgres flexible-server show --resource-group "$GROUP" --name "$DB_SERVER" >/dev/null 2>&1; then
  DB_PASSWORD="Gl$(openssl rand -hex 24)"
  # Source: https://learn.microsoft.com/en-us/cli/azure/postgres/flexible-server?view=azure-cli-latest#az-postgres-flexible-server-create
  az postgres flexible-server create --resource-group "$GROUP" --name "$DB_SERVER" \
    --location "$LOCATION" --tier Burstable --sku-name Standard_B1ms --storage-size 32 \
    --version 16 --admin-user "$DB_USER" --admin-password "$DB_PASSWORD" \
    --public-access 0.0.0.0 --yes -o none
elif ! has_secret DATABASE_URL; then
  echo "The server exists but GitHub has no DATABASE_URL, so its password is replaced."
  DB_PASSWORD="Gl$(openssl rand -hex 24)"
  # Source: https://learn.microsoft.com/en-us/cli/azure/postgres/flexible-server?view=azure-cli-latest#az-postgres-flexible-server-update
  az postgres flexible-server update --resource-group "$GROUP" --name "$DB_SERVER" \
    --admin-password "$DB_PASSWORD" -o none
fi

step "Creating the database $DB_NAME"
# Source: https://learn.microsoft.com/en-us/cli/azure/postgres/flexible-server/db?view=azure-cli-latest#az-postgres-flexible-server-db-show
if ! az postgres flexible-server db show --resource-group "$GROUP" --server-name "$DB_SERVER" \
  --name "$DB_NAME" >/dev/null 2>&1; then
  # Source: https://learn.microsoft.com/en-us/cli/azure/postgres/flexible-server/db?view=azure-cli-latest#az-postgres-flexible-server-db-create
  az postgres flexible-server db create --resource-group "$GROUP" --server-name "$DB_SERVER" \
    --name "$DB_NAME" -o none
fi
DB_HOST=$(az postgres flexible-server show --resource-group "$GROUP" --name "$DB_SERVER" \
  --query fullyQualifiedDomainName -o tsv)

step "Creating the container registry $REGISTRY (Basic)"
# Source: https://learn.microsoft.com/en-us/cli/azure/acr?view=azure-cli-latest#az-acr-show
if ! az acr show --resource-group "$GROUP" --name "$REGISTRY" >/dev/null 2>&1; then
  # Source: https://learn.microsoft.com/en-us/cli/azure/acr?view=azure-cli-latest#az-acr-create
  # Source: https://learn.microsoft.com/en-us/azure/container-registry/container-registry-rbac-abac-repository-permissions
  mode=""
  if az acr create --help 2>/dev/null | grep -- "--role-assignment-mode" >/dev/null; then
    mode="--role-assignment-mode rbac"
  fi
  az acr create --resource-group "$GROUP" --name "$REGISTRY" --location "$LOCATION" \
    --sku Basic --admin-enabled false $mode -o none
fi
REGISTRY_ID=$(az acr show --resource-group "$GROUP" --name "$REGISTRY" --query id -o tsv)

step "Letting GitHub Actions push images to $REGISTRY"
# Source: https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/containers#acrpush
grant "$GITHUB_PRINCIPAL_ID" "AcrPush" "$REGISTRY_ID"

step "Creating the Container Apps environment $ENVIRONMENT"
# Source: https://learn.microsoft.com/en-us/cli/azure/containerapp/env?view=azure-cli-latest#az-containerapp-env-show
if ! az containerapp env show --resource-group "$GROUP" --name "$ENVIRONMENT" >/dev/null 2>&1; then
  # Source: https://learn.microsoft.com/en-us/cli/azure/containerapp/env?view=azure-cli-latest#az-containerapp-env-create
  az containerapp env create --resource-group "$GROUP" --name "$ENVIRONMENT" \
    --location "$LOCATION" --logs-destination none -o none
fi

step "Creating the app's own identity ($APP_IDENTITY)"
make_identity "$APP_IDENTITY"
APP_PRINCIPAL_ID=$(az identity show --resource-group "$GROUP" --name "$APP_IDENTITY" --query principalId -o tsv)

step "Letting the app pull its image from $REGISTRY"
# Source: https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/containers#acrpull
grant "$APP_PRINCIPAL_ID" "AcrPull" "$REGISTRY_ID"

step "Letting the app call $OPENAI_NAME"
# Source: https://learn.microsoft.com/en-us/azure/ai-foundry/openai/how-to/role-based-access-control#cognitive-services-openai-user
grant "$APP_PRINCIPAL_ID" "Cognitive Services OpenAI User" "$OPENAI_ID"

step "Storing the Azure ids as GitHub secrets on $REPO"
# Source: https://learn.microsoft.com/en-us/azure/developer/github/connect-from-azure-openid-connect
# Source: https://cli.github.com/manual/gh_secret_set
put_secret AZURE_CLIENT_ID "$GITHUB_CLIENT_ID"
put_secret AZURE_TENANT_ID "$TENANT_ID"
put_secret AZURE_SUBSCRIPTION_ID "$SUBSCRIPTION_ID"

step "Storing DATABASE_URL, JWT_SECRET, DEVICE_KEY and RESET_KEY as GitHub secrets (kept if already there)"
if [ -n "$DB_PASSWORD" ]; then
  put_secret DATABASE_URL "postgresql://$DB_USER:$DB_PASSWORD@$DB_HOST:5432/$DB_NAME?sslmode=require"
fi
has_secret JWT_SECRET || put_secret JWT_SECRET "$(openssl rand -hex 32)"
has_secret DEVICE_KEY || put_secret DEVICE_KEY "$(openssl rand -hex 16)"
has_secret RESET_KEY || put_secret RESET_KEY "$(openssl rand -hex 16)"

step "Storing the Azure OpenAI address and deployment as GitHub variables"
# Source: https://cli.github.com/manual/gh_variable_set
gh variable set AZURE_OPENAI_ENDPOINT --repo "$REPO" --body "$OPENAI_ENDPOINT"
gh variable set AZURE_OPENAI_DEPLOYMENT --repo "$REPO" --body "$OPENAI_DEPLOYMENT"

step "Done"
echo "Deploy with:"
echo "  git push origin $MAIN_BRANCH:$DEPLOY_BRANCH"
echo "Step 5 of deploy/README.md puts the app on greenloop.ie. Steps 6 and 7 turn on the live models and Stripe."

WANTED="${APP_HOST:-greenloop.ie}"
if [ "$WANTED" != "none" ]; then
  if records=$(bash "$HERE/domain.sh" --records "$WANTED" 2>&1); then
    printf '%s\n' "$records" | sed -n '/^==> The two DNS records/,$p'
    echo "Add these two records at the registrar. The next deployment puts the app on https://$WANTED."
  else
    echo
    echo "The DNS records for $WANTED could not be read now. './deploy/domain.sh --records $WANTED' prints them."
  fi
fi
