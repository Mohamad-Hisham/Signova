#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "Usage: bash deploy/azure.sh <azure-region> <registry-name> [docker|acr]" >&2
  exit 2
fi

region=$1
registry=$2
build_method=${3:-docker}
if ! [[ $region =~ ^[a-z0-9]+$ && $registry =~ ^[a-z0-9]{5,50}$ ]]; then
  echo "Use an Azure region code and a globally unique registry name of 5–50 lowercase letters or digits." >&2
  exit 2
fi
if [[ $build_method != docker && $build_method != acr ]]; then
  echo "Build method must be docker or acr." >&2
  exit 2
fi

cd "$(dirname "$0")/.."
for checkpoint in ml/alphabet/checkpoints/aasl31_best.pth ml/words/checkpoints/karsl_vocab.pt; do
  if [[ ! -s $checkpoint ]]; then
    echo "Add the trusted checkpoint at $checkpoint before deploying." >&2
    exit 1
  fi
done

subscription=$(az account show --query id -o tsv)
echo "Deploying Signova to subscription $subscription in $region."
group="rg-signova-$region"
environment=signova-env
app=signova
identity=signova-registry-pull
tag="signova:$(date -u +%Y%m%d%H%M%S)-$$"

if [[ $build_method == docker ]]; then
  docker build --platform linux/amd64 --tag "$tag" .
fi

for provider in Microsoft.App Microsoft.ContainerRegistry Microsoft.ManagedIdentity; do
  az provider register --subscription "$subscription" --namespace "$provider" --wait
done
az group create --subscription "$subscription" --name "$group" --location "$region" -o none
registry_id=$(az acr create --subscription "$subscription" --resource-group "$group" \
  --name "$registry" --location "$region" --sku Basic --role-assignment-mode rbac \
  --query id -o tsv)
server=$(az acr show --subscription "$subscription" --resource-group "$group" \
  --name "$registry" --query loginServer -o tsv)
az acr config authentication-as-arm update --registry "$registry" \
  --subscription "$subscription" --status enabled -o none

identity_id=$(az identity create --subscription "$subscription" --resource-group "$group" \
  --name "$identity" --location "$region" --query id -o tsv)
principal_id=$(az identity show --subscription "$subscription" --resource-group "$group" \
  --name "$identity" --query principalId -o tsv)
az role assignment create --subscription "$subscription" --scope "$registry_id" \
  --assignee-object-id "$principal_id" --assignee-principal-type ServicePrincipal \
  --role AcrPull -o none

if [[ $build_method == docker ]]; then
  az acr login --subscription "$subscription" --name "$registry"
  docker tag "$tag" "$server/$tag"
  docker push "$server/$tag"
else
  az acr build --subscription "$subscription" --registry "$registry" --file Dockerfile \
    --platform linux/amd64 --image "$tag" .
fi

dns_suffix=$(az containerapp env list --subscription "$subscription" --resource-group "$group" \
  --query "[?name=='$environment'].properties.defaultDomain | [0]" -o tsv)
if [[ -z $dns_suffix ]]; then
  dns_suffix=$(az containerapp env create --subscription "$subscription" --resource-group "$group" \
    --name "$environment" --location "$region" --enable-workload-profiles true \
    --logs-destination none --query properties.defaultDomain -o tsv)
fi

origin="https://$app.$dns_suffix"
app_args=(--name "$app" --resource-group "$group" --subscription "$subscription")
app_exists=$(az containerapp list --subscription "$subscription" --resource-group "$group" \
  --query "[?name=='$app'].name | [0]" -o tsv)
if [[ -z $app_exists ]]; then
  az containerapp create "${app_args[@]}" --environment "$environment" \
    --workload-profile-name Consumption --ingress external --target-port 8000 --transport http \
    --cpu 1 --memory 2Gi --min-replicas 0 --max-replicas 1 --revisions-mode single \
    --user-assigned "$identity_id" --registry-server "$server" --registry-identity "$identity_id" \
    --image "$server/$tag" --env-vars "SIGNOVA_CORS_ORIGINS=[\"$origin\"]" -o none
else
  az containerapp update "${app_args[@]}" --image "$server/$tag" \
    --set-env-vars "SIGNOVA_CORS_ORIGINS=[\"$origin\"]" -o none
fi

app_id="/subscriptions/$subscription/resourceGroups/$group/providers/Microsoft.App/containerApps/$app"
az resource wait --ids "$app_id" --api-version 2025-07-01 --interval 5 --timeout 300 \
  --custom 'properties.latestReadyRevisionName != `null` && properties.latestRevisionName == properties.latestReadyRevisionName'
echo "Checking both recognition models at $origin ..."
curl --fail-with-body --silent --show-error --retry 8 --retry-all-errors --retry-delay 5 \
  --max-time 45 "$origin/api/v1/health/ready"
curl --fail --silent --show-error --max-time 15 "$origin/" -o /dev/null
printf '\nSignova is ready at %s\n' "$origin"
