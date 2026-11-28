# JARVIS (bras-droit): a local-first personal agent for the home and the homelab

*[Version française (principale)](README.md)*

> **In short**
> - **What it does**: it reads and controls the house (Home Assistant), watches the homelab (Proxmox) and takes
>   initiatives within budgets (morning briefing, alerts).
> - **Where it runs**: entirely at home, `gpt-oss:20b` on a 16 GB consumer graphics card; nothing is exposed to the
>   Internet.
> - **The rule**: the agent prepares, a human validates; acting on the house needs a button, the model's risky tools
>   are turned off.
> - **What is measured**: prompt processing, generation, real agent turns and a real coding test.
> - **What an RTX 5080 would change**: faster answers and real-time voice; not better code.

**Contents**: [What it does](#what-it-does) · [Why local](#why-it-is-a-local-agent) · [Architecture](#architecture) ·
[Provenance](#provenance-what-comes-from-where) · [Technical choices](#technical-choices-worth-a-look) ·
[Found and fixed](#found-and-fixed-the-models-terminal) · [Hardware and measurements](#hardware) ·
[RTX 5080](#what-an-rtx-5080-16-gb-would-change) · [Quick try](#quick-try) · [Installation](#installation) ·
[Tests](#tests) · [What comes next](#what-comes-next) · [Known limits](#known-limits) · [Licence](#licence)

**The need.** Running a homelab and Home Assistant means spending a lot of time checking that everything
is up, noticing what stopped, and controlling the house from several interfaces. JARVIS gives one
assistant that knows the state of the house and the servers, warns when something breaks, and prepares
actions without carrying them out on its own. It runs locally because it sees the whole home network:
that data has no reason to go to a model provider.

**Reusable** by anyone with a homelab and Home Assistant: addresses, accounts and initiatives are
declared in configuration.

JARVIS is a personal assistant that runs **entirely on hardware at home**: a Proxmox server hosts the
agent, and a desktop tower with a consumer GPU runs the language model. It answers through a web app
(installable as a PWA) and Telegram, watches the homelab, reads and controls Home Assistant, and takes
**proactive initiatives** (morning briefing, alerts) under explicit budgets.

The rule behind every design choice: **the agent prepares, a human validates**. Reading is free,
acting on the house needs an explicit approval, and nothing is exposed to the Internet.

<p align="center"><img src="docs/captures/interface.jpg" alt="The JARVIS web app" width="900"></p>
<p align="center"><em>The web app: JARVIS reads the shutter's state from Home Assistant; notifications on the left, the conversation on the right (in French).</em></p>

---

## What it does

| Capability | How | LLM? |
|---|---|---|
| Chat (web app and Telegram) | [Hermes Agent](https://github.com/NousResearch/hermes-agent) sessions, persistent memory, skills | yes, local |
| Home: read the state of the house | Home Assistant through MCP (`GetLiveContext`) | yes, local |
| Home: act (shutter, lights, climate) | Home Assistant MCP actions, **each one approved by a human**, with a button, from Telegram only; not available from the web app (see "Known limits") | yes, local |
| On-demand homelab inventory | **suspended**: the `homelab-inventory` skill went through the terminal, now disabled (see "Found and fixed") | — |
| Alert: a container stopped | every 5 min, deterministic, one alert per incident and a recovery message | no |
| Alert: backup too old | every hour, from the vzdump task history | no |
| Morning briefing | weekdays 10:00, homelab state collected in Python (Proxmox API, read-only `PVEAuditor` token), budget-capped; short fallback when the model is offline | yes, local |
| Push notifications | self-hosted ntfy, write-only tokens per topic, sent by the initiatives; sending decided by the model (`notifier` skill) is suspended | no |
| Document Q&A on a sandboxed corpus | secret scan, redacted copy, local semantic index, scored benchmark | yes, local |

<p align="center"><img src="docs/captures/validation-telegram.png" alt="Approval request on Telegram, with its buttons" width="420"></p>
<p align="center"><em>An action on the house waits for approval: Hermes asks for it on Telegram, with buttons.</em></p>
<!-- TO DO if it exists: docs/captures/action-reussie-telegram.png next to it (an action actually run after approval). -->

---

## Why it is a *local* agent

- **The model runs at home.** `gpt-oss:20b` served by Ollama on the tower's GPU (AMD RX 9060 XT,
  16 GB, ROCm backend according to Ollama's log): about 11.7 GB of VRAM plus 1.5 GB of RAM with a 128K context. Fallback model:
  `qwen3.5`. The comparison that led to this choice is in
  [`docs/model-compare-2026-09-22.md`](docs/model-compare-2026-09-22.md).
- **Embeddings run at home too**: `qwen3-embedding:0.6b` on the tower's CPU (the GPU is busy with the
  chat model), pure-Python cosine search, no vector database.
- **What stays at home, what goes out.** The model, the agent's memory and the data (conversations,
  state of the house and of the homelab) stay on the local network. Only two flows carry content to
  the Internet: **Telegram**, whose messages go through its servers, and the agent's **web search**.
  The web app works without them.
- **Tailscale**, which provides access from outside, exchanges connection metadata with its
  coordination servers; the traffic itself stays end-to-end encrypted.
- **Tolerant of the tower being off.** The agent says so immediately, the briefing degrades to a
  deterministic report, and the alerts keep working (they use no LLM).

  <table><tr>
  <td width="50%"><img src="docs/captures/briefing-telegram-2026-11-28.png" alt="Briefing written by the model"></td>
  <td width="50%"><img src="docs/captures/briefing-telegram-2026-11-27.png" alt="Fallback briefing, model offline"></td>
  </tr><tr>
  <td><em>Briefing written by the model (in French).</em></td>
  <td><em>Fallback, model offline: the containers' state, with no model.</em></td>
  </tr></table>

- **Cost is measured in tokens, calls and seconds**, not dollars: every LLM turn of an initiative has
  a hard budget (`max_tokens`, `max_api_calls`, `max_duration_s`) and the run is stopped, between
  two model calls, as soon as it exceeds it.

---

## Architecture

```mermaid
flowchart LR
    subgraph Clients
        PWA["Phone / PC<br/>web app (PWA)"]
        TG["Telegram app"]
    end

    subgraph Internet["Internet (the only outbound flows that carry content)"]
        TGS["Telegram servers"]
        WEB["Web search"]
    end

    subgraph Edge["Container: Tailscale gateway"]
        TS["tailscale serve<br/>HTTPS, tailnet only"]
    end

    subgraph Agent["Container: agent (Debian 12, unprivileged, nftables: inbound default-deny)"]
        UI["bras-droit-web<br/>UI + WebSocket bridge"]
        HERMES["Hermes Agent<br/>Sessions API on 127.0.0.1<br/>memory, skills, Telegram"]
        TERM["Hermes terminal<br/>disabled"]
        INIT["initiatives<br/>APScheduler, budgets,<br/>autonomy cap, SQLite"]
        PROXY["MCP-only proxy<br/>holds the HA token"]
    end

    subgraph Home
        HA["Home Assistant<br/>MCP server"]
        PVE["Proxmox API<br/>read-only token"]
        NTFY["ntfy<br/>(self-hosted)"]
    end

    subgraph Tower["Desktop tower (GPU)"]
        OLLAMA["Ollama<br/>gpt-oss:20b, qwen3-embedding"]
        SB["sandbox folder<br/>(restricted Windows account)"]
    end

    PWA --> TS --> UI
    TG <--> TGS <--> HERMES
    HERMES -- "web search" --> WEB
    HERMES -. "terminal tool, off" .-> TERM
    UI -- "SSE ⇄ WebSocket" --> HERMES
    INIT -- "1 session per run" --> HERMES
    INIT -- "notifications, approvals" --> UI
    INIT --> NTFY
    INIT --> PVE
    HERMES -- "OpenAI-compatible API" --> OLLAMA
    HERMES -- "MCP" --> PROXY --> HA
    INIT -- "SSH, writes only in sandbox" --> SB
```

Three services run under one unprivileged account (`agent`) in a dedicated container, each as a
systemd unit (examples in [`config/`](config)):

- **`hermes-gateway`**: Hermes Agent, the "brain". Its HTTP API listens on loopback only; the web
  bridge and the initiatives are its only clients.
- **`initiatives`**: the proactive layer ([`initiatives/`](initiatives)). Each initiative is declared
  in YAML with a trigger, an autonomy level and a budget; runs are logged in SQLite with their status
  (`ok | refused | over_budget | error | stopped`), tokens, calls and duration.
- **`bras-droit-web`**: a trimmed fork of jarvis-OS's web front, rewired to Hermes's Sessions API
  (chat, notifications and Yes/No approvals over WebSocket, token login with an httpOnly cookie,
  rate limiting). The code lives in a **separate AGPL repository**, **[bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui)**;
  `bras-droit-web` is the name of the service that runs it.

---

## Provenance: what comes from where

| Part | Origin | Licence | In this repository? |
|---|---|---|---|
| Agent runtime (sessions, memory, tool calls, Telegram) | [Hermes Agent](https://github.com/NousResearch/hermes-agent), Nous Research | MIT | no: installed and **configured** (`config/hermes-gateway.service.example`, `config/SOUL.md.example`) |
| Web front | [jarvis-OS](https://github.com/Grominet95/jarvis-OS), forked and trimmed | AGPL-3.0 | no: separate repository [bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui) (service `bras-droit-web`) |
| Skills `web-researcher`, `youtube-analyzer` (suspended), `bambulab-printer`, `fusion360` | [jarvis-skills](https://github.com/Grominet95/jarvis-skills), ported to the Hermes skill format by `tools/port_skill.py` | MIT, © 2026 Barth ([`skills/LICENSE-jarvis-skills-MIT`](skills/LICENSE-jarvis-skills-MIT)) | yes, `skills/` |
| **Everything else** | written for this project | **AGPL-3.0** | yes |

Written for this project:

- `initiatives/`: scheduler, budget enforcement (before, during and after each run), autonomy cap
  hard-coded at 1, SQLite run log, notification queue and approvals, Telegram/ntfy routing with
  fallback, the container and backup alerts, the morning briefing, the tower job
  (`tower.py`, `tower_morning.py`), the semantic index (`embed.py`) and the benchmark scorer
  (`bench_score.py`);
- skills `maison` (Home Assistant), `homelab-inventory` (Proxmox), `notifier` (ntfy), the last two
  suspended while the terminal is off;
- `tools/port_skill.py` (jarvis-skills → Hermes), the scripts that set up the restricted account on
  the tower (`tools/tour/`), the host backup script (`tools/host/`);
- benchmarks of the Sessions API and of local models (`bench/`, `docs/model-compare-*.md`);
- the systemd units, the nftables rules, the MCP-only proxy (`config/*.example`);
- in [bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui): the Hermes client, the WebSocket hub, authentication, guards,
  PWA and their tests.

---

## Technical choices worth a look

- **Human in the loop, by construction.** Initiatives cannot exceed autonomy 1
  (`initiatives/models.py`, independent of the YAML). Home Assistant actions go through a separate
  MCP server that Hermes treats as untrusted, so each call needs an explicit approval.
- **Least privilege.** Proxmox token with the auditor role only; a write-only ntfy token
  per topic; the HA token is held by the local proxy, in a file the agent account cannot read; the
  tower is reached with a dedicated Windows account whose writes are refused outside one sandbox
  folder (checked in code *and* by Windows ACLs).
- **Documents read by the agent: a redacted copy.** Before the agent reads a document corpus, a
  deterministic scan replaces every secret-looking value in a *copy* of the corpus; the model only
  reads that copy.
- **"Phantom memory" guard.** Local models sometimes claim "I've noted that" without calling the
  memory tool; the bridge detects the wording and flags it in the UI (`engine/guards.py` in [bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui)).
- **Model offline.** Health check of the model before each turn, immediate "model offline"
  answer, degraded briefing, LLM-free alerts.
- **Network.** Container firewall in inbound default-deny, the UI reachable only through the HTTPS gateway of
  the tailnet, the Hermes API on loopback, no SSH server in the agent container.

The design notes are in [`docs/`](docs): current decisions
([`docs/decisions.md`](docs/decisions.md)), measurements, model comparison, skill porting report. The
September log (bridge plan, results per phase) is in [`docs/historique/`](docs/historique).

### Found and fixed: the model's terminal

In November 2026, a security audit showed that **Hermes's terminal could reach local services without
going through the approvals**, and read the secrets of the account it runs as. Hermes, in its version
0.21.4, can only ask for approval on commands it considers dangerous, not on every command. Until the
module core is in place, the tools that allowed this are therefore **disabled**:

| Tools turned off | Why |
|---|---|
| terminal, code execution, browser, computer control | bypassing the approvals and access to secrets |
| files (read, write, patch, search) | access to secrets, and writing configuration files |
| text-to-speech | Edge TTS, the default tool, is an online service |
| image analysis | provider not verified |

What remains: chat, web search and page reading (which refuse local addresses), memory, skills, Home
Assistant through MCP (actions approved on Telegram) and all the initiatives. The `homelab-inventory`, `notifier` and
`youtube-analyzer` skills are suspended. The homelab state stays in the briefing and the alerts,
collected in Python. The four secrets written in clear in the history of an old session have all been renewed or
revoked: they are now worthless.

At first, turning the tools off only applied to new sessions: Hermes 0.21.4 restored the frozen tools of a resumed
session. This is fixed here by resetting the sessions, and in recent Hermes versions (since 0.21.6).

Home Assistant actions from the web app: the instruction in the prompt was not enough, the model called the tool
anyway (Hermes refused it outright); the configuration now prevents it.

<table><tr>
<td width="30%"><img src="docs/captures/validation-refusee-chat.png" alt="Before the fix: typed approval refused"></td>
<td width="70%"><img src="docs/captures/interface-apres-correctif.jpg" alt="After the fix: JARVIS points to Telegram"></td>
</tr><tr>
<td><em>Before: an approval typed in the chat is not enough, the action stays refused.</em></td>
<td><em>After: from the web app, JARVIS no longer has the action tools and points to the Telegram button (in French).</em></td>
</tr></table>

**Next step (in progress): modules.** Each capability becomes a module that declares in a manifest
its tools, its permissions and the secrets it needs; a small core runs them, exposes them to the
agent as MCP tools, and asks for the human confirmation of sensitive actions itself, out of the
agent's reach.

---

## Hardware

| Machine | Role | Specs |
|---|---|---|
| Proxmox host | hosts the agent container, Home Assistant, ntfy, the Tailscale gateway | Dell OptiPlex 3050 Micro, 7th-gen Intel Core i3, 16 GB RAM, 1 TB NVMe |
| Agent container (CT 109) | Hermes, initiatives, web UI | Debian 12, unprivileged, 2 vCPU, 3 GB RAM |
| Desktop tower | Ollama: chat model on the GPU, embeddings on the CPU | AMD Ryzen 5 7500F, 32 GB DDR5-6000, AMD Radeon RX 9060 XT 16 GB, Windows; Ollama 0.40.11 on ROCm (`rocm_v7_1` library, `gfx1200`) |

The split is deliberate: the small, always-on server carries everything that must stay available
(alerts, notification queue, UI); the tower only computes the model, and everything degrades
gracefully when it is off.

### Measured on this hardware

Measured on 26 November 2026, **before the tools were turned off** (see "Found and fixed"): Hermes's
instructions have been shorter since. Measured with Ollama's API (`prompt_eval_count`, `prompt_eval_duration`,
`eval_count`, `eval_duration`) on a warm `gpt-oss:20b`, 128K context. The benchmark does not send Hermes's real instructions but a text of the same size (the
skills and some notes of this repository: 13,906 tokens), and makes every session unique to measure the worst case,
with no cache. Details and script: [`docs/mesures-ollama-2026-11-26.md`](docs/mesures-ollama-2026-11-26.md),
[`bench/mesure_ollama.py`](bench/mesure_ollama.py).

| Phase | Measured throughput | What it costs |
|---|---|---|
| Prompt processing (Hermes's instructions and tools on the first call of a real turn, question included: 13,636 tokens on 26 November, **9,252 since the tools were turned off**) | **about 1,350 tokens/s** | **about 10 s** when everything must be read; 0.1 s when the prefix is cached |
| Generation, with 14,000 tokens of context | **about 33 tokens/s** | 400 tokens in about 12 s |
| Generation, with a short context | about 61 tokens/s | |
| Model load (after 5 minutes without a request, `OLLAMA_KEEP_ALIVE`) | | about 15 s |

**The cache survives from one session to the next** as long as the model stays loaded: Hermes's instructions are the
same for every session, and Ollama reuses the prefix it has already computed. On the first call of the no-tool
question below, 13,144 of the 13,636 tokens came from the cache. The 10 s are therefore only paid after a model load,
on top of the 15 s of the load itself. And the model unloads after 5 minutes without a request, even in the middle of
a session: in the satellite test, almost 9 minutes separated two turns, and the second one read its whole prompt again.
These 5 minutes are a choice: the tower is also used for gaming, and a loaded model holds 11.7 GB of VRAM.

**Since the tools were turned off** (measured on 28 November: same no-tool question, a single call, disposable
session, Ollama server log), the first call has **9,252 tokens**, read in **6.5 s** right after a model load,
instead of about 10 s.

**Real JARVIS turns**, measured on 2026-11-26 through Hermes's Sessions API (disposable sessions,
read-only scenarios): every stream event timestamped, session counters read every 0.5 s (script: [`bench/mesure_tour.py`](bench/mesure_tour.py)).

| Turn | Duration | In tools | In the model | Model calls | Tokens read (new / cached) | Tokens generated |
|---|---|---|---|---|---|---|
| Question, no tool | 35 s | 0 | 35 s | 1 | 492 / 13,144 | 1,122 |
| Web search (2 searches) | 278 s | 2.9 s | 275 s, of which 52 s of compute for this turn | 3 | 6,649 / 39,427 | 1,381 |

- **Prompt processing**: the instructions were cached from the first call, carried over from the
  previous session; the new tokens to read (492 and 6,649) account for less than 5 s at the measured
  rate.
- **Without tools, it is all generation**: 1,122 tokens at about 33 tokens/s make the 35 s. The visible
  answer is only about 450 characters: most generated tokens are the model's reasoning, which is not
  shown.
- **With web search, the turn itself took about 55 s**: 2.9 s of tools and 52 s of GPU compute for its
  3 calls. The tower's Ollama server log, read back over the measurement period, explains the rest. The
  GPU computed without a break during the 278 s, **about 225 s of it for four calls that do not belong to
  the measured session**: their prompts (22,000 to 27,000 tokens) are larger than that session, and the
  first one continues the conversation of the previous, longer session. They are most likely the
  background work Hermes starts after a turn (title, review of the session). Ollama serves one request
  at a time (`OLLAMA_NUM_PARALLEL=1`): the measured turn's calls were waiting in the queue.
- **The hypothesis that auxiliary calls reload the model is wrong**: a single load over the whole series
  of measurements, and the same context size (131,072 tokens) for every call. A short auxiliary call
  (343 tokens) did evict the cached prefix, but Ollama restored it from a checkpoint on the next call.

So the waiting comes from the model, not from the tools: generation, and Hermes's background work keeping
the GPU busy right after a long turn. The next question waits until it is done. The first lever is therefore
software, before hardware: limit that background work, or hand it to a small model.

### What an RTX 5080 (16 GB) would change

The RTX 5080 has **the same amount of VRAM** as the RX 9060 XT: the point is not to run bigger models. The same models
would fit, the same way: measured on the tower, a model larger than 16 GB (`qwen3:32b`) drops to 2.3 tokens/s
([`docs/mesures-ollama-2026-11-26.md`](docs/mesures-ollama-2026-11-26.md)). The two phases measured above do not depend on the same thing:

- **prompt processing depends on compute**: it sets the 10 s of full reading after a model load, and the cost of every
  new document or tool result to read;
- **generation depends on memory bandwidth**: every token requires reading the model's active weights and the context
  from VRAM again (hence 33 tokens/s with a long context against 61 with a short one). The RTX 5080 offers about
  960 GB/s, against about 320 GB/s for the RX 9060 XT.

On top of that comes **the CUDA ecosystem**, the primary target of most inference tools and voice components.

What it would unlock, concretely:

- **a real-time voice pipeline** (wake word, speech recognition, answer, speech synthesis), already a stated goal and
  not implemented today: voice needs the answer to start quickly (prompt processing) and to be written faster than it
  is listened to (generation);
- **high reasoning effort in everyday chat**, since generating the reasoning tokens is mostly what makes people wait:
  35 s for a simple question, measured above;
- **more frequent or richer initiatives** within the same time budgets (the briefing has 120 s today, load included);
- **longer documents** for the tower job, where every chunk is a new prompt to read;
- **running the model benchmarks more often**: comparing two models currently takes a morning of the tower.

**A real test** ([`docs/test-code-satellite-2026-11-28.md`](docs/test-code-satellite-2026-11-28.md)): two attempts at
changing the web app's sphere, about 6 min each, with no working code. The card would shorten every attempt, without
making the code better. The lesson: without execution, the agent cannot check its code. A lead for the module core,
not a promise: an isolated execution sandbox, with no secrets and no network.

How many times faster, I have not measured, and I do not claim it: the first thing to do with the card would be to run
`bench/mesure_ollama.py` again.

---

## Quick try

The minimum to chat with JARVIS in the web app:

1. **Ollama** with `gpt-oss:20b`, on a machine whose GPU has 16 GB of VRAM. Another model works if it
   advertises a context of at least 64K, the minimum Hermes requires.
2. **Hermes Agent**, with its API server enabled on loopback and its model pointed at Ollama (step 2 of
   the installation below).
3. **The web app** [bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui): `pip install -e .`, two
   required variables (`WEB_AUTH_TOKEN`, `API_SERVER_KEY`), see its README.

Everything else is optional: the initiatives (alerts, briefing), Home Assistant, Proxmox, ntfy, Telegram and the
tower job. **Telegram is not required**: chat, notifications and initiative approvals also go through the web
app. Home Assistant actions, however, can only be approved from Telegram; the web app has no access to
them. Without Telegram, do not connect the actions MCP server.

---

## Installation

**Tested versions**: Debian 12, Python 3.11, Hermes Agent 0.21.4, Ollama 0.40.11, `gpt-oss:20b`.

Prerequisites: a Debian 12 machine or container for the agent, Python 3.11, an Ollama server with
`gpt-oss:20b` (and `qwen3-embedding:0.6b` for the document index); optionally a Telegram bot, Home
Assistant (with its MCP server), Proxmox and ntfy.

1. **Account.** Create an unprivileged user `agent`; everything below runs under it, except the
   `apt` and `systemctl` commands and the skills copy (step 6), which run as root.
2. **Hermes Agent.** Install it following its [official documentation](https://github.com/NousResearch/hermes-agent),
   point its model at your Ollama server (`model.provider: custom`, `model.base_url: http://<ollama>:11434/v1`,
   `model.default: gpt-oss:20b`), enable its API server on loopback, and use
   [`config/SOUL.md.example`](config/SOUL.md.example) as a starting point for its persona. **Restrict its
   tools** with `agent.disabled_toolsets`, the list used on the CT: `cronjob`, `homeassistant`,
   `terminal`, `code_execution`, `browser`, `browser-use`, `computer_use`, `file`, `tts`, `vision`
   (why: see "Found and fixed"). The block to merge into `~/.hermes/config.yaml` is in
   [`config/hermes-config.yaml.example`](config/hermes-config.yaml.example).
3. **Secrets.** Copy [`.env.example`](.env.example) to `/home/agent/.env`, `chmod 600`, and fill it in.
   It is never versioned (`.gitignore`).
4. **This repository and its dependencies.** The `initiatives` unit runs the code from `/home/agent`,
   so it must be reachable as `/home/agent/initiatives`.

   ```bash
   git clone https://github.com/Yannix-techk/bras-droit.git /home/agent/bras-droit
   ```

   ```bash
   ln -s /home/agent/bras-droit/initiatives /home/agent/initiatives
   ```

   The only third-party dependencies are `apscheduler` (3.x) and `pyyaml`. On Debian 12, use the system
   packages, since Debian's Python refuses `pip install` outside a virtual environment:

   ```bash
   apt install python3-apscheduler python3-yaml
   ```

   Elsewhere: `pip install -r requirements.txt` in a virtual environment.
5. **Initiatives.** `cp initiatives/config.yaml.example initiatives/config.yaml` and adapt the
   triggers. The addresses and the values specific to the installation go in `/home/agent/.env`
   (`PROXMOX_API_URL`, `OLLAMA_URL`, `TOWER_SSH`, `WEB_UI_URL`, `TOWER_READ_DIR`, `OWNER_NAME`, with example
   values in `.env.example`); none is written in the code.
6. **Skills.** As root, copy them to `/home/agent/skills-bras-droit` (the `notifier` skill expects its
   script there), owned by `root` and read-only for `agent`, as on the CT: the model must be able to read
   them, not change them (its `skill_manage` tool also writes to external folders). Add that folder to
   `skills.external_dirs` in Hermes's configuration (same example file as in step 2), then check with
   `hermes skills list`:

   ```bash
   mkdir -p /home/agent/skills-bras-droit && cp -r /home/agent/bras-droit/skills/* /home/agent/skills-bras-droit/
   ```

   ```bash
   chown -R root:root /home/agent/skills-bras-droit && chmod -R u=rwX,go=rX /home/agent/skills-bras-droit
   ```
7. **Services.** As root, copy `config/hermes-gateway.service.example` and
   `config/initiatives.service.example` to `/etc/systemd/system/` without the `.example`, adapt the
   paths if needed, then `systemctl daemon-reload` and `systemctl enable --now hermes-gateway initiatives`. Optional: the nftables rules
   and the MCP-only proxy for Home Assistant, also in `config/`.

All addresses, names and paths in this repository are **examples** (`192.168.50.0/24`,
`passerelle.exemple.ts.net`, user `Sam`): replace them with yours.

---

## Tests

The tests only use Python's standard library (3.11 or later). From the root of the clone, on Linux,
with nothing to install:

```bash
python3 -m initiatives.tests.run_all
```

On Windows, Python has no time zone database: the `tzdata` package provides it (`requirements.txt`
installs it on Windows only). In PowerShell:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m initiatives.tests.run_all
```

The initiatives tests are scripts that print one line per check and end with `VERDICT : PASS`,
`FAIL` or `SKIP`; `run_all` runs them all and sums up. They use a temporary database
(`initiatives/tests/_isolate.py`) and simulate Proxmox, Telegram, ntfy, Hermes, Ollama, the tower and
the clock. On a fresh clone, with nothing configured: **5 passed, 2 skipped, 0 failed**.

| Test | Covers |
|---|---|
| `test_notify` (8 checks) | notification queue, copy to Telegram (kept in the queue even if Telegram fails), approvals and their expiry, purge |
| `test_ntfy` (8 checks) | message format (no Markdown, token as Bearer), routing per initiative (ntfy topic or Telegram), fallback to Telegram when ntfy is down |
| `test_ct_alert_simulated` (4 steps) | stop detected, no duplicate alert, recovery closes the incident, nothing to do afterwards |
| `test_backup_freshness` (7 checks) | stale or missing backup, no duplicate, recovery, alert after three unreadable histories |
| `test_tower_morning` (24 checks) | the whole tower job: secrets masked in the copy, files never read or excluded, nothing written outside the sandbox, benchmark hidden during the run then restored, scores, retries while the tower is off then gives up, clean stop when Ollama drops, memory change detected, deadline, report readable on Telegram |

**Integration tests.** Two tests need the **real** homelab. Without their variables (in the
environment or in `/home/agent/.env`), they are skipped automatically:

| Test | Needs | Checks |
|---|---|---|
| `test_morning_brief_ollama_down` | `PROXMOX_TOKEN_ID`, `PROXMOX_TOKEN_SECRET` (and `TELEGRAM_BOT_TOKEN` without `--no-send`) | model simulated offline: the fallback briefing goes out with the real container states |
| `test_morning_brief_over_budget` | `API_SERVER_KEY` and a running Hermes | a turn that exceeds its call budget is stopped |

To run them on the agent machine, as `agent`:

```bash
python3 -m initiatives.tests.test_morning_brief_ollama_down --no-send
```

```bash
python3 -m initiatives.tests.test_morning_brief_over_budget --no-send
```

`--no-send` prints the messages instead of sending them to Telegram.

Not covered by automated tests: the skills (checked by hand through Hermes), the systemd units and
the firewall (checked on the machine).

---

## What comes next

What is left to do, with no promised date:

- **Module core**: each capability declares its tools, permissions and secrets; the core asks for confirmations
  itself, showing the target device and the value.
- **Approvals in the web app**: run the turns through Hermes's runs API (`/v1/runs`) to show the request in the same
  Yes/No widget as the initiatives.
- **Reading the state again after an action**: check the device a few seconds later, before reporting the result.
- **A lead, not a promise**: an isolated execution sandbox (no secrets, no network), so the agent can check its code.
- **Local speech synthesis.**
- **Delta Dore shutters through the Tydom integration**: get the commands through again.
- **Update Hermes Agent** (0.21.4 → current version), which fixes the tool freeze.

---

## Known limits

- **Terminal and code execution disabled** until the module core is in place (see "Found and
  fixed"): the `homelab-inventory`, `notifier` and `youtube-analyzer` skills are suspended. The three
  services still share one secrets file under one account; separating them is one of the goals of the
  core.
- Outbound traffic from the agent container is not filtered.
- **Reasoning sometimes shown**: rarely (3 known answers), `gpt-oss` writes its reasoning, in English, in the answer
  text instead of the dedicated field; Ollama then returns it as the answer, and it is shown as is.
- **From the web app, JARVIS has no access to Home Assistant actions** (removed by configuration); it offers them
  on Telegram, the only place where they can be approved. The web app can read the house.
- **The approval request names the tool, not its arguments**: you approve without seeing the target device or the
  value. The module core will have to show the target and the value in the confirmation.
- **On Telegram, Hermes also offers "Session" and "Always"**, and no setting hides them. For these actions, version
  0.21.4 does not seem to remember them, judging by its code, but they must never be used: only "Allow Once" or
  "Deny".
- **JARVIS reports the result returned by Home Assistant, without checking the device's actual state afterwards**:
  on 28/11, it answered "I closed the shutter" while the shutter had not moved. The module core will have to read
  the state again a few seconds after an action.

  <img src="docs/captures/annonce-sans-verification-telegram.png" alt="Action reported without checking" width="420">

  *The action was approved, Home Assistant answered "success", JARVIS reported it, but the shutter did not move (in French).*

- **Delta Dore shutters, through the Tydom integration, no longer respond to Home Assistant commands**, while
  their wall buttons work: to be fixed after the contest.
- **The model can still create or change its own skills and its memory**: this is on purpose, for
  self-improvement. A malicious instruction read on the web could therefore persist there. These
  changes are versioned every day (local git repository of `~/.hermes`, see
  [`config/hermes-git/`](config/hermes-git/)), and an alert on their changes is planned.
- **Results claimed without a tool.** As with phantom memory, a local model can claim a result without
  calling any tool: asked to run `echo test`, it answered `test` while the terminal was off. An
  instruction in `SOUL.md` tells it to say what it cannot do; it fixed that case, with no guarantee, and
  no guard detects it yet.
- The tower must be on for anything that needs the model.
- `fusion360` and `bambulab-printer` are ported but not usable yet (no remote execution tool in
  Hermes for them, see [`docs/skills-porting-report.md`](docs/skills-porting-report.md)).
- Voice is not implemented yet (the target is local speech synthesis).

---

## Built with Claude Code

This project was developed with the help of [Claude Code](https://claude.com/claude-code), Anthropic's coding
assistant: design, code, tests and documentation were written with it, under my direction and with my review. The
commits concerned carry a `Co-Authored-By: Claude` line.

---

## Licence

Copyright (C) 2026 Yannix-techk.

This project is licensed under the **GNU Affero General Public License v3.0** ([`LICENSE`](LICENSE)).
The skills ported from jarvis-skills keep their MIT licence and copyright notice
([`skills/LICENSE-jarvis-skills-MIT`](skills/LICENSE-jarvis-skills-MIT)). Hermes Agent (MIT) is a
dependency and is not redistributed here.
