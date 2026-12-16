param(
    [Parameter(Mandatory = $true)][string]$Target,
    [Parameter(Mandatory = $true)][ValidateSet("check", "kill")][string]$Mode
)

$ErrorActionPreference = "Stop"

function Get-TargetProcesses {
    $targetPath = [IO.Path]::GetFullPath($Target)
    $result = @()
    foreach ($proc in @(Get-Process -Name "RealTimeTranslate" -ErrorAction SilentlyContinue)) {
        $path = $null
        try { $path = $proc.Path } catch { $path = $null }
        if ($null -eq $path) {
            $result += $proc
            continue
        }
        try {
            if ([IO.Path]::GetFullPath($path) -ieq $targetPath) {
                $result += $proc
            }
        } catch { }
    }
    return $result
}

try {
    $procs = @(Get-TargetProcesses)
    if ($procs.Count -eq 0) { exit 0 }
    if ($Mode -eq "check") { exit 1 }

    foreach ($proc in $procs) {
        try {
            if ($proc.MainWindowHandle -ne 0) {
                [void]$proc.CloseMainWindow()
            }
        } catch { }
    }
    Start-Sleep -Milliseconds 1500

    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        $left = @(Get-TargetProcesses)
        if ($left.Count -eq 0) { exit 0 }
        foreach ($proc in $left) {
            try { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } catch { }
        }
        Start-Sleep -Milliseconds 300
    }
    exit 2
} catch {
    exit 3
}
