# Ship the Rev3 HRRR forecast model: build the image in ACR, reconfigure the scoring job (twice-daily schedule, new
# env) and the API, run the job once and check the live API.
#   1. az login --tenant 9fc173b6-12fa-4927-bf55-32ec7299c0ef
#   2. apply migration 044 first (adds columns only; runs inside Azure):  .\apply_migration_044.ps1
#   3. .\deploy_rev3.ps1 -Tag 3.0 -SkipBuild          (image 3.0 is already in ACR; -SkipRun to not start the job)
# Then publish the portal: ..\deploy\azure\deploy_frontend.ps1
# Roll back: .\deploy_rev3.ps1 is not needed; point the job and the API at the previous image tag and restore their
# old env (FEATURES_URI, cron */5) -- the database changes are additive, so old images keep working.
param(
    [Parameter(Mandatory = $true)][string]$Tag,
    [string]$Variant = "rev3",
    # UTC. 02:40 = after the HRRR 00Z cycle (48h product), 14:40 = after the 12Z cycle (24h product).
    [string]$Cron = "40 2,14 * * *",
    [switch]$SkipBuild,
    [switch]$SkipRun
)
. "$PSScriptRoot\..\deploy\azure\config.ps1"
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$image = "$acr.azurecr.io/wildfire-ignition:$Tag"
$job = "wildfire-ignition-job"; $app = "wildfire-ignition-api"

# az with retries on this machine's transient SSL drops; returns the last non-empty output line.
function AzRetry {
    for ($i = 1; $i -le 8; $i++) {
        $out = (& $az @args 2>&1 | Out-String)
        if ($out -notmatch "SSLError|SSLEOF|Max retries|Certificate verification|UNEXPECTED_EOF|Connection aborted") {
            return ($out -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -Last 1)
        }
        Start-Sleep 8
    }
    throw "network kept failing: az $($args -join ' ')"
}

Write-Output "== account"
Write-Output ("  " + (AzRetry account show --query "{sub:name, user:user.name}" -o tsv))

foreach ($f in "model\$Variant\bundle.json", "model\model_card.json", "data\hex_static.parquet", "data\drought_fallback.parquet") {
    if (-not (Test-Path $f)) { throw "$f missing: run  python import_rev3_bundle.py --variant $Variant  first" }
}

if (-not $SkipBuild) {
    Write-Output "== build $image (about 10 minutes)"
    BuildImage "wildfire-ignition" $Tag "."
}

Write-Output "== job -> $Tag, cron '$Cron' (UTC)"
$jobEnv = @("PRODUCT=auto", "MODEL_VARIANT=$Variant", "HRRR_WAIT_MINUTES=60",
    "DROUGHT_URI=az://$storageAccount/wildfire-data/drought", "STATUS_URI=az://$storageAccount/wildfire-data/predictions")
$trigger = AzRetry containerapp job show -g $rg -n $job --query properties.configuration.triggerType -o tsv
if ($trigger -eq "Schedule") {
    Write-Output ("  " + (AzRetry containerapp job update -g $rg -n $job --image $image --cron-expression $Cron `
        --replica-timeout 5400 --cpu 2 --memory 4Gi --set-env-vars @jobEnv `
        --remove-env-vars FEATURES_URI FORCE TARGET_FILE FILL --query properties.provisioningState -o tsv))
} else {
    # The trigger type cannot be changed in place: recreate the job with the same identity and database secret.
    Write-Output "  job trigger is '$trigger': recreating it as a scheduled job"
    $dbUrl = (& $az containerapp job secret show -g $rg -n $job --secret-name database-url --query value -o tsv 2>$null)
    if (-not $dbUrl) { throw "could not read the database-url secret of $job; nothing was changed" }
    $rid = AzRetry identity show -g $rg -n $identity --query id -o tsv
    $cid = AzRetry identity show -g $rg -n $identity --query clientId -o tsv
    AzRetry containerapp job delete -g $rg -n $job --yes -o none | Out-Null
    Write-Output ("  " + (AzRetry containerapp job create -g $rg -n $job --environment $envName `
        --trigger-type Schedule --cron-expression $Cron `
        --replica-timeout 5400 --replica-retry-limit 0 --replica-completion-count 1 --parallelism 1 `
        --image $image --registry-server "$acr.azurecr.io" --registry-identity $rid --mi-user-assigned $rid `
        --cpu 2 --memory 4Gi --secrets "database-url=$dbUrl" `
        --env-vars @jobEnv "AZURE_CLIENT_ID=$cid" "DATABASE_URL=secretref:database-url" `
        --query properties.provisioningState -o tsv))
    Remove-Variable dbUrl
}

Write-Output "== api -> $Tag"
$suffix = "v" + ($Tag -replace "\.", "") + "-" + (Get-Date -Format "HHmm")
Write-Output ("  " + (AzRetry containerapp update -g $rg -n $app --image $image --revision-suffix $suffix `
    --set-env-vars "MODEL_VARIANT=$Variant" --query properties.latestRevisionName -o tsv))

if (-not $SkipRun) {
    # PRODUCT=auto: before 12:00 UTC this scores the 48h product from today's 00Z cycle, after it the 24h product.
    Write-Output "== run the job once"
    $exec = (AzRetry containerapp job start -g $rg -n $job --query name -o tsv).Trim()
    Write-Output "  execution: $exec"
    $st = ""
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep 20
        $st = (AzRetry containerapp job execution show -g $rg -n $job --job-execution-name $exec --query properties.status -o tsv).Trim()
        Write-Output "  job: $st"
        if ($st -match "Succeeded|Failed|Stopped|Degraded") { break }
    }
    if ($st -ne "Succeeded") {
        Write-Output "  job did not succeed; see: az containerapp job logs show -g $rg -n $job --execution $exec --container $job"
    }
}

Write-Output "== live API"
$fqdn = AzRetry containerapp show -g $rg -n $app --query properties.configuration.ingress.fqdn -o tsv
for ($i = 0; $i -lt 16; $i++) {
    try {
        $h = Invoke-RestMethod "https://$fqdn/health" -TimeoutSec 90
        if ($h.model -like "*rev3*" -and $h.database_ok) {
            $d = Invoke-RestMethod "https://$fqdn/api/v1/ignition/dates" -TimeoutSec 90
            foreach ($x in $d.dates) { Write-Output "  $($x.for_date) $($x.product) run $($x.run_id) degraded: $($x.degraded)" }
            $c = Invoke-RestMethod "https://$fqdn/api/v1/ignition/coverage?res=5" -TimeoutSec 90
            Write-Output "  RESULT: $($c.count) hexagons for $($c.for_date) ($($c.product)), stale: $($d.stale)"
            break
        }
        Write-Output "  waiting for the new revision: $($h | ConvertTo-Json -Compress)"
    } catch { Write-Output "  (api not ready: $($_.Exception.Message))" }
    Start-Sleep 15
}
Write-Output "DONE"
