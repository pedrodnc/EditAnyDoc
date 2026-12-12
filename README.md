# Local Document Studio

Aplicación web local para inspeccionar PDFs, anotar regiones y exportar una copia identificada. La Fase 1 admite PDF nativo, escaneado, mixto y páginas sin clasificar. Las anotaciones se editan en un borrador de la sesión y se guardan en la copia exportada.

## Arranque en Windows

Requisitos del proyecto: uv 0.13.14, CPython 3.12.16 instalado por uv y Node.js 26.15.0 LTS con npm. Desde PowerShell:

```powershell
Set-Location '<ruta-del-repositorio>'
uv sync --locked
npm.cmd --prefix frontend ci
```

**Terminal 1 · API**

```powershell
Set-Location '<ruta-del-repositorio>'
uv run --locked uvicorn studio.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

**Terminal 2 · interfaz**

```powershell
Set-Location '<ruta-del-repositorio>\frontend'
npm.cmd run dev
```

Abre [127.0.0.1:5173](http://127.0.0.1:5173). Para detener los servicios, pulsa `Ctrl+C` en la terminal de Vite y en la terminal de Uvicorn. Para servir la compilación localmente usa `npm.cmd run build` seguido de `npm.cmd run preview`; su URL es [127.0.0.1:4173](http://127.0.0.1:4173) y usa la misma API local.

La raíz de datos predeterminada es `%USERPROFILE%\AI\work\local-document-studio`. Para cambiarla, copia `.env.example` a `.env`, edita la ruta y añade `--env-file .env` después de `uv run --locked` al comando del backend. Mantén esa ruta fuera del repositorio.

## Uso

1. Importa o arrastra un PDF de hasta 50 MiB y 250 páginas. El inspector muestra sus metadatos y los elementos detectados en la página seleccionada.
2. Activa **Seleccionar región** y arrastra sobre la página. Elige contorno o resaltado y añade una nota opcional. Puedes quitar anotaciones antes de exportar.
3. Revisa la página con **Previsualizar**. La vista usa el renderizado del servidor y superpone las anotaciones del borrador.
4. Confirma la autorización y selecciona **Exportar copia**. La descarga incluye la marca visible «COPIA MODIFICADA». El archivo importado se guarda sin cambios y la exportación se guarda por separado.

[Vía de desarrollo](ROADMAP.md) · [Arquitectura](docs/ARCHITECTURE.md) · [Decisiones](docs/DECISIONS.md) · [Pruebas](docs/TESTING.md)
