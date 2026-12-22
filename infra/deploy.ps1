<#
.SYNOPSIS
  Deploys (or updates) the whole system to Azure from this machine.

.DESCRIPTION
  1. Creates the resource group and the platform (main.bicep, first pass).
  2. Puts the secrets in Key Vault: the model key (read from backend/.env),
     a generated session secret, the database URL, and demo accounts. Existing secrets are
     kept, so running the script again does not rotate passwords.
  3. Builds the Docker images on this machine and pushes them to Azure Container Registry.
     (Building inside the registry, "az acr build", is blocked on free-credit subscriptions.)
  4. Creates or updates the three container apps (second pass) and prints the URL.

  Needs the Azure CLI, signed in (az login), and Docker running. Secrets never go into the
  repository or the GitHub Actions configuration, and are not printed.

.EXAMPLE
  ./infra/deploy.ps1 -ResourceGroup cv-review-prod -Location northeurope
#>
param(
  [string]$ResourceGroup = "cv-review-prod",
  [string]$Location = "northeurope",
  [string]$Prefix = "cvreview",
  [string]$WebFolder = "frontend",
  [string]$ImageTag = "",
  [switch]$AlwaysOn                   # no cold starts (costs more)
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
if (-not $ImageTag) { $ImageTag = (git -C $root rev-parse --short HEAD).Trim() }

# The error names the command only: its arguments may hold a password.
function Invoke-Az { $out = & az @args; if ($LASTEXITCODE -ne 0) { throw "az $($args[0..2] -join ' ') failed" }; $out }
# For commands that may fail normally (a secret that does not exist yet). Windows PowerShell 5.1
# turns redirected error output into an exception when the preference is "Stop".
function Invoke-AzQuiet { $ErrorActionPreference = "Continue"; & az @args 2>$null }
function New-Secret([int]$Length = 32) {
  $chars = [char[]]"abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
  $bytes = New-Object byte[] $Length
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })
}
function Get-VaultSecret($vault, $name) {
  $v = Invoke-AzQuiet keyvault secret show --vault-name $vault --name $name --query value -o tsv
  if ($LASTEXITCODE -eq 0) { return $v } else { return $null }
}
function Set-VaultSecret($vault, $name, $value) {
  # Through a temp file: JSON and special characters survive, and nothing is on the command line.
  $tmp = New-TemporaryFile
  try {
    [IO.File]::WriteAllText($tmp, $value, (New-Object Text.UTF8Encoding $false))
    for ($i = 1; $i -le 10; $i++) {
      Invoke-AzQuiet keyvault secret set --vault-name $vault --name $name --file "$tmp" --encoding utf-8 --output none
      if ($LASTEXITCODE -eq 0) { return }
      Write-Host "  waiting for Key Vault permissions to apply..." ; Start-Sleep -Seconds 15
    }
    throw "Could not write secret $name"
  } finally { Remove-Item $tmp -Force }
}
function Read-DotEnv($path) {
  $values = @{}
  if (Test-Path $path) {
    foreach ($line in Get-Content $path) {
      if ($line -match '^\s*([A-Z_]+)\s*=\s*(.*)$') { $values[$Matches[1]] = $Matches[2].Trim() }
    }
  }
  $values
}

Write-Host "== Azure account"
$account = Invoke-Az account show --query "{name:name, id:id}" -o json | ConvertFrom-Json
Write-Host "  subscription: $($account.name)"
$me = (Invoke-Az ad signed-in-user show --query id -o tsv).Trim()

& docker info --format "{{.ServerVersion}}" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker is not running. Start Docker Desktop and run this again." }

Write-Host "== Azure services of this subscription"
foreach ($provider in "Microsoft.App", "Microsoft.ContainerRegistry", "Microsoft.KeyVault", "Microsoft.Storage",
    "Microsoft.DBforPostgreSQL", "Microsoft.OperationalInsights", "Microsoft.ManagedIdentity") {
  Invoke-Az provider register -n $provider --wait --output none
}

Write-Host "== Resource group $ResourceGroup ($Location)"
Invoke-Az group create -n $ResourceGroup -l $Location --output none

