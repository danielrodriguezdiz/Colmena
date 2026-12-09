# Crea un acceso directo "Colmena" en el escritorio y en el menú Inicio.
# Uso: clic derecho > "Ejecutar con PowerShell"
#   o: powershell -ExecutionPolicy Bypass -File crear_acceso_directo.ps1

$raiz = Split-Path -Parent $MyInvocation.MyCommand.Path
$bat = Join-Path $raiz "Colmena.bat"
$icono = Join-Path $raiz "colmena\web\colmena.ico"
$shell = New-Object -ComObject WScript.Shell

$destinos = @(
  [Environment]::GetFolderPath("Desktop"),
  (Join-Path ([Environment]::GetFolderPath("ApplicationData")) "Microsoft\Windows\Start Menu\Programs")
)

foreach ($carpeta in $destinos) {
  $acceso = $shell.CreateShortcut((Join-Path $carpeta "Colmena.lnk"))
  $acceso.TargetPath = $bat
  $acceso.WorkingDirectory = $raiz
  $acceso.IconLocation = $icono
  $acceso.WindowStyle = 7
  $acceso.Description = "Colmena: equipos de sesiones de Claude Code"
  $acceso.Save()
}

Write-Host "Listo: tienes Colmena en el escritorio y en el menu Inicio."
