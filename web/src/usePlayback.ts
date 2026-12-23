import { useEffect, useState } from 'react'

const MESSAGE_MS = 420
const CHECKING_MS = 1300

const wantsNoMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

export type Stage = 'chat' | 'checking' | 'decided'

/** Plays a chat message by message, then "checking", then the decision. */
export function usePlayback(messageCount: number, startAtDraft: boolean) {
  const last = messageCount + 1 // one more step after the last message: the decision
  const [step, setStep] = useState(() =>
    wantsNoMotion() ? last : startAtDraft ? messageCount : 1,
  )

  useEffect(() => {
    if (step >= last) return
    const wait = step >= messageCount ? CHECKING_MS : MESSAGE_MS
    const timer = window.setTimeout(() => setStep(step + 1), wait)
    return () => window.clearTimeout(timer)
  }, [step, last, messageCount])

  const stage: Stage = step >= last ? 'decided' : step >= messageCount ? 'checking' : 'chat'
  return {
    shown: Math.min(step, messageCount),
    stage,
    skip: () => setStep(last),
    replay: () => setStep(1),
  }
}
