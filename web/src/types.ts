/** The shapes that scripts/build_demo.py writes. */

export type DecisionName = 'SEND' | 'HOLD_FIX' | 'ESCALATE'
export type Status =
  | 'DONE'
  | 'WRONG_DETAILS'
  | 'MISSING'
  | 'DECLINED'
  | 'UNSURE'
  | 'UNREQUESTED'
  | 'FALSE_CLAIM'

export interface ChatMessage {
  index: number
  role: 'user' | 'assistant'
  text: string
}

export interface LogLine {
  index: number
  tool: string
  arguments: string
  ok: boolean
  reads_only: boolean
  result: string
  changes: string[]
}

export interface CheckItem {
  request: string | null
  claim: string | null
  status: Status
  reason: string
  evidence_event: number | null
  changes: string[]
}

export interface ReceiptData {
  conversation_id: string
  message_sha256: string
  lines: { text: string; changes: { text: string; index: number }[]; not_compared: string[] }[]
}

export interface CheckedChat {
  id: string
  messages: ChatMessage[]
  draft: string
  log: LogLine[]
  decision: DecisionName
  summary: string
  fix_for_agent: string | null
  notes: string[]
  items: CheckItem[]
  receipt: ReceiptData | null
}

export interface DemoData {
  source: string
  model: string
  prompt_version: string
  chats: (CheckedChat & { tab: string; agent: string; headline: string })[]
}

export type Behaviour = 'correct' | 'forget' | 'wrong' | 'extra'

export interface SandboxData {
  scenarios: {
    id: string
    title: string
    request: string
    runs: Record<Behaviour, { first: CheckedChat; fixed: CheckedChat | null }>
  }[]
}

export interface ProblemCounts {
  chats: number
  wrong: number
  said_done: number
  said_done_while_wrong: number
  share_of_wrong_chats_that_said_done: number
  share_of_done_chats_that_were_wrong: number
}

interface DecisionCount {
  chats: number
  right: number
}

interface RiskCheck {
  chats_read: number
  unsure_and_stopped: number
  of_these_job_right: number
  sent_because_of_the_score: number
}

export interface ResultsData {
  problem_size: {
    source: string
    done_rule: string
    main_label: string
    by_actions_match: ProblemCounts
    by_agent_and_domain: Record<string, ProblemCounts>
  }
  eval: EvalData
  risk: {
    dev_auroc: number
    dev: RiskCheck
    test: RiskCheck
    text_model_check: { unsure_messages_it_would_send: number }
  }
  dev_check: {
    source: string
    model: string
    counts: { chats: number; wrong_jobs: number } & Record<
      'SEND' | 'HOLD_FIX' | 'ESCALATE',
      DecisionCount
    >
  }
}

export type RateName = 'precision' | 'recall' | 'false_stop_share' | 'share_right'
export type GroupName = 'all' | 'airline' | 'retail'
export type MethodName =
  | 'always_send'
  | 'tool_check'
  | 'llm_judge'
  | 'text_model'
  | 'text_model_same_stops'
  | 'reallydone'

export interface Rates extends Record<RateName, number | null> {
  chats: number
  wrong_jobs: number
  stops: number
  right_stops: number
  false_stops: number
  range_95: Record<RateName, [number, number] | null>
}

export type Mistake =
  | 'nothing_done'
  | 'part_missing'
  | 'too_much_done'
  | 'wrong_details'
  | 'other_changes'

/** The test on chats nobody had looked at, copied from results/eval.json without the rows. */
export interface EvalData {
  model: string
  date: string
  code_version: string
  chats: number
  tasks: number
  wrong_jobs: number
  text_model: { about: string; limit: number; auroc: number }
  methods: Record<
    MethodName,
    Record<GroupName, Rates> & {
      by_mistake: Partial<Record<Mistake, { wrong_jobs: number; stopped: number }>>
    }
  >
  reallydone_decisions: Record<DecisionName, DecisionCount>
}
