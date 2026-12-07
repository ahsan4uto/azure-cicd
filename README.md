# Azure CI/CD Demo: Test, Build and Deploy to AKS

A small end-to-end CI/CD project on Azure. A code push to `main` runs unit tests, builds a container image, pushes it to Azure Container Registry (ACR) and deploys it to Azure Kubernetes Service (AKS). No passwords or keys are stored anywhere, because the pipelines log in with workload identity federation (OIDC).

I built this to practise DevOps on Azure, and I wrote this README so I can rebuild the lab later without looking anything up.

## What it does

- **Test:** unit tests run first as a quality gate. If they fail, nothing else runs.
- **Build:** the app is packaged as a container image, tagged with the build ID, and pushed to ACR.
- **Deploy:** the pipeline deploys that exact image to AKS. Kubernetes keeps 2 replicas running behind a load balancer.

## Architecture

```mermaid
flowchart LR
    A[git push to main] --> B[Test stage: unit tests]
    B --> C[Build stage: docker build, tag with build ID, push to ACR]
    C --> D[Deploy stage: kubectl apply to AKS]
    D --> E[2 pods behind a LoadBalancer Service]
```

## Tech stack

Azure DevOps Pipelines, GitHub Actions, Azure Container Registry, Azure Kubernetes Service, Docker, Python, YAML, Azure CLI, kubectl.

## Repository structure

```
.
├── app.py                           # tiny Python web server (port 8080)
├── test_app.py                      # unit tests
├── Dockerfile                       # builds the container image
├── k8s/deployment.yaml              # Kubernetes Deployment + Service
├── azure-devops/azure-pipelines.yml # Azure DevOps pipeline (Test, Build, Deploy)
└── .github/workflows/ci.yml         # GitHub Actions version (Test, Build and push, OIDC login)
```

## Key ideas (my short notes)

| Idea | In plain words |
|---|---|
| CI | Build and test automatically on every push |
| CD | Deliver the result to an environment automatically |
| Quality gate | If tests fail, the pipeline stops before anything is built or deployed |
| Image tag = build ID | I can see exactly which version runs, and roll back to an older one. `latest` is a moving label |
| Service connection | The approved identity the pipeline uses to reach Azure, with no password in the YAML |
| Workload identity federation (OIDC) | Azure trusts short-lived tokens from the pipeline, so there is no secret to leak or rotate |
| Managed identity | An identity Azure gives to a resource you own (a VM, AKS). It does not work on Microsoft-hosted agents |
| AcrPull | Role that lets AKS pull images from ACR without a password |
| Deployment | Kubernetes keeps the desired number of pods running, and replaces any that die |
| Service (LoadBalancer) | Gives the pods one stable public address |

## How to rebuild this lab (step by step)

### 1. Prerequisites

- An Azure subscription
- An Azure DevOps organization (create the project as **Private** so the free Microsoft-hosted agent minutes apply)
- A GitHub account
- Azure CLI (or use Azure Cloud Shell)

### 2. Create the Azure resources

Replace the values in angle brackets. The registry name must be globally unique, lowercase letters and numbers only.

```bash
az group create -n rg-learn-devops -l <region>

az acr create -g rg-learn-devops -n <registry-name> --sku Basic

az aks create -g rg-learn-devops -n aks-devops \
  --node-count 1 --node-vm-size Standard_D2s_v3 \
  --attach-acr <registry-name> --generate-ssh-keys
```

`--attach-acr` gives the cluster the AcrPull role on the registry. If the region gives a quota error, change the region or the VM size.

### 3. Azure DevOps project and repo

1. Create a Private project, for example `azure-devops-lab`.
2. In **Repos**, add the files from this repository: `app.py`, `test_app.py`, `Dockerfile`, `k8s/deployment.yaml`.

### 4. Create two service connections

**Project settings, then Service connections, then New service connection.**

| Name | Type | Used for |
|---|---|---|
| `acr-connection` | Docker Registry, Azure Container Registry | Pushing the image |
| `azure-arm` | Azure Resource Manager, workload identity federation (automatic), scope: the resource group | Deploying to AKS |

If the subscription or registry list is empty, connect the Azure DevOps organization to the same Microsoft Entra directory as the subscription (**Organization settings, then Microsoft Entra**).

### 5. Create the pipeline

**Pipelines, then Create Pipeline, then Azure Repos Git, then your repo, then Starter pipeline.** Replace the YAML with this and set `acrName`:

<details>
<summary>azure-pipelines.yml</summary>

