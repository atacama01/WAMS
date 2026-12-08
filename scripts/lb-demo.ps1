# Load-balancing demo (WAMS 2.6).
#
# Scales the `offers` service to two replicas behind Traefik, sends a burst of
# requests to the gateway and reports which instance answered each one through
# the `X-Service-Instance` response header. Both replicas must appear.
#
#   pwsh -File scripts/lb-demo.ps1
#
# Requires the Compose stack to be built (see README). The script leaves the
# two replicas running; scale back with:
#   docker compose -f infra/docker/docker-compose.yml up -d --scale offers=1

$ErrorActionPreference = "Stop"

$compose = @(
    "compose",
    "--env-file", ".env",
    "-f", "infra/docker/docker-compose.yml",
    "-f", "infra/docker/docker-compose.lb.yml"
)

Write-Host "Starting two offers replicas behind Traefik..." -ForegroundColor Cyan
& docker @compose up -d --scale offers=2 offers | Out-Null

$deadline = (Get-Date).AddMinutes(3)
$instances = @{}
do {
    Start-Sleep -Seconds 2
    $instances = @{}
    foreach ($i in 1..20) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing `
                -Uri "http://localhost/svc/offers/health/" -TimeoutSec 5
            $instance = [string]($response.Headers["X-Service-Instance"] | Select-Object -First 1)
            if ($instance) {
                $instances[$instance] = 1 + ($instances[$instance] ?? 0)
            }
        } catch {
            # A replica may not be registered yet; retry.
        }
    }
} while ($instances.Count -lt 2 -and (Get-Date) -lt $deadline)

if ($instances.Count -lt 2) {
    Write-Host "FAIL: only $($instances.Count) instance(s) answered: $($instances.Keys -join ', ')" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "Requests distributed across $($instances.Count) replicas:" -ForegroundColor Green
$instances.GetEnumerator() | Sort-Object Name | ForEach-Object {
    Write-Host ("  {0}  ->  {1} request(s)" -f $_.Key, $_.Value)
}

Write-Host ""
Write-Host "Proof from Consul:" -ForegroundColor Cyan
$services = Invoke-RestMethod -Uri "http://localhost:8500/v1/health/service/offers?passing=true"
$services | ForEach-Object {
    Write-Host ("  {0}:{1}  ({2})" -f $_.Service.Address, $_.Service.Port, $_.Service.ID)
}

Write-Host ""
Write-Host "Both replicas served traffic: load balancing is active." -ForegroundColor Green
