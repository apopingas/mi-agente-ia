import { CloudToolsAdapter } from './cloudTools'
import type { AgentAdapter, StreamCallbacks, WorkspaceFile } from './toolAdapter'

interface TauriGlobal {
  core?: {
    invoke: <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>
  }
}

export interface LocalCommandResult {
  ok: boolean
  exit_code: number | null
  stdout: string
  stderr: string
  requires_confirmation: boolean
  reason: string | null
}

function invokeTauri<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const tauri = (window as unknown as { __TAURI__?: TauriGlobal }).__TAURI__
  if (!tauri?.core?.invoke) {
    return Promise.reject(new Error('Entorno Tauri no disponible.'))
  }
  return tauri.core.invoke<T>(cmd, args)
}

/**
 * Adaptador de escritorio (Tauri):
 * Opera sobre una carpeta Workspace autorizada por el usuario y exige confirmación
 * antes de ejecutar comandos destructivos.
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

  async getWorkspaceDir(): Promise<string | null> {
    return invokeTauri<string | null>('get_workspace_dir')
  }

  async selectWorkspaceDir(): Promise<string | null> {
    return invokeTauri<string | null>('select_workspace_dir')
  }

  async listWorkspaceFiles(dir = '.'): Promise<WorkspaceFile[]> {
    const entries = await invokeTauri<Array<{ name: string; path: string; entry_type: string }>>(
      'local_list_files',
      { dir },
    )
    return entries.map((e) => ({ name: e.name, path: e.path, type: e.entry_type }))
  }

  async readLocalFile(path: string): Promise<string> {
    return invokeTauri<string>('local_read_file', { path })
  }

  async writeLocalFile(path: string, content: string): Promise<number> {
    return invokeTauri<number>('local_write_file', { path, content })
  }

  async runLocalCommand(
    command: string,
    onConfirmDestructive?: (reason: string) => Promise<boolean>,
  ): Promise<LocalCommandResult> {
    const initial = await invokeTauri<LocalCommandResult>('local_run_bash', {
      command,
      confirmed: false,
    })

    if (initial.requires_confirmation && onConfirmDestructive) {
      const approved = await onConfirmDestructive(
        initial.reason || 'Comando potencialmente destructivo',
      )
      if (!approved) {
        return {
          ...initial,
          ok: false,
          stderr: 'Ejecución cancelada por el usuario.',
        }
      }
      return invokeTauri<LocalCommandResult>('local_run_bash', {
        command,
        confirmed: true,
      })
    }

    return initial
  }
}
