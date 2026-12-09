<#
.SYNOPSIS
Docker-based task runner for the Aeroplus project on Windows PowerShell.

.EXAMPLE
.\scripts\tasks.ps1 setup
.\scripts\tasks.ps1 test
.\scripts\tasks.ps1 lint
.\scripts\tasks.ps1 format
.\scripts\tasks.ps1 shell
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("setup", "test", "lint", "format", "shell")]
    [string]$Task
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ComposeFile = "docker-compose.dev.yml"

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)]
        [scriptblock]$Command
    )
    & $Command
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

Push-Location $ProjectRoot
try {
    switch ($Task) {
        "setup" {
            Invoke-Checked { docker compose -f $ComposeFile build }
        }
        "test" {
            Invoke-Checked { docker compose -f $ComposeFile run --rm dev pytest }
        }
        "lint" {
            Invoke-Checked { docker compose -f $ComposeFile run --rm dev sh -c "ruff check . && black --check ." }
        }
        "format" {
            Invoke-Checked { docker compose -f $ComposeFile run --rm dev sh -c "ruff check --fix . && black ." }
        }
        "shell" {
            Invoke-Checked { docker compose -f $ComposeFile run --rm dev bash }
        }
    }
}
finally {
    Pop-Location
}
