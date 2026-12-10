# Write one agent's three-state status to %USERPROFILE%\.agent-status\<tool>.json
# Called by hooks / statusLine of Claude Code, CodeBuddy/WorkBuddy, Codex, Antigravity.
#
# Usage (Windows hook command, absolute path, forward slashes):
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:/Users/YOU/.agent-status/write_status.ps1 -Tool claude -State running
#
# The hook payload is read from stdin (optional) and used only to extract the project name.
param(
    [Parameter(Mandatory = $true)][string]$Tool,
    [Parameter(Mandatory = $true)]
    [ValidateSet('running', 'idle', 'approval')][string]$State
)

$ErrorActionPreference = 'Stop'

# Read stdin without relying on $input across shells.
$raw = ''
try {
    $reader = New-Object System.IO.StreamReader([Console]::OpenStandardInput())
    $raw = $reader.ReadToEnd()
} catch { $raw = '' }

$project = ''
if ($raw) {
    try {
        $obj = $raw | ConvertFrom-Json
        if ($obj.cwd) { $project = Split-Path $obj.cwd -Leaf }
        elseif ($obj.workspace -and $obj.workspace.current_dir) {
            $project = Split-Path $obj.workspace.current_dir -Leaf
        }
    } catch { }
}

$dir = Join-Path $env:USERPROFILE '.agent-status'
if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }

$payload = [ordered]@{
    tool       = $Tool
    state      = $State
    project    = $project
    updated_at = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
}

$outFile = Join-Path $dir ($Tool + '.json')
$payload | ConvertTo-Json -Compress | Set-Content -Path $outFile -Encoding UTF8