# Reuse the database password of an earlier deployment, if any.
$vaultName = Invoke-AzQuiet keyvault list -g $ResourceGroup --query "[0].name" -o tsv
$pgPassword = $null
if ($vaultName) { $pgPassword = Get-VaultSecret $vaultName "postgres-password" }
if (-not $pgPassword) { $pgPassword = New-Secret 28 }

Write-Host "== Platform (registry, Key Vault, storage, PostgreSQL, Container Apps environment)"
$platform = Invoke-Az deployment group create -g $ResourceGroup -n platform `
  --template-file "$PSScriptRoot/main.bicep" `
  --parameters prefix=$Prefix location=$Location deployerPrincipalId=$me postgresPassword=$pgPassword deployApps=false `
  --query properties.outputs -o json | ConvertFrom-Json
$vaultName = $platform.vault.value
$registry = $platform.registry.value

Write-Host "== Secrets in Key Vault $vaultName"
$envFile = Read-DotEnv "$root/backend/.env"
if (-not $envFile.LLM_API_KEY -or -not $envFile.LLM_MODEL) {
  throw "Set LLM_API_KEY and LLM_MODEL in backend/.env first."
}
Set-VaultSecret $vaultName "postgres-password" $pgPassword
Set-VaultSecret $vaultName "database-url" "postgresql+psycopg://cvreview:$pgPassword@$($platform.postgresHost.value):5432/cvreview?sslmode=require"
Set-VaultSecret $vaultName "llm-api-key" $envFile.LLM_API_KEY
if (-not (Get-VaultSecret $vaultName "session-secret")) { Set-VaultSecret $vaultName "session-secret" (New-Secret 48) }
$users = Get-VaultSecret $vaultName "bootstrap-users"
if (-not $users) {
  $users = @(
    @{ email = "manager@example.com"; name = "Demo Manager"; role = "manager"; password = (New-Secret 16) },
    @{ email = "reviewer@example.com"; name = "Demo Reviewer"; role = "reviewer"; password = (New-Secret 16) }
  ) | ConvertTo-Json -Compress
  Set-VaultSecret $vaultName "bootstrap-users" $users
}

Write-Host "== Images (built here, pushed to $registry)"
$server = $platform.registryServer.value
Invoke-Az acr login -n $registry --output none
foreach ($image in @(@("backend", "backend"), @("web", $WebFolder))) {
  $name = "$server/$($image[0]):$ImageTag"
  & docker build --platform linux/amd64 --quiet -t $name "$root/$($image[1])"
  if ($LASTEXITCODE -ne 0) { throw "docker build of $($image[1]) failed" }
  & docker push --quiet $name
  if ($LASTEXITCODE -ne 0) { throw "docker push of $name failed" }
}

Write-Host "== Container apps (tag $ImageTag)"
$baseUrl = if ($envFile.LLM_BASE_URL) { $envFile.LLM_BASE_URL } else { "https://api.openai.com/v1/" }
$tokens = if ($envFile.LLM_TOKENS_PER_MINUTE) { $envFile.LLM_TOKENS_PER_MINUTE } else { "30000" }
Invoke-Az deployment group create -g $ResourceGroup -n apps `
  --template-file "$PSScriptRoot/main.bicep" `
  --parameters prefix=$Prefix location=$Location deployerPrincipalId=$me postgresPassword=$pgPassword deployApps=true llmModel=$($envFile.LLM_MODEL) llmBaseUrl=$baseUrl llmTokensPerMinute=$tokens imageTag=$ImageTag webImage=web alwaysOn=$($AlwaysOn.IsPresent.ToString().ToLower()) `
  --output none

$fqdn = (Invoke-Az containerapp show -g $ResourceGroup -n "$Prefix-web" --query properties.configuration.ingress.fqdn -o tsv).Trim()
Write-Host ""
Write-Host "Deployed: https://$fqdn"
Write-Host "Demo accounts:"
($users | ConvertFrom-Json) | ForEach-Object { Write-Host "  $($_.role): $($_.email)" }
Write-Host "Their passwords are in Key Vault. To read them:"
Write-Host "  az keyvault secret show --vault-name $vaultName --name bootstrap-users --query value -o tsv"
