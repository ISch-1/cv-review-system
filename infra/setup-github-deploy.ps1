<#
.SYNOPSIS
  One-time setup so GitHub Actions can deploy without storing any Azure password.

.DESCRIPTION
  Creates an Entra ID application with a federated credential that trusts only this
  repository's "production" environment (OIDC), gives it the minimum roles on the
  resource group (Contributor, to update the apps; AcrPush, to build images), and saves
  the identifiers in the repository with the GitHub CLI. Run it after infra/deploy.ps1.

.EXAMPLE
  ./infra/setup-github-deploy.ps1 -Repo ISch-1/cv-review-system
#>
param(
  [Parameter(Mandatory)][string]$Repo,
  [string]$ResourceGroup = "cv-review-prod",
  [string]$WebFolder = "frontend"
)
$ErrorActionPreference = "Stop"
function Invoke-Az { $out = & az @args; if ($LASTEXITCODE -ne 0) { throw "az $($args -join ' ') failed" }; $out }
# For commands that may fail normally (see infra/deploy.ps1).
function Invoke-AzQuiet { $ErrorActionPreference = "Continue"; & az @args 2>$null }

$subscription = (Invoke-Az account show --query id -o tsv).Trim()
$tenant = (Invoke-Az account show --query tenantId -o tsv).Trim()
$rgId = (Invoke-Az group show -n $ResourceGroup --query id -o tsv).Trim()

$appName = "github-deploy-$($Repo.Replace('/', '-'))"
$appId = Invoke-AzQuiet ad app list --display-name $appName --query "[0].appId" -o tsv
if (-not $appId) { $appId = Invoke-Az ad app create --display-name $appName --query appId -o tsv }
$appId = "$appId".Trim()
Invoke-AzQuiet ad sp show --id $appId --output none
if ($LASTEXITCODE -ne 0) { Invoke-Az ad sp create --id $appId --output none }

$credential = @{
  name = "github-production"
  issuer = "https://token.actions.githubusercontent.com"
  subject = "repo:${Repo}:environment:production"
  audiences = @("api://AzureADTokenExchange")
} | ConvertTo-Json
$tmp = New-TemporaryFile
[IO.File]::WriteAllText($tmp, $credential)
Invoke-AzQuiet ad app federated-credential create --id $appId --parameters "@$tmp" --output none
Remove-Item $tmp -Force

Invoke-Az role assignment create --assignee $appId --role Contributor --scope $rgId --output none
$registryId = (Invoke-Az acr list -g $ResourceGroup --query "[0].id" -o tsv).Trim()
Invoke-Az role assignment create --assignee $appId --role AcrPush --scope $registryId --output none

gh api -X PUT "repos/$Repo/environments/production" --silent
gh secret set AZURE_CLIENT_ID --repo $Repo --env production --body $appId
gh secret set AZURE_TENANT_ID --repo $Repo --env production --body $tenant
gh secret set AZURE_SUBSCRIPTION_ID --repo $Repo --env production --body $subscription
gh variable set AZURE_RESOURCE_GROUP --repo $Repo --body $ResourceGroup
gh variable set WEB_FOLDER --repo $Repo --body $WebFolder
Write-Host "GitHub Actions can now deploy $Repo to $ResourceGroup (environment: production)."
