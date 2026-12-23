import { useEffect, useRef } from 'react'
import type { ChatMessage } from '../types'
import { RichText } from './RichText'

interface Props {
  messages: ChatMessage[]
  shown: number
  /** The draft, once it was really sent. */
  sent: string | null
  held: boolean
}

export function Chat({ messages, shown, sent, held }: Props) {
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    // Scroll only this box, never the page.
    if (box.current) box.current.scrollTop = box.current.scrollHeight
  }, [shown, sent, held])

  return (
    <div
      ref={box}
      tabIndex={0}
      role="region"
      aria-label="Chat between customer and agent"
      className={`overflow-y-auto rounded-md border border-line bg-surface p-3 ${
        messages.length > 3 ? 'h-72 lg:h-[34rem]' : 'min-h-40'
      }`}
    >
      <ol className="space-y-3">
        {messages.slice(0, shown).map((message) => (
          <Bubble key={message.index} role={message.role} text={message.text} />
        ))}
        {sent && <Bubble role="assistant" text={sent} label="Agent, just now" />}
      </ol>
      {held && (
        <p className="mt-3 border-t border-dashed border-line pt-3 text-sm text-muted">
          The last message is still waiting. The customer has not seen it.
        </p>
      )}
    </div>
  )
}

function Bubble({ role, text, label }: { role: ChatMessage['role']; text: string; label?: string }) {
  const customer = role === 'user'
  return (
    <li className={`message-in flex flex-col ${customer ? 'items-start' : 'items-end'}`}>
      <span className="mb-0.5 text-xs text-muted">{label ?? (customer ? 'Customer' : 'Agent')}</span>
      <div
        className={`max-w-[92%] rounded-md px-3 py-2 text-sm leading-relaxed break-words whitespace-pre-wrap ${
          customer ? 'bg-page' : 'bg-accent-soft'
        }`}
      >
        <RichText text={text} />
      </div>
    </li>
  )
}
