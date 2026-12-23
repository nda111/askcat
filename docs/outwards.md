# askcat outside the browser

Three programs reach your askcat server from outside the browser. None of them keeps your chats or keys: they ask the server.

| | What it is | Made of |
|---|---|---|
| `askcat` | the terminal app: chats, models, files | `apps/cli` (Rust, one file per OS) |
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

## `askcat`

```
askcat                         a new chat
askcat chat [-m MODEL] [-f FILE]…
askcat ask [-m MODEL] [-f FILE]… QUESTION   (QUESTION "-" reads stdin)
askcat chats [WORDS…]          newest first; with words, the chats that have them all
askcat open CHAT_ID            a chat printed, then go on with it
askcat models | model MODEL    the models; the default
askcat whoami | logout
```

In a chat: `/model [MODEL]`, `/attach FILE`, `/new`, `/chats [WORDS]`, `/open CHAT_ID`, `/help`, `/quit`; a line ending with `\` goes
on to the next. Ctrl-C stops an answer being written; the server keeps what there is.

Chats made here are your askcat chats, at the top of the list on the web, and the web's chats open here: the answer is written by the
server's chat API, with its web search, memory and permission modes. When the model wants to do something your chat's mode asks you
about, the terminal asks (yes once, always in this chat, or no). A file attached goes to askcat's space on the server, as on the web.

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
claude mcp add askcat -- askcat-mcp   # Claude Code; other clients: command `askcat-mcp`, no arguments
askcat-mcp --http [--port 8737]       # streamable HTTP at http://127.0.0.1:8737/mcp, this computer only
```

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
