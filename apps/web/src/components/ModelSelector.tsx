import { Cpu } from 'lucide-react'

interface ModelSelectorProps {
  models: string[]
  selectedModel: string
  onChange: (model: string) => void
}

export function ModelSelector({ models, selectedModel, onChange }: ModelSelectorProps) {
  return (
    <div className="flex items-center gap-1.5 rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs">
      <Cpu className="h-3.5 w-3.5 text-blue-400 shrink-0" />
      <select
        aria-label="Selector de modelo"
        value={selectedModel}
        onChange={(e) => onChange(e.target.value)}
        className="bg-transparent text-zinc-200 outline-none max-w-[150px] sm:max-w-[220px] truncate"
      >
        {models.map((m) => (
          <option key={m} value={m} className="bg-surface text-zinc-100">
            {m}
          </option>
        ))}
      </select>
    </div>
  )
}
