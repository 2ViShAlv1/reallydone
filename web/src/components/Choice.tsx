interface Props<T extends string> {
  label: string
  options: { value: T; text: string; hint?: string }[]
  value: T
  onChange: (value: T) => void
  strong?: boolean
}

/** A row of buttons of which one is on. */
export function Choice<T extends string>({ label, options, value, onChange, strong }: Props<T>) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((option) => {
        const on = option.value === value
        const look = on
          ? strong
            ? 'border-accent bg-accent text-white'
            : 'border-accent bg-accent-soft text-accent'
          : 'border-line bg-surface text-ink hover:border-accent'
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(option.value)}
            className={`min-h-11 rounded-md border px-3.5 py-2 text-left text-sm font-medium ${look}`}
          >
            {option.text}
            {option.hint && <span className="block text-xs font-normal">{option.hint}</span>}
          </button>
        )
      })}
    </div>
  )
}
