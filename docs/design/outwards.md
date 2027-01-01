# Outwards: askcat-mcp, the terminal app, `askcat code` (step 4, built ahead of the apps' tools)

What was built on branch `next-4-outwards`, how an outside program signs in today, and what corecat lacks for doing it properly: for
the design step (step 1, `docs/design/tools-and-ask.md`) and corecat's part (step 2). Nothing in corecat was changed.

## 1. Signing in from outside: what corecat has

| Way | What it gives | Fit for a terminal program |
|---|---|---|
| `POST /api/core/login` (+ `/login/code` for two-step) | a **cookie** session (`kind = 'cookie'`): the whole account, its settings, the admin's pages if an admin | as a step only: too wide to keep |
| `/connect` → `POST /api/core/token` (PKCE) | a **token** (`kind = 'token'`, `Authorization: Bearer`), limited to the apps asked for, and `TOKEN_CORE` of the server's own API; 30 days from last use; listed and ended on the account page | **no**: the code goes back only to a *hub* origin the server knows (`hub_origins`) or an app's Chrome extension. A program on the person's computer has no such origin: a loopback `http://127.0.0.1:<port>` would have to be added by the admin, and a port fixed, and the same origin would then be let read the API by CORS |
| askcat's `POST /api/askcat/tokens` (askcat-web's, not in its pages yet) | a token for `askcat` only, client `askcat-cli: <name>`, with the **browser's** provider keys wrapped for it (`keys.holder_of(tok, 't')`) | yes, once askcat-web has a page for it (see 4) |

