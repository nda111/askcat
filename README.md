<p align="center"><img src="apps/web/public/icons/app-192.png" width="96" alt=""></p>

<h1 align="center">askcat</h1>

<p align="center">
LLMs on your own server, for everyone who has an account there.<br>
Your own keys locked with your vault, or the server's own models, in one chat and one endpoint for agents.
</p>

<p align="center">
<a href="https://github.com/nda111/askcat/releases/latest"><img src="https://img.shields.io/github/v/release/nda111/askcat?label=release&logo=github&color=6495ed" alt="Latest release"></a>
<a href="https://askcat.ghyeok.com/"><img src="https://img.shields.io/website?url=https%3A%2F%2Faskcat.ghyeok.com%2F&label=askcat.ghyeok.com&color=6495ed" alt="The site"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/nda111/askcat?color=6495ed" alt="Licence: AGPL-3.0"></a>
</p>

<p align="center">
<a href="https://askcat.ghyeok.com/"><b>Open askcat</b></a> ·
<a href="https://hubcat.ghyeok.com/"><b>Your own server</b></a> ·
<a href="https://github.com/nda111/askcat/issues">Report a problem</a>
</p>

---

askcat is a chat with LLMs that goes through your own CSW Studio server. Each account adds its own keys for the services it uses
(OpenAI, Claude, Gemini, Mistral and any other OpenAI-compatible one). The keys are locked with the account's vault, so the
server can't read them while it keeps them. Or you can use the models the server runs itself with Ollama, which need no key at all. It's free,
and the chats stay on your server.

