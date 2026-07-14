import { AlertCircle, Circle, LoaderCircle, Wifi, WifiOff } from 'lucide-react'
import type { ConnectionStatus } from '../types/protocol'

const STATUS_CONTENT: Record<
  ConnectionStatus,
  { label: string; className: string; icon: typeof Circle }
> = {
  offline: { label: 'Offline', className: 'text-gray-600 bg-gray-100', icon: WifiOff },
  connecting: {
    label: 'Connecting',
    className: 'text-amber-800 bg-amber-50',
    icon: LoaderCircle,
  },
  connected: { label: 'Connected', className: 'text-emerald-800 bg-emerald-50', icon: Wifi },
  reconnecting: {
    label: 'Reconnecting',
    className: 'text-amber-800 bg-amber-50',
    icon: LoaderCircle,
  },
  error: { label: 'Error', className: 'text-red-800 bg-red-50', icon: AlertCircle },
}

export function StatusBadge({ status }: { status: ConnectionStatus }) {
  const content = STATUS_CONTENT[status]
  const Icon = content.icon
  const isSpinning = status === 'connecting' || status === 'reconnecting'

  return (
    <span
      className={`inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium ${content.className}`}
    >
      <Icon
        aria-hidden="true"
        className={`h-3.5 w-3.5 ${isSpinning ? 'motion-safe:animate-spin' : ''}`}
      />
      {content.label}
    </span>
  )
}