**What's used now** (`askcat login`): the server's own password sign-in, then askcat's `/tokens` with that session, then
`/api/core/logout` at once. Only the askcat-only token is kept. It works with two-step sign-in, needs nothing new in corecat, and the
token is listed and ended like any other. Its limits:
- the program sees the password (typed in the terminal, sent once to the person's own server, never kept); a password manager or a
  passkey can't be used, and a server signed in through another service later couldn't sign in this way;
- the token carries none of the person's own provider keys: they're opened only in a browser with the vault, and the CLI has no browser;
- a short-lived full session exists for a moment.

## 2. What corecat should have (proposal for step 2): sign-in for programs, device-code style

RFC 8628's device authorization grant, kept as small as corecat's PKCE connect:

1. The program: `POST /api/core/device {client: "askcat-cli on <host>", apps: ["askcat"]}` → `{device_code, user_code: "WDJB-MJHT",
   verification_uri: "<server>/device", interval: 5, expires_in: 600}`. No sign-in, rate-limited like `/login`.
2. The person opens `<server>/device` (the server's own page, its cookie; signs in there first if need be, with passkeys, two-step,
   whatever the page offers), types the code, sees "**askcat-cli on <host>** wants to use **askcat** on your account", says yes.
3. The program polls `POST /api/core/device/token {device_code}` → `authorization_pending` / `slow_down` / `expired_token` /
   `access_denied`, then `{token, user, apps, server}`: the same `auth.new_token` as the hub's (kind `token`, apps-limited, 30 days from
   last use, listed and ended on the account page and the admin's).

Why this and not loopback PKCE: it works over SSH and in containers (no browser on the same machine), needs no `hub_origins` entry and
no CORS, and the person signs in only on the server's own page. A loopback redirect could be added later for desktop convenience.
Strings for `/device`: en + ko, as the server's other pages.

Open with corecat-main: (a) the code's shape and length (8 letters from an unambiguous set, as RFC 8628 §6.1); (b) whether the page
shows the app's own name and icon; (c) whether a plugin may add a step after the yes (askcat would like to wrap the browser's keys for
the new token, as `/tokens` does: a hook `on('token_made', token, request)` with the approving page's request, its `X-Askcat-Secret`).

## 3. What the apps' tools need from outside (for step 1's design, part c)

askcat-mcp loads, at each `tools/list` (cached a minute), `GET /api/askcat/tools` → `{tools: [{name, description, inputSchema,
annotations}]}` (MCP's own shape), and calls one with `POST /api/askcat/tools/call {name, arguments}` → `{content: [{type: "text",
text}], isError}`. The list is empty today; nothing serves `/tools/call` yet. Proposed for step 2/3:
- the list is the corecat registry's tools the **token** may use: its apps (a token for `askcat` only sees none of bibcat's, unless the
  person's approval covered them, see 2's apps), filtered by the account's permissions; names `<app>_<tool>`;
- `readOnlyHint`/`destructiveHint` from the tool's declared kind (read / write / delete);
- a writing tool called from outside goes through askcat's permission modes the same as in a chat: with no page to ask on, the MCP
  client is asked (MCP elicitation, where the client has it) or the call is refused with "allow it on askcat-web" — to decide in step 1;
- results that are files: a link the person's server signs (`/api/<app>/store/<node>/url`), not the bytes.

## 4. Built here

- **Server** (`askcat_server/outside.py`, routes in `plugin.py`), read only, an agent's token or a page's cookie:
  `GET /chats?q=&limit=&offset=` (newest first, `snippet` where the words are, `top`: the rank a new chat takes at the top of the list),
  `GET /chats/{id}` (its turns, oldest first; not one in the trash), `GET /memories` (the words, not the settings; `/memory` stays the
  browser's), `GET /web/search?q=`, `GET /web/page?url=` (the server's SearXNG and reader, as answers use them; public addresses only),
  `GET /tools` (empty: see 3).
- **askcat-mcp** (`apps/mcp`, Python, the official `mcp` SDK 2.x, low-level server so the server's tools can be added with their own
  schemas): stdio and streamable HTTP (127.0.0.1, the SDK's DNS-rebinding guard on). *Why Python:* the repository's server side is
  Python and already has an environment (uv), the official SDK carries both transports and their protocol versions, and the tools are
  thin calls to the server. *Against it:* a person needs Python (uv installs it); a Rust `askcat mcp` inside the terminal app would be one
  file with nothing to install — possible later if that matters more than keeping up with the protocol.
- **`askcat`** (`apps/cli`, Rust; ureq with rustls, serde_json, sha2, rpassword, ctrlc, getrandom): writes a chat as askcat-web does
  (the same `chat`/`place`/`turn` changes to the account's sync, device `askcat-cli`), asks `/chat` with `keep` so the server puts the
  answer among the chats itself, reads the answer by polling `/chat/{run}` (in UTF-16 units, as the web), answers permission cards,
  stops on Ctrl-C. Files go up in 4 MiB blocks to askcat's space (`/store/uploads`), marked askcat's own (`/files/made`).
  ~1.8 MB, release profile, Linux x86-64.
  Since task 44, on a terminal it's a full screen (`src/tui/`): ratatui 0.30 over crossterm 0.29 (both MIT; chosen as the most used and
  kept Rust TUI pair, crossterm working the same on Linux, macOS and Windows terminals and over SSH and tmux), pulldown-cmark (MIT) for
  Markdown, syntect (MIT, its bundled syntaxes, pure-Rust regexes) for code, coloured only with the terminal's 16 colours and no
  background. The screen's state (`tui/app.rs`) never waits on the network: what's to do comes out as actions, done on threads, and
  what came of them goes back in as messages, so it's tested on ratatui's TestBackend. `-c` opens the newest chat, `-r` a picker over
  `/chats` (with each chat's `first` line). `/chats/{id}` gives a chat's `apps`, `reads` and `skills`, sent with each question as the web
  sends them; `/skills/names` lists the skills' names and descriptions to an agent's token (for `/skills`).
  **Task 51 (after 1.0.0-dev.38):** the chat in the terminal went, full screen and plain (`src/tui/`, `src/chat.rs`; ratatui,
  crossterm, pulldown-cmark, syntect, unicode-width and sha2 with it). `askcat` is now a launcher: login, models, and OpenCode
  (`askcat` = `askcat code --with opencode`; `-c` OpenCode's `--continue`, `-r ID` its `--session`). The server's `/chats`,
  `/chats/{id}` and `/skills/names` stay (askcat-mcp reads the first two; nothing else asks `/skills/names` now).
- **`askcat code`**: OpenCode 2's setup (`providers.askcat` with `@opencode/ai/providers/openai-compatible`, `mcp.servers.askcat`)
  in `OPENCODE_CONFIG_CONTENT`, the token in `ASKCAT_TOKEN`, `--standalone`. Tried with OpenCode 2.6.7 (in a cache folder): its model
  list has askcat's models, and `opencode run` was answered by the server's model with askcat-mcp started.

## 5. Step 4, part two (task 33): scopes, device login in askcat, the harnesses

The user's answers to 5 (below, as it was): the tokens page now; askcat-mcp stays in Python; the terminal app stays English only.

**Scopes** (`askcat_server/agents.py`, table `askcat_token_scopes (tid, user_id, scopes)`), chosen when a token is made, as other
services do: `read` always; `change`; `lasting` (can't be undone), only beside `change`. A token with no row (made before) is read only.
They hold back tools, not chats: a chat written by the program is the person's own doing. In a chat asked with a token, `Permits.may`
refuses a tool past the scopes before the mode is asked (the model is told why); `/tools` lists only the tools the scopes allow, and
`/tools/call` refuses others with 403 (an unknown tool: 404; the rest: 501 until the registry comes). Ending a token in Settings deletes
its session, its keys' copies and its scopes, and fires corecat's `signout` for it.

**Device login** in askcat, not corecat, since askcat must wrap the approving browser's keys for the new token (2's (c)); the shape is
2's, ready to move into corecat if it gets one:
- `POST /api/askcat/device {name}` (no sign-in) → `{device_code, user_code: "XXXX-XXXX", expires_in: 600, interval: 3}`. Eight letters
  from 20 consonants (RFC 8628 §6.1). Per address: at most 5 open at once and 20 begun in ten minutes (429).
- Kept in memory, ten minutes; the device code only as its SHA-256. The user code is kept as typed (it must be found by it); an account
  may type 5 wrong ones an hour.
- `POST /device/look {code}` (signed in, a browser's own session) → `{name, ip, agent, at}`: the page shows the name and the address
  that asked before the yes. `POST /device/approve {code, scopes}` makes the token as `/tokens` does (the browser's keys, the scopes
  chosen there); `POST /device/deny {code}`.
- `POST /device/token {device_code}` (no sign-in) → 400 `authorization_pending` / `slow_down` / `expired_token` / `access_denied`, or
  `{token}` once.
- askcat-web: `#device/<code>` opens Settings → Tokens for agents with the code typed in; the terminal prints that link
  (`https://askcat.ghyeok.com`, or `ASKCAT_WEB`). The address shown is what the server saw: behind a proxy on the same machine
  (Tailscale Serve), 127.0.0.1.

