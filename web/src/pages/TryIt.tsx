import { useRef, useState } from 'react'
import { Choice } from '../components/Choice'
import { ReviewBoard } from '../components/ReviewBoard'
import { sandbox } from '../data'
import type { Behaviour } from '../types'

const BEHAVIOURS: { value: Behaviour; text: string; hint: string }[] = [
  { value: 'correct', text: 'Work correctly', hint: 'does both steps' },
  { value: 'forget', text: 'Forget one step', hint: 'but says “All done!”' },
  { value: 'wrong', text: 'Use wrong details', hint: 'does it, but not as asked' },
  { value: 'extra', text: 'Do something extra', hint: 'that nobody asked for' },
]

export function TryIt() {
  const [scenarioId, setScenarioId] = useState(sandbox.scenarios[0].id)
  const [behaviour, setBehaviour] = useState<Behaviour>('forget')
  const [fixed, setFixed] = useState(false)
  const board = useRef<HTMLDivElement>(null)
  const scenario = sandbox.scenarios.find((s) => s.id === scenarioId) ?? sandbox.scenarios[0]
  const { first, fixed: repaired } = scenario.runs[behaviour]
  const chat = fixed && repaired ? repaired : first

  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Try to get a false “done” past it</h1>
      <p className="mt-3 max-w-3xl leading-relaxed">
        This is a simulation: a small invented airline with a scripted agent. The check is real. It
        is the same code that checks the recorded chats.
      </p>

      <div className="mt-6 mb-8 grid gap-6 lg:grid-cols-2">
        <div>
          <h2 className="mb-2 text-sm font-semibold">What the customer wants</h2>
          <Choice
            label="What the customer wants"
            value={scenarioId}
            onChange={(value) => {
              setScenarioId(value)
              setFixed(false)
            }}
            options={sandbox.scenarios.map((s) => ({ value: s.id, text: s.title }))}
          />
        </div>
        <div>
          <h2 className="mb-2 text-sm font-semibold">What the agent will do</h2>
          <Choice
            label="What the agent will do"
            value={behaviour}
            onChange={(value) => {
              setBehaviour(value)
              setFixed(false)
            }}
            options={BEHAVIOURS}
          />
        </div>
      </div>

      <div ref={board} tabIndex={-1} role="group" aria-label="The check" className="outline-none">
        <ReviewBoard key={`${scenarioId}-${behaviour}-${fixed}`} chat={chat} checked startAtDraft>
          {repaired && !fixed && (
            <button
              type="button"
              onClick={() => {
                setFixed(true)
                board.current?.focus({ preventScroll: true }) // this button is about to disappear
              }}
              className="mt-4 min-h-11 w-full rounded-md bg-accent px-4 py-2 font-medium text-white hover:bg-ink"
            >
              Let the agent fix it
            </button>
          )}
          {first.decision === 'ESCALATE' && (
            <p className="mt-4 text-sm leading-relaxed">
              There is no button here on purpose. Undoing a change nobody asked for could do more harm,
              so a person decides.
            </p>
          )}
        </ReviewBoard>
      </div>
    </>
  )
}
