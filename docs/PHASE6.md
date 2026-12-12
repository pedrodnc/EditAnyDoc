# Fase 6 · Arranque y mantenimiento en Windows

## Arquitectura

El acceso directo **Local Document Studio** abre un panel de Windows Forms ejecutado por Windows PowerShell 5.1. El panel delega las acciones en `studio.services` con el Python del entorno existente. Los comandos PowerShell de desarrollo y de ComfyUI usan el mismo controlador. Cerrar el panel permite que Studio siga abierto. **Detener Studio** cancela las operaciones en curso y detiene los servicios registrados.

En producción, Uvicorn y FastAPI sirven el backend, el HTML, los recursos de Vite y los de PDF.js desde `http://127.0.0.1:8000`. Se ejecuta un servidor permanente para el editor y Windows mantiene los pequeños procesos de redirección del Python gestionado por uv. El modo de desarrollo conserva Vite y el proxy a la API. PDF.js obtiene el worker, CMaps, fuentes, WASM e ICC desde el mismo origen de la página en ambos modos.

| Alternativa comprobada | Decisión |
| --- | --- |
| Windows Forms y PowerShell 5.1 | Incluidos en Windows y probados con el acceso directo. Cubre los controles, el diagnóstico y la compatibilidad con el shell en una sola ventana. |
| Tkinter | Tk 8.6 está disponible en el Python de uv. Es una opción viable. Exigiría que el Python y Tk estuvieran operativos incluso para mostrar el diagnóstico inicial. |
| WebView2 | El runtime está instalado. Incrustarlo añade la integración de un control y los procesos de Edge para un panel que usa controles nativos. |
| Binario WinForms, instalador monolítico o Electron | Un ejecutable WinForms puede tener sentido al distribuir versiones firmadas. Para este equipo el acceso directo reutiliza la instalación existente y evita mantener otro paquete de distribución. |

Producción requiere una compilación del frontend al instalar o actualizar. Durante el uso diario Node interviene solo en desarrollo. La instalación ya incluye psutil, PyTorch, PaddleOCR, OpenCV, ComfyUI y los pesos. El launcher reutiliza estas ubicaciones.

## Ciclo de vida y límites

