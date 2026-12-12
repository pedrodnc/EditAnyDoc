#requires -Version 5.1
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv/Scripts/python.exe'
$mutex = [Threading.Mutex]::new($false, 'Local\LocalDocumentStudio.Launcher')
try {
    try { $owner = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $owner = $true }
    if (!$owner) {
        [Windows.Forms.MessageBox]::Show('El panel de Local Document Studio ya está abierto.', 'Local Document Studio') | Out-Null
        return
    }

    $palette = @{
        background = [Drawing.ColorTranslator]::FromHtml('#101820')
        panel = [Drawing.ColorTranslator]::FromHtml('#202e39')
        text = [Drawing.ColorTranslator]::FromHtml('#e4ecf1')
        muted = [Drawing.ColorTranslator]::FromHtml('#aebdca')
        accent = [Drawing.ColorTranslator]::FromHtml('#76ddc4')
        dark = [Drawing.ColorTranslator]::FromHtml('#112d29')
        warning = [Drawing.ColorTranslator]::FromHtml('#ffd68d')
    }
    $window = [Windows.Forms.Form]::new()
    $window.Text = 'Local Document Studio'
    $window.Name = 'StudioLauncher'
    $window.StartPosition = 'CenterScreen'
    $window.Font = [Drawing.Font]::new('Segoe UI', 10)
    $window.AutoScaleMode = 'Dpi'
    $window.BackColor = $palette.background
    $window.ForeColor = $palette.text
    $window.ClientSize = [Drawing.Size]::new(700, 635)
    $window.MinimumSize = [Drawing.Size]::new(660, 650)
    $window.Icon = [Drawing.Icon]::new((Join-Path $PSScriptRoot 'studio.ico'))

    $layout = [Windows.Forms.TableLayoutPanel]::new()
    $layout.Dock = 'Fill'
    $layout.Padding = [Windows.Forms.Padding]::new(22, 16, 22, 14)
    $layout.ColumnCount = 1
    $layout.RowCount = 10
    $layout.ColumnStyles.Add([Windows.Forms.ColumnStyle]::new('Percent', 100)) | Out-Null
    foreach ($height in 48, 36, 45, 50, 45, 26, 105, 26, 50) {
        $layout.RowStyles.Add([Windows.Forms.RowStyle]::new('Absolute', $height)) | Out-Null
    }
    $layout.RowStyles.Add([Windows.Forms.RowStyle]::new('Percent', 100)) | Out-Null
    $window.Controls.Add($layout)

    function New-Label($text, $color) {
        $label = [Windows.Forms.Label]::new()
        $label.Text = $text
        $label.ForeColor = $color
        $label.Dock = 'Fill'
        $label.TextAlign = 'MiddleLeft'
        return $label
    }

    function New-Row($row) {
        $panel = [Windows.Forms.FlowLayoutPanel]::new()
        $panel.Dock = 'Fill'
        $panel.WrapContents = $false
        $layout.Controls.Add($panel, 0, $row)
        return $panel
    }

    function New-Button($panel, $text, $action, [switch]$Primary) {
        $button = [Windows.Forms.Button]::new()
        $button.Text = $text
        $button.Height = 33
        $button.AutoSize = $true
        $button.Padding = [Windows.Forms.Padding]::new(8, 0, 8, 0)
        $button.Margin = [Windows.Forms.Padding]::new(0, 3, 8, 0)
        $button.FlatStyle = 'Flat'
        $button.FlatAppearance.BorderSize = 0
        $button.BackColor = $palette.panel
        $button.ForeColor = $palette.text
        if ($Primary) {
            $button.BackColor = $palette.accent
            $button.ForeColor = $palette.dark
        }
        $button.Add_Click($action)
        $panel.Controls.Add($button)
        return $button
    }

    $title = New-Label 'Local Document Studio' $palette.accent
    $title.Font = [Drawing.Font]::new('Segoe UI Semibold', 21)
    $layout.Controls.Add($title, 0, 0)
    $message = New-Label 'Consultando el estado local…' $palette.muted
    $message.AccessibleName = 'Estado de la operación'
    $layout.Controls.Add($message, 0, 1)
    $studioRow = New-Row 2
    $serviceState = New-Label 'Editor · Vite · ComfyUI' $palette.muted
    $layout.Controls.Add($serviceState, 0, 3)
    $engineRow = New-Row 4
    $layout.Controls.Add((New-Label 'RECURSOS Y TRABAJOS' $palette.accent), 0, 5)
    $resources = New-Label 'Esperando la primera lectura…' $palette.text
    $resources.AccessibleName = 'Recursos del equipo y de Studio'
    $layout.Controls.Add($resources, 0, 6)
    $layout.Controls.Add((New-Label 'ARCHIVOS Y MANTENIMIENTO' $palette.accent), 0, 7)
    $filesRow = New-Row 8
    $detail = [Windows.Forms.TextBox]::new()
    $detail.Dock = 'Fill'
    $detail.Multiline = $true
    $detail.ReadOnly = $true
    $detail.ScrollBars = 'Vertical'
    $detail.BackColor = $palette.panel
    $detail.ForeColor = $palette.text
    $detail.BorderStyle = 'FixedSingle'
    $detail.AccessibleName = 'Resultado del diagnóstico'
    $layout.Controls.Add($detail, 0, 9)

    $script:tasks = [Collections.Generic.List[object]]::new()
    $script:status = $null
    $script:firstRead = $true
    $script:nextRefresh = [DateTime]::MinValue
    $states = @{
        stopped = 'detenido'; ready = 'listo'; starting = 'iniciando'
        stopping = 'deteniendo'; occupied = 'puerto ocupado'; unavailable = 'sin respuesta'
    }

    function Show-Message($text, [switch]$Warning) {
        $message.Text = $text
        $message.ForeColor = if ($Warning) { $palette.warning } else { $palette.muted }
    }

    function Run-Controller($arguments, $kind) {
        if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
            Show-Message 'Falta el entorno Python. Ejecuta uv sync --locked en el repositorio.' -Warning
            return
        }
        try {
            $info = [Diagnostics.ProcessStartInfo]::new($python, "-m studio.services $arguments")
            $info.WorkingDirectory = $root
            $info.UseShellExecute = $false
            $info.CreateNoWindow = $true
            $info.RedirectStandardOutput = $true
            $info.RedirectStandardError = $true
            $info.StandardOutputEncoding = [Text.UTF8Encoding]::new($false)
            $proc = [Diagnostics.Process]::Start($info)
            $script:tasks.Add([pscustomobject]@{
                Kind = $kind
                Process = $proc
                Output = $proc.StandardOutput.ReadToEndAsync()
                ErrorStream = $proc.StandardError.ReadToEndAsync()
            })
        } catch { Show-Message 'No se pudo ejecutar el controlador de Studio.' -Warning }
    }

    function Open-Directory($path) {
        if (!$path) { return }
        try {
            [IO.Directory]::CreateDirectory($path) | Out-Null
            Start-Process -FilePath $path
        } catch { Show-Message 'Windows no pudo abrir esa carpeta.' -Warning }
    }

    function Start-Studio($action) {
        Show-Message 'Preparando el editor…'
        Run-Controller "$action studio" 'openAfter'
    }

    function Read-Status($data) {
        $script:status = $data
        $s = $data.services
        $serviceState.Text = "Editor: $($states[$s.api.state]) ($($s.api.port))   ·   Vite: $($states[$s.vite.state])   ·   ComfyUI: $($states[$s.comfyui.state]) ($($s.comfyui.port))"
        $browser.Enabled = $s.api.state -eq 'ready' -and ($s.api.mode -ne 'development' -or $s.vite.state -eq 'ready')
        $gpu = $data.gpus | Select-Object -First 1
        $gpuLine = if ($gpu) {
            "GPU $($gpu.utilization_pct) % · VRAM libre $($gpu.free_mib) de $($gpu.total_mib) MiB"
        } else { 'GPU y VRAM sin lectura' }
        $own = @($data.studio_processes)
        $ram = [Math]::Round(($own | Measure-Object -Property ram_mib -Sum).Sum, 1)
        $cpu = [Math]::Round(($own | Measure-Object -Property cpu_pct -Sum).Sum, 1)
        $jobs = @()
        if ($data.jobs.ocr) { $jobs += 'OCR' }
        if ($data.jobs.restoration) { $jobs += 'restauración' }
        if ($data.jobs.visual) { $jobs += 'Estudio IA' }
        if ($data.jobs.gpu_owner -eq 'comfyui' -and !$data.jobs.visual) { $jobs += 'ComfyUI' }
        $jobLine = if ($jobs.Count) { $jobs -join ', ' } else { 'ninguno' }
        $features = if ($data.jobs) {
            @('OCR', 'OpenCV', 'SwinIR' | ForEach-Object {
                $label = $_
                $installed = $data.jobs.engines.PSObject.Properties[$label].Value
                if ($installed) { "$label disponible" } else { "$label sin entorno o pesos" }
            }) -join ' · '
        } else { 'Inicia el editor para consultar OCR, OpenCV y SwinIR.' }
        $external = if ($data.external_compute_detected) { 'Se detecta cómputo externo.' }
                    elseif ($data.compute_inventory_available) { 'Sin cómputo externo visible.' }
                    else { 'Inventario de cómputo no disponible.' }
        $vram = @($data.processes | Where-Object studio_engine | ForEach-Object {
            $_.vram_mib.PSObject.Properties | ForEach-Object Value
        } | Where-Object { $null -ne $_ })
        $vramLine = if ($vram.Count) { "$( ($vram | Measure-Object -Sum).Sum) MiB visibles" }
                    else { 'no disponible' }
        $space = if ($null -ne $data.work_free_mib) { "$([Math]::Round($data.work_free_mib / 1024, 1)) GiB libres" } else { 'sin lectura' }
        $launcherRam = [Math]::Round([Diagnostics.Process]::GetCurrentProcess().WorkingSet64 / 1MB, 1)
        $resources.Text = @(
            "Equipo · CPU $($data.cpu_pct) % · RAM libre $($data.ram.available_mib) de $($data.ram.total_mib) MiB"
            "$gpuLine · Disco de trabajo $space"
            "Servicios · CPU $cpu % · RAM $ram MiB · VRAM $vramLine · Launcher $launcherRam MiB"
            "$external Trabajos: $jobLine."
            $features
        ) -join "`r`n"
        if ($script:firstRead) {
            $script:firstRead = $false
            Show-Message 'Panel listo.'
            if ($data.start_on_launcher_open) { Start-Studio 'start' }
        }
    }

    $start = New-Button $studioRow 'Iniciar Studio' { Start-Studio 'start' } -Primary
    $browser = New-Button $studioRow 'Abrir editor' {
        $s = $script:status.services
        $port = if ($s.api.mode -eq 'development') { $s.vite.port } else { $s.api.port }
        Start-Process "http://127.0.0.1:$port"
    }
    $browser.Enabled = $false
    $restart = New-Button $studioRow 'Reiniciar Studio' { Start-Studio 'restart' }
    $stop = New-Button $studioRow 'Detener Studio' {
        Show-Message 'Deteniendo servicios y trabajos de Studio…'
        Run-Controller 'stop studio' 'action'
    }
    $comfyStart = New-Button $engineRow 'Iniciar ComfyUI' {
        Show-Message 'Comprobando recursos para ComfyUI…'
        Run-Controller 'start comfyui' 'action'
    }
    $comfyStop = New-Button $engineRow 'Detener ComfyUI' {
        Show-Message 'Deteniendo ComfyUI…'
        Run-Controller 'stop comfyui' 'action'
    }
    $cancel = New-Button $engineRow 'Cancelar arranque' {
        Run-Controller 'cancel studio' 'cancel'
    }
    $work = New-Button $filesRow 'Trabajo' { Open-Directory $script:status.work_dir }
    $exports = New-Button $filesRow 'Exportaciones' { Open-Directory $script:status.export_dir }
    $logs = New-Button $filesRow 'Registros' { Open-Directory $script:status.log_dir }
    $config = New-Button $filesRow 'Configuración' { Run-Controller 'config' 'config' }
    $diagnose = New-Button $filesRow 'Diagnóstico' {
        Show-Message 'Ejecutando diagnóstico local…'
        Run-Controller 'diagnose' 'diagnose'
    }
    $detail.Text = 'Los resultados del diagnóstico se mostrarán aquí.'

    $timer = [Windows.Forms.Timer]::new()
    $timer.Interval = 200
    $timer.Add_Tick({
        foreach ($task in $script:tasks.ToArray()) {
            if (!$task.Process.HasExited -or !$task.Output.IsCompleted -or !$task.ErrorStream.IsCompleted) { continue }
            [void]$script:tasks.Remove($task)
            try {
                $data = $task.Output.Result | ConvertFrom-Json
                if (!$data -or $data.error) {
                    $errorText = if ($data.error) { $data.error } else { 'El controlador no responde. Revisa uv y las dependencias.' }
                    Show-Message $errorText -Warning
                    continue
                }
                switch ($task.Kind) {
                    'status' { Read-Status $data }
                    'diagnose' {
                        $detail.Text = $data.checks -join "`r`n"
                        Show-Message 'Diagnóstico completado.'
                    }
                    'config' {
                        Start-Process -FilePath 'notepad.exe' -ArgumentList ('"{0}"' -f $data.path) -WindowStyle Normal
                        Show-Message 'Detén Studio antes de cambiar puertos o rutas. Guarda el JSON para aplicar los cambios.'
                    }
                    default {
                        Show-Message $data.message
                        if ($task.Kind -eq 'openAfter' -and $data.open_browser) { Start-Process $data.url }
                        $script:nextRefresh = [DateTime]::MinValue
                    }
                }
            } catch { Show-Message 'No se pudo leer el estado del controlador.' -Warning }
            finally { $task.Process.Dispose() }
        }
        $active = @($script:tasks | Where-Object Kind -in 'action','openAfter').Count -gt 0
        $start.Enabled = $restart.Enabled = $comfyStart.Enabled = !$active
        $cancel.Enabled = $active -or ($script:status.services.comfyui.state -eq 'starting')
        if ([DateTime]::UtcNow -ge $script:nextRefresh -and !($script:tasks | Where-Object Kind -eq 'status')) {
            $script:nextRefresh = [DateTime]::UtcNow.AddSeconds(4)
            Run-Controller 'status' 'status'
        }
    })
    $window.Add_Shown({
        $window.WindowState = 'Normal'
        $window.Activate()
        $timer.Start()
    })
    $window.Add_FormClosed({ $timer.Stop(); $timer.Dispose() })
    [Windows.Forms.Application]::Run($window)
} finally {
    if ($owner) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
