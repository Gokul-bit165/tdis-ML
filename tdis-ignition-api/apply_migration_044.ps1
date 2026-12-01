# Apply migration 044 (forecast columns for the Rev3 HRRR model; adds columns only) as the database admin.
# Postgres is not reachable from this PC (port 5432 is blocked), so the SQL runs inside Azure: a manual Container Apps
# job (wildfire-ignition-migrate, image RUN_MODE=migrate) with the admin URL as a secret. A manual job costs nothing
# while idle and can be reused for later migrations (change SQL_FILE).
#   .\apply_migration_044.ps1                  prompts for the wfadmin password (never printed or written to a file)
# Do not know the password? Set a new one yourself first (nothing running uses wfadmin; the job and the API use the
# wildfire_job / wildfire_api roles):
#   az postgres flexible-server update -g tdis-rg -n pg-wildfire-tdis --admin-password "<new password>"
param(
    [string]$Tag = "3.0",
    [string]$DbHost = "pg-wildfire-tdis.postgres.database.azure.com",
    [string]$Database = "wildfire",
    [string]$DbUser = "wfadmin",
    [string]$SqlFile = "sql/044_add_wildfire_ignition_forecast_columns.sql"
)
. "$PSScriptRoot\..\deploy\azure\config.ps1"
$ErrorActionPreference = "Continue"
$job = "wildfire-ignition-migrate"
$rid = Az identity show -g $rg -n $identity --query id -o tsv
$adminUrl = Read-DatabaseUrl $DbHost $Database $DbUser

$exists = & $az containerapp job show -g $rg -n $job --query name -o tsv 2>$null
if ($exists) {
    & $az containerapp job secret set -g $rg -n $job --secrets "database-admin-url=$adminUrl" -o none
    & $az containerapp job update -g $rg -n $job --image "$acr.azurecr.io/wildfire-ignition:$Tag" `
        --set-env-vars "SQL_FILE=$SqlFile" -o none
} else {
    & $az containerapp job create -g $rg -n $job --environment $envName --trigger-type Manual `
        --replica-timeout 600 --replica-retry-limit 0 --replica-completion-count 1 --parallelism 1 `
        --image "$acr.azurecr.io/wildfire-ignition:$Tag" --registry-server "$acr.azurecr.io" `
        --registry-identity $rid --mi-user-assigned $rid --cpu 0.5 --memory 1Gi `
        --secrets "database-admin-url=$adminUrl" `
        --env-vars "RUN_MODE=migrate" "SQL_FILE=$SqlFile" "DATABASE_ADMIN_URL=secretref:database-admin-url" -o none
}
Remove-Variable adminUrl

$exec = (& $az containerapp job start -g $rg -n $job --query name -o tsv).Trim()
Write-Output "execution $exec"
for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep 15
    $st = (& $az containerapp job execution show -g $rg -n $job --job-execution-name $exec --query properties.status -o tsv).Trim()
    Write-Output "  $st"
    if ($st -match "Succeeded|Failed|Stopped|Degraded") { break }
}
Write-Output "log (may take a minute to appear):"
& $az containerapp job logs show -g $rg -n $job --execution $exec --container $job --format text 2>$null | Select-Object -Last 6
if ($st -ne "Succeeded") { Write-Output "MIGRATION DID NOT SUCCEED (wrong password?). Do not run deploy_rev3.ps1 yet."; exit 1 }
Write-Output "migration applied; next: .\deploy_rev3.ps1 -Tag $Tag -SkipBuild"