- Se bloquea cada operación con un archivo local. El arranque detecta primero puertos ocupados y dependencias ausentes. Una segunda solicitud reutiliza un servicio listo con la misma configuración. Un proceso activo bajo otro puerto, modo o identidad produce un estado verificable.
- El controlador registra PID, hora de creación, ejecutable, modo, puerto y un token en la línea de comandos. Para confirmar disponibilidad exige un listener loopback de la familia registrada y una respuesta HTTP válida. Tras un fallo, un nuevo arranque reconoce el registro obsoleto y puede recuperarse.
- Los workers se ejecutan sin terminal visible. Cada uno entra en un Job Object de Windows antes de crear hijos. Si el worker termina inesperadamente, Windows cierra su grupo al liberar el último handle. La parada normal drena Uvicorn y cancela los trabajadores de restauración y Estudio IA. Vite cierra su servidor al recibir el fin de su entrada estándar. ComfyUI recibe Ctrl+C en su consola privada oculta. Si se agota el plazo, solo se aplica el cierre al servicio registrado y su grupo. [Job Objects de Windows](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
- **Iniciar Studio** carga el editor sin modelos generativos en memoria. ComfyUI se inicia al pedirlo desde el launcher o desde **Estudio IA**, donde el usuario puede cancelar el arranque. El inicio comprueba el espacio de VRAM global y devuelve el motivo si falta margen. La generación y SwinIR conservan la reserva de GPU existente. SwinIR carga sus pesos durante su trabajo y los libera al salir el worker.
- Los umbrales de VRAM son filtros de admisión. La memoria disponible cambia con las cargas externas. WDDM puede omitir el uso de VRAM por PID. Los contadores globales de GPU, CPU, RAM y disco y los conjuntos de trabajo de los procesos gestionados se muestran por separado. La suma de conjuntos de trabajo puede contar páginas compartidas.
- El acceso directo abre el panel en la sesión actual. Las preferencias de arranque se aplican al abrir ese panel. Los scripts de instalación y retirada solo actúan sobre el acceso directo de esta instalación.
- Los registros de ciclo de vida se guardan bajo `%LOCALAPPDATA%\Local Document Studio\logs` con 1 MiB por archivo activo y hasta tres archivos rotados. Incluyen fecha, servicio, nivel, tiempos y errores resumidos. El diagnóstico comprueba Python, uv, dependencias, pesos, puertos, GPU y disco. Las consolas de los motores y las trazas con datos de solicitud quedan fuera de los registros.
- Un cierre forzado interrumpe el trabajo en curso. Los límites de parada cubren también peticiones largas, como OCR. Los procesos ajenos, incluso los que ocupan puertos configurados, permanecen fuera del control de Studio.

## Configuración

Abre **Configuración** para crear o editar `%LOCALAPPDATA%\Local Document Studio\settings.json`. Usa rutas locales absolutas y puertos distintos entre 1024 y 65535. Detén Studio antes de cambiar rutas o puertos. El archivo `.env` anterior y las variables `LDS_*` de rutas siguen admitidos. El JSON prevalece sobre `.env` y las variables de entorno explícitas prevalecen sobre ambos. `LDS_SETTINGS_FILE` permite usar un perfil alternativo para pruebas.

| Ajustes | Valores y comportamiento |
| --- | --- |
| `api_port`, `vite_port`, `comfy_port` | 8000, 5173 y 8188. Todos en loopback. |
| `work_dir`, `export_dir` | Datos en `%USERPROFILE%\AI\work\local-document-studio`. Con `export_dir` vacío, el catálogo usa `artifacts\exports` y las copias PDF conservan la carpeta por documento. Con una ruta alternativa, las copias nuevas usan `pdf` y `artifacts` bajo esa ruta. Las copias históricas del área de trabajo siguen en el catálogo. Conserva el directorio si ya usabas una ruta de exportación alternativa y deseas cambiarla de ubicación. |
| `comfy_install`, `comfy_runtime`, `comfy_models` | Portable, directorios de ejecución y pesos reutilizables bajo `%USERPROFILE%\AI`. |
| `ocr_python`, `ocr_models`, `restoration_python`, `swinir_models` | Rutas separadas para OCR CPU y restauración. Se mantienen los valores históricos. |
| `log_dir`, `log_level`, `state_dir` | Directorio de registro por usuario, nivel INFO y registros privados en `.lds-runtime\managed`. |
| `open_browser`, `start_on_launcher_open`, `comfy_on_demand` | Valores predeterminados true, false y true. El navegador predeterminado se abre tras iniciar o reiniciar. Puedes elegir **Abrir editor** en cualquier momento con el servicio listo. |
| `startup_seconds`, `comfy_startup_seconds`, `shutdown_seconds` | Límites predeterminados de 25, 180 y 20 segundos. La parada completa reserva un segundo plazo de parada para que la API pueda drenar su trabajo antes de cerrar ComfyUI. |

## Mantenimiento y preparación de Fase 7

Detén el editor desde el panel, actualiza el código, ejecuta `uv sync --locked` y reconstruye el frontend con `npm.cmd --prefix frontend ci` y `npm.cmd --prefix frontend run build`. Vuelve a instalar el acceso directo si cambia la ubicación del checkout. Los scripts de instalación de motores siguen siendo operaciones separadas. Un puerto ocupado se puede cambiar desde la configuración o se puede volver a intentar cuando esté disponible.

Para una fase posterior quedan el controlador común, las pruebas aisladas y la telemetría separada por proceso. El siguiente trabajo puede reutilizarlos para evaluar distribución portable o firmada y ejecutar una validación de rendimiento GPU con cargas controladas. [Verificación de Fase 6](TESTING.md#launcher-de-windows-fase-6)


## Inventario de archivos

| Área | Archivos creados | Archivos modificados |
| --- | --- | --- |
| Escritorio y operación | `scripts/launcher.ps1`, `scripts/install-shortcut.ps1`, `scripts/remove-shortcut.ps1`, `scripts/studio.ico` | `scripts/start.ps1`, `scripts/stop.ps1`, `scripts/start-comfyui.ps1`, `scripts/stop-comfyui.ps1` |
| Configuración, procesos y métricas | `studio/config.py`, `studio/services.py`, `studio/service_worker.py`, `studio/windows_job.py`, `studio/telemetry.py` | `.env.example`, `studio/app.py`, `studio/comfy.py`, `studio/resources.py`, `studio/ocr.py`, `studio/restoration.py`, `studio/visual.py` |
| Aplicación y persistencia | `frontend/scripts/dev-service.mjs` | `frontend/vite.config.ts`, `frontend/src/VisualStudio.tsx`, `studio/storage.py`, `studio/artifacts.py` |
| Verificación | `tests/test_windows_services.py`, `tests/browser_launcher.cjs` | `tests/browser_phase2.cjs`, `tests/browser_phase3.cjs`, `tests/browser_phase4.cjs`, `tests/browser_phase5.cjs` |
| Documentación | `docs/PHASE6.md` | `README.md`, `ROADMAP.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/TESTING.md`, `docs/VISUAL.md` y la nota de Obsidian |
