#requires -Version 5.1
$ErrorActionPreference = 'Stop'
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
if (!$desktop) { return }
$link = Join-Path $desktop 'Local Document Studio.lnk'
if (!(Test-Path -LiteralPath $link -PathType Leaf)) { return }
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($link)
$launcher = Join-Path $PSScriptRoot 'launcher.ps1'
if (!$shortcut.Arguments.EndsWith(('-File "{0}"' -f $launcher), [StringComparison]::OrdinalIgnoreCase)) {
    throw 'El acceso directo pertenece a otra instalación de Studio.'
}
Remove-Item -LiteralPath $link