```yaml
trigger:
- main

pool:
  vmImage: ubuntu-latest

variables:
  imageRepo: 'hello-app'
  acrName: 'YOUR-REGISTRY-NAME'

stages:
- stage: Test
  jobs:
  - job: UnitTests
    steps:
    - checkout: self
    - script: python3 -m unittest -v
      displayName: Run unit tests

- stage: Build
  dependsOn: Test
  jobs:
  - job: BuildPush
    steps:
    - task: Docker@2
      displayName: Build and push image
      inputs:
        command: buildAndPush
        containerRegistry: 'acr-connection'
        repository: $(imageRepo)
        Dockerfile: Dockerfile
        tags: |
          $(Build.BuildId)
          latest

- stage: Deploy
  dependsOn: Build
  jobs:
  - job: DeployToAKS
    steps:
    - checkout: self
    - task: AzureCLI@2
      displayName: Deploy to AKS
      inputs:
        azureSubscription: 'azure-arm'
        scriptType: bash
        scriptLocation: inlineScript
        inlineScript: |
          set -e
          az aks get-credentials --resource-group rg-learn-devops --name aks-devops --admin --overwrite-existing
          sed -i "s|IMAGE_PLACEHOLDER|$(acrName).azurecr.io/$(imageRepo):$(Build.BuildId)|" $(Build.SourcesDirectory)/k8s/deployment.yaml
          kubectl apply -f $(Build.SourcesDirectory)/k8s/deployment.yaml
          kubectl rollout status deployment/hello-app --timeout=180s
          kubectl get service hello-app
```

</details>

The first time it runs, it may ask for permission to use a service connection. Click **View, then Permit**.

<details>
<summary>k8s/deployment.yaml</summary>

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: hello-app
spec:
  replicas: 2
  selector:
    matchLabels:
      app: hello-app
  template:
    metadata:
      labels:
        app: hello-app
    spec:
      containers:
      - name: hello-app
        image: IMAGE_PLACEHOLDER
        ports:
        - containerPort: 8080
---
apiVersion: v1
kind: Service
metadata:
  name: hello-app
spec:
  type: LoadBalancer
  selector:
    app: hello-app
  ports:
  - port: 80
    targetPort: 8080
```

</details>

### 6. Run it and check it

1. Wait for all three stages to turn green.
2. Open the **Deploy to AKS** step and find the `EXTERNAL-IP` of the service.
3. Open `http://<external-ip>` in a browser to see the app.
4. Change the message in `app.py`, commit to `main`, and watch the pipeline deploy the new version by itself.

### 7. Prove the quality gate works

Change an assertion in `test_app.py` so it fails and commit. The **Test** stage turns red, and **Build** and **Deploy** never start. Change it back and all three stages go green again.

### 8. Clean up

```bash
az group delete -n rg-learn-devops --yes --no-wait
```

This deletes the cluster and the registry. Remember that AKS also creates a hidden `MC_...` resource group, and it should disappear with the cluster.

## GitHub Actions version (OIDC)

`.github/workflows/ci.yml` runs the tests, then logs in to Azure with OIDC, builds the image and pushes it to ACR.

Setup in short:

1. In Microsoft Entra ID, create an **app registration** and add a **federated credential** for this repository and the `main` branch.
2. Give the app the **AcrPush** role on the registry (the narrowest role that works).
3. In the repository settings, add the secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` and the variable `ACR_NAME`. These IDs are not passwords.
4. The workflow needs `permissions: id-token: write` to request the OIDC token.

How the login works: each run gets a short-lived signed token from GitHub. Azure checks the **issuer** (GitHub), the **subject** (this repository and branch) and the **audience** (Azure). If all three match, Azure exchanges it for an access token with only the permissions of the assigned role.

## Problems I hit and how I fixed them

| Problem | Cause | Fix |
|---|---|---|
| `Could not fetch access token for Managed Service Principal` | I chose the managed identity option on the service connection, but Microsoft-hosted agents are not my own Azure VMs | Use a service principal or workload identity federation |
| Service connection could not list my subscription or registry | The Azure DevOps organization was not connected to the same Entra directory | Connect it in Organization settings, then Microsoft Entra |
| `sed: can't read k8s/deployment.yaml: No such file or directory` | The deploy job had no checked-out repository, or the path was wrong | Add `checkout: self` and use `$(Build.SourcesDirectory)` for paths |
| Quota error when creating a resource | The subscription's quota for that size or region was 0 | Change the region or the size or tier |
| GitHub Actions login: no matching federated identity record | The credential trusted a different branch than the one that ran | Make the subject (repository and branch) match exactly |

A habit that helped: read a failed log from the top down and fix the first error. The lines after it are often only consequences.

## What I learned

- Reading logs from the first error down
- Tag images with the build ID, not only `latest`
- Prefer OIDC and short-lived tokens over stored secrets
- Use the narrowest role that works (AcrPush, AcrPull)
- Tests first, so a failure stops everything before anything is deployed
..............................................................
Branch Protection enabled 

## Next steps

- Infrastructure as code with Bicep and Terraform for the registry and the cluster
- Branch protection and pull request checks
- Environments with manual approvals
- Security scanning (Dependabot, CodeQL, secret scanning)
