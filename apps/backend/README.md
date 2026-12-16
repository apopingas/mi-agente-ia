---
title: Mi Agente IA Backend
emoji: 🤖
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# Backend — Mi Agente IA (Fase 2)

Servidor FastAPI con bucle ReAct, conexión a FreeLLMAPI, Sandbox E2B y Google Drive OAuth 2.0.

## Despliegue en Hugging Face Spaces (Capa Gratuita)

1. Crea un nuevo Space en https://huggingface.co/new-space con SDK **Docker** (Hardware: **CPU basic - 2 vCPU, 16 GB RAM - Gratis**).
2. Sube el contenido de `apps/backend/` al repositorio del Space (o sincronízalo desde GitHub).
3. En **Settings → Variables and secrets**, configura los Secrets:
   - `FREELLMAPI_BASE_URL` (URL de tu gateway FreeLLMAPI)
   - `FREELLMAPI_API_KEY`
   - `MODEL_FALLBACK_LIST`
   - `E2B_API_KEY` (de https://e2b.dev)
   - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` (y opcionalmente `GOOGLE_REFRESH_TOKEN`)
4. Verifica el despliegue abriendo `GET /health` y `GET /auth/google/status`.
