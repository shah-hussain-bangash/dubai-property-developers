param(
    [Parameter(Mandatory = $true)][string]$PythonExecutable,
    [Parameter(Mandatory = $true)][string]$BrowserExecutable,
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [string[]]$TestPaths = @(
        'tests/browser',
        'tests/integration/test_invitation_outcomes.py',
        'tests/integration/test_operator_sessions.py',
        'tests/integration/test_operator_session_migration.py',
        'tests/integration/test_operator_recovery.py',
        'tests/integration/test_operator_recovery_migration.py'
    )
)
$ErrorActionPreference = 'Stop'
$pythonPath = (Resolve-Path -LiteralPath $PythonExecutable).Path
$browserPath = (Resolve-Path -LiteralPath $BrowserExecutable).Path
$outputPath = [IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $outputPath) { throw 'Choose a new evidence directory; existing evidence is preserved.' }
New-Item -ItemType Directory -Path $outputPath | Out-Null
$dockerConfig = Join-Path $outputPath 'docker-config'
New-Item -ItemType Directory -Path $dockerConfig | Out-Null
$fixtureId = [guid]::NewGuid().ToString('N')
$containerName = 'dpd-recipient-browser-' + $fixtureId
$fixturePassword = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$containerId = $null
$previousEnvironment = @{}
$settings = @{
    ENVIRONMENT = 'test'
    RUN_INTEGRATION_TESTS = '1'
    RUN_RECIPIENT_DB_BROWSER_TESTS = '1'
    RECIPIENT_BROWSER_DISPOSABLE_DB = '1'
    RECIPIENT_BROWSER_EXECUTABLE = $browserPath
    RECIPIENT_BROWSER_OUTPUT = $outputPath
}
try {
    # Never pull, mount host data, reuse a database or operate another project's container.
    $containerId = (& docker --config $dockerConfig run --pull never --detach --rm --name $containerName --label "dpd.recipient.fixture=$fixtureId" -e 'POSTGRES_USER=dpd_fixture' -e "POSTGRES_PASSWORD=$fixturePassword" -e 'POSTGRES_DB=dpd_recipient_browser' -p '127.0.0.1::5432' 'pgvector/pgvector:pg16').Trim()
    if ($LASTEXITCODE -ne 0 -or $containerId -notmatch '^[0-9a-f]{64}$') { throw 'Unable to create the isolated cached-image database.' }
    $endpoint = (& docker --config $dockerConfig port $containerId '5432/tcp').Trim()
    if ($LASTEXITCODE -ne 0 -or $endpoint -notmatch '^127\.0\.0\.1:(\d+)$') { throw 'Database must bind a generated loopback port only.' }
    $databasePort = $Matches[1]
    $settings.DATABASE_URL = "postgresql+asyncpg://dpd_fixture:${fixturePassword}@127.0.0.1:${databasePort}/dpd_recipient_browser"
    foreach ($entry in $settings.GetEnumerator()) {
        $previousEnvironment[$entry.Key] = [Environment]::GetEnvironmentVariable($entry.Key, 'Process')
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process')
    }
    $ready = $false
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        & docker --config $dockerConfig exec $containerId pg_isready -h 127.0.0.1 -U dpd_fixture -d dpd_recipient_browser *> $null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Milliseconds 250
    }
    if (-not $ready) { throw 'Disposable PostgreSQL did not become ready.' }
    & $pythonPath -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Disposable database migration failed.' }
    & $pythonPath -m pytest @TestPaths -q -p no:cacheprovider "--basetemp=$outputPath/pytest-temp" "--junitxml=$outputPath/durable-browser-results.xml"
    if ($LASTEXITCODE -ne 0) { throw 'Durable browser journey failed; inspect the saved evidence.' }
    Write-Host 'Selected disposable browser/database checks passed; exact results are in the JUnit report.'
}
finally {
    try {
        if ($containerId -match '^[0-9a-f]{64}$') {
            $label = (& docker --config $dockerConfig inspect --format '{{ index .Config.Labels "dpd.recipient.fixture" }}' $containerId).Trim()
            if ($LASTEXITCODE -ne 0 -or $label -ne $fixtureId) { throw 'Cleanup ownership check failed; no container was stopped.' }
            & docker --config $dockerConfig stop --time 10 $containerId | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'Could not stop the owned temporary database.' }
            Write-Host 'Owned temporary database removed; existing containers preserved.'
        }
    }
    finally {
        foreach ($entry in $previousEnvironment.GetEnumerator()) {
            [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process')
        }
    }
}
