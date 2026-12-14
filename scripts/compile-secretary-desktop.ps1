param(
    [ValidatePattern('^[a-zA-Z0-9._/-]*$')]
    [ValidateScript({ $_ -eq '' -or ($_ -notmatch '^-' -and $_ -notmatch '\.\.') })]
    [string]$Revision = ''
)
$ErrorActionPreference = 'Stop'

$candidateRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ((Test-Path (Join-Path $candidateRoot 'main.py')) -and (Test-Path (Join-Path $candidateRoot 'secretary'))) {
    $taskRoot = $candidateRoot
} elseif ((Test-Path (Join-Path $candidateRoot 'personal-secretary/main.py')) -and (Test-Path (Join-Path $candidateRoot 'personal-secretary/secretary'))) {
    $taskRoot = (Resolve-Path (Join-Path $candidateRoot 'personal-secretary')).Path
} else {
    throw "Could not locate the Personal Secretary Python project next to '$PSScriptRoot'."
}

if ($Revision) {
    $compileSources = @'
import pathlib, subprocess, sys, tempfile
root = pathlib.Path(sys.argv[1])
revision = sys.argv[2]
excluded = {".git", ".venv", "venv", "build", "dist", "__pycache__"}
def included(path):
    return not (excluded.intersection(pathlib.PurePosixPath(path).parts))
def source(path):
    return subprocess.run(["git", "show", revision + ":" + path], cwd=root, check=True, stdout=subprocess.PIPE).stdout
tracked = subprocess.run(["git", "ls-tree", "-r", "--name-only", revision, "--"], cwd=root, check=True, stdout=subprocess.PIPE, text=True).stdout.splitlines()
python_names = tuple(path for path in tracked if path.endswith(".py") and included(path))
javascript_names = tuple(path for path in tracked if path.startswith("ui/") and path.endswith(".js"))
revision_scripts = {path for path in tracked if path.startswith("scripts/") and path.endswith((".ps1", ".sh"))}
for path in sorted(revision_scripts):
    if not (root / path).is_file() or source(path) != (root / path).read_bytes():
        raise SystemExit("A working PowerShell or shell script differs from the selected revision; compile a clean matching checkout.")
if not python_names or not javascript_names:
    raise SystemExit("The selected revision has no Python sources or UI JavaScript sources.")
for path in python_names:
    compile(source(path).decode("utf-8-sig"), path, "exec")
for path in javascript_names:
    with tempfile.NamedTemporaryFile(prefix="secretary-compile-", suffix=".js", delete=False) as temporary:
        temporary.write(source(path))
        temporary_path = pathlib.Path(temporary.name)
    try:
        subprocess.run(["node", "--check", str(temporary_path)], check=True)
    finally:
        temporary_path.unlink(missing_ok=True)
'@
    $previousOutputEncoding = $OutputEncoding
    try {
        $OutputEncoding = [System.Text.UTF8Encoding]::new($false)
        $compileSources | & python -X utf8 - $taskRoot $Revision
    } finally {
        $OutputEncoding = $previousOutputEncoding
    }
    if ($LASTEXITCODE -ne 0) { throw 'Selected revision Python/JavaScript syntax compile failed.' }
    $revisionScriptPaths = @(& git -C $taskRoot ls-tree -r --name-only $Revision -- scripts)
    if ($LASTEXITCODE -ne 0) { throw "Could not list scripts in revision '$Revision'." }
    $powerShellRelativePaths = @($revisionScriptPaths | Where-Object { $_ -like '*.ps1' })
    $shellRelativePaths = @($revisionScriptPaths | Where-Object { $_ -like '*.sh' })
} else {
    & (Join-Path $PSScriptRoot 'compile-secretary-runtime.ps1')
    $powerShellRelativePaths = @(
        Get-ChildItem -LiteralPath (Join-Path $taskRoot 'scripts') -Recurse -File -Filter '*.ps1' |
            ForEach-Object { $_.FullName.Substring($taskRoot.Length).TrimStart([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar) }
    )
    $shellRelativePaths = @(
        Get-ChildItem -LiteralPath (Join-Path $taskRoot 'scripts') -Recurse -File -Filter '*.sh' |
            ForEach-Object { $_.FullName.Substring($taskRoot.Length).TrimStart([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar) }
    )
}

foreach ($relativePath in $powerShellRelativePaths) {
    $sourcePath = Join-Path $taskRoot $relativePath
    if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
        throw "PowerShell source is missing: '$relativePath'."
    }
    $tokens = $null
    $parseErrors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($sourcePath, [ref]$tokens, [ref]$parseErrors)
    if ($parseErrors.Count) {
        throw "PowerShell syntax failed in '$sourcePath': $($parseErrors -join '; ')"
    }
}

$bash = Get-Command bash -ErrorAction SilentlyContinue
if ($bash) {
    foreach ($relativePath in $shellRelativePaths) {
        $sourcePath = Join-Path $taskRoot $relativePath
        if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
            throw "Shell source is missing: '$relativePath'."
        }
        & $bash.Source -n $sourcePath
        if ($LASTEXITCODE -ne 0) { throw "Shell syntax compile failed: '$relativePath'." }
    }
} else {
    Write-Output 'Shell syntax compile skipped: bash is unavailable.'
}

Write-Output 'Secretary desktop compile-only passed (Python, JavaScript, PowerShell and available shell scripts). No app imports, services, tests, network, downloads or packages.'
