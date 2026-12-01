# Deploy Signova to Azure for Students

This setup runs the React build, FastAPI, both CPU recognition models, and
the local chatbot in one Azure Container App. Azure supplies the HTTPS URL
and forwards WebSocket traffic. One Uvicorn worker and at most one replica
keep requests for active sessions in the same process. A restart, deployment,
or scale-to-zero clears sessions in memory. [Azure ingress](https://learn.microsoft.com/azure/container-apps/ingress-overview)

## Before deploying

1. Sign in to Azure CLI and select the subscription with your student credit.
   Run these commands in Bash. [Install Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli/)

   ```bash
   az login --use-device-code
   az account list --output table
   az account set --subscription 'Azure for Students'
   az extension add --name containerapp --upgrade
   ```

2. Keep both trusted checkpoints in the checkout at
   `ml/alphabet/checkpoints/aasl31_best.pth` and
   `ml/words/checkpoints/karsl_vocab.pt`. The detectors are already in Git.
   The checkpoints go into the image in your private Azure Container Registry.
   [Alphabet release handoff](../../artifacts/alphabet/README.md) · [Word model handoff](../../ml/words/README.md)

3. Check your remaining credit in Azure Education Hub. Container Apps
   Consumption includes monthly free grants per subscription. This setup uses
   1 vCPU and 2 GiB and scales to zero between visits. Basic Container Registry
   is billed while it exists. A build on Azure may also incur a charge.
   [Student credit and budgets](https://learn.microsoft.com/azure/education-hub/navigate-costs) · [Container Apps billing](https://learn.microsoft.com/azure/container-apps/billing) · [Registry pricing](https://azure.microsoft.com/en-us/pricing/details/container-registry/)

## Deploy

From the project root, supply a region allowed by your subscription and a
globally unique registry name. The signed-in account needs permission to
create resources and grant the app identity the `AcrPull` role. The script
uses `rg-signova-<region>` for the resources and retains the same app URL
when you rerun it with the same region and registry.
[Managed identity for registry pulls](https://learn.microsoft.com/azure/container-apps/managed-identity-image-pull)

```bash
bash deploy/azure.sh germanywestcentral signovayouruniquename
```

The default builds with Docker on your machine. If Docker is unavailable,
add `acr` to build with Azure Container Registry Tasks from this same checkout.
If your subscription reports `TasksOperationsNotAllowed`, use the Docker command
above from a machine with Docker. If Azure reports `RequestDisallowedByAzure`,
check the allowed locations in the error details and use one that offers
Container Apps. [ACR Tasks](https://learn.microsoft.com/azure/container-registry/container-registry-tasks-overview) · [Azure policy errors](https://learn.microsoft.com/azure/azure-resource-manager/troubleshooting/error-policy-requestdisallowedbypolicy)

```bash
bash deploy/azure.sh germanywestcentral signovayouruniquename acr
```

## Verify the public app

The script checks that both models are ready and that the homepage responds.
Open the printed HTTPS URL and grant camera access. Try one alphabet sign and
one word, confirm the results into the transcript, and refresh a translator
page directly to verify that its link works. After idle periods, the first
visit can take longer while Azure starts the container and warms both models.

To see startup and model load messages, use the live log stream.

```bash
az containerapp logs show --resource-group rg-signova-germanywestcentral --name signova --follow
```

To stop Azure charges for this deployment, delete the Signova resource group
when you are finished with it. This removes the app, registry, and images.
