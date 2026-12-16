// The Mac account's full name ("Liam Example"), as System Settings shows it, for the profile row at
// the sidebar's foot (renderer/shell/Profile.tsx) until the person types a name of their own. Asked
// of macOS once, and only shown: it is never stored, logged or sent anywhere.

import { execFile } from 'node:child_process'

type Run = (done: (text: string) => void) => void

const ask: Run = (done) => {
  execFile('/usr/bin/id', ['-F'], { timeout: 2000, encoding: 'utf8', maxBuffer: 4096 }, (error, stdout) => done(error ? '' : stdout))
}

// One line of plain text, at most 60 characters; empty when macOS doesn't say.
export function cleanMacName(text: string): string {
  return text.split('\n')[0].replace(/[\u0000-\u001f\u007f-\u009f]/g, '').trim().slice(0, 60)
}

let known: Promise<string> | null = null
export function macName(run: Run = ask): Promise<string> {
  known ??= new Promise((resolve) => run((text) => resolve(cleanMacName(text))))
  return known
}
