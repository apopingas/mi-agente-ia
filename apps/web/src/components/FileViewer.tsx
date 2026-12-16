import { FileText, FolderOpen, X } from 'lucide-react'

export interface AttachedFileItem {
  name: string
  size: number
  preview?: string
}

interface FileViewerProps {
  files: AttachedFileItem[]
  onRemove: (name: string) => void
  onClose: () => void
}

export function FileViewer({ files, onRemove, onClose }: FileViewerProps) {
  return (
    <div className="fixed inset-y-0 right-0 z-40 flex w-full max-w-xs flex-col border-l border-border bg-surface shadow-2xl safe-top safe-bottom">
      <div className="flex items-center justify-between border-b border-border px-4 py-3">
        <div className="flex items-center gap-2">
          <FolderOpen className="h-4 w-4 text-blue-400" />
          <h2 className="text-sm font-semibold text-zinc-100">Archivos adjuntos</h2>
        </div>
        <button
          onClick={onClose}
          className="rounded-lg p-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4">
        {files.length === 0 ? (
          <p className="text-xs text-zinc-500">
            No hay archivos adjuntos en esta sesión. Usa el botón de clip en la barra inferior para adjuntar desde iPhone, iCloud, Drive o PC.
          </p>
        ) : (
          <ul className="space-y-2">
            {files.map((f) => (
              <li
                key={f.name}
                className="flex items-start justify-between gap-2 rounded-xl border border-border bg-background p-2.5"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <FileText className="h-3.5 w-3.5 shrink-0 text-blue-400" />
                    <span className="truncate text-xs font-medium text-zinc-200">{f.name}</span>
                  </div>
                  <span className="text-[11px] text-zinc-500">{(f.size / 1024).toFixed(1)} KB</span>
                  {f.preview && (
                    <pre className="mt-1.5 max-h-20 overflow-hidden rounded bg-zinc-900 p-1.5 text-[10px] text-zinc-400">
                      {f.preview}
                    </pre>
                  )}
                </div>
                <button
                  onClick={() => onRemove(f.name)}
                  className="rounded p-1 text-zinc-500 hover:bg-zinc-800 hover:text-zinc-200"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
