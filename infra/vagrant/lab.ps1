# STAGELINK multi-server lab (WAMS 2.7).
#
# Creates the swarm (manager + five workers), labels every node with the
# microservice it hosts, then delegates the build/publish/deploy to
# infra/swarm/deploy.sh inside the manager VM.
#
#   cd infra/vagrant
#   ./lab.ps1
#
# Prerequisites: Vagrant and VirtualBox on the host, ~10 GB RAM available for
# the six VMs. First run downloads the Ubuntu box and provisions Docker.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$manager = "manager"
$managerIp = "192.168.56.10"
$workers = [ordered]@{
    "worker1" = "identity"
    "worker2" = "offers"
    "worker3" = "applications"
    "worker4" = "internships"
    "worker5" = "notifications"
}

Write-Host "==> Bringing up the six VMs (this can take a while on first run)" -ForegroundColor Cyan
vagrant up

Write-Host "==> Initialising the swarm on ${manager}" -ForegroundColor Cyan
vagrant ssh $manager -c "docker swarm init --advertise-addr ${managerIp} 2>/dev/null || true"
$token = (vagrant ssh $manager -c "docker swarm join-token -q worker").Trim()
if (-not $token) {
    throw "Could not read the worker join token"
}

foreach ($worker in $workers.Keys) {
    Write-Host "==> Joining ${worker}"
    vagrant ssh $worker -c "docker swarm join --token $token ${managerIp}:2377 2>/dev/null || true"
}

Write-Host "==> Labelling nodes" -ForegroundColor Cyan
foreach ($entry in $workers.GetEnumerator()) {
    vagrant ssh $manager -c "docker node update --label-add stagelink.role=$($entry.Value) $($entry.Key)"
}

Write-Host "==> Building, publishing and deploying the stack" -ForegroundColor Cyan
vagrant ssh $manager -c "bash /vagrant/infra/swarm/deploy.sh"

Write-Host ""
Write-Host "Lab is ready. Open http://${managerIp}/ for the web client." -ForegroundColor Green
