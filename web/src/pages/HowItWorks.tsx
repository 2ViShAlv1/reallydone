import type { ReactNode } from 'react'
import { demo, results } from '../data'

export function HowItWorks() {
  const { counts } = results.dev_check
  const stopped = counts.HOLD_FIX.right + counts.ESCALATE.right
  const goodJobs = counts.chats - counts.wrong_jobs
  return (
    <div className="max-w-4xl">
      <h1 className="text-3xl font-bold tracking-tight sm:text-[2.6rem]">
        The AI reads. Code decides.
      </h1>
      <p className="mt-4 max-w-3xl text-lg leading-relaxed">
        A language model turns the chat into a list: what was asked, and what the message claims. It
        never says if the job was done, because confident wording can fool it. Plain code compares
        the list with the company’s own records.
      </p>

      <Diagram />

      <div className="mt-12 grid gap-10 md:grid-cols-2">
        <Section title="The three answers">
          <p>
            <strong>Send:</strong> every request and every claim fits a real change. The message goes
            out with a receipt.
          </p>
          <p>
            <strong>Hold for the agent:</strong> something is missing, wrong or untrue. The agent
            gets the exact reason.
          </p>
          <p>
            <strong>Hold for a person:</strong> something changed that nobody asked for, or we are
            not certain. An error in our own check also ends here, never at “send”.
          </p>
        </Section>

        <Section title="Limits">
          <ul className="list-disc space-y-2 pl-5">
            <li>
              On {counts.chats} development chats it stopped {stopped} of {counts.wrong_jobs} wrong
              jobs and let {counts.SEND.right} of {goodJobs} right ones pass. We built the rules on
              these chats, so this is not a final result.
            </li>
            <li>
              It compares the chat with the records. If the agent misunderstood the customer and the
              customer agreed, it sees no problem.
            </li>
            <li>It does not check advice, tone, or whether company rules were followed.</li>
            <li>Vague words such as “my other card” go to a person, even when all is well.</li>
            <li>
              The chats are simulated, in English, from two AI models and two kinds of company. No
              real company has used it yet.
            </li>
          </ul>
        </Section>

        <Section title="Use of AI">
          <p>
            Vishal Verma directed this project. Claude (including Claude Code) helped to plan it,
            wrote most of the code, the tests and this website, and ran the Git commands on
            Vishal’s instructions.
          </p>
          <p>
            The product uses {demo.model} only to read requests and claims out of text. All decisions
            are made by code.
          </p>
        </Section>

        <Section title="Credits">
          <p>
            The recorded chats and starting records come from{' '}
            <Link to="https://github.com/sierra-research/tau-bench">tau-bench</Link> by Sierra (MIT
            licence). The agents in them are GPT-4o and Claude 3.5 Sonnet.
          </p>
          <p>
            The idea that a language model should not be the judge follows a study of false success
            messages, <Link to="https://arxiv.org/abs/2606.09863">arXiv 2606.09863</Link>.
          </p>
        </Section>
      </div>
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-3 text-xl font-semibold">{title}</h2>
      <div className="space-y-3 leading-relaxed">{children}</div>
    </section>
  )
}

function Link({ to, children }: { to: string; children: ReactNode }) {
  return (
    <a href={to} className="text-accent underline underline-offset-2">
      {children}
    </a>
  )
}

const READERS = [
  { from: 'Customer chat', by: 'Language model', gives: 'what was asked' },
  { from: 'Message to the customer', by: 'Language model', gives: 'what is claimed' },
  { from: 'Log and records', by: 'Code', gives: 'what really changed' },
]
const OUTCOMES = ['Send, with a receipt', 'Hold for the agent', 'Hold for a person']

function Diagram() {
  const box = 'rounded-md border border-line bg-surface p-3'
  return (
    <figure className="mt-8">
      <div className="grid items-center gap-3 text-sm md:grid-cols-[1.5fr_auto_1fr_auto_1fr]">
        <ul className="space-y-3">
          {READERS.map((reader) => (
            <li key={reader.from} className={box}>
              <span className="block font-semibold">{reader.from}</span>
              <span className="text-muted">
                {reader.by} finds {reader.gives}
              </span>
            </li>
          ))}
        </ul>
        <Arrow />
        <div className="rounded-md bg-accent p-4 text-white">
          <span className="block font-semibold">Compare and decide</span>
          Code with fixed rules. No AI.
        </div>
        <Arrow />
        <ul className="space-y-3">
          {OUTCOMES.map((outcome) => (
            <li key={outcome} className={`${box} font-semibold`}>
              {outcome}
            </li>
          ))}
        </ul>
      </div>
      <figcaption className="sr-only">
        Three readers feed one comparison made by code, which has three possible answers.
      </figcaption>
    </figure>
  )
}

function Arrow() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      className="mx-auto h-6 w-6 rotate-90 stroke-accent md:rotate-0"
      fill="none"
      strokeWidth="2"
    >
      <path d="M3 12h17M14 6l6 6-6 6" />
    </svg>
  )
}
