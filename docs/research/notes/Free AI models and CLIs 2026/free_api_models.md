# Free and near-free LLM APIs for Tearsheet (state as of 9 Nov 2026)

Workload assumed throughout: ~40 calls per report; ~400k input + ~40k output tokens per report; median input ~2k tokens, 10-K sections 15-25k, worst case ~60k; up to 5 calls in parallel; one web-search call per report; output is one JSON object matching a JSON Schema.

Cost formula used for every per-report figure: cost = 0.4 x (input $/1M) + 0.04 x (output $/1M).

Research method note: every number below comes from the provider's own page unless it is explicitly flagged as "third-party" or "community". Pages that gave no date are flagged "undated"; I fetched them on 9 Nov 2026, so they show what is live now, but I can't tell when they last changed.

## Which providers have a genuinely free API tier now, and what are the exact limits?

### Takeaway
Only a handful of free tiers can actually run Tearsheet. Gemini (AI Studio) is the strongest: 3.x Flash-Lite allows ~500 requests a day. Z.ai's GLM-4.7-Flash is fully free with 200K context, but its limits aren't published. NVIDIA build.nvidia.com gives ~40 RPM on frontier open models under trial terms. OpenRouter :free gives 1,000 requests a day once $10 has been bought. Mistral's free mode exists but its numbers aren't published. Several big 2026 changes: GitHub Models was retired on 30 Jul 2026, Groq Compound (its built-in web search) was shut down on 21 Sep 2026, Hugging Face free accounts no longer get monthly credits, Cerebras has "no permanently free tier", and Alibaba removed free quotas from qwen-plus, qwen-flash and qwen-max on 29 Oct 2026.

### Cited Findings

