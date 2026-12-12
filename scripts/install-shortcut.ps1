#requires -Version 5.1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
if (!$desktop -or !(Test-Path -LiteralPath $desktop -PathType Container)) {
    throw 'Windows no devolvió una carpeta de Escritorio disponible.'
}
$link = Join-Path $desktop 'Local Document Studio.lnk'
$shell = New-Object -ComObject WScript.Shell
$launcher = Join-Path $PSScriptRoot 'launcher.ps1'
$argsForLauncher = '-NoLogo -NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}"' -f $launcher
$shortcut = $shell.CreateShortcut($link)
if ((Test-Path -LiteralPath $link) -and $shortcut.Arguments -ne $argsForLauncher) {
    throw 'El acceso directo existente apunta a otra instalación de Studio.'
}
$shortcut.TargetPath = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
$shortcut.Arguments = $argsForLauncher
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = "$(Join-Path $PSScriptRoot 'studio.ico'),0"
$shortcut.Description = 'Abrir el panel de Local Document Studio'
$shortcut.WindowStyle = 1
$shortcut.Save()
Write-Output $link
