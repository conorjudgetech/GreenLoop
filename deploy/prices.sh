#!/usr/bin/env bash
set -euo pipefail

REGION="northeurope"

prices() {
  # Source: https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices
  # Source: https://learn.microsoft.com/en-us/cli/azure/reference-index?view=azure-cli-latest#az-rest
  az rest --method get --skip-authorization-header \
    --url "https://prices.azure.com/api/retail/prices" \
    --url-parameters "currencyCode='EUR'" "\$filter=serviceName eq '$1' and armRegionName eq '$REGION'" \
    --query "Items[?$2].{product:productName, meter:meterName, price:retailPrice, unit:unitOfMeasure, type:type}" \
    -o table
}

echo "PostgreSQL Flexible Server, Burstable B1ms and storage, $REGION, EUR"
prices "Azure Database for PostgreSQL" \
  "contains(productName, 'Flexible Server') && (contains(meterName, 'B1MS') || contains(meterName, 'B1ms') || contains(meterName, 'Storage'))"
echo
echo "Container Registry, Basic, $REGION, EUR"
prices "Container Registry" "skuName == 'Basic'"
echo
echo "Container Apps, Consumption, $REGION, EUR"
prices "Azure Container Apps" "skuName == 'Standard' && !contains(meterName, 'GPU') && !contains(meterName, 'Dedicated')"
