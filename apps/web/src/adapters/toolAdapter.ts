export type RuntimeMode = 'cloud' | 'desktop'

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  toolEvents?: ToolExecutionEvent[]
  model?: string
}

export interface ToolExecutionEvent {
  id: string
  name: string
  arguments: string
  result?: string
  status: 'running' | 'done' | 'error'
}

export interface StreamCallbacks {
  onMeta?: (data: { model: string; iteration: number }) => void
  onToken?: (content: string) => void
  onToolCall?: (data: { id: string; name: string; arguments: string }) => void
  onToolResult?: (data: { id: string; name: string; result: string }) => void
  onDone?: (data: { iterations: number; model: string }) => void
  onError?: (detail: string) => void
}

export interface WorkspaceFile {
  name: string
  path: string
  type: string
}

export interface AgentAdapter {
  mode: RuntimeMode
  fetchModels(): Promise<{ fallbackList: string[]; available: string[] }>
  sendChat(
    messages: Array<{ role: string; content: string }>,
    model: string | undefined,
    callbacks: StreamCallbacks,
    signal?: AbortSignal,
  ): Promise<void>
  listWorkspaceFiles?(dir?: string): Promise<WorkspaceFile[]>
}

export function isDesktopRuntime(): boolean {
  return typeof window !== 'undefined' && Boolean((window as unknown as Record<string, unknown>).__TAURI__)
}