**Google Gemini API (AI Studio) — free tier, best overall fit (NEW 2026 models)**
- Free-tier models on the pricing page: Gemini 3.8 Flash, 3.6 Flash, 3 Flash Preview, 3.5 Flash-Lite, 3.1 Flash-Lite, 2.5 Flash (deprecated), 2.5 Flash-Lite (deprecated). Free-tier content "may be used to improve products" on all of them; paid-tier content is not. Gemini 3.1 Pro Preview is NOT on the free tier. Page undated. — [Gemini API pricing](https://aistudio.google.com/docs/pricing)
- Free-tier Google Search grounding works only on the 2.5 models (up to 500 requests a day, shared between 2.5 Flash and 2.5 Flash-Lite). For 3.x models it's "Not available" on the free tier. — [Gemini API pricing](https://aistudio.google.com/docs/pricing)
- The official rate-limits page (ai.google.dev now redirects to aistudio.google.com/docs) prints no per-model free numbers. It only says limits vary by model, can be viewed in AI Studio (aistudio.google.com/rate-limit), and that the free tier requires an active project or free trial (some projects need verification). The page is undated. — [Gemini rate limits](https://aistudio.google.com/docs/rate-limits)
- 2026 model timeline from the changelog: 3.1 Flash-Lite GA 7 May; 3.5 Flash GA 19 May; 3.6 Flash and 3.5 Flash-Lite GA 21 Jul (`temperature`, `top_p` and `top_k` deprecated the same day); 3.7 Flash GA 13 Aug; 3.8 Flash GA 2 Sep; 2.5 models limited to recent users from 18 Sep; 3.7 Flash routes to 3.8 Flash and 3.5 Flash to 3.6 Flash (8 Oct); 2.5-pro routes to 3.8-flash and 2.5-flash to 3.5-flash-lite on 1 Dec 2026 (announced 2 Nov). The changelog lists no free-tier limit changes for May–Nov 2026. — [Gemini API changelog](https://aistudio.google.com/docs/changelog)
- Structured-output API change: the Interactions API `response_format` and response schema changed, with the new schema the default from 26 May and the legacy one removed on 8 Jun 2026. — [Gemini API changelog](https://aistudio.google.com/docs/changelog)
- Region limits (EEA/UK/Switzerland excluded from the free tier): known from the brief; not re-verified this session.

**Z.ai (Zhipu GLM) — completely free models (GLM-4.7-Flash is a late-2025/early-2026 model)**
- Three models are listed as free for input, cached input and output: GLM-4.7-Flash, GLM-4.5-Flash and GLM-4.6V-Flash. The built-in web search tool costs $0.01 per use. The page gives no rate or concurrency limits for the free models. Undated. — [Z.ai pricing](https://docs.z.ai/guides/overview/pricing)
- GLM-4.7-Flash: billed as "Lightweight, Completely Free"; 200K context; 128K max output; text only. The GLM-4.7 series lists thinking mode, function calling, context caching and structured output such as JSON (not stated for Flash specifically). Undated; images suggest Dec 2025–Jan 2026. — [Z.ai GLM-4.7 docs](https://docs.z.ai/guides/llm/glm-4.7)

**NVIDIA build.nvidia.com (NIM hosted API) — free trial endpoint with frontier open models (several are NEW in Sep–Oct 2026)**
- The catalog lists 109 models, including kimi-k3.1-pro (3T-class, 1M context), nemotron-3-ultra-550b-a55b (1M context), Mistral Large 4 (1T total, 52B active), deepseek-v4.1-flash (552B MoE) and glm-5-3-flash. The catalog page itself says nothing about free access or limits. — [build.nvidia.com models](https://build.nvidia.com/models)
- DeepSeek V4.1 Flash on NVIDIA: hosted at integrate.api.nvidia.com/v1 and governed by the NVIDIA API Trial Terms of Service; 1,048,576-token context (input and output combined); function calling and reasoning are listed, but guided_json / JSON-schema isn't documented. Released on Build 18 Sep 2026. — [NVIDIA DeepSeek V4.1 Flash page](https://build.nvidia.com/deepseek-ai/deepseek-v4.1-flash)
- Rate limit: about 40 RPM, community-reported and account-wide. NVIDIA doesn't publish it, and many 2026 forum threads ask for 200 RPM. In a May 2026 forum thread, community members (not staff) say there's no total cap and that it's meant for development rather than production. — [NVIDIA forum: Is NIM free](https://forums.developer.nvidia.com/t/is-nim-free/369368); [NVIDIA forum: 40→200 RPM request](https://forums.developer.nvidia.com/t/request-for-nvidia-build-api-rate-limit-increase-40-rpm-200-rpm/377433)

**OpenRouter :free models**
- 20 requests a minute for every account. 50 requests a day if under $10 of credits has ever been bought; 1,000 a day at $10 or more. The day is counted in UTC. BYOK requests don't count. Undated. Confirms the brief's figures. — [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits)

**Mistral (Studio / La Plateforme "free mode")**
- Free mode is the default and has "the lowest limits", meant for evaluation and prototyping. No numbers are published; the article says to check the Limits page in the Admin panel. Paid tiers rise automatically with billed spend: Tier 2 above $20, Tier 3 above $100, Tier 4 above $500, contact support above $2,000. Prepaid credits don't raise limits. Article dated 12 Aug 2026. — [Mistral help: rate limits](https://help.mistral.ai/en/articles/698531-why-am-i-hitting-api-rate-limits-and-how-do-i-increase-them)
- Mistral's own model list (undated, ©2026) now includes third-party models it hosts: Z.ai GLM 5.3 Flash (1M context), DeepSeek V4.1 Flash 1017 (1M context), GLM 5.3 (1M), plus Mistral Small 4 (v26.03) and Mistral Large 4 (v26.10). Current API IDs aren't listed. — [Mistral models](https://docs.mistral.ai/getting-started/models/)
- Third-party figures for the free tier: 1 request per second, 500K tokens per minute, 1B tokens a month (per model), phone verification, no card. One Oct 2026 tracker says Mistral no longer publishes these numbers and the old help article is a 404. That 404 is consistent with my own fetch of the old help.mistral.ai Experiment-plan article (also 404). — [free-llm-api-resources: Mistral](https://mintlify.com/cheahjs/free-llm-api-resources/providers/free/mistral-plateforme); [agentdeals Mistral 2026](https://agentdeals.dev/mistral-api-pricing-2026)
- Training terms conflict. The help centre says Studio free-mode input and output may be used for training, with an opt-out toggle ("Anonymous improvement data") in the admin panel. Mistral's inference page says API data isn't used for training. — [Mistral help: training](https://help.mistral.ai/en/articles/347617-do-you-use-my-user-data-to-train-your-artificial-intelligence-models); [Mistral help: opt-out](https://help.mistral.ai/en/articles/455207-can-i-opt-out-of-my-input-or-output-data-being-used-for-training); [Mistral inference](https://mistral.ai/cloud/inference/)

**Google Vertex AI express mode (now "Gemini Enterprise Agent Platform in express mode")**
- Free for up to 90 days within quotas for new Google Cloud users with a @gmail.com account; no billing details needed. Existing GCP users, or anyone who enables billing, lose the free tier. Pre-GA terms apply. — [Vertex express mode overview](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/start/express-mode/overview)
- Supported models include gemini-3.1-pro-preview and gemini-3-flash-preview with "Dynamic" RPM, plus 2.5 Pro, 2.5 Flash and 2.5 Flash-Lite capped at 10 RPM. No requests-per-day figure is given. Undated. — [Vertex express mode overview](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/start/express-mode/overview)

**Groq — free plan exists, but its token limits are tiny**
- The rate-limits table lists openai/gpt-oss-120b, gpt-oss-20b and qwen/qwen3.8-27b each at 30 RPM, 1K RPD, 8K TPM and 200K TPD. The page has Free and Developer tabs, and the scrape couldn't tell which tab this table belongs to. (These figures match Groq's historical free plan; treat as probable, not confirmed.) Limits are per organization. The page says cached tokens don't count towards rate limits. Undated. — [Groq rate limits](https://console.groq.com/docs/rate-limits)
- Models: gpt-oss-120b (131K context, 65K max output), gpt-oss-20b (131K), qwen3.8-27b (preview, 131K context, 16K max output); llama-3.3-70b and minimax-m2.7 are "contact sales". — [Groq models](https://console.groq.com/docs/models)
- Strict json_schema Structured Outputs work only on gpt-oss-20b, gpt-oss-120b, qwen3.8-27b and muse-spark-open. Streaming and tool use aren't supported together with Structured Outputs, every property must be required, and every object needs additionalProperties:false. — [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
- Groq's web-search systems groq/compound and compound-mini were deprecated on 24 Aug 2026 and decommissioned on 21 Sep 2026, with no replacement listed. — [Groq Compound deprecation](https://console.groq.com/docs/compound)

**Cerebras — trial credits only (no permanent free tier)**
- Free Trial limits: gpt-oss-120b and qwen-3.8-27b each at 5 RPM, 30K uncached TPM, 90K total TPM, 1M tokens an hour and 1M tokens a day. New accounts get $5 of credits after adding a verified payment method; credits expire after 30 days. Without a payment method, the Playground and API stay inactive. The page states there's no permanently free tier. Undated. — [Cerebras rate limits](https://inference-docs.cerebras.ai/support/rate-limits)
- Context: gpt-oss-120b 65k on free / 131k on paid; qwen-3.8-27b 64k / 128k. — [Cerebras models](https://inference-docs.cerebras.ai/models/overview)

**SambaNova Cloud — free tier exists but is tiny (UNCONFIRMED: official page returned 403)**
- Third-party summaries of SambaNova's docs: the free tier applies when no payment method is linked; each model (e.g. Llama-3.3-70B, gpt-oss-120b, DeepSeek-V3.2, gemma-4-31B) gets 20 RPM, 20 requests a day and 200K tokens a day. The Developer tier (with a payment method) is capped at 20M tokens a day across all models. — [SambaNova rate-limits doc (403 when fetched)](https://docs.sambanova.ai/docs/en/models/rate-limits.md); [eesel SambaNova pricing 2026 (third-party)](https://eesel.ai/blog/sambanova-cloud-pricing)

**Cohere — trial keys**
- Trial keys allow 20 requests a minute on every Chat model (Command A, A+, A Reasoning, R+, R, R7B, North Mini Code) and are capped at 1,000 API calls a month. The page doesn't say whether production or commercial use is allowed. Undated. — [Cohere rate limits](https://docs.cohere.com/docs/rate-limits)
- Trial usage is described as free but limited and aimed at testing and proofs of concept. Card requirement not stated. — [Cohere pricing explainer](https://docs.cohere.com/docs/how-does-cohere-pricing-work)

**Cloudflare Workers AI — small daily free allocation**
- 10,000 Neurons a day at no charge, reset at 00:00 UTC; then $0.011 per 1,000 Neurons. Last updated 20 Oct 2026. — [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
- Models that need a paid billing method: DeepSeek V4 Pro, V4 Flash and V4.1 Flash, GLM-5.2, 5.3 and 5.3-Flash, Kimi K2.6 and K2.7-code. Models usable on the free allocation include gpt-oss-120b (31,818 input / 68,182 output neurons per 1M tokens = $0.35/$0.75), qwen3.8-27b ($0.45/$3.20), nemotron-3-120b-a12b ($0.50/$1.50), kimi-k2.5 ($0.60/$3.00) and llama-3.3-70b-fp8-fast. — [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)

**Alibaba Cloud Model Studio (Qwen) — one-off new-user quota**
- Each eligible model gets its own one-off quota, usually 1,000,000 tokens (input and output combined). It lasts 90 days and is Singapore (international) region only. Completing account information is required from 15 Sep. Real-time inference only. — [Model Studio free quota](https://www.alibabacloud.com/help/en/model-studio/new-free-quota)
- The free quotas for qwen-plus, qwen-flash, qwen-max and several Qwen3.x models were removed on 29 Oct 2026 for new users; quotas are still granted for newly released models. A "Free Quota Only" switch (off by default) stops overage billing. — [Model Studio free quota](https://www.alibabacloud.com/help/en/model-studio/new-free-quota)

**Not free (checked)**
- GitHub Models: fully retired on 30 Jul 2026. The playground, catalog, inference API and BYOK are all gone; GitHub points to Azure AI Foundry and Copilot instead. — [GitHub Models docs](https://docs.github.com/en/github-models/use-github-models/prototyping-with-ai-models)
- Hugging Face Inference Providers: free users get no monthly credits now ("None"; they must buy credits). PRO users and Team/Enterprise seats get $2 a month. Provider rates pass through with no markup. — [HF Inference Providers pricing](https://huggingface.co/docs/inference-providers/pricing)
- Moonshot Kimi (the platform moved to platform.kimi.ai): a $1 minimum recharge is needed to use the API, and a $5 voucher arrives once cumulative recharge reaches $5. The tier table didn't load in the fetch. — [Kimi limits](https://platform.kimi.ai/docs/pricing/limits)
- xAI: tiers T0 ($0) to T4 ($5,000) by cumulative spend since 1 Jan 2026. The docs mention no signup or data-sharing credits. grok-4.3 costs $1.25/$2.50 per 1M tokens with 1M context; grok-4.7 costs $2/$6 with 500k context. — [xAI rate limits](https://docs.x.ai/docs/key-information/consumption-and-rate-limits); [xAI models](https://docs.x.ai/docs/models)
- Together AI: no free credits mentioned. "Ternary Bonsai 27B" is listed at $0/$0 and "Tev1 4B Experimental" has free output. Serverless traffic is best-effort and may return 429/503. — [Together pricing](https://www.together.ai/pricing); [Together rate limits](https://docs.together.ai/docs/rate-limits)
- DeepSeek: paid only (pricing below). — [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing)

### Inferences
- Ranked by fit for Tearsheet (free first, quality and reliability weighed):
  1. **Gemini 3.5/3.1 Flash-Lite free.** ~12 reports a day if the community-reported limits hold; native JSON-schema output; 1M-class context. Use 3.8 Flash only for the few hardest calls. Web search on the free tier is effectively gone after 1 Dec 2026, because only the 2.5 models had free grounding. Prompts are used for training, and EEA/UK users are excluded.
  2. **Z.ai GLM-4.7-Flash.** $0, 200K context fits the 60k worst case, structured JSON. Unknown limits make it a fallback rather than a primary.
  3. **NVIDIA build.** The highest free throughput (~40 RPM, no published daily cap) and the strongest open models (DeepSeek V4.1 Flash 1M, Kimi K3.1 Pro). The trial terms and the unpublished limits make it risky to depend on for a shipped app.
  4. **OpenRouter :free with $10 bought once.** 1,000 RPD, but the free models are thin.
  5. **Mistral free mode.** It now hosts GLM 5.3 Flash and DeepSeek V4.1 Flash, but the limits aren't published and the training terms conflict.
  6. **Vertex express.** 90 days free with gemini-3.1-pro-preview at "Dynamic" RPM. Useful only for new @gmail.com users with no GCP billing; pre-GA.
- Groq's and Cerebras's free tiers can't take Tearsheet's 15-25k-token 10-K calls in parallel (Groq's 8K TPM is below one big call; Cerebras is 5 RPM and 30K uncached TPM). Both are fine as paid backends.
- After Groq Compound's shutdown, the only first-party API web-search options I confirmed are Gemini grounding (5,000 free requests a month on the paid tier for Gemini 3+, $14 per 1,000 after) and Z.ai's web search tool ($0.01 per use). xAI mentions Web Search and X Search tools but gives no price.

### Gaps
- Gemini official per-model free RPM/TPM/RPD: Google doesn't print them publicly, and I found no Google-staff post giving numbers (see the next question for third-party figures).
- Z.ai free-model rate and concurrency limits, and Z.ai data/training terms: not on the pricing or model pages.
- Mistral free-mode numbers, current API model IDs, and whether the hosted GLM and DeepSeek models are usable in free mode.
- NVIDIA: the official trial terms text (production use) and an official RPM or daily cap; JSON-schema / guided_json support per model.
- SambaNova: the official page returned 403 twice; its figures come from third-party pages only.
- Kimi tier table (RPM/TPM per tier); Alibaba's list of models currently eligible for the free quota; xAI web-search pricing; OpenRouter free-model data/logging terms; DeepSeek data-residency terms. None of these were retrieved.

## What are the actual Gemini free-tier requests-per-day / per-minute / tokens-per-minute numbers?

### Takeaway
Google doesn't publish them; they're visible only per project in AI Studio. The best evidence is one third-party snapshot of an AI Studio free project from 21 Oct 2026: 3.x Flash at 5 RPM / 250K TPM / 20 RPD, and 3.5/3.1 Flash-Lite at 15 RPM / 250K TPM / 500 RPD. A Google developer-forum thread from Sep–Oct 2026 independently cites the 20 RPD for 3.8 Flash and 500 RPD for Flash-Lite. Treat these as unconfirmed.

### Cited Findings
- Snapshot of the AI Studio rate-limit page for one free project, taken 21 Oct 2026 (third-party):

  | Model | RPM | TPM | RPD |
  |---|---|---|---|
  | Gemini 3.8 Flash | 5 | 250,000 | 20 |
  | Gemini 3.6 Flash | 5 | 250,000 | 20 |
  | Gemini 3 Flash | 5 | 250,000 | 20 |
  | Gemini 3.5 Flash-Lite | 15 | 250,000 | 500 |
  | Gemini 3.1 Flash-Lite | 15 | 250,000 | 500 |
  | Gemini 2.5 Flash-Lite | 10 | not given | 20 |

  — [imisofts Gemini free-tier limits (third-party)](https://imisofts.com/blog/gemini-api-free-tier-limits/)
- A post on Google's developer forum (3 Sep 2026, user Wen-Ting_Wang) says 3.8 Flash is capped at 20 RPD and Flash-Lite at 500 RPD, and asks for 100–200 RPD. The only reply (16 Oct 2026) is from a user, not Google staff. Related thread titles mention a "92% free tier quota" cut (20 May 2026) and "Free tier 5 RPM" (12 Jan 2026). — [Google AI forum thread](https://discuss.ai.google.dev/t/gemini-3-8-flash-free-tier-20-rpd-is-too-limited-for-practical-evaluation/180609)
- Conflicting third-party figures, which I judge less reliable: about 10 RPM / 1,500 RPD for 3.x Flash (community tracking, Oct 2026), and "5,000 free requests per month" (this looks like a confusion with the paid grounding allowance). — [klymentiev Gemini free tier (third-party)](https://klymentiev.com/blog/gemini-api-free-tier); [morphllm Gemini pricing (third-party)](https://www.morphllm.com/gemini-api-pricing); [Gemini API pricing (5,000 grounding/month is paid-tier)](https://aistudio.google.com/docs/pricing)
- Google's own page shows free-tier figures only for Gemini Omni Flash, as "Not supported". — [Gemini rate limits](https://aistudio.google.com/docs/rate-limits)

### Inferences
- If the snapshot is right, Flash-Lite at 500 RPD allows about 12 reports a day, and 3.8 Flash at 20 RPD allows about half a report a day. The workable design is Flash-Lite for the ~35 extraction calls and 3.8 Flash for the 1–5 synthesis calls.
- 250K TPM covers 5 parallel 25k-token calls (125K), but not 5 parallel 60k worst-case calls (300K). Tearsheet needs to throttle when big inputs coincide.
- 15 RPM means 40 calls take at least about 2.7 minutes; at 5 RPM (3.x Flash) they'd take at least 8 minutes.

### Gaps
- No Google-staff or official statement of free-tier numbers was found; the AI Studio rate-limit page needs sign-in. Daily input-token caps (TPD), if any, are unknown.
- Whether 2.5 Flash-Lite keeps working after 1 Dec 2026: the changelog names routings for 2.5-pro and 2.5-flash only.

## Which very cheap paid options cost under about $0.05 per report?

### Takeaway
A few options come in under or near $0.05 a report. Below it: Groq gpt-oss-20b ($0.042), Z.ai GLM-4.7-FlashX ($0.044) and GLM-4-32B ($0.044), and DeepSeek's deepseek-flash (V4.1 Flash, 1M context, JSON output) at about $0.04–0.055 off-peak once caching takes hold. Just above it: deepseek-flash with no cache hits ($0.084), gpt-oss-120b on Groq or Together ($0.084), GLM-5.3-Flash ($0.08) and the now-deprecated Gemini 2.5 Flash-Lite ($0.056). Gemini 3.x paid costs $0.16–0.45 a report.

### Cited Findings
- **DeepSeek** deepseek-flash (DeepSeek-V4.1-Flash-1017): 1M context; up to 384K output; JSON output and tool calls supported; concurrency limit 2,500. Per 1M tokens, off-peak / peak: input with cache hit $0.003 / $0.006, cache miss $0.15 / $0.30, output $0.60 / $1.20. Peak hours are 01:00–04:00 and 06:00–10:00 UTC on weekdays. deepseek-v4-pro costs $0.66 / $1.32 input and $1.98 / $3.96 output. Undated. — [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing)
- **Groq** gpt-oss-20b $0.075 in / $0.30 out; gpt-oss-120b $0.15 / $0.60; qwen3.8-27b $0.80 / $4.00. — [Groq models](https://console.groq.com/docs/models)
- **Z.ai** GLM-4.7-FlashX $0.07 / $0.40 (cached $0.01); GLM-4-32B-0414-128K $0.10 / $0.10; GLM-5.3-Flash $0.15 / $0.50; GLM-4.5-Air $0.20 / $1.10; GLM-4.6V-FlashX $0.04 / $0.40 (vision model); web search $0.01 per use. — [Z.ai pricing](https://docs.z.ai/guides/overview/pricing)
- **Together** Qwen3.8 Flash $0.15 / $0.47; GLM-5.3-Flash $0.15 / $0.50; gpt-oss-120B $0.15 / $0.60; DeepSeek V4.1 Flash $0.30 / $1.20. — [Together pricing](https://www.together.ai/pricing)
- **Gemini** paid prices: 2.5 Flash-Lite $0.10 / $0.40 (deprecated); 3.1 Flash-Lite $0.25 / $1.50; 3.5 Flash-Lite $0.30 / $2.50; 3.8 Flash $0.75 / $3.75 through 31 Dec 2026, then $1.50 / $7.50 from 1 Jan 2027. Grounding for Gemini 3+ on paid: 5,000 free a month, then $14 per 1,000. — [Gemini API pricing](https://aistudio.google.com/docs/pricing)
- **Cloudflare** gpt-oss-120b $0.35 / $0.75; glm-5.3-flash $0.15 / $0.50 (paid plan required). — [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
- **Mistral** Large: $0.5 / $1.5, the only API price example on the pricing page; batch is 50% off. — [Mistral pricing](https://mistral.ai/pricing)
- **xAI** grok-4.3 $1.25 / $2.50. — [xAI models](https://docs.x.ai/docs/models)

Per-report cost math (400k in, 40k out):

| Option | Input cost | Output cost | Per report |
|---|---|---|---|
| Z.ai GLM-4.7-Flash (free) | 0 | 0 | **$0.000** |
| Z.ai GLM-4.6V-FlashX | 0.4x0.04 = 0.016 | 0.04x0.40 = 0.016 | **$0.032** (vision model; text quality unverified) |
| DeepSeek flash, off-peak, 75% cache hits | 0.1x0.15 + 0.3x0.003 = 0.0159 | 0.04x0.60 = 0.024 | **$0.040** |
| Groq gpt-oss-20b | 0.4x0.075 = 0.030 | 0.04x0.30 = 0.012 | **$0.042** |
| Z.ai GLM-4.7-FlashX | 0.4x0.07 = 0.028 | 0.04x0.40 = 0.016 | **$0.044** |
| Z.ai GLM-4-32B-0414-128K | 0.4x0.10 = 0.040 | 0.04x0.10 = 0.004 | **$0.044** |
| DeepSeek flash, off-peak, 50% cache hits | 0.2x0.15 + 0.2x0.003 = 0.0306 | 0.024 | **$0.055** |
| Gemini 2.5 Flash-Lite (deprecated) | 0.4x0.10 = 0.040 | 0.04x0.40 = 0.016 | $0.056 |
| Together Qwen3.8 Flash | 0.060 | 0.0188 | $0.079 |
| Z.ai / Together / Cloudflare GLM-5.3-Flash | 0.060 | 0.020 | $0.080 |
| DeepSeek flash, off-peak, no cache | 0.060 | 0.024 | $0.084 |
| Groq / Together gpt-oss-120b | 0.060 | 0.024 | $0.084 |
| DeepSeek flash, peak, no cache | 0.120 | 0.048 | $0.168 |
| Gemini 3.1 Flash-Lite | 0.100 | 0.060 | $0.160 |
| Cloudflare gpt-oss-120b | 0.140 | 0.030 | $0.170 |
| Gemini 3.5 Flash-Lite | 0.120 | 0.100 | $0.220 |
| Mistral Large ($0.5 / $1.5) | 0.200 | 0.060 | $0.260 |
| DeepSeek v4-pro, off-peak | 0.264 | 0.079 | $0.343 |
| Gemini 3.8 Flash (intro price) | 0.300 | 0.150 | $0.450 (doubles to $0.90 in Jan 2027) |
| Groq qwen3.8-27b | 0.320 | 0.160 | $0.480 |
| xAI grok-4.3 | 0.500 | 0.100 | $0.600 |

Adding one web search per report: Z.ai +$0.01; Gemini paid grounding is free up to 5,000 searches a month.

### Inferences
- **DeepSeek flash** is the strongest model in the near-free price band. It has 1M context, native JSON output and a concurrency limit of 2,500, and it gets cheaper still if Tearsheet keeps a stable prompt prefix (system prompt plus schema) so that repeated 10-K text hits the cache. Scheduling reports off-peak halves the price.
- **Groq gpt-oss-20b** is the cheapest option with strict JSON-schema enforcement, but it's a 20B model. gpt-oss-120b at $0.084 is the quality step up.
- Gemini 2.5 Flash-Lite at $0.056 is a dead end after 1 Dec 2026 and its 18 Sep access restriction.

### Gaps
- Cache-hit rates for Tearsheet's real prompts are unknown, so the 50% and 75% DeepSeek rows are illustrative.
- Cerebras and SambaNova paid per-token prices weren't retrieved. Mistral's per-model API prices for Small 4, Large 4 and the hosted GLM/DeepSeek models aren't on its pricing page. Cohere Command A pricing wasn't retrieved.
- Quality comparisons between these models on SEC-filing extraction weren't researched.

## How many full reports per day does each free tier allow (40 calls; TPM vs 25k-token inputs x5 in parallel)?

### Takeaway
By its limits, only the Gemini Flash-Lite free tier (~12 a day, unconfirmed), NVIDIA build (RPM-bound, roughly dozens a day, trial terms), OpenRouter :free after $10 (25 a day) and possibly Mistral free mode (if the old 1B-tokens-a-month figure still holds) support more than about one report a day. Groq, Cerebras, SambaNova, Cohere, Cloudflare and Alibaba each allow roughly one report a day or less, or fail on TPM for 10-K-sized inputs.

### Cited Findings
Limits are taken from the sources cited in the first section; the arithmetic is mine.

| Provider / model | Limits | Reports a day (40 calls, 440k tokens) | 25k x 5 in parallel? | Source |
|---|---|---|---|---|
| Gemini 3.5/3.1 Flash-Lite free | 15 RPM, 250K TPM, 500 RPD (third-party) | 500/40 = **12.5** | Yes (125K < 250K); 60k x 5 = 300K, no | [imisofts (third-party)](https://imisofts.com/blog/gemini-api-free-tier-limits/) |
| Gemini 3.8 / 3.6 / 3 Flash free | 5 RPM, 250K TPM, 20 RPD (third-party) | 20/40 = **0.5** | Yes on TPM; 5 RPM serialises calls | [imisofts (third-party)](https://imisofts.com/blog/gemini-api-free-tier-limits/); [Google forum](https://discuss.ai.google.dev/t/gemini-3-8-flash-free-tier-20-rpd-is-too-limited-for-practical-evaluation/180609) |
| OpenRouter :free (under $10 bought) | 20 RPM, 50 RPD | 50/40 = **1.25** | Depends on the upstream model | [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits) |
| OpenRouter :free ($10+ bought) | 20 RPM, 1,000 RPD | 1,000/40 = **25** | Depends on the upstream model | [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits) |
| NVIDIA build (trial) | ~40 RPM account-wide (community); no published daily cap | Not capped by RPD; 40 calls in about 1 minute | TPM unpublished | [NVIDIA forum](https://forums.developer.nvidia.com/t/is-nim-free/369368) |
| Groq gpt-oss-120b free (probable) | 30 RPM, 1K RPD, 8K TPM, 200K TPD | Requests allow 25, but TPD gives 200K/440K = **0.45** | **No**: a single 25k call exceeds 8K TPM | [Groq rate limits](https://console.groq.com/docs/rate-limits) |
| Cerebras trial ($5 credit, 30 days) | 5 RPM, 30K uncached TPM, 1M TPD, 64-65k context on free | 1M/440K = **2.3** by tokens (while credit lasts) | **No**: only one 25k call per minute fits in 30K uncached TPM | [Cerebras rate limits](https://inference-docs.cerebras.ai/support/rate-limits) |
| SambaNova free (unconfirmed) | 20 RPM, 20 RPD, 200K TPD per model | 20/40 = **0.5** per model | Daily caps make it moot | [eesel (third-party)](https://eesel.ai/blog/sambanova-cloud-pricing) |
| Cohere trial | 20 RPM, 1,000 calls a month | 1,000/40 = **25 a month** (about 0.8 a day) | Not checked (TPM not published) | [Cohere rate limits](https://docs.cohere.com/docs/rate-limits) |
| Cloudflare Workers AI gpt-oss-120b | 10,000 neurons a day; 400k x 31,818/1M + 40k x 68,182/1M = 15,454 neurons per report | 10,000/15,454 = **0.65** | n/a | [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) |
| Alibaba Model Studio | 1M tokens per eligible model, one-off, 90 days | 1M/440K = **about 2.3 reports per model, ever** | n/a | [Model Studio free quota](https://www.alibabacloud.com/help/en/model-studio/new-free-quota) |
| Z.ai GLM-4.7-Flash | Free; limits unpublished | Unknown | Context 200K fits the 60k worst case | [Z.ai pricing](https://docs.z.ai/guides/overview/pricing) |
| Mistral free mode | Unpublished; old third-party figure: 1 RPS, 500K TPM, 1B tokens a month | If true: 1B/440K = about 2,270 a month | If true: yes on TPM; 1 RPS limits bursts | [Mistral help](https://help.mistral.ai/en/articles/698531-why-am-i-hitting-api-rate-limits-and-how-do-i-increase-them); [free-llm-api-resources (third-party)](https://mintlify.com/cheahjs/free-llm-api-resources/providers/free/mistral-plateforme) |
| Vertex express (90 days) | 3.x preview models "Dynamic"; 2.5 models 10 RPM; RPD not stated | Unknown | Unknown | [Vertex express mode](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/start/express-mode/overview) |
| Hugging Face free account | No monthly credits | **0** (purchase needed) | n/a | [HF pricing](https://huggingface.co/docs/inference-providers/pricing) |
| GitHub Models | Retired 30 Jul 2026 | **0** | n/a | [GitHub Models docs](https://docs.github.com/en/github-models/use-github-models/prototyping-with-ai-models) |

### Inferences
- A realistic all-free setup: Gemini Flash-Lite as the primary (~12 a day), with 3.8 Flash for a handful of synthesis calls. When Gemini quota runs out, fall back to Z.ai GLM-4.7-Flash or NVIDIA build. OpenRouter :free is a third fallback if the user has bought $10 once. The one web-search call per report has no free first-party source on Gemini 3.x after 1 Dec 2026. Options: Z.ai web search ($0.01), Gemini paid grounding (5,000 free a month once billing is enabled), or a non-LLM news API.
- Mixing Gemini models helps on paper: Flash-Lite's 500 RPD and 3.8 Flash's 20 RPD are separate per-model buckets, if per-model buckets work as the snapshot implies.
- Tearsheet should budget TPM, not just RPM: cap parallelism so that concurrent input tokens stay under the provider's TPM (for example, under 250K on Gemini free means at most 4 parallel 60k calls).

### Gaps
- NVIDIA and Z.ai TPM and daily caps, Mistral free-mode figures, and Vertex express RPD are all unpublished. Testing with a real key would be needed, which was out of scope (no sign-ups).
- Whether Gemini free-tier limits differ by project age or verification status: the rate-limits page says some projects need verification, without details.
