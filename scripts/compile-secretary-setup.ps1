# Keep the setup compile entry point aligned with this Python project's source tree.
param(
    [ValidatePattern('^[a-zA-Z0-9._/-]*$')]
    [ValidateScript({ $_ -eq '' -or ($_ -notmatch '^-' -and $_ -notmatch '\.\.') })]
    [string]$Revision = ''
)
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'compile-secretary-desktop.ps1') -Revision $Revision
