// The only outside pages Tearsheet opens in the user's browser: the pages the window may ask for,
// and, separately, the tool makers' sign-in pages, which only the installer opens (first-run
// design item 14).

import { NEWS_SITES } from './newsSites'

// www.sec.gov: a company's filings on EDGAR, from a stock's right-click menu (renderer/stock).
export const HOSTS: ReadonlySet<string> = new Set(['massive.com', 'www.massive.com', 'fred.stlouisfed.org', 'fredaccount.stlouisfed.org', 'claude.ai', 'www.sec.gov'])

// The hosts a sign-in link may open on, used only by the installer's openSignInPage. Checked
// against the tools on 2026-11-08: Claude Code 2.1.317 signs in to a plan at
// claude.com/cai/oauth/authorize (claude.ai on older copies), and Codex 0.165.0 at
// auth.openai.com. platform.claude.com is the Console's API-key sign-in, so it isn't on the list.
export const SIGN_IN_HOSTS: readonly string[] = ['claude.ai', 'claude.com', 'auth.openai.com']

// https on one of `hosts`, with no port, user or password.
function onHost(url: string, hosts: { has(host: string): boolean }): boolean {
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'https:' && parsed.port === '' && parsed.username === '' && parsed.password === '' && hosts.has(parsed.hostname)
  } catch {
    return false
  }
}

// A news site on the engine's allowlist, as its Allowlist.allows reads one: the site or its www.
// form, and, for a section ("bbc.com/news/business"), that path or one under it.
const NEWS = NEWS_SITES.map((site) => {
  const [host, ...path] = site.toLowerCase().split('/')
  return { host, path: path.length ? `/${path.join('/').replace(/\/+$/, '')}` : '/' }
})
function onNewsSite(url: string): boolean {
  if (!onHost(url, { has: () => true })) return false
  const parsed = new URL(url)
  const path = parsed.pathname || '/'
  return NEWS.some(
    (site) =>
      (parsed.hostname === site.host || parsed.hostname === `www.${site.host}`) &&
      (site.path === '/' || path === site.path || path.startsWith(`${site.path}/`))
  )
}

// The pages the window may ask to open (tearsheet:openExternal): the fixed hosts above, and Dig
// deeper's news links on the news allowlist.
export function isAllowedExternal(url: string): boolean {
  return onHost(url, HOSTS) || onNewsSite(url)
}

// A link pressed inside a report. The pages Tearsheet knows open at once. Any other https page (a
// news site the person added to allowlist.local.yaml, say) opens only when they agree to its real
// address. One with a name or password in it, which can dress up as another site, never opens.
export async function openReportLink(url: string, open: (url: string) => Promise<void>, agrees: (host: string, url: string) => Promise<boolean>): Promise<boolean> {
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return false
  }
  if (parsed.protocol !== 'https:' || parsed.username !== '' || parsed.password !== '') return false
  if (!isAllowedExternal(url) && !(await agrees(parsed.host, parsed.href))) return false
  await open(parsed.href)
  return true
}

// A sign-in page the installer may open. The window never sends these links.
export function isSignInLink(url: string, hosts: readonly string[] = SIGN_IN_HOSTS): boolean {
  return onHost(url, new Set(hosts))
}

// A ticker as the S&P 500 list writes them (BRK.B, BF.B): what Copy ticker may put on the clipboard.
const TICKER = /^[A-Z][A-Z0-9.-]{0,9}$/
export function isTicker(text: unknown): text is string {
  return typeof text === 'string' && TICKER.test(text)
}
