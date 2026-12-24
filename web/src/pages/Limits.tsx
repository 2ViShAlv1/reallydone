import type { ReactNode } from 'react'
import { count, demo, results } from '../data'

export function Limits() {
  const { counts } = results.dev_check
  const { dev, text_model_check: textModel } = results.risk
  const stopped = counts.HOLD_FIX.right + counts.ESCALATE.right
  const goodJobs = counts.chats - counts.wrong_jobs
  const goodStopped = goodJobs - counts.SEND.right
  return (
    <div className="max-w-4xl">
      <h1 className="text-3xl font-bold tracking-tight sm:text-[2.6rem] sm:leading-tight">
        Limits and responsible use
      </h1>
      <p className="mt-4 max-w-3xl text-lg leading-relaxed">
        On {counts.chats} development chats, ReallyDone stopped {stopped} of {counts.wrong_jobs}{' '}
        wrong jobs. The other {counts.wrong_jobs - stopped} went through. It stopped {goodStopped} of{' '}
        {goodJobs} good messages. We built the rules on these chats, so expect weaker results on new
        ones. That test is not finished yet.
      </p>

      <div className="mt-10 grid gap-x-12 gap-y-10 md:grid-cols-2">
        <Section title="What it cannot see">
          <li>Wrong advice, a rude tone, or a broken company rule.</li>
          <li>Mistakes that leave no trace in the records.</li>
          <li>A misunderstanding, if the customer agreed to the wrong thing.</li>
          <li>Gift card balances, because the returned records do not show them.</li>
          <li>A wrong refund amount in a message about a cancelled booking or order.</li>
          <li>
            A false message, if someone tricks the language model into reporting nothing at all and
            nothing was changed in the system.
          </li>
        </Section>

        <Section title="What happens when it is wrong">
          <li>If it stops a good message, the customer waits longer.</li>
          <li>
            If it misses a mistake, the customer reads that all is well when it is not. “Send” means
            that we found no problem, not that there is none.
          </li>
        </Section>

        <Section title="People stay in control">
          <li>Unsure cases go to a person. So does every error in our own check.</li>
          <li>It never changes or undoes anything in the company’s system.</li>
          <li>Every stop comes with a reason that a person can check in the log.</li>
        </Section>

        <Section title="Privacy">
          <li>All customers on this website are simulated.</li>
          <li>
            The chat text goes to a language model ({demo.model}). Before real use, hide personal
            data first, or run a model on your own computers.
          </li>
          <li>Our API saves no chats. The provider of the language model has its own rules.</li>
        </Section>

        <Section title="Where the test data falls short">
          <li>
            {count(results.problem_size.by_actions_match.chats)} chats with simulated customers, in
            English only.
          </li>
          <li>Two older AI models, and two kinds of company: an airline and a shop.</li>
          <li>
            Researchers have reported flaws in the benchmark itself (
            <a
              href="https://arxiv.org/abs/2603.03116"
              className="text-accent underline underline-offset-2"
            >
              arXiv 2603.03116
            </a>
            ).
          </li>
          <li>No real company has used ReallyDone yet.</li>
        </Section>

        <section>
          <h2 className="mb-3 text-xl font-semibold">An idea that did not work</h2>
          <div className="space-y-3 leading-relaxed">
            <p>
              We trained a risk score to let some unsure messages out without a person. It was hardly
              better than guessing: {results.risk.dev_auroc.toFixed(2)}, where 0.5 is a coin flip and
              1 is perfect.
            </p>
            <p>
              Of {dev.unsure_and_stopped} unsure messages in {dev.chats_read} development chats,{' '}
              {dev.of_these_job_right} were about a job done right. A stronger model that reads the wording would have sent{' '}
              {textModel.unsure_messages_it_would_send} of them. So the score is switched off, and
              people decide.
            </p>
          </div>
        </section>
      </div>
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-3 text-xl font-semibold">{title}</h2>
      <ul className="list-disc space-y-2 pl-5 leading-relaxed">{children}</ul>
    </section>
  )
}
