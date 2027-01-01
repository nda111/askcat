# askcat outside the browser

Three programs reach your askcat server from outside the browser. None of them keeps your chats or keys: they ask the server.

| | What it is | Made of |
|---|---|---|
| `askcat` | the terminal launcher: signs in, then starts OpenCode on your askcat models with askcat-mcp | `apps/cli` (Rust, one file per OS) |
| `askcat code` | OpenCode, Claude Code or Codex, with askcat-mcp | the same file |
| `askcat-mcp` | an MCP server over askcat, for any MCP client | `apps/mcp` (Python) |

## Signing in

`askcat login` asks the server's address (as you open it: `https://<your server>`) and shows a code, as a TV app does (device login,
RFC 8628's shape):

```
To sign in, open askcat and type this code in Settings → Tokens for agents → Connect a device:

    WDJB-MJHT

https://askcat.ghyeok.com/#device/WDJBMJHT
```

In askcat-web, signed in (the link opens the right place: your server's own site's askcat when the server has one, else askcat.ghyeok.com;
`ASKCAT_WEB` names another and wins), type the code: the
page shows the name the program gave ("askcat-cli on <this computer>") and the address it asked from, so a code someone else sent you
can be told apart. Choose what it may do, and allow it (or don't). The terminal then has a **token for askcat only**, kept in

- Linux: `~/.config/askcat/config.json` (or `$XDG_CONFIG_HOME/askcat/config.json`)
- macOS: `~/Library/Application Support/askcat/config.json`
- Windows: `%APPDATA%\askcat\config.json`

readable by you alone (`ASKCAT_CONFIG` puts it elsewhere). The token opens askcat's part of the server and nothing else of your account
(not your settings, not the other apps), and carries the keys opened in the browser that allowed it, so your own providers' models work
too. It lasts 30 days from when it was last used. Settings → Tokens for agents lists it, to end it; `askcat logout` ends it too.

A code lasts ten minutes and is used once; the server keeps the program's device code only as its hash, lets an address begin only a
few sign-ins at a time, and an account type only a few wrong codes an hour.

- `askcat login --password` signs in with your username, password and, if it's on, two-step code instead, as the server's own page does;
  it makes the token, ends that sign-in at once and keeps only the token (read only, and without your own providers' keys, which are
  opened only in a browser).
- `askcat login --token <token>` takes a token made in Settings → Tokens for agents.

`ASKCAT_SERVER` and `ASKCAT_TOKEN` (both) stand in for the file, for scripts; `ASKCAT_MODEL` for the default model.

## What a token may do (its scopes)

Chosen when it's made, in Settings → Tokens for agents or when a device is allowed, as other services do:

| Scope | | |
|---|---|---|
| Read | always | ask your models, read your chats and memories, search the web, and tools that only look |
| Change | off by default | tools that change something (files, references, tabs) |
| Can't be undone | off by default, only beside Change | tools whose change can't be taken back |

A chat written from the terminal is yours to write with any token; what the scopes hold back is the tools. In a chat asked with a read
token, a tool that would change something isn't run, and the model is told why. askcat-mcp lists to a client only the tools its token
may use, each marked as MCP says (`readOnlyHint`, `destructiveHint`), so the client asks you before one that changes something.

Some changes show a plan you can narrow in askcat web (rows to untick, a name to type). Through askcat-mcp the first call does nothing:
it answers with the plan in plain words, every row numbered, for the client to show you. Your reply ("1,3", "2-5", "all", "none", and
"label: value" for a field) goes back with the second call in its `askcat_answer` argument, and only what you kept is done. A reply askcat
can't read is refused, saying what to type; "none" does nothing. Such tools list `askcat_answer` beside their own arguments.
askcat can't tell whether you typed that reply or the client wrote it by itself: the token's scopes are what hold a client back, so give
Change (and Can't be undone) only to a client you trust to ask you first.

What no token may do, whatever its scopes: approve a card askcat shows in a chat (only you can, in askcat web, in a browser of yours;
a chat asked from the terminal that needs your approval waits there, and `askcat ask` says so and ends; a temporary chat asked with a
token gets a no at once, as no browser has it), change a chat's mode or the tools allowed in it, or the mode new chats start with
(a token may ask its own questions in a stricter mode only), or manage your account: providers and their keys, your ChatGPT sign-in,
MCP servers, your profile, which models draw, see and hear, groups, imports and exports, the workspace's undo, tokens, memory, skills
and packages; delete a chat or its turns for good (it may put a chat in the trash), save or delete copies of your chats, or use the
server's own file, share and link routes of askcat (it reads them), or put a chat in the trash as of another time than now. Its sync
changes are only chat, place, turn and trash, as strict JSON (no NaN or Infinity); in a chat of the person's it only adds a turn (no renaming,
moving, trash, workspace, MCP servers, skills or model, no turn written over); in a chat it made, as it will, placed at the top of the list
or in a group a token made, never in the person's groups. A token's question in a chat goes in the strictest of the mode it asks for,
the chat's own and the one new chats start with (where none is the strictest, Ask each time), also when its temporary chat is kept in
one of the person's chats. A token reads your providers, ChatGPT sign-in and MCP servers without their
sealed keys (it has the keys it was given).

## `askcat`

```
askcat [OPENCODE ARGS…]        OpenCode on your askcat models, with askcat-mcp (as `askcat code --with opencode`)
askcat -c, --continue          OpenCode's last session, continued (OpenCode's own --continue)
askcat -r, --resume SESSION    an OpenCode session by its id (made OpenCode's --session SESSION)
askcat -m, --model MODEL       the askcat model OpenCode starts on
askcat run [-c | -s SESSION] MESSAGE…   one message, the answer printed (OpenCode's own run)
askcat --web [--port 8096] [DIR]        OpenCode's web screen (as `askcat code --with opencode --web`)
askcat ask [-m MODEL] [--temp] QUESTION…  one question to askcat itself, the answer printed as it's written
askcat --no-sync               this run's OpenCode sessions not sent to askcat web (askcat code --sync off: never)
askcat models | model MODEL    the models; the default
askcat whoami | logout
```

Anything else after `askcat` goes to OpenCode as it is: its folder, its subcommands (`askcat session list`, say). `askcat models` is
askcat's own; `askcat code models` is OpenCode's.

`-c` and `-r` are OpenCode's own. OpenCode 2.6.7's flags are `--continue` / `-c` (the last session) and `--session` / `-s ID` (a session by
its id, made if there is none with that id); it has no flag that lets you pick one, so `askcat -r` without an id says so and points to
`askcat session list` (OpenCode's own list of the folder's sessions). With `--web` they're refused: the web screen is where you pick.

The terminal's own full-screen chat went in task 51: `askcat chat`, `chats`, `open` and `--plain` say so and end. askcat web's chats
aren't in OpenCode; to read them from OpenCode, askcat-mcp's `search_chats` and `read_chat`.

### `askcat ask`

`askcat ask "QUESTION"` asks your askcat server once, as askcat web does (its tools, web search and memory as there), and prints the
answer's text to stdout as it's written; it ends with 0. The question may come on stdin: `echo … | askcat ask`, or `askcat ask -`. It
uses your default model (`askcat model`), or `-m MODEL`. The chat is kept in askcat web's list like any other; with `--temp` nothing is
kept. If answering needs your approval (a change in one of your apps, in the "Ask" mode), `ask` doesn't answer it: it prints
`This needs your approval: open it in askcat web: <link>` on stderr and ends with 3, and the chat waits for you there (with `--temp`
the run is stopped instead, as a temporary chat can't be opened elsewhere). A failed answer: its reason on stderr, exit 1.

### OpenCode's sessions in askcat web

After each OpenCode run that `askcat` starts in the terminal (plain `askcat`, `askcat -c`, `-r`, `run`, or `askcat code --with
opencode`; not `--web`, and not OpenCode's other subcommands such as `session list`), askcat asks OpenCode for the folder's sessions
(`opencode --standalone session list --format json -n 100`) and, for each that changed since the last send, `opencode --standalone
session export ID`. It sends a read-only copy of each to your askcat server with your token (`PUT /api/askcat/terminal/ID`), and askcat
web lists them under "In the terminal", with "Continue in the terminal: askcat -r ID". What is sent of a session:

- its id, its title, when it was made and last changed;
- the last name of its folder only (`myproj`, never `/home/you/code/myproj`: the server refuses anything with a `/` or `\`);
- its turns as text: your words and the answers' words; each tool call as one short line, its name only (`[tool: read]`), never its
  input or output; no files, no thinking, nothing else of OpenCode's.

It's capped: the last 200 turns, 50 KB a turn, 200 KB a session (the earlier turns left out, and the page says how many); at most 20
sessions a run (the rest the next time). The server keeps at most 500 for an account (those changed longest ago go first). Deleting one
in askcat web deletes askcat's copy only; it's sent again only if it changes in OpenCode. What was sent is noted beside the sign-in
(`sent-sessions.json`: ids and times only).

Not signed in, or the server can't be reached: one short line on stderr, and OpenCode's own exit code is kept. To turn it off for a run:
`askcat --no-sync` (or `askcat code --no-sync`); for good: `askcat code --sync off` (`"sync": false` in the sign-in's config.json),
`--sync on` again.

## `askcat code`

`askcat code [--with opencode|claude|codex] [--model MODEL] [their own arguments]` starts a coding agent with askcat-mcp as an MCP server named
`askcat`. `askcat code --default claude` (or another) says which one starts when `--with` isn't given; OpenCode to begin with.

The askcat model OpenCode and Codex run on: `--model` (`-m`) if given; else your default (`askcat model MODEL`, or `ASKCAT_MODEL`) if
it's still among your models; else the server's default, as askcat-web picks it for a new chat (`/v1/models` marks it `"default": true`:
the admin's choice in Server settings if there is one, else the first of the server's own models that takes pictures and sound, such as
gemma4:e4b, never the light model by itself, else the first that sees pictures, else the first); else the first that isn't a picture
model. `askcat` and `askcat models` use the same rule. With Claude Code, and with Codex's `--own-model`, `--model` is theirs and passed on.

| `--with` | Its models | How askcat-mcp is given |
|---|---|---|
| `opencode` | your askcat server's: a provider `askcat` (`<server>/api/askcat/v1`), your models listed, your default model chosen | `OPENCODE_CONFIG_CONTENT`, over your own settings, for this run; OpenCode on a private server of its own (`--standalone`) |
| `claude` | Claude Code's own, with its own sign-in | `--mcp-config` (JSON, this run only) |
| `codex` | your askcat server's, by the Responses API (`<server>/api/askcat/v1/responses`), your default model; `--own-model`: Codex's own, with its own sign-in | `-c mcp_servers.askcat.…` (this run only) |

askcat never touches Claude Code's or Codex's sign-in, accounts or tokens, nor any of their settings files: what it adds is given on
the command line for that run. The askcat token goes only in the environment (`ASKCAT_TOKEN`), which askcat-mcp reads; it is never on
the command line or in a file.

Codex runs on your askcat models by default, as OpenCode does, since that is what `askcat code` is for: your server's models and keys,
with nothing to sign in to at OpenAI. It's given a provider `askcat` for that run (`-c model_provider="askcat"`,
`model_providers.askcat.base_url="<server>/api/askcat/v1"`, `wire_api="responses"`, `env_key="ASKCAT_TOKEN"`, `model="<your default
askcat model>"`). `askcat code --with codex --own-model` leaves its models and sign-in to Codex, with only askcat-mcp added.

Codex knows no askcat model by itself, so it's also told the model's context window as `/v1/models` gives it (`context_window`: for
the server's Ollama, what askcat really has the model read at once, its `[askcat] context`; for others' models, what their provider says,
else nothing): `-c model_context_window=<n>`, and `-c model_auto_compact_token_limit=<n − room>`, so it compacts its conversation while
there's still room for the answer (the room askcat leaves in its own chats: 8192, at most a quarter). Codex still says "Model metadata
for … not found. Defaulting to fallback metadata" (as of Codex 0.179): only a whole model catalog of its own (`model_catalog_json`)
would quiet that, and the context window given is used all the same.

None of them is bundled. One not installed: `askcat code` prints its official install line and exits with 127.
`ASKCAT_OPENCODE`, `ASKCAT_CLAUDE`, `ASKCAT_CODEX` name another executable. askcat-mcp is found as `askcat-mcp` on PATH, or `ASKCAT_MCP`
(a command line), or `uvx --from $ASKCAT_MCP_FROM askcat-mcp`; none, and the agent starts without it, saying so.
`askcat code --print-setup` prints what would be given.

## The endpoint: Chat Completions and Responses

`<server>/api/askcat/v1` speaks OpenAI's API with a token for askcat: `GET /models`, `POST /chat/completions` and `POST /responses`.
The Responses API is there for agents that use only it (Codex): as much of it as they use, with any of your models, answered through the
same path as Chat Completions (your keys, your pace, the server's GPU taking turns, usage counted).
- `GET /models`: besides OpenAI's fields, each model's `context_window` where it's known (the server's Ollama: what askcat has it read at
  once; others': what their provider says) and `"default": true` on the server's default model (as askcat-web picks it).
- In: `instructions`, `input` (a string, or items: messages, `function_call` / `function_call_output`, `custom_tool_call` /
  `custom_tool_call_output`), `tools` (functions; tools in a `namespace`, as Codex sends an MCP server's; `custom` free-text tools),
  `tool_choice`, `parallel_tool_calls`, `max_output_tokens`, `temperature`, `top_p`, `reasoning.effort`, `stream`.
- Out: the response, or its events streamed: `response.created`, `.in_progress`, each output item (a message's text, a reasoning
  summary, a function call's arguments) added, in pieces, and done, then `response.completed` (`.incomplete` at the model's limit,
  `.failed` on an error).
- Nothing is kept (`store` is false): `previous_response_id` is refused; send the whole conversation. Reasoning items sent back, and
  the providers' own tools (web search…), are left out.

## askcat-mcp

```
uv tool install askcat-mcp            # from the release's wheel, for now: uv tool install ./askcat_mcp-<version>-py3-none-any.whl
claude mcp add --scope user askcat -- askcat-mcp   # Claude Code; other clients: command `askcat-mcp`, no arguments
codex mcp add askcat -- askcat-mcp                 # Codex
askcat-mcp --http [--port 8737]       # streamable HTTP at http://127.0.0.1:8737/mcp, this computer only
```

### Claude Code and Codex

They stay outside askcat's launcher, on their own models and sign-in, and reach your apps through askcat-mcp. `askcat code --with
claude` (or `--with codex`) gives it to them for one run; to keep it in their own settings (askcat's Settings → Claude Code and Codex
shows the same lines, to copy):

```
uv tool install askcat-mcp
askcat login                                       # askcat-mcp uses this sign-in
claude mcp add --scope user askcat -- askcat-mcp
codex mcp add askcat -- askcat-mcp
```

Without `askcat login`, give askcat-mcp your server's address and a token made in Settings → Tokens for agents (they keep it in their own
settings file, as plain text):

```
claude mcp add --scope user askcat -e ASKCAT_SERVER=https://your-server.example -e ASKCAT_TOKEN=YOUR_TOKEN -- askcat-mcp
codex mcp add askcat --env ASKCAT_SERVER=https://your-server.example --env ASKCAT_TOKEN=YOUR_TOKEN -- askcat-mcp
```

Codex waits 60 seconds for a tool by default; askcat's `ask` can take longer, so in `~/.codex/config.toml` under `[mcp_servers.askcat]`,
`tool_timeout_sec = 900` (what `askcat code --with codex` gives it). The CSW Studio skill (askcat's Settings → Skills, to download) teaches
them to use the tools well.

Its own tools, all read only (`readOnlyHint`):

| Tool | |
|---|---|
| `ask` | a question to one of your models (default: your default model), through the server's endpoint; not kept as a chat |
| `list_models` | your models' ids |
| `search_chats` | your chats, newest first; with a query, those with all its words, and where |
| `read_chat` | one chat, all of it |
| `list_memories` | what askcat remembers of you |
| `web_search`, `read_web_page` | the web through your server's SearXNG and its reader |

and the tools the server lists for outside clients (`GET /api/askcat/tools`), loaded as they come: none yet. When the apps' tools come
(bibcat, dbcat, tabcat, pdfcat, by corecat's tool registry), they appear here with no change to askcat-mcp: only those the token's scopes
allow, with the hints the registry gives them (passed on unchanged), or else their kind's (read: `readOnlyHint`; change and can't be
undone: `destructiveHint`).

## Outside MCP servers that are programs

An account may add an MCP server that is a package of PyPI or npm, at an exact version, when the server's admin has turned programs on
(Server settings) and the account may run code (Running code, for each account). askcat runs it on the server, in its sandbox:

- **No network.** Servers run on this server have no network in this release, whatever the admin's older list of packages that might
  reach it says (that list is kept, so nothing breaks on upgrade, and not used). A network of their own that reaches only the internet
  comes later.
- Its keys are environment variables, kept sealed as an HTTP server's headers are, and given to the process through a file descriptor
  the sandbox reads: never on a command line, which other users of the computer could read.
- Each of its tools is asked about first, as a change, whatever the server says of it (its `readOnlyHint` is its own word).
- Only where systemd holds the sandbox's limits of the whole (memory, processes); so many programs at once, an account's and the
  server's; so many looks at programs an hour.
- Installed once for every account that adds the same package and version, in a folder named by a hash of both, made aside and then
  renamed into place, one install at a time. Before it's added the page shows what it installs: each package, its version and a hash.
  Those are kept with the server, and a program whose installed packages are no longer those is not run until it's looked at again.
  Environments no saved server uses are deleted after two days; an account may have only a few of them.
- npm: what the package needs is resolved first with nothing of it run (`npm install --package-lock-only --ignore-scripts`), the lock
  is checked (every package must be an https file of registry.npmjs.org with its hash: no tarball addresses, git, `file:` or links;
  the dependency refused is named), and it's installed from that lock alone (`npm ci --ignore-scripts`, git turned off). PyPI: uv,
  ready-made wheels from PyPI only; a dependency named by its URL is refused.
