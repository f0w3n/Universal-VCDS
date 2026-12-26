# Open every test log in the packaged program and press Import, as a user would.
# The program gets no Python, no project folder and only the system folders on PATH.
#
#   powershell -ExecutionPolicy Bypass -File release\check.ps1
param(
    [string]$Program = "$PSScriptRoot\..\dist\Universal VCDS.exe",
    [string]$Logs = "$PSScriptRoot\..\tests\fixtures"
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$Program = (Resolve-Path $Program).Path
$folder = Split-Path $Program
# The one-file program unpacks itself here at every start, and must clean up after itself.
$unpacked = Join-Path ([IO.Path]::GetTempPath()) '_MEI'
# These must stop at the preview: not measuring logs, or a decision is needed.
$blocked = 'adaptation_record.csv', 'ambiguous_decimal.csv', 'ambiguous_delimiter.csv',
    'basic_settings_record.csv', 'blockmap-000-000-000-A.CSV'

$settings = Join-Path ([IO.Path]::GetTempPath()) "universal-vcds-check-$PID"

function Start-Clean([string]$File) {
    $info = New-Object Diagnostics.ProcessStartInfo $Program
    if ($File) { $info.Arguments = '"' + $File + '"' }
    $info.UseShellExecute = $false
    $info.WorkingDirectory = $env:SystemRoot
    $keep = 'SystemRoot', 'SystemDrive', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA'
    foreach ($name in @($info.EnvironmentVariables.Keys)) {
        if ($keep -notcontains $name) { $info.EnvironmentVariables.Remove($name) }
    }
    # The logs opened here must not fill the user's own list of recent files.
    $info.EnvironmentVariables['LOCALAPPDATA'] = $settings
    $info.EnvironmentVariables['PATH'] = "$env:SystemRoot\System32;$env:SystemRoot"
    [Diagnostics.Process]::Start($info)
}

# The started program and the copy of itself that it starts after unpacking.
function Get-Own($Process) {
    $Process.Id
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$($Process.Id)" |
        Where-Object ExecutablePath -eq $Program | ForEach-Object ProcessId
}

function Find-Element($Process, [string]$Name, [string]$Type) {
    $root = [Windows.Automation.AutomationElement]::RootElement
    $windows = foreach ($id in Get-Own $Process) {
        $root.FindAll('Children', (New-Object Windows.Automation.PropertyCondition(
            [Windows.Automation.AutomationElement]::ProcessIdProperty, [int]$id)))
    }
    foreach ($window in $windows) {
        if ($Type -eq 'Window' -and $window.Current.Name -like $Name) { return $window }
        $named = New-Object Windows.Automation.PropertyCondition(
            [Windows.Automation.AutomationElement]::NameProperty, $Name)
        $found = $window.FindFirst('Descendants', $named)
        if ($Type -ne 'Window' -and $found) { return $found }
    }
}

function Wait-Element($Process, [string]$Name, [string]$Type, [double]$Seconds = 15) {
    $end = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end -and -not $Process.HasExited) {
        try { $found = Find-Element $Process $Name $Type } catch { $found = $null }
        if ($found) { return $found }
        Start-Sleep -Milliseconds 100
    }
}

$failed = 0
$files = @(Get-ChildItem $Logs -Recurse -File | Where-Object { $_.Extension -eq '.csv' })
foreach ($file in $files) {
    $before = (Get-FileHash $file.FullName).Hash
    $process = Start-Clean $file.FullName
    try {
        $button = Wait-Element $process 'Import' 'Button'
        if (-not $button) { $result = 'no preview' }
        elseif ($blocked -contains $file.Name) {
            $result = if ($button.Current.IsEnabled) { 'import was not blocked' } else { 'ok' }
        }
        elseif (-not $button.Current.IsEnabled) { $result = 'import is blocked' }
        else {
            $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
            $title = "$($file.Name) - Universal VCDS"
            $result = if (Wait-Element $process $title 'Window') { 'ok' } else { 'log did not open' }
            $modules = Get-Own $process | ForEach-Object { (Get-Process -Id $_).Modules }
            $foreign = @($modules | ForEach-Object FileName | Where-Object {
                $_ -notlike "$folder\*" -and $_ -notlike "$unpacked*" -and $_ -notlike "$env:SystemRoot\*" -and
                $_ -notlike '*\Windows Defender\*' })
            if ($foreign) { $result = "uses files outside the program: $($foreign -join ', ')" }
        }
        if ((Get-FileHash $file.FullName).Hash -ne $before) { $result = 'the log was changed' }
    }
    finally {
        # Ending the copy lets the started program delete what it unpacked.
        $own = @(Get-Own $process)
        [array]::Reverse($own)
        foreach ($id in $own) {
            Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
            if ($id -ne $process.Id) { $process.WaitForExit(10000) | Out-Null }
        }
    }
    if ($result -ne 'ok') { $failed++; "FAILED $($file.Name): $result" }
}
Remove-Item $settings -Recurse -Force -ErrorAction SilentlyContinue
"$($files.Count - $failed) of $($files.Count) logs behaved as expected"
exit [int]($failed -gt 0)
