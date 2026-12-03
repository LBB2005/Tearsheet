# Lockable AI coding CLIs with free or cheap model access (state as of 9 Nov 2026)

Scope: CLIs that another program can run headless, that can be locked down to "read the text we send, answer with JSON", and that give free or cheap model access to people with no Claude or ChatGPT subscription. Sources are official docs, READMEs and changelogs unless marked "(secondary)". Nothing was installed or signed into; every lockdown claim below is from the docs and still needs a bait-file test like the one already run on OpenCode and Codex.

Legend: **[doc]** stated on an official page; **[secondary]** blog, tracker or third-party wrapper only; **[snippet]** seen only in a search-result summary of an official page, not in a full fetch; **[inference]** my reading, not stated anywhere.

---

## Antigravity CLI (Google, `agy`): free usage, headless mode, lockdown

### Takeaway
This CLI gives the most free usage (a weekly quota on any personal Google account, CLI included) and has a well-specified headless JSON mode with bounded retries. But its lockdown relies on deny or "strict" rules in a single user-global settings file. The docs show no way to drop tools from the model's list, no way to stop GEMINI.md/AGENTS.md rules or MCP/plugins from loading, and no web-search-only switch.

### Cited Findings
**Free usage**
- Users not on Google AI Pro/Ultra get a "meaningful quota, refreshed weekly" plus a weekly rate limit. Google gives no numbers. Every plan includes the CLI. Bring-your-own-key is not supported for extra rate limits. Gemini 3.8 Flash is named as a core model. [doc] — [Antigravity Plans](https://antigravity.google/docs/plans)
- Google AI Pro refreshes a high quota every five hours, up to a weekly cap. [doc] — [Antigravity Plans](https://antigravity.google/docs/plans)
- Personal @gmail accounts can use the free tier if 18+ and in a supported country. Gemini CLI stopped serving free and individual accounts on 18 June 2026. [secondary] — [CodeAgentSwarm guide](https://www.codeagentswarm.com/en/guides/antigravity-plans-and-pricing); [sanj.dev](https://sanj.dev/post/antigravity-cli-deep-dive/)
- Lists of which models the free tier gets disagree between sources (Gemini 3.6–3.8 Flash and 3.1 Pro; Claude Sonnet 4.6 and GPT-OSS-120b "until removed" or "until Nov 2"). [secondary, conflicting] — [twitterapi.io](https://twitterapi.io/blog/antigravity-pricing); [preuve.ai](https://preuve.ai/blog/antigravity-review)
- Forum users say the default model can hit per-minute token limits almost at once with multi-agent work. [secondary] — [Google AI Developers Forum](https://discuss.ai.google.dev/t/antigravitys-usage-quota-is-very-restrictive/146716)
- A forum thread asks whether external orchestration of headless mode is allowed with account-based (non-API) usage. I did not read it. [lead] — [Forum thread](https://discuss.ai.google.dev/t/is-external-orchestration-of-antigravity-cli-headless-mode-supported-with-account-based-usage/183051)

**Headless and JSON**
- Flags: `-p`/`--print`/`--prompt`; `--output-format text|json|stream-json`; `--input-format stream-json` (needs stream-json output); `--json-schema` (inline schema, a `.json` path, or a primitive type); `--print-timeout` (default `0s`, no limit). [doc] — [Headless mode](https://antigravity.google/docs/cli/headless/)
- The `json` envelope has `conversation_id`, `status`, `response`, `error`, `duration_seconds`, `num_turns`, `structured_output`/`json_schema` (with `--json-schema`), and `usage` (`input_tokens`, `output_tokens`, `thinking_tokens`, `cache_read_tokens`, `total_tokens`). `stream-json` emits `init` (which lists `tools` and `permission_mode`), then `step_update`, then `result`. Status values: `SUCCESS`, `ERROR`, `CANCELED`, `INTERRUPTED`, `INVALID`, `WAITING`, `RUNNING`. [doc] — [Headless mode](https://antigravity.google/docs/cli/headless/)
- Exit codes: 0 = success, including runs where tools were soft-denied; 1 = unknown model, bad JSON input and similar; 2 = control events in streaming input. With no terminal and no sign-in it fails with "authentication required" instead of hanging. An unknown `--model` exits non-zero and does not fall back to another model. [doc] — [Headless mode](https://antigravity.google/docs/cli/headless/)
- Changelog (latest 1.5.3; the page shows no dates): exit code 3 when a run fails mid-response, with the partial response in the JSON (1.2.10); `finished_reason` set to `print_timeout`/`interrupted`/`error` (1.4.11); `--json-schema` rejects non-object roots with exit 1 (1.2.14); headless runs skip search indexing (1.4.7). [doc] — [CHANGELOG](https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md)
- Refused tool actions show up as `denied_actions` in the JSON output. [snippet; not in the part of the changelog I read] — [CHANGELOG](https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md)
- Known bug: in 1.2.7, stream-json plus `--json-schema` returned SUCCESS with an empty response and no `structured_output`. [doc, issue title] — [Issue #1065](https://github.com/google-antigravity/antigravity-cli/issues/1065)

**Errors and retries**
- It retries 429/5xx and honours `Retry-After` (1.5.0). The longest wait between retries is 30 s (1.3.4). It stops instead of retrying when the server asks for more than 30 s or the limit is a daily or billing cap (1.2.13). `GEMINI_API_KEY` sessions stop at once when the daily quota or spend cap is used up (1.2.12). Message when plan quota and credits are both gone: "Your AI credits balance is too low to continue." (1.2.15). [doc] — [CHANGELOG](https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md)

**Tools and permissions**
- Settings live in `~/.gemini/antigravity-cli/settings.json`. Key `toolPermission` takes `request-review` (default), `proceed-in-sandbox`, `strict` or `always-proceed`. `strict` prompts before every tool action, file reads included, even when an allow rule matches, and it overrides `auto`. Other keys: `agentMode` (`default`/`accept-edits`/`plan`/`auto`), `enableTerminalSandbox`, `allowNonWorkspaceAccess` (default off), `permissions` {allow, ask, deny}. [doc] — [Settings (CLI)](https://antigravity.google/docs/settings?tab=cli); [CLI reference](https://antigravity.google/docs/cli/reference)
- Rule syntax is `action(target)`, and deny beats ask beats allow. Actions: `read_file`, `write_file` (path or `*`), `read_url` (domain or `*`), `execute_url` (browser subagent), `command` (prefix, `regex:`, or `*`), `mcp` (`server/tool`, `server/*`, `*`), and `unsandboxed` (Business/Enterprise only). No web-search action is listed. [doc] — [Permissions (CLI)](https://antigravity.google/docs/permissions?tab=cli)
- In headless mode, a tool that needs approval it cannot get is soft-denied. The run continues and exits 0 with a notice on stderr. `--dangerously-skip-permissions` approves everything. `--sandbox` defaults to false. [doc] — [Headless mode](https://antigravity.google/docs/cli/headless/)
- Flags: `--mode accept-edits|auto|plan`, `--sandbox`, `--disable-slash-commands`, `--add-dir`, `--log-file`. The reference lists no flag to turn off tools, MCP, plugins, skills or rules files, and no `--allowed-tools`-style flag. The only documented env vars are `GEMINI_API_KEY` and `$EDITOR`. [doc] — [CLI reference](https://antigravity.google/docs/cli/reference)
- Since 1.5.2, `--dangerously-skip-permissions` still blocks commands on the system denylist. Since 1.3.3 the macOS sandbox blocks `~/Library/Application Support` by default. [doc] — [CHANGELOG](https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md)

**Instruction files, MCP, plugins**
- MCP config is read from `~/.gemini/config/mcp_config.json` and `<workspace>/.agents/mcp_config.json`. Plugins are read from `~/.gemini/config/plugins/` and `<workspace>/.agents/plugins/`. Hooks are read from `~/.gemini/config/hooks.json`. No settings key turns MCP off. [doc] — [Settings (CLI)](https://antigravity.google/docs/settings?tab=cli)
- `GEMINI.md` and `AGENTS.md` rules explicitly override built-in instructions (1.4.4). Global rules sit in `~/.gemini/config` (1.2.15). `.agents` manifests load from every folder between the working directory and the project root (1.2.16). Since 1.5.2, plugin and skill manifest entries load only from inside the workspace or repo root. [doc] — [CHANGELOG](https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md)

**Disk and telemetry**
- `historySize` (default 2000; `0` clears) controls prompt history on disk. The docs don't say where conversations are stored. The changelog mentions a conversation-history database (1.2.9). [doc] — [Settings (CLI)](https://antigravity.google/docs/settings?tab=cli); [CHANGELOG](https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md)
- Telemetry is set in `/config`, saved with the account, and has no settings.json key. It is always off for Business accounts. [doc] — [Settings (CLI)](https://antigravity.google/docs/settings?tab=cli); [CLI reference](https://antigravity.google/docs/cli/reference)

### Inferences
- [inference] The closest documented lockdown: `toolPermission: "strict"` plus deny `*` on every action (`read_file`, `write_file`, `read_url`, `execute_url`, `command`, `mcp`), with no `--dangerously-skip-permissions`. In headless mode every tool call should then be soft-denied. The tools are still offered to the model; only their use is refused. The `init` event's `tools` field would show whether anything was actually removed.
- [inference] There is no documented inline-config env var (like `OPENCODE_CONFIG_CONTENT`) or config-dir override. Locking down means editing the user's own `~/.gemini/antigravity-cli/settings.json`, or pointing `HOME` at a temp folder, which may also hide the sign-in token. The token location is not documented.
- [inference] An empty working folder keeps project `GEMINI.md`/`AGENTS.md`/`.agents` from loading. Global rules in `~/.gemini/config` and global MCP/plugins probably still load, which would fail Tearsheet's rule. Needs a bait-file test.
- [inference] Allowing web search alone looks impossible from the docs. The only web permissions are `read_url`/`execute_url`, and no search tool is documented.
- Retries are bounded (at most 30 s waits, and it stops on daily caps), which beats OpenCode's silent retry loop.

### Gaps
- Exact free quota (requests or tokens per week) and the free model list: Google publishes neither.
- Where the OAuth token is stored, whether there is a config-dir env var, and whether rules/MCP/plugins can be turned off.
- The licence of the antigravity-cli repo (not shown on the changelog page), and release dates.
- Whether Google's terms allow a third-party app to drive `agy -p` on a personal free account (see the forum lead above).

---

## Qwen Code (Alibaba): free OAuth tier and lockdown

### Takeaway
The free Qwen OAuth tier is gone. It was cut to 100 requests a day and its entry point closed on 15 April 2026. Qwen Code now needs a paid Qwen subscription or an API key. Its lockdown settings are good (tools can be hidden from the registry, chat recording and usage stats can be turned off, JSON output).

### Cited Findings
- Issue #3203, "Qwen OAuth Free Tier Policy Adjustment" (opened 13 Apr 2026): the daily quota drops from 1,000 to 100 requests at once, and the free OAuth entry point closes completely on 2026-04-15. Users are pointed to OpenRouter, Fireworks or ModelStudio. The issue was closed as completed on 6 Aug 2026. [doc] — [GitHub issue #3203](https://github.com/QwenLM/qwen-code/issues/3203)
- The README's `/auth` options are now "Qwen Account with Subscription" (Plus/Pro) or an API-key provider. No free tier is mentioned. Licence Apache-2.0. Headless with `qwen -p`. The `qwen serve` daemon listens on 127.0.0.1:4170 with no bearer auth by default. [doc] — [Qwen Code README](https://github.com/QwenLM/qwen-code)
- A paid Coding Plan of about $50/month (~90k requests/month) is reported. [secondary] — [InventiveHQ](https://inventivehq.com/blog/qwen-code-still-free-2026-shutdown)
- Settings: `tools.disabled` hides tools from the registry so they can't be called. `tools.core`, `tools.exclude` and `tools.allowed` are deprecated in favour of `permissions.allow`/`permissions.deny`. `tools.approvalMode` takes `plan`/`default`/`auto-edit`/`auto`/`yolo` (default `auto`). `tools.sandbox`. Top-level `mcpServers`. `context.fileName` sets the context file name (example `QWEN.md`). `privacy.usageStatisticsEnabled` (default true). `general.chatRecording` (default true; turning it off disables `--continue`/`--resume`). `output.format` takes `text`/`json`/`stream-json`. [doc] — [Qwen Code settings](https://qwenlm.github.io/qwen-code-docs/en/users/configuration/settings/)

### Inferences
- [inference] Qwen Code is a Gemini CLI fork. `tools.disabled` for every built-in tool, `mcpServers: {}`, `general.chatRecording: false` and `privacy.usageStatisticsEnabled: false` should give a no-tool, no-history run. But with no free tier it doesn't meet the "free for users without a subscription" goal unless the user brings an OpenRouter or ModelStudio key.

### Gaps
- Alibaba's own announcement of the shutdown (only the GitHub issue was found). Whether any free trial credits exist on ModelStudio/Qwen Cloud for new accounts.
- The current CLI flag names (`--approval-mode`, `--exclude-tools`) and the context-file disable setting, which sat in the part of the settings page I didn't read.

---

## GitHub Copilot CLI: free tier and lockdown

### Takeaway
It has the strongest documented lockdown of any CLI checked. It can drop tools from the model's list, deny URLs, skip AGENTS.md-style instructions, turn off built-in MCP, and move its home folder. It is available on the Copilot Free plan, but since 1 June 2026 Free gets an unpublished allowance of "AI Credits" with auto model selection only.

### Cited Findings
- Non-interactive: `-p PROMPT`; `-s` (response only); `--no-ask-user`; `--output-format text|json` (`json` emits JSONL). Requests that need approval are denied unless permissions allow them. [doc] — [Copilot CLI programmatic reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference)
- Tool control: `--available-tools` (only these tools are available to the model); `--excluded-tools` (removes tools from the model's set); `--allow-tool`/`--deny-tool` with `Kind(arg)` filters. Kinds are `shell`, `write`, `read`, `url`, `memory` and MCP server names. `--allow-url`/`--deny-url` (deny wins); `--allow-all`/`--yolo`. [doc] — [Copilot CLI programmatic reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference)
- If both `--available-tools` and `--excluded-tools` are given, the allowlist wins. [snippet] — [Allowing tools (ja)](https://docs.github.com/ja/enterprise-cloud@latest/copilot/how-tos/copilot-cli/use-copilot-cli/allowing-tools)
- `--no-custom-instructions` stops AGENTS.md and related files from loading. `--disable-builtin-mcps` turns off built-in MCP servers (currently github-mcp-server). [snippet] — [CLI command reference](https://docs.github.com/en/copilot/reference/cli-command-reference)
- Sign-in: token env vars are checked in the order `COPILOT_GITHUB_TOKEN` → `GH_TOKEN` → `GITHUB_TOKEN`. Classic `ghp_` PATs are not supported; fine-grained PATs with "Copilot Requests" permission are. If no credential store is found, the token is saved as plain text under `~/.copilot/` (or `COPILOT_HOME`). [doc] — [CLI command reference](https://docs.github.com/en/copilot/reference/cli-command-reference); [programmatic reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference)
- `COPILOT_HOME` moves the config folder (default `~/.copilot`, with `settings.json`). `COPILOT_AUTO_UPDATE=false` stops auto-update. `--trust-folder` trusts a folder's hooks and MCP config for one non-interactive session, so leave it off. `/env` lists loaded instructions, MCP, skills, plugins and hooks. `copilot skill` and `copilot plugin` can enable or disable those. [doc] — [CLI command reference](https://docs.github.com/en/copilot/reference/cli-command-reference); [programmatic reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference)
- Free plan: on 1 June 2026 every plan moved to usage-based AI Credits. Free gets "an allowance" of credits (number not published) and auto model selection only. All plans include Copilot CLI. [snippet] — [Copilot plans](https://docs.github.com/en/copilot/get-started/plans); older figure of 50 premium requests/month now outdated [secondary] — [costbench](https://costbench.com/software/ai-coding-assistants/github-copilot/free-plan/)

### Inferences
- [inference] Best candidate for a real "no tools offered" run: `copilot -p … -s --output-format json --available-tools=<none or a web tool> --deny-tool=shell --deny-tool=write --deny-tool=read --deny-url='*' --no-custom-instructions --disable-builtin-mcps --no-ask-user`, with `COPILOT_HOME` set to an app-owned folder. It still needs a test of whether an empty `--available-tools` is accepted.
- [inference] Web search alone may be possible by listing only the web tool in `--available-tools` plus `--allow-url`, but the built-in web tool names were not confirmed.
- [inference] Every user needs a GitHub account and a free Copilot opt-in. The free allowance is small and opaque, and Free is "auto model only", so Tearsheet can't pin a model.

### Gaps
- The built-in tool names (e.g. `web_fetch`, `bash`, `view`), exit codes for `-p` runs, retry and rate-limit behaviour, telemetry/OTel switches, and where sessions are stored. These sit in the 470k-character reference page, which I read only in part.
- Licence: assumed proprietary (not confirmed). The size of Copilot Free's AI-credit allowance.

---

## Kimi Code CLI (Moonshot), the new 2026 replacement for Kimi CLI

### Takeaway
Moonshot archived the Python `kimi-cli` and replaced it with the MIT-licensed TypeScript **Kimi Code CLI**, which has `-p` plus `--output-format stream-json`. Non-interactive runs auto-approve tool calls by default (only static deny rules stop them), and I found no free quota, so it is a weak lockdown and free-tier fit.

### Cited Findings
- The `kimi-cli` repo is archived and read-only. It has been replaced by Kimi Code CLI, and existing installs "will stop working". Old data in `~/.kimi/` is read by Kimi Code. Logins, MCP auth and plugins are not migrated. [doc] — [MoonshotAI/kimi-cli](https://github.com/MoonshotAI/kimi-cli)
- Kimi Code CLI: MIT licence; Node ≥ 24.15. `/login` offers Kimi Code OAuth or a Moonshot Open Platform API key. MCP is set up with `/mcp-config`. Skills and MCP install from a marketplace or GitHub. [doc] — [MoonshotAI/kimi-code](https://github.com/MoonshotAI/kimi-code)
- Flags: `-p/--prompt`; `--output-format text|stream-json` (requires `-p`; one JSON object per line; thinking not included); `--plan`, `--yolo`, `--auto` (none can be combined with `-p`); `--skills-dir` (replaces the auto-found user and project skill folders); `--agent`/`--agent-file`; `--add-dir`; `-m`. In `-p` runs no approval is asked: regular tool calls follow the `auto` policy and only static deny rules still apply. Config and logs live under `KIMI_CODE_HOME` (default `~/.kimi-code`). `kimi login` uses the device-code flow. [doc] — [kimi command reference](https://www.kimi.com/code/docs/en/kimi-code-cli/reference/kimi-command)

### Inferences
- [inference] Because `-p` means "auto" permission, a lockdown depends entirely on static deny rules or a custom `--agent-file` with no tools. Neither was documented on the pages I read. Pointing `KIMI_CODE_HOME` at an app-owned folder and `--skills-dir` at an empty folder should isolate config and skills.

### Gaps
- Any free usage on a Kimi account (none found), the deny-rule syntax, how AGENTS.md loads, telemetry, and how errors and rate limits are reported in stream-json.

---

## Mistral Vibe CLI

### Takeaway
Vibe has clean lockdown controls: an allowlist flag, enabled/disabled tool lists, a movable home folder, a telemetry switch, and turn and price caps. Free model access is only through Mistral's free "Experiment" API plan (Devstral 2). Vibe itself is bundled with Le Chat Pro/Team.

### Cited Findings
- Apache-2.0. Programmatic flags: `-p/--prompt`, `--prompt-file`, `--output text|json|streaming`, `--max-turns N`, `--max-price DOLLARS`, `--enabled-tools TOOL` (programmatic mode only, repeatable), `--auto-approve`/`--yolo`. [doc] — [mistral-vibe README](https://github.com/mistralai/mistral-vibe)
- `config.toml` keys: `enabled_tools` narrows the tool set, then `disabled_tools` removes matches (names, globs or `re:`). Per-tool permission is set under `[tools.<name>]`. MCP goes under `[[mcp_servers]]`. Skills load from `~/.vibe/skills`, `~/.agents/skills`, and `.vibe/skills`/`.agents/skills` in trusted projects; filter them with `enabled_skills`/`disabled_skills`. AGENTS.md loads from `~/.vibe/AGENTS.md` and from project folders up to the trust root, trusted folders only. `include_project_context` off leaves AGENTS.md out. `VIBE_HOME` moves `~/.vibe` (config, `.env`, logs). `enable_telemetry = false` turns off telemetry and crash reports. The API key comes from `MISTRAL_API_KEY`, or setup saves it to `~/.vibe/.env`. [doc] — [mistral-vibe README](https://github.com/mistralai/mistral-vibe)
- Vibe 2.0 (Jan 2026): Devstral 2 moved to paid API access but stays free on the Experiment plan in Mistral Studio. Vibe is included with Le Chat Pro and Team. [snippet] — [Mistral Vibe 2.0 announcement](https://mistral.ai/fr/news/mistral-vibe-2-0)
- Free Le Chat/Vibe consumer limits are unpublished, and secondary sources conflict. [secondary] — [costbench](https://costbench.com/software/ai-chatbots/mistral/free-plan/)

### Inferences
- [inference] Lockdown recipe: `VIBE_HOME=<app folder>`, `enabled_tools = []` (or `--enabled-tools` pointing at a nonexistent name), `include_project_context = false`, no `[[mcp_servers]]`, `enabled_skills = []`, `enable_telemetry = false`, `--max-turns 1`. Needs a test of whether an empty enabled list really means zero tools.
- [inference] For a user with no subscription, the path is a free Experiment-plan API key from Mistral Studio pasted into Tearsheet. Not a one-click sign-in.

### Gaps
- Experiment plan limits and data-use terms (I did not read Mistral's pricing or help pages). Whether Vibe has a web-search tool that could be enabled alone. Exit-code and retry behaviour.

---

## Crush (Charm)

### Takeaway
Crush can hide tools from the agent and turn off metrics, but it is bring-your-own-key only (or Charm's paid Hyper). Its headless flags weren't documented in the README.

### Cited Findings
- Licence FSL-1.1-MIT. Providers come from env vars (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `HYPER_API_KEY`). Hyper has subscription and prepaid options, with no free tier mentioned. `permissions deny bash sourcegraph` hides tools from the agent. `--yolo` skips prompts. Skills load from `.agents/skills`, `.crush/skills`, `.claude/skills` and `.cursor/skills`. Global context comes from `~/.config/crush/CRUSH.md` and `~/.config/AGENTS.md`. Per-project data sits in `.crush` (override with `CRUSH_DATA_DIR`). Metrics are off with `CRUSH_DISABLE_METRICS=1` or `DO_NOT_TRACK=1`. [doc] — [Crush README](https://github.com/charmbracelet/crush)

### Inferences
- [inference] Crush reads `.claude/skills` and `.cursor/skills` and a global `AGENTS.md`, so it is more exposed to the user's other-tool config than most. A low priority for Tearsheet.

### Gaps
- The non-interactive command (`crush run`?) and its JSON output, a way to stop context-file loading, and free models. None of these are in the README.

---

## Goose (now under the Agentic AI Foundation)

### Takeaway
`goose run` is a capable headless runner (JSON/stream-JSON output, `--no-session`, explicit extension flags). Goose is bring-your-own-provider with no bundled free models.

### Cited Findings
- `goose run` flags include `-t/--text`, `-i/--instructions`, `--system`, `--no-session`, `--with-extension`, `--with-builtin`, `--max-turns`, `--max-tool-repetitions`, `-q/--quiet`, `--output-format`, `--provider`, `--model`. Modes are `auto`, `approve`, `chat`, `smart_approve`. Since 1.10.0, sessions are kept in a SQLite `sessions.db`. The site copyright is AAIF (Agentic AI Foundation), and the repo is `aaif-goose/goose`. [doc] — [goose CLI commands](https://goose-docs.ai/docs/guides/goose-cli-commands)
- `--output-format text|json|stream-json`. `--no-session` creates no session file. [snippet] — [goose running tasks](https://goose-docs.ai/docs/guides/running-tasks)
- The `goose run` man page lists `--no-profile`. [secondary] — [ManKier goose-run(1)](https://www.mankier.com/1/goose-run)

### Inferences
- [inference] `goose run --no-profile --no-session --output-format json` with mode `chat` might give a tool-free run (in my prior knowledge, `chat` mode means no tool use), but the docs I read don't confirm what `chat` does.

### Gaps
- What `chat` mode and `--no-profile` do exactly, how `.goosehints`/AGENTS.md loading can be turned off, telemetry, licence, and error and retry behaviour.

---

## Cline CLI (2.x)

### Takeaway
It is a poor fit. In the CLI, tool auto-approval is on by default, there is no allow or deny list for shell commands (you block them with a hook), and free models come only as time-limited promotions.

### Cited Findings
- Headless mode turns on with `--json`, piped stdin or redirected stdout. `--auto-approve <boolean>` (default `true`; `false` only in ACP mode), `-p/--plan`, `-t/--timeout` (default 0 = none), `--retries` (default 3 consecutive mistakes), `--config` (default `~/.cline`), `--data-dir` (default `~/.cline/data`). [doc] — [Cline CLI reference](https://docs.cline.bot/cli/cli-reference.md)
- JSON lines carry `type` and `ts`: `agent_event`, `hook_event`, `team_event`, `run_result` (with `finishReason`, `usage`, `text`), `run_aborted`. Errors go to stderr as `{"type":"error",...}`. Rules, skills, hooks, agents and plugins load from `~/.cline/` and `.cline/`. [doc] — [Cline CLI reference](https://docs.cline.bot/cli/cli-reference.md)
- No shell allow or deny list exists; the docs say to cancel `run_commands` with a `PreToolUse` hook. [doc] — [Cline CLI core flows](https://docs.cline.bot/cline-cli/three-core-flows.md)
- CLI 2.0 (Feb 2026) launched with Kimi K2.5 and MiniMax M2.5 free "for a limited time". Earlier free promos (MiniMax 2.1) have ended. [secondary] — [Cline CLI 2.0 announcement (mirror)](https://www.plushcap.com/content/cline/blog/cline-announcing-cline-cli-20-with-free-kimi-k25-a-major-upgrade-on-both-interactive-and-autonomous-agentic-coding-in-terminal); [havoptic Cline Jan 2026](https://www.havoptic.com/releases/cline/2026/1)

### Inferences
- [inference] Locking down would need `--auto-approve false` plus a PreToolUse hook that cancels every tool. That is fragile, and the hook is code that Tearsheet would ship and run.

### Gaps
- Which free models (if any) a Cline account gets in Nov 2026, telemetry opt-out, licence (believed Apache-2.0, not confirmed), and exit codes.

---

## Kilo Code CLI

### Takeaway
It has real free model access (`kilo-auto/free` and models marked "(free)" through the Kilo Gateway). The CLI appears to share OpenCode's `run --format json` design, so OpenCode's tested lockdown may carry over. The free providers may log prompts.

### Cited Findings
- Free options: "Auto Free" (`kilo-auto/free`) routes to free models with no setup, and models marked "(free)" can be picked in `/models`. Some free models are rate limited upstream. Auto Free may route to providers that log prompts and outputs to improve their services; NVIDIA's free endpoints are trial-only and logged. Background tasks spend credits unless `small_model` is set to a free model in `~/.config/kilo/config.json`. [doc] — [Kilo free and budget models](https://kilo.ai/docs/code-with-ai/agents/free-and-budget-models)
- Third-party wrappers call `kilo run --auto --format json` and parse NDJSON events `text`, `step_finish` (tokens/cost), `tool_use`, `error`. [secondary] — [embacle KiloCliRunner](https://docs.rs/embacle/0.12.0/embacle/kilo_cli/struct.KiloCliRunner.html)

### Inferences
- [inference] Kilo CLI looks OpenCode-derived (same `run --format json` shape and JSON config). If so, a `"permission":"deny"` config and a project-config disable flag may work as they did in the OpenCode 1.19.5 test, but the env var names (e.g. `KILO_CONFIG_CONTENT`) are unconfirmed. It may also inherit OpenCode's silent retry-forever on 429.
- [inference] Prompt logging by free providers matters, because Tearsheet sends the user's own data.

### Gaps
- Kilo CLI docs for permissions, inline config, disabling AGENTS.md, retry behaviour, and whether sign-in to a Kilo account is needed for `kilo-auto/free`, plus its daily caps.

---

## Cursor CLI (`agent`, formerly `cursor-agent`)

### Takeaway
Headless JSON mode and a permission file both exist. Without `--force`, file changes are only proposed. I found no confirmed free CLI allowance.

### Cited Findings
- `-p/--print`; `--output-format text|json|stream-json`; `--stream-partial-output`. Without `--force`/`--yolo`, print mode only proposes file changes. Auth uses `CURSOR_API_KEY`. [doc] — [Cursor CLI headless](https://cursor.com/docs/cli/headless)
- Permissions live in `~/.cursor/cli-config.json` (global) or `<project>/.cursor/cli.json`, with `allow`/`deny` arrays of `Shell(cmd)`, `Read(glob)`, `Write(glob)`, `WebFetch(domain)` and `Mcp(server:tool)`. Deny beats allow. No deny-all token or web-search rule is documented. [doc] — [Cursor CLI permissions](https://cursor.com/docs/cli/reference/permissions)

### Inferences
- [inference] Denying `Read(**)`, `Shell(*)`, `WebFetch(*)` and `Mcp(*:*)` may block tool use, but the global config file is the user's own (the same isolation problem as Antigravity).

### Gaps
- Hobby/free plan CLI usage, whether rules/AGENTS.md/CLAUDE.md can be turned off, session storage, and privacy mode.

---

## Factory Droid (`droid exec`)

### Takeaway
It defaults to read-only and has a true tool allowlist (`--only-tools`), but "read-only" still allows file reads and read-only shell commands. It needs a Factory API key; no free tier was confirmed.

### Cited Findings
- `-o text|json|stream-json|stream-jsonrpc|acp`; `--auto low|medium|high`; `--only-tools`, `--add-tools`, `--remove-tools`; `--list-tools`; `--skip-permissions-unsafe`; `-m`; `--cwd`. The default is read-only: Droid can read files and run read-only commands (git status/log/diff) but cannot edit. Exit 0 = run completed (not necessarily task success); non-zero = permission stop, bad flag or API error. Auth uses `FACTORY_API_KEY`. BYOK via `~/.factory/settings.json`. MCP tools are picked as `MCP:<server>/<tool>`. [doc] — [Droid exec overview](https://docs.factory.com/cli/droid-exec/overview)

### Inferences
- [inference] `--only-tools` set to nothing or a single web tool would be the lockdown lever. The default read-only mode alone fails Tearsheet's "no file reads, no shell" rule.

### Gaps
- Free usage, whether `--only-tools` accepts an empty list, the web-search tool name, AGENTS.md loading, telemetry, and licence.

---

## Amp (Sourcegraph/Amp Inc.)

### Takeaway
Amp no longer gives free model access. Ad-supported Amp Free was cut back in May 2026, and the September 2026 "Free Agent"/Hobby tier is free only with your own keys or subscriptions. Execute mode also never used the ad-supported credits.

### Cited Findings
- `-x/--execute` runs one turn and exits. `--mcp-config` adds MCP for one run. Scripts authenticate with `AMP_API_KEY` (`sgamp_…`); the `amp login` session token is rejected. `-ox` runs the prompt on Amp's servers. [doc] — [Amp execute mode](https://ampcode.com/docs/cli/execute-mode)
- `--stream-json` (needs `--execute`) emits Claude-Code-compatible stream JSON. [snippet] — [Amp streaming JSON](https://ampcode.com/docs/cli/streaming-json)
- Hobby (Free) tier: all features, BYOK, "No Amp token fees or limits". Web search and other non-model tools use credits. [doc] — [Amp pricing](https://ampcode.com/docs/pricing)
- Amp Free went ad-free (training opt-in dropped earlier). On 23 May 2026 Amp paused or reduced Amp Free's daily allowance for more users. On 13 Sep 2026, "Free Agent" became free with your own compute and model keys/subscriptions. [doc/secondary mix] — [Amp Free is ad-free](https://ampcode.com/news/amp-free-is-ad-free); [havoptic Amp 2026.09.13](https://www.havoptic.com/r/amp-free-agent)

### Inferences
- [inference] It is not useful for Tearsheet's "no subscription" users, and threads are stored on Amp's servers.

### Gaps
- Current terms of the old Amp Free allowance for existing users, licence (closed source), and thread retention.

---

## OpenCode: changes since the 8 Nov 2026 test (1.19.5)

### Takeaway
OpenCode now has a 2.x line (2.2.6 on 6 Nov 2026). 1.x installs stay on 1.x unless `opencode upgrade --major` is run. 2.x adds scripted sessions in fresh git worktrees and other changes whose effect on the tested lockdown is unknown.

### Cited Findings
- v1.19.0 (11 Oct) added `opencode upgrade --major` to OpenCode 2. v1.19.1 (15 Oct) ended session sharing. v1.19.2: 1.x installs stay on 1.x. v1.19.5 (28 Oct) is the latest 1.x. v2.2.0 (27 Oct) and v2.2.3 (30 Oct, which allows a Claude Code login inside OpenCode) list breaking changes, cut off on the tracker. v2.2.6 (6 Nov) shares one MCP connection across projects and runs scripted sessions in fresh git worktrees. [secondary] — [havoptic OpenCode tracker](https://www.havoptic.com/tools/opencode)

### Inferences
- [inference] Pin OpenCode to 1.19.x until 2.x's `run` behaviour is re-tested. "Scripted sessions in fresh git worktrees" and shared MCP connections could break the empty-folder and no-MCP assumptions.

### Gaps
- Official 2.x release notes (opencode.ai changelog / GitHub releases not fetched). Whether `OPENCODE_CONFIG_CONTENT`, `"permission":"deny"` and `OPENCODE_DISABLE_PROJECT_CONFIG` still work in 2.x.

---

## Comparison and ranking for Tearsheet

### Takeaway
No CLI offers both a documented "zero tools offered" lockdown and generous no-subscription free usage. **Antigravity CLI** wins on free usage, and **Copilot CLI** wins on lockdown. **Kilo CLI** (free models, OpenCode-like) and **Mistral Vibe** (clean config, free Experiment API key) come next. Qwen Code's free tier is gone, and Amp's is BYOK-only.

### Cited Findings (summary table; every cell is sourced in the sections above)

| CLI | Headless + JSON | Remove tools from model? | Instruction files off? | Isolate config | Free usage without Claude/ChatGPT sub | Retry/limit behaviour |
|---|---|---|---|---|---|---|
| Antigravity (`agy`) | `-p --output-format json\|stream-json`, `--json-schema` | No (deny/`strict` → soft-deny) | No documented switch | No documented env var | Weekly quota, any personal Google account | Bounded; stops on daily cap |
| Copilot CLI | `-p -s --output-format json` (JSONL) | Yes (`--available-tools`, `--excluded-tools`) | Yes (`--no-custom-instructions`) | `COPILOT_HOME` | Copilot Free AI-credit allowance (size unpublished, auto model) | Not found |
| Kilo CLI | `kilo run --format json` [secondary] | Likely via OpenCode-style permissions [inference] | Unknown | `~/.config/kilo/config.json` | `kilo-auto/free` + "(free)" models; prompts may be logged | Unknown |
| Mistral Vibe | `-p --output json\|streaming`, `--max-turns`, `--max-price` | Yes (`enabled_tools`/`disabled_tools`, `--enabled-tools`) | `include_project_context` off | `VIBE_HOME` | Experiment-plan API key (Devstral 2) | Unknown |
| Qwen Code | `-p`, `output.format json\|stream-json` | Yes (`tools.disabled`) | `context.fileName` (partial) | Not checked | None since 15 Apr 2026 | Unknown |
| Kimi Code | `-p --output-format stream-json` | Unknown; `-p` auto-approves | Unknown | `KIMI_CODE_HOME` | None found | Unknown |
| Factory Droid | `exec -o json\|stream-json` | Yes (`--only-tools`) | Unknown | `~/.factory` | None found | Exit codes documented |
| Cursor CLI | `-p --output-format json\|stream-json` | Deny rules only | Unknown | Global file only | None confirmed | Unknown |
| Goose | `run --output-format json --no-session` | `--no-profile`/mode `chat`? | Unknown | Not checked | BYOK only | Unknown |
| Crush | Not documented | `permissions deny` hides tools | No | `CRUSH_DATA_DIR` | BYOK / paid Hyper | Unknown |
| Cline CLI | `--json` NDJSON | No (hooks only); auto-approve default on | No | `--config`, `--data-dir` | Time-limited promos only | `--retries`, stderr errors |
| Amp | `-x --stream-json` | Unknown | Unknown | Not checked | BYOK only now | Unknown |

### Inferences
- **Ranking (easiest to lock down + most free usage), all pending bait-file tests:**
  1. **Antigravity CLI.** Biggest free pool for ordinary users (Google account, weekly quota) and the best headless contract (`--json-schema`, status/exit codes, bounded retries). Risks: lockdown only by deny/`strict` in the user-global settings file, possible loading of global GEMINI.md/AGENTS.md rules and MCP/plugins, no web-search-only option, and an open terms-of-use question on external orchestration.
  2. **GitHub Copilot CLI.** The most complete documented lockdown (tool allowlist, URL deny, no custom instructions, no built-in MCP, `COPILOT_HOME`), and free for any GitHub user. The free allowance is small and opaque and the model is auto-picked. Proprietary.
  3. **Kilo CLI.** Real free models with likely OpenCode-style lockdown. Check retry-forever and prompt logging by free providers.
  4. **Mistral Vibe.** Clean, isolatable config with turn and price caps. Free only via a Mistral Experiment API key the user must create.
  5. **Factory Droid / Cursor CLI.** Lockable on paper, but no confirmed free usage.
  6. **Qwen Code.** Lockable, but no free tier now.
  7. **Kimi Code, Goose, Crush.** BYOK or unknown free usage; lockdown under-documented.
  8. **Cline CLI, Amp.** Auto-approve by default with no tool deny list (Cline) or no free model access (Amp).
- The pattern across CLIs: most offer "deny on use" rather than "not offered to the model". Only Copilot (`--available-tools`/`--excluded-tools`), Qwen (`tools.disabled`), Vibe (`enabled_tools`) and Droid (`--only-tools`) document real removal. The `init`/`tools` field in stream-JSON (Antigravity) or a `--list-tools` command (Droid) is the way to verify.

### Gaps
- **Not researched (budget):** Warp CLI, Aider (BYOK, no hosted free tier, from prior knowledge only, unsourced), Trae/other new 2026 CLIs, Gemini CLI paid/API-key paths.
- Exact numbers for every free tier (Antigravity weekly quota, Copilot Free credits, Kilo free caps, Mistral Experiment limits): none of the vendors publish them on the pages read.
- None of the lockdown recipes above have been tested. Each needs the bait-file test (fake SSH key, canary file, AGENTS.md/CLAUDE.md/GEMINI.md code word, and read/run/fetch prompts) before it is trusted.
