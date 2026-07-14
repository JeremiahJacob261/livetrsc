import { APP_CONFIG } from '../config'
import type { ConnectionStatus } from '../types/protocol'
import { StatusBadge } from './StatusBadge'

interface HeaderProps {
  connectionStatus: ConnectionStatus
  latencyMs: number | null
}

export function Header({ connectionStatus, latencyMs }: HeaderProps) {
  return (
    <header className="flex min-h-20 items-center justify-between gap-4 border-b border-gray-200/90 py-4">
      <div className="min-w-0">
        <p className="text-base font-semibold tracking-[-0.02em] text-ink">{APP_CONFIG.productName}</p>
        <p className="mt-0.5 truncate text-xs text-gray-500 sm:text-sm">{APP_CONFIG.subtitle}</p>
      </div>
      <div className="flex shrink-0 items-center gap-2 sm:gap-3">
        {latencyMs !== null && (
          <span className="hidden text-xs tabular-nums text-gray-500 min-[410px]:inline">
            {latencyMs} ms
          </span>
        )}
        <StatusBadge status={connectionStatus} />
      </div>
    </header>
  )
}
