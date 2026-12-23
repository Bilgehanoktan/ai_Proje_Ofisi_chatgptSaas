param([switch]$Browser)
$ErrorActionPreference = 'Stop'
$previous = $env:POSTGRES_PASSWORD
$id = $null
try {
    $env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
    $name = 'aios-mvp-accept-' + [guid]::NewGuid().ToString('N')
    $id = docker run --rm -d --name $name -p 127.0.0.1:55450:5432 -e POSTGRES_USER=aios -e POSTGRES_DB=aios_test -e POSTGRES_PASSWORD postgres:16-alpine
    if ($LASTEXITCODE -or $id -notmatch '^[a-f0-9]{64}$') { throw 'TEST_DATABASE_START_FAILED' }
    for ($i=0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        docker exec $id pg_isready -h 127.0.0.1 -U aios -d aios_test | Out-Null
        if ($LASTEXITCODE -eq 0) { break }
    }
    if ($i -eq 30) { throw 'TEST_DATABASE_UNAVAILABLE' }
    $options = @('--integration')
    if ($Browser) { $options += '--browser' }
    py -u (Join-Path $PSScriptRoot 'mvp_live.py') @options
    if ($LASTEXITCODE -ne 0) { throw 'MVP_FAILED' }
} finally {
    $env:POSTGRES_PASSWORD = $previous
    if ($id -match '^[a-f0-9]{64}$') {
        docker stop $id | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'TEST_DATABASE_CLEANUP_FAILED' }
    }
}
