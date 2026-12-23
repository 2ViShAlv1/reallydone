import type { DemoData, ResultsData, SandboxData } from '../types'
import demoJson from './demo.json'
import resultsJson from './results.json'
import sandboxJson from './sandbox.json'

// All three files are written by scripts/build_demo.py. Do not edit them by hand.
export const demo = demoJson as unknown as DemoData
export const sandbox = sandboxJson as unknown as SandboxData
export const results = resultsJson as unknown as ResultsData

export const percent = (share: number) => `${Math.round(share * 100)}%`
export const count = (n: number) => n.toLocaleString('en-US')
