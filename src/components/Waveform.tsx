const BAR_COUNT = 30
const BAR_ENVELOPE = Array.from({ length: BAR_COUNT }, (_, index) =>
  Math.sin(((index + 1) / (BAR_COUNT + 1)) * Math.PI),
)

interface WaveformProps {
  level: number
  active: boolean
}

export function Waveform({ level, active }: WaveformProps) {
  const currentLevel = active ? level : 0

  return (
    <div
      className="flex h-10 w-full items-center justify-center gap-[3px] overflow-hidden"
      role="img"
      aria-label={active ? `Live microphone level ${Math.round(level * 100)} percent` : 'Microphone level inactive'}
    >
      {BAR_ENVELOPE.map((weight, index) => (
        <span
          // Positional history has no stable semantic identity.
          key={index}
          className="w-1 rounded-full bg-emerald-600/70 transition-[height] duration-75 motion-reduce:transition-none"
          style={{ height: `${Math.max(3, Math.round(currentLevel * weight * 32))}px` }}
        />
      ))}
    </div>
  )
}
