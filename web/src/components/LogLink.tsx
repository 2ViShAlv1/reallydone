interface Props {
  index: number
  onLog: (index: number) => void
  short?: boolean
}

export function LogLink({ index, onLog, short }: Props) {
  return (
    <button
      type="button"
      onClick={() => onLog(index)}
      aria-label={`Show log line ${index}`}
      className="shrink-0 self-start py-0.5 font-mono text-xs text-accent underline underline-offset-2 hover:text-ink"
    >
      {short ? `log ${index}` : `Log line ${index}`}
    </button>
  )
}
