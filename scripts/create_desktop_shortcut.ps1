$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root 'desktop\release\win-unpacked\AI Creator Studio.exe'
$ico = Join-Path $root 'desktop\icon.ico'
$sh = New-Object -ComObject WScript.Shell
foreach ($dir in @($root, [Environment]::GetFolderPath('Desktop'))) {
  $lnk = $sh.CreateShortcut((Join-Path $dir 'AI Creator Studio.lnk'))
  $lnk.TargetPath = $exe
  $lnk.WorkingDirectory = $root
  $lnk.IconLocation = $ico
  $lnk.Description = 'AI Creator Studio Desktop'
  $lnk.Save()
  Write-Output "Shortcut created: $dir"
}
