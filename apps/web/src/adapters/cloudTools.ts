import type { AgentAdapter, StreamCallbacks } from './toolAdapter'

export function getBackendUrl(): string {
  const saved = typeof localStorage !== 'undefined' ? localStorage.getItem('backend_url') : null
  return saved || (import.meta.env.VITE_BACKEND_URL as string) || 'http://localhost:7860'
}

export class CloudToolsAdapter implements AgentAdapter {
  mode = 'cloud' as const

  async fetchModels(): Promise<{ fallbackList: string[]; available: string[] }> {
    try {
      const resp = await fetch(`${getBackendUrl()}/models`)
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      const data = await resp.json()
      return {
        fallbackList: data.fallback_list ?? ['auto'],
        available: data.available_from_freellmapi ?? [],
      }
    } catch {
      return {
        fallbackList: ['qwen/qwen-2.5-72b-instruct', 'meta-llama/llama-3.3-70b-instruct', 'auto'],
        available: [],
      }
    }
  }

  async sendChat(
    messages: Array<{ role: string; content: string }>,
    model: string | undefined,
    callbacks: StreamCallbacks,
    signal?: AbortSignal,
  ): Promise<void> {
    const resp = await fetch(`${getBackendUrl()}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ messages, model: model || null }),
      signal,
    })

    if (!resp.ok || !resp.body) {
      throw new Error(`Error del backend (${resp.status})`)
    }

    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { value, done } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() ?? ''

      for (const block of blocks) {
        if (!block.trim()) continue
        const lines = block.trim().split('\n')
        const eventLine = lines.find((l) => l.startsWith('event: '))
        const dataLine = lines.find((l) => l.startsWith('data: '))
        if (!eventLine || !dataLine) continue

        const event = eventLine.replace('event: ', '').trim()
        const data = JSON.parse(dataLine.replace('data: ', ''))

        if (event === 'meta') callbacks.onMeta?.(data)
        else if (event === 'token') callbacks.onToken?.(data.content)
        else if (event === 'tool_call') callbacks.onToolCall?.(data)
        else if (event === 'tool_result') callbacks.onToolResult?.(data)
        else if (event === 'done') callbacks.onDone?.(data)
        else if (event === 'error') callbacks.onError?.(data.detail)
      }
    }
  }
}
