# Mi Agente IA Multiplataforma

Arquitectura unificada para **Web**, **iPhone (PWA)** y **Escritorio (PC)** con ejecución en la nube, herramientas locales y conexión a modelos vía **FreeLLMAPI**.

## Estructura del Monorepo

```text
mi-agente-ia/
├── apps/
│   ├── web/              # Frontend React + Tailwind + PWA (Fase 3)
│   ├── desktop/          # Contenedor Tauri para PC (Fase 4)
│   └── backend/          # Servidor FastAPI (Python) + Bucle ReAct (Fase 1 & 2)
│       ├── agent/        # Bucle ReAct, cliente FreeLLMAPI y fallback
│       └── tools/        # Registro de herramientas (prueba en Fase 1, E2B/Drive en Fase 2)
├── packages/
│   └── shared/           # Esquemas JSON de herramientas y tipos compartidos
└── .github/
    └── workflows/        # Automatización y Releases (Fase 5)
```

## Estado de Fases

- [x] **Fase 1** — Backend mínimo y Tool Calling (`apps/backend` con FastAPI, FreeLLMAPI con fallback de modelos, endpoint `/chat` SSE y herramienta de prueba).
- [x] **Fase 2** — Sandbox E2B (`run_bash`, `read_file`, `write_file`, `list_files`), Google Drive OAuth 2.0 (`drive_download`, `drive_upload`) y `Dockerfile` para Hugging Face Spaces (puerto `7860`).
- [x] **Fase 3** — Frontend Web + PWA iPhone (`apps/web` con React + Vite + Tailwind, `manifest.json`, Safe Areas iOS, Supabase Auth y `vercel.json`).
- [x] **Fase 4** — Envoltorio de Escritorio (`apps/desktop` con Tauri v2, selector de carpeta Workspace segura y confirmación de comandos destructivos).
- [x] **Fase 5** — Publicación automática en GitHub Releases (`.github/workflows/release.yml` para `.exe`, `.dmg`, `.AppImage` y `ci.yml`).

## Inicio rápido (Fase 1: Backend)

```bash
cd apps/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload --port 7860
```

Para probar el agente en consola (incluye modo `--mock` si aún no tienes FreeLLMAPI corriendo):

```bash
python cli_test.py --mock "Calcula 25 * 4 + 10 y dime la hora del servidor"
```