**MCP hints**: askcat-mcp's own seven tools carry `readOnlyHint: true, destructiveHint: false`. A tool the server lists keeps the hints it
comes with, unchanged (corecat 1.10's registry sets them from the tool's kind); one with none gets its kind's (read: read only;
change, lasting: destructive); one of no known kind is taken as a change.

**Harnesses** (`apps/cli/src/code.rs`), `askcat code --with opencode|claude|codex`, the default kept in the terminal's config (`harness`):
- Claude Code: `--mcp-config '{"mcpServers":{"askcat":{"type":"stdio","command":…,"args":[…],"env":{"ASKCAT_SERVER":…,
  "ASKCAT_TOKEN":"${ASKCAT_TOKEN}"}}}}'`; Claude Code fills `${ASKCAT_TOKEN}` from its own environment. Tried with Claude Code 2.1.355
  in a cache folder, never signed in: the server was started with the variables set.
- Codex: `-c mcp_servers.askcat.command=…`, `args=[…]`, `env={ASKCAT_SERVER=…}`, `env_vars=["ASKCAT_TOKEN"]` (passed through by name),
  `tool_timeout_sec=900`. Tried with Codex 0.179.0, never signed in: `codex mcp list` shows it.
- Codex as askcat's provider (task 34, the user's yes): Codex 0.179 takes other providers only with `wire_api = "responses"`, so
  askcat's endpoint has `POST /v1/responses` (`askcat_server/responses.py`): the request translated to Chat Completions and put under
  way by `plugin._asked`, the same path `/v1/chat/completions` now takes; the chunks translated back to Responses events. Codex sends an
  MCP server's tools as a `namespace` (`{type: namespace, name: mcp__askcat, tools: [...]}`): each is sent to the model as one function,
  `mcp__askcat__list_models`, and a call of it comes back as `{name: list_models, namespace: mcp__askcat}`, which Codex then runs.
  Custom (free-text) tools go as a function of one string `input`, and come back as `custom_tool_call`. `askcat code --with codex`
  points Codex at it by default (`model_provider`, `model_providers.askcat.{base_url, env_key, wire_api}`, `model`); `--own-model`
  keeps Codex's own. Tried with Codex 0.179.0 in a cache folder, never signed in: answered by a made-up Ollama through askcat, and
  askcat-mcp's `list_models` called and its output read back.
- Each one's sign-in, accounts and settings files are left alone: what askcat adds is on the command line for that run, the token only
  in the environment.

## 6. Open questions for the user (as asked in part one; answered above)

1. A page on askcat-web for agents' tokens (Settings → Tokens for agents: make, list, end; the browser's keys wrapped for it): the
   server has `/tokens`, but no page of askcat-web uses it. Wanted now, or wait for corecat's device sign-in (2)?
2. askcat-mcp in Python (needs uv/Python on the person's computer) or inside the Rust `askcat` (one file)? Built in Python now.
3. The terminal app in English only for now; Korean too?
4. askcat-mcp published on PyPI (`uvx askcat-mcp` would then just work) while the repository is private, or only as a release file?
