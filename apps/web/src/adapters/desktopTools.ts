import { CloudToolsAdapter } from './cloudTools'
import type { AgentAdapter, StreamCallbacks, WorkspaceFile } from './toolAdapter'

/**
 * Adaptador de escritorio (Tauri) — preparado para Fase 4.
 * En Fase 4 delegará las herramientas de archivos y terminal local vía window.__TAURI__.
 */
export class DesktopToolsAdapter implements AgentAdapter {
  mode = 'desktop' as const
  private cloudFallback = new CloudToolsAdapter()

  async fetchModels(): Promise<{ fallbackList: string[]; available: string[] }> {
    return this.cloudFallback.fetchModels()
  }

  async sendChat(
    messages: Array<{ role: string; content: string }>,
    model: string | undefined,
    callbacks: StreamCallbacks,
    signal?: AbortSignal,
  ): Promise<void> {
    return this.cloudFallback.sendChat(messages, model, callbacks, signal)
  }

  async listWorkspaceFiles(_dir = '.'): Promise<WorkspaceFile[]> {
    return []
  }
}