It's one of the CSW Studio family: [tabcat](https://github.com/nda111/tabcat) keeps your tabs,
[pdfcat](https://github.com/nda111/pdfcat) reads and edits PDFs, [bibcat](https://github.com/nda111/bibcat) keeps your papers,
[dbcat](https://github.com/nda111/dbcat) holds your files, and [hubcat](https://hubcat.ghyeok.com) is the server they share.

## Getting started

Open [askcat.ghyeok.com](https://askcat.ghyeok.com/) and connect your CSW Studio server (hubcat). Then pick one of the server's own
models, or add a key in Settings → My keys, and ask. A key comes from the provider's own site and is billed there. A ChatGPT plan
(Plus, Pro) can be used too, by signing in with ChatGPT in Settings, where the server's admin allows it; a Claude or Gemini subscription can't.

### In the terminal: `askcat`

`askcat` is askcat's terminal app (one file for Linux, macOS or Windows, from the release). `askcat login` asks your server's address
and shows a code: type it in askcat's Settings → Tokens for agents → Connect a device, where you see who asked and choose what it may do.
It keeps a token for askcat alone, listed there to end it (`askcat logout` ends it too). `askcat login --password` signs in with your
username and password instead, `--token` takes a token made in Settings.

```sh
askcat                      # a new chat, full screen; /help for keys and commands
askcat -c                   # go on with your newest chat (made here or on the web)
askcat -r                   # pick a chat to go on with (type to search)
askcat ask -f notes.pdf "What does it say about cats?"
askcat chats sleepy cats    # your chats with those words
askcat open 3f2a…           # a chat, to go on with
askcat models; askcat model ollama/qwen2.5:3b
```

On a terminal a chat is a full screen: the answer drawn as it's written (Markdown, code coloured in the terminal's own colours), the
model's thinking and each tool it used folded to a line (Ctrl+O opens them), permission cards asked in the screen, and a message box
with history, `@FILE` to attach and `/` commands (`/resume`, `/model`, `/mode`, `/apps`, `/skills`, `/files`, `/title`…). Into a pipe,
or with `--plain`, it's lines in and out as before. It works over SSH and in tmux. The mouse wheel scrolls; a drag selects text and
copies it as you let go, a double-click a word (by OSC 52, the terminal's clipboard: in tmux, with `set -g set-clipboard on`); Shift-drag
is the terminal's own selection, and `/mouse` gives the mouse back to the terminal.

Chats there are your askcat chats, the same as on the web, with the same web search, memory and permissions (asked in the terminal). A
token allowed in a browser carries the provider keys, and the MCP servers' keys, opened there; one made with `--password` holds none (it uses the server's models).

### Coding agents: `askcat code`

`askcat code` starts [OpenCode](https://opencode.ai), [Claude Code](https://code.claude.com) or [Codex](https://github.com/openai/codex)
(`--with opencode|claude|codex`; `--default` to choose the usual one) with askcat-mcp as its tools. None is bundled: one not installed,
and `askcat code` prints its official install line. OpenCode and Codex run on your askcat models (Codex by the Responses API;
`--own-model` keeps it on its own); Claude Code uses its own models and sign-in. askcat never touches their sign-in. Nothing of their settings is changed:
askcat's part is given for that run only. `askcat code --print-setup` shows it.
`askcat code --with opencode --web [--port 8096] [DIR]` starts OpenCode's web screen instead (`opencode serve`, on 127.0.0.1 only, with a
password made for the run and printed once), to open from another computer through Tailscale serve, or to share with
`opencode --server` in another terminal.

### In other programs: askcat-mcp

askcat-mcp is an MCP server over your askcat: ask your models, search and read your chats, read what askcat remembers, search the web
through your server. Any MCP client can use it (Claude Code, Codex CLI, Gemini CLI, Goose, Claude Desktop…); it uses the sign-in of
`askcat login`, or ASKCAT_SERVER and ASKCAT_TOKEN, and lists only the tools that token may use, marked so the client asks before one that
changes something. Install it with `uv tool install askcat-mcp` (from the release's wheel), then, for
example, `claude mcp add askcat -- askcat-mcp`. `askcat-mcp --http` serves it on this computer at `http://127.0.0.1:8737/mcp`. More:
[docs/outwards.md](docs/outwards.md).

## What you can do

- Chat with any model your keys reach (Claude, OpenAI including Codex, Gemini, …), or with the server's own, and see the answer as it's
  written. Your chats are kept on your server, the same in all your browsers.
- Keep your keys on the server, locked with your vault. Each browser opens a key once with your vault password.
- Use the same models from agents (Goose, OpenCode, Codex CLI) through the server's OpenAI-compatible endpoint (Chat Completions and
  Responses), with a token of their own.
- Embeddings from any embedding model the server or your providers have (`POST /api/askcat/v1/embeddings`, OpenAI's shape), and for
  your other apps on the server (pdfcat's search, say). Embedding models are marked in `/v1/models` and never answer in chats.
- Ask for a picture in any chat: the server's picture model draws it, and the chat goes on with its own model.
- Chats exported from ChatGPT, Claude or another askcat imported, read by your server alone, each import in a group of its own; your chats exported, one as Markdown or all as one zip.
- Charts and diagrams in the answer, some with sliders to try values, some in 3D to turn, drawn shut off from the page and the internet.
- Change a picture a model made: draw on it, pin notes to places or say what to change, and get a new one. The first stays as it was.
- Let askcat remember what helps in later chats: what you do, what you're working on, how you like answers. Say "remember that …" or let it
  notice by itself, and see, change or delete it all in Settings.
- Ask in a temporary chat that isn't saved anywhere, and keep it as a chat after all if it turns out worth it.
- Let a model look things up on the web, if the server's admin has turned that on: it reads about three pages of different sites for an
  answer, each shown as it's read, and numbers in the answer open them.
- Choose how far a model may act by itself: ask you before each search and page, read by itself, or only write a plan till you say go ahead.
- Turn on a chat's workspace, and the model writes and changes files for that chat, in My files. If the server's admin allows it for you, it also
  runs the code it writes, on the server in a sandbox with no network, and shows what it printed, its files and its pictures. Each step that changed a file can be undone.
- If you're the server's admin (Settings → Server settings), get models for the server from Ollama's library or Hugging Face, and see
  their size and whether they fit. You also choose which models everyone may use, how many requests a minute each account may send, and
  who may use askcat, and you edit askcat's part of the settings file.

## Your data

Your chats are kept on your server, and each of your browsers keeps a copy of them. What you ask goes to your server, and from there
only to the provider whose model you picked. A model on the server's own computer gets it without anything leaving that computer.
Files you attach, and pictures made in a chat, are in My files, under AppData/askcat; a file you pick from My files is read where it is. Deleting a chat for good
deletes the files askcat made for it, and never one that's yours or that another app uses.
What askcat remembers of you is on your server too, and is told to the model you ask, an outside one included. You can switch it off.
A chat's workspace is in My files too, under AppData/askcat/workspaces, and each chat is also kept there as a file to read (AppData/askcat/chats). What
files say and what programs print goes to the model that answers, an outside one included.
When a model wants to install Python packages for a chat's workspace, your server looks their names up at pypi.org before you're asked, to show you what
would come with them. Nothing is installed until you allow it.
See the [privacy statement](https://askcat.ghyeok.com/privacy.html).
Your keys are kept on your server in two forms: one locked with your vault, and one locked for each browser or agent you opened them in.
The server opens a key only while it answers that browser's or agent's request.
Signing in with ChatGPT is kept the same way: its tokens are only on your server, locked so that it can use them only while it answers you, with your name and email
from the sign-in. What you ask a ChatGPT plan model goes to OpenAI, as with a key; nobody else on the server can use your plan, and its admin can't read the sign-in.

## Your own server

askcat needs a CSW Studio server (hubcat) with askcat's plugin. Connect it from Account → Connect.

### Ollama

The server's own models come from [Ollama](https://ollama.com) (MIT), which isn't bundled. Install it on the server's computer, pull a
model, and askcat finds it at `http://127.0.0.1:11434`. A good first one is `gemma4:e4b` (Apache 2.0, 6.6 GB): it also sees pictures and hears sound,
and askcat starts new chats with it unless the admin picks another (`ollama pull gemma4:e4b`, or Server settings → Get a model). If Ollama is somewhere else (in Docker, on the host:
`http://host.docker.internal:11434`), set it in the server's `config.toml`:

```toml
[askcat]
ollama_url = "http://127.0.0.1:11434"
```

Only the server talks to Ollama. No account can reach it, or any other address on the server's network.

### A small model for small jobs

A small fixed model can name a chat after its first answer, suggest what you might say next, and mark where a long chat turns to something
new. It works on the server, in the background, after an answer. None is set at first, and then none of this shows. To turn it on, pull
one (`ollama pull qwen3.5:0.8b`, Apache 2.0, about 1 GB) and name it in the settings:

```toml
[askcat]
light_model = "qwen3.5:0.8b"
```

### How much a model on the server reads at once

A model reads only so much of a chat at a time, its answer included. askcat asks the server's Ollama for 32768 tokens where there's a GPU with
8 GB or more, else 8192, and never more than the model's own most. More takes more of the GPU's memory. To set it yourself:

```toml
[askcat]
context = 16384
```

When a chat grows past that, its oldest exchanges are summarised by the chat's own model, on the server, and the summary is read in their
place (at most an eighth of the context). It's kept with the chat, made again only when more falls out, and the person can read it under
the answer. If it can't be made, the oldest exchanges are left out, as the answer says.

### Several people asking at once

The server's own models answer one at a time, and askcat keeps the order: the accounts take turns, an answer each, and each person is told how
many come first. An account can have 10 answers waiting or being written. If your Ollama is set to run several requests of a model at once
(`OLLAMA_NUM_PARALLEL`), tell askcat the same number. Each one more takes more of the GPU's memory:

```toml
[askcat]
at_once = 2
```

### Models on other computers

Another computer on your network with Ollama (or another OpenAI-compatible server) can lend its models: Server settings, **Other servers of models**, its name and
address, such as `http://192.168.0.20:11434`. Only this server reaches it, and everyone here may use its models. Ollama there must listen on the network
(`OLLAMA_HOST=0.0.0.0`); keep it off the internet.

A model on two or more of them, this server's own Ollama included, can be used as one: Server settings suggests it, or **Use servers together** makes a group by hand. Each request
goes to the one with the fewest under way; one that doesn't answer, or not within two minutes of being asked, is left out for a minute and the request goes to the next.
An answer once begun stays where it began: if that server stops halfway, the answer says so and isn't asked again elsewhere. A chat stays on the same Ollama when it can, as it
reads a long chat again faster. Server settings shows each member as it is now; an answer's Info says which server wrote it. Anyone can group their own providers of one model
in Settings, under their keys, though for paid ones that's rarely worth it.

### Searching the web

A model can search the web and read pages while it answers, if the server's admin turns it on: Server settings, **Web search**, *Turn on web search*. askcat then
installs [SearXNG](https://github.com/searxng/searxng), a search program, in the server's data folder and runs it there, for this server only. The window says first
what it downloads (about 45 MB, from github.com and pypi.org). Every file is checked against a hash kept in askcat, and no compiler or pip is needed. It takes about 150 MB
of disk and 100 MB of memory, and stops with the server. It works on Linux (x86-64 and ARM), macOS and Windows with Python 3.11 to 3.14, and in hubcat's Docker image. Tried
so far on Linux on x86-64 only. If it can't be installed (the server may not write in its data folder, or nothing may be run from there), the window says why.

SearXNG is a program of its own, under AGPL-3.0-or-later, unchanged by askcat and not shipped with it.

If you run a SearXNG already, or want it in a container beside the server, name its address and askcat installs nothing. Its settings need `json` among `search: formats:`.

```toml
[askcat]
search_url = "http://127.0.0.1:8080"
```

```sh
docker run -d --name searxng -p 127.0.0.1:8080:8080 -v searxng:/etc/searxng searxng/searxng
```

The words searched for go to search engines (Google, Bing, Naver and others), and the pages read see the server's address. Models read public https pages only: never anything on the
server's own network.

### Pictures from the server's own model

Ollama makes no pictures on Linux, so the server's own pictures come from a second program beside it:
[stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp)'s `sd-server`, which speaks OpenAI's images API.

1. Get it from its [releases](https://github.com/leejet/stable-diffusion.cpp/releases): the `-vulkan` zip on Linux (NVIDIA and AMD),
   the macOS build (Metal), or the `-cuda` zip on Windows.
2. A small model to start with: FLUX.2 klein 4B (Apache 2.0): its GGUF (Q8_0), a Qwen3 4B GGUF as its text encoder, and the FLUX.2 VAE.
3. Run it on this computer only (`--listen-ip 127.0.0.1`), at a port of its own, such as 11436.
4. Tell askcat where it is, in Server settings → Edit the settings file, or in `config.toml`:

```toml
[askcat]
image_url = "http://127.0.0.1:11436"
```

It shows in the model picker by its model's name when sd-server tells it; when it doesn't (its files given on its command line), name it
yourself: `image_model_name = "FLUX.2 klein 4B"` beside `image_url`. A picture takes tens of seconds on a GPU, minutes on a CPU, and longer the first time,
while the model loads. Mind the GPU's memory: a text model and a picture model at once may not fit; sd-server's
`--weight-residency-ttl <seconds>` lets the GPU go when it's been idle, so the two take turns.

If the picture server has OpenAI's `/v1/images/edits` too (sd-server does, with a model that edits, such as FLUX.2 klein), pictures can be changed as well as made.

### Running code

Off until you, the server's admin, allow it for an account: Server settings, **Running code**. Then a model can run programs in a chat's workspace, on the
server's computer. Only that computer is set up, once; the people who use askcat install nothing.

It needs Linux with [bubblewrap](https://github.com/containers/bubblewrap) (LGPL-2.0-or-later, not shipped with askcat) and systemd. On Ubuntu and Debian: `sudo apt install bubblewrap`.
Newer Ubuntus let no program make a sandbox without a rule for it: Server settings says whether it works here, and shows the one command to run if it doesn't.
In Docker, on macOS and on Windows it stays off. Everything else works there, the workspace's files included.

A program sees the files of its own chat and Python, and nothing else of the computer: no network, not your home folder, not askcat's data or keys. Its time, memory,
processors and files have limits, which you can change there. It may use a GPU only if you allow that too, for each account. A program gets a GPU of its own, the one with the most
memory free, and sees only that one; only one program uses a GPU at a time, so on a computer with several, as many run at once. Another waits, up to two minutes, and none starts
while less than 1 GiB of its GPU's memory is free, so a model already loaded there isn't pushed out. A program may ask for more than one GPU if you allow it (`gpu_most`). To change
these, in Server settings → Edit the settings file, or in the server's `config.toml`:

```toml
[askcat]
gpu_floor = 2048  # MiB of a GPU's memory that must be free (0: don't look)
gpu_wait = 300    # seconds a program waits for a GPU before it's refused
gpu_most = 2      # GPUs one program may ask for (1 at first)
```
Python packages are installed with [uv](https://github.com/astral-sh/uv) (Apache-2.0 or MIT), which comes along with askcat's plugin: ready-made ones of pypi.org only, so nothing of theirs
runs while they're installed, and each only after the person has allowed it once.

How far this has been tried: what's shut off and the limits are in askcat's tests, as the kernel reports them. Three things were left untried on purpose, as they could harm
the computer they're tried on: a set-uid program run inside, a real kill signal sent at something outside, and a real process bomb. A sandbox like this shares the server's kernel: allow
it to people you trust.

## Questions and problems

Ask, or report a problem, in the [issues](https://github.com/nda111/askcat/issues).

## Working on it

- `apps/plugin`: askcat's plugin for the server (`askcat-server`, Python). It holds the providers (OpenAI's Chat Completions and Anthropic's Messages), the
  keys, the server's own models, the chat API and the OpenAI-compatible endpoint (`/api/askcat/v1`).
- `apps/web`: the chat (React, Vite). The plugin's wheel carries its build, for a server's own site.
- `apps/mcp`: askcat-mcp (Python, the official MCP SDK), stdio and streamable HTTP.
- `apps/cli`: the terminal app `askcat` and `askcat code` (Rust): `cargo build --release` in it; `cargo test` for its own tests.
- `tests/`: `uv run python tests/test_plugin.py` (the plugin, with fake providers), `uv run python tests/test_outwards.py` (askcat-mcp and the
  terminal app against a real server, ports 8820–8823), `uv run python tests/test_files.py` (whose each file is, and what's
  ever deleted) and `uv run python tests/test_app.py` (the page
  in Chromium). A run keeps all its temporary files in one folder, and removes it and ends what it started, however it ends; `ASKCAT_KEEP_TMP=1` keeps the folder.

`uv sync` and `uv run npm install` set it up. `uv run npm run build` builds the page, and `uv build --wheel apps/plugin` builds the
wheel. Its shared parts come from [corecat](https://github.com/nda111/corecat), as its release files. A `vX.Y.Z` tag makes the release
(`.github/workflows/release.yml`).

## Licence

© 2026 Yu Geunhyeok. [AGPL-3.0-only](LICENSE).

Anyone may use, change and distribute it. Anyone who distributes a changed version, or offers it as a service over a network, has to
publish its source under the same licence. What you write in askcat, and the answers you get, come with no conditions at all.

The name askcat and its logo are not given by this licence: a changed version that's distributed has another name and logo.

The licences of the libraries and fonts askcat is made with are in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).
