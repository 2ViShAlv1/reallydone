/** Shows the agent's **bold** marks as bold. Everything else stays plain text, never HTML. */
export function RichText({ text }: { text: string }) {
  return text
    .split(/\*\*(.+?)\*\*/g)
    .map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part))
}
