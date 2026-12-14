# Compile Python and browser JavaScript sources without importing or executing the app.
$ErrorActionPreference = 'Stop'

$candidateRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ((Test-Path (Join-Path $candidateRoot 'main.py')) -and (Test-Path (Join-Path $candidateRoot 'secretary'))) {
    $taskRoot = $candidateRoot
} elseif ((Test-Path (Join-Path $candidateRoot 'personal-secretary/main.py')) -and (Test-Path (Join-Path $candidateRoot 'personal-secretary/secretary'))) {
    $taskRoot = (Resolve-Path (Join-Path $candidateRoot 'personal-secretary')).Path
} else {
    throw "Could not locate the Personal Secretary Python project next to '$PSScriptRoot'."
}

$excludedDirectories = @('.git', '.venv', 'venv', 'build', 'dist', '__pycache__')
$pythonSources = @(
    Get-ChildItem -LiteralPath $taskRoot -Recurse -File -Filter '*.py' |
        Where-Object {
            $relativePath = $_.FullName.Substring($taskRoot.Length).TrimStart([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
            $parts = $relativePath -split '[\\/]'
            -not ($parts | Where-Object { $_ -in $excludedDirectories })
        } |
        Sort-Object FullName
)
if ($pythonSources.Count -eq 0) { throw "No Python sources found under '$taskRoot'." }

$pythonCode = @'
import pathlib,sys
for path in sys.argv[1:]:
    compile(pathlib.Path(path).read_text(encoding="utf-8-sig"), path, "exec")
'@
$previousOutputEncoding = $OutputEncoding
try {
    $OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    $pythonCode | & python -B - @($pythonSources | ForEach-Object { $_.FullName })
} finally {
    $OutputEncoding = $previousOutputEncoding
}
if ($LASTEXITCODE -ne 0) { throw 'Personal Secretary Python syntax compile failed.' }

$javascriptSources = @(Get-ChildItem -LiteralPath (Join-Path $taskRoot 'ui') -File -Filter '*.js' | Sort-Object FullName)
if ($javascriptSources.Count -eq 0) { throw "No browser JavaScript sources found under '$(Join-Path $taskRoot 'ui')'." }
foreach ($source in $javascriptSources) {
    & node --check $source.FullName
    if ($LASTEXITCODE -ne 0) { throw "Browser JavaScript syntax compile failed: $($source.Name)." }
}

Write-Output 'Secretary runtime compile-only passed (Python and browser JavaScript). No imports, services, tests, network, models or retained output.'
