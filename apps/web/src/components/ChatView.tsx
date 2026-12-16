import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import {
  AlertTriangle,
  Bot,
  FolderCheck,
  FolderOpen,
  Paperclip,
  Send,
  Settings2,
  Square,
  Terminal,
  User as UserIcon,
  Wrench,
} from 'lucide-react'
import type { User } from '@supabase/supabase-js'
import { CloudToolsAdapter, getBackendUrl } from '../adapters/cloudTools'
import { DesktopToolsAdapter } from '../adapters/desktopTools'
import { isDesktopRuntime, type ChatMessage, type ToolExecutionEvent } from '../adapters/toolAdapter'
import { AuthPanel } from './AuthPanel'
import { FileViewer, type AttachedFileItem } from './FileViewer'
import { ModelSelector } from './ModelSelector'

interface ChatViewProps {
  user: User | null
}

export function ChatView({ user }: ChatViewProps) {
  const desktop = isDesktopRuntime()
  const adapterRef = useRef(desktop ? new DesktopToolsAdapter() : new CloudToolsAdapter())

  const [models, setModels] = useState<string[]>(['auto'])
  const [selectedModel, setSelectedModel] = useState<string>('auto')
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [attachedFiles, setAttachedFiles] = useState<AttachedFileItem[]>([])
  const [showFiles, setShowFiles] = useState(false)
  const [showAuth, setShowAuth] = useState(false)
  const [showSettings, setShowSettings] = useState(false)
  const [backendUrl, setBackendUrl] = useState(getBackendUrl())
  const [workspaceDir, setWorkspaceDir] = useState<string | null>(null)
  const [pendingConfirm, setPendingConfirm] = useState<{
    command: string
    reason: string
    resolve: (ok: boolean) => void
  } | null>(null)

  const abortRef = useRef<AbortController | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const bottomRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    adapterRef.current.fetchModels().then(({ fallbackList }) => {
      if (fallbackList.length > 0) {
        setModels(fallbackList)
        setSelectedModel(fallbackList[0])
      }
    })
  }, [backendUrl])

  useEffect(() => {
    if (desktop && adapterRef.current instanceof DesktopToolsAdapter) {
      adapterRef.current.getWorkspaceDir().then(setWorkspaceDir).catch(() => {})
    }
  }, [desktop])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  async function handleSelectWorkspace() {
    if (adapterRef.current instanceof DesktopToolsAdapter) {
      const dir = await adapterRef.current.selectWorkspaceDir()
      if (dir) setWorkspaceDir(dir)
    }
  }

  function confirmDestructiveCommand(command: string, reason: string): Promise<boolean> {
    return new Promise((resolve) => {
      setPendingConfirm({ command, reason, resolve })
    })
  }
  void confirmDestructiveCommand

  function handleSaveBackendUrl(e: FormEvent) {
    e.preventDefault()
    localStorage.setItem('backend_url', backendUrl.trim())
    setShowSettings(false)
  }

  async function handleFileSelect(e: ChangeEvent<HTMLInputElement>) {
    const fileList = e.target.files
    if (!fileList || fileList.length === 0) return

    const next: AttachedFileItem[] = []
    for (const file of Array.from(fileList)) {
      let preview: string | undefined
      if (file.type.startsWith('text/') || /\.(md|txt|json|py|ts|tsx|csv)$/i.test(file.name)) {
        preview = (await file.text()).slice(0, 800)
      }
      next.push({ name: file.name, size: file.size, preview })
    }
    setAttachedFiles((prev) => [...prev, ...next])
    e.target.value = ''
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const trimmed = input.trim()
    if (!trimmed || streaming) return

    const contextPrefix =
      attachedFiles.length > 0
        ? `[Archivos adjuntos: ${attachedFiles.map((f) => f.name).join(', ')}]\n\n`
        : ''

    const userMsg: ChatMessage = {
      id: crypto.randomUUID(),
      role: 'user',
      content: `${contextPrefix}${trimmed}`,
    }

    const assistantId = crypto.randomUUID()
    const assistantMsg: ChatMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      toolEvents: [],
    }

    const historyPayload = [...messages, userMsg].map((m) => ({
      role: m.role,
      content: m.content,
    }))

    setMessages((prev) => [...prev, userMsg, assistantMsg])
    setInput('')
    setStreaming(true)

    const controller = new AbortController()
    abortRef.current = controller

    try {
      await adapterRef.current.sendChat(
        historyPayload,
        selectedModel,
        {
          onMeta: ({ model }) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, model } : m)),
            )
          },
          onToken: (token) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: m.content + token } : m,
              ),
            )
          },
          onToolCall: ({ id, name, arguments: args }) => {
            const ev: ToolExecutionEvent = {
              id,
              name,
              arguments: args,
              status: 'running',
            }
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, toolEvents: [...(m.toolEvents ?? []), ev] }
                  : m,
              ),
            )
          },
          onToolResult: ({ id, result }) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      toolEvents: (m.toolEvents ?? []).map((t) =>
                        t.id === id ? { ...t, result, status: 'done' } : t,
                      ),
                    }
                  : m,
              ),
            )
          },
          onError: (detail) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, content: m.content + `\n\n[Error]: ${detail}` }
                  : m,
              ),
            )
          },
        },
        controller.signal,
      )
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? {
                  ...m,
                  content:
                    m.content ||
                    `No se pudo conectar al backend (${getBackendUrl()}). Verifica que esté activo.`,
                }
              : m,
          ),
        )
      }
    } finally {
      setStreaming(false)
      abortRef.current = null
    }
  }

  return (
    <div className="flex h-dvh flex-col bg-background text-zinc-100">
      {/* Barra superior con Safe Area para Dynamic Island / Notch en iPhone */}
      <header className="safe-top flex items-center justify-between gap-2 border-b border-border bg-surface/90 px-3 pb-2.5 backdrop-blur-md sm:px-5">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-blue-600/20 text-blue-400">
            <Bot className="h-4 w-4" />
          </div>
          <div className="hidden sm:block">
            <h1 className="text-sm font-semibold leading-none">Mi Agente IA</h1>
            <span className="text-[11px] text-zinc-400">
              {desktop ? 'Modo Escritorio (Local)' : 'Modo Nube (E2B + Drive)'}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-1.5 sm:gap-2">
          {desktop && (
            <button
              type="button"
              onClick={handleSelectWorkspace}
              title={workspaceDir || 'Seleccionar carpeta Workspace segura'}
              className="flex items-center gap-1.5 rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs text-zinc-200 hover:bg-zinc-800"
            >
              <FolderCheck className={`h-3.5 w-3.5 ${workspaceDir ? 'text-emerald-400' : 'text-amber-400'}`} />
              <span className="max-w-[110px] truncate">
                {workspaceDir ? workspaceDir.split(/[/\\]/).pop() : 'Workspace'}
              </span>
            </button>
          )}
          <ModelSelector
            models={models}
            selectedModel={selectedModel}
            onChange={setSelectedModel}
          />
          <button
            type="button"
            onClick={() => setShowFiles(true)}
            title="Archivos adjuntos"
            className="relative rounded-lg border border-border bg-surface p-2 text-zinc-300 hover:bg-zinc-800"
          >
            <FolderOpen className="h-4 w-4" />
            {attachedFiles.length > 0 && (
              <span className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-blue-600 text-[10px] font-bold text-white">
                {attachedFiles.length}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setShowSettings((s) => !s)}
            title="Configurar backend"
            className="rounded-lg border border-border bg-surface p-2 text-zinc-300 hover:bg-zinc-800"
          >
            <Settings2 className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => setShowAuth(true)}
            title="Cuenta"
            className="rounded-lg border border-border bg-surface p-2 text-zinc-300 hover:bg-zinc-800"
          >
            <UserIcon className={`h-4 w-4 ${user ? 'text-emerald-400' : ''}`} />
          </button>
        </div>
      </header>

      {showSettings && (
        <form
          onSubmit={handleSaveBackendUrl}
          className="flex items-center gap-2 border-b border-border bg-zinc-900/90 px-4 py-2 text-xs"
        >
          <span className="text-zinc-400 shrink-0">Backend URL:</span>
          <input
            type="url"
            value={backendUrl}
            onChange={(e) => setBackendUrl(e.target.value)}
            className="flex-1 rounded-lg border border-border bg-background px-2.5 py-1 text-zinc-100 outline-none focus:border-blue-500"
          />
          <button
            type="submit"
            className="rounded-lg bg-blue-600 px-3 py-1 font-medium text-white hover:bg-blue-500"
          >
            Guardar
          </button>
        </form>
      )}

      {/* Área de mensajes */}
      <main className="flex-1 overflow-y-auto px-3 py-4 sm:px-6">
        <div className="mx-auto max-w-3xl space-y-4">
          {messages.length === 0 && (
            <div className="mt-12 rounded-2xl border border-border bg-surface/60 p-6 text-center">
              <Bot className="mx-auto mb-3 h-9 w-9 text-blue-400" />
              <h2 className="text-base font-semibold text-zinc-100">
                Listo para trabajar en {desktop ? 'tu PC' : 'la nube'}
              </h2>
              <p className="mt-1 text-xs text-zinc-400">
                Pide al agente que ejecute comandos en el sandbox, lea/edite archivos o sincronice con Google Drive.
              </p>
            </div>
          )}

          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex gap-3 ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              <div
                className={`max-w-[88%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed sm:max-w-[80%] ${
                  msg.role === 'user'
                    ? 'bg-blue-600 text-white'
                    : 'border border-border bg-surface text-zinc-100'
                }`}
              >
                {msg.toolEvents && msg.toolEvents.length > 0 && (
                  <div className="mb-2.5 space-y-1.5">
                    {msg.toolEvents.map((ev) => (
                      <details
                        key={ev.id}
                        className="rounded-xl border border-zinc-800 bg-background/80 px-3 py-1.5 text-xs"
                      >
                        <summary className="flex cursor-pointer items-center gap-1.5 font-medium text-zinc-300">
                          {ev.name === 'run_bash' ? (
                            <Terminal className="h-3.5 w-3.5 text-amber-400" />
                          ) : (
                            <Wrench className="h-3.5 w-3.5 text-blue-400" />
                          )}
                          <span>{ev.name}</span>
                          <span className="ml-auto text-[10px] text-zinc-500">
                            {ev.status === 'running' ? 'ejecutando...' : 'completado'}
                          </span>
                        </summary>
                        <pre className="mt-1.5 overflow-x-auto text-[11px] text-zinc-400">
                          {ev.arguments}
                        </pre>
                        {ev.result && (
                          <pre className="mt-1.5 max-h-40 overflow-auto rounded bg-zinc-950 p-2 text-[11px] text-emerald-300">
                            {ev.result}
                          </pre>
                        )}
                      </details>
                    ))}
                  </div>
                )}

                <div className="whitespace-pre-wrap break-words">
                  {msg.content || (msg.role === 'assistant' && streaming ? 'Pensando...' : '')}
                </div>

                {msg.model && (
                  <div className="mt-1.5 text-[10px] text-zinc-500">Modelo: {msg.model}</div>
                )}
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
      </main>

      {/* Caja de texto inferior con Safe Area para indicador de inicio de iPhone */}
      <footer className="safe-bottom border-t border-border bg-surface/90 px-3 pt-2.5 backdrop-blur-md sm:px-6">
        <form
          onSubmit={handleSubmit}
          className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-border bg-background p-2"
        >
          {/* Selector estándar <input type="file"> compatible con explorador nativo de iOS */}
          <input
            ref={fileInputRef}
            type="file"
            multiple
            onChange={handleFileSelect}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            title="Adjuntar archivo"
            className="rounded-xl p-2 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
          >
            <Paperclip className="h-5 w-5" />
          </button>

          <textarea
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                handleSubmit(e)
              }
            }}
            placeholder="Escribe una instrucción para el agente..."
            className="max-h-36 flex-1 resize-none bg-transparent py-2 text-sm text-zinc-100 placeholder-zinc-500 outline-none"
          />

          {streaming ? (
            <button
              type="button"
              onClick={() => abortRef.current?.abort()}
              className="rounded-xl bg-red-600 p-2 text-white hover:bg-red-500"
              title="Detener"
            >
              <Square className="h-5 w-5" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!input.trim()}
              className="rounded-xl bg-blue-600 p-2 text-white hover:bg-blue-500 disabled:opacity-40"
              title="Enviar"
            >
              <Send className="h-5 w-5" />
            </button>
          )}
        </form>
      </footer>

      {showFiles && (
        <FileViewer
          files={attachedFiles}
          onRemove={(name) => setAttachedFiles((prev) => prev.filter((f) => f.name !== name))}
          onClose={() => setShowFiles(false)}
        />
      )}

      {showAuth && <AuthPanel user={user} onClose={() => setShowAuth(false)} />}

      {pendingConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-2xl border border-amber-500/40 bg-surface p-5 shadow-2xl">
            <div className="mb-3 flex items-center gap-2 text-amber-400">
              <AlertTriangle className="h-5 w-5" />
              <h2 className="text-base font-semibold">Confirmar comando destructivo</h2>
            </div>
            <p className="text-xs text-zinc-300">{pendingConfirm.reason}</p>
            <pre className="my-3 overflow-x-auto rounded-xl border border-border bg-background p-3 text-xs text-amber-200">
              {pendingConfirm.command}
            </pre>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  pendingConfirm.resolve(false)
                  setPendingConfirm(null)
                }}
                className="rounded-xl border border-border px-4 py-2 text-xs text-zinc-300 hover:bg-zinc-800"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={() => {
                  pendingConfirm.resolve(true)
                  setPendingConfirm(null)
                }}
                className="rounded-xl bg-red-600 px-4 py-2 text-xs font-medium text-white hover:bg-red-500"
              >
                Autorizar y ejecutar
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
