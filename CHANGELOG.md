# Changelog

What changed in each release of askcat. Its web app, its plugin for the server (`askcat-server`), its MCP server and its command have one
version together.

## 1.0.0-dev.36 (a development build, 2026-12-23)

This build also holds dev.35's changes (dev.35 was never released).

- Smaller models use your apps' tools better: a chat's model is told which apps' tools are on in it, one line each, and answers
  "what tools do you have" from that list. Turn an app on or off in the Apps menu during a chat, and the next question tells the model
  so, once, so it no longer goes by its earlier "I can't". A list a tool gives comes with how many it holds, for the model to count
  from, and the model is told to say only what a tool's result holds.
- Skills, in the Agent Skills format (a folder with a SKILL.md): kept in My files (AppData/askcat/skills), made and changed in Settings →
  Skills, or imported from GitHub or a skills.sh page, where all of the SKILL.md and every file (scripts marked, with a warning) is shown
  before anything is kept, and where it came from and its commit are kept with it. A chat's Skills menu turns them on; new chats have
  them all on unless Settings says otherwise. The model sees each skill's name and description and, before answering, loads the one
  whose description fits the request. A temporary chat uses skills but never makes or changes one. A skill's scripts run
  only in the chat's workspace, a skill never gives the model more than the chat allows, and the model asks every time before it writes
  to a skill. The CSW Studio skill, which teaches Claude Code, Codex and OpenCode to use askcat's tools well, can be downloaded from
  Settings, and `askcat code` puts it where the harness reads the folder's skills for the run, also when askcat-mcp isn't installed yet
  (the skill then says how to install it); never over your own files, and `--no-skill` leaves it out.
- Each app in a chat's Apps menu is "Read only" or "All". Read only gives the model only the app's tools that read; All gives its tools
  that change things too (each change still asked first, as the mode says). With the server's own models an app starts as Read only, with
  outside models as All; what you choose is kept with the chat. Changing it during a chat tells the model so with your next question.
  A question asked from an app's page has that app set to All.
- Pictures an app's tool gives back (a page of a PDF, say) are shown to the model as pictures, with their labels, if it can see pictures;
  a model that can't is told a picture came and wasn't shown. askcat-mcp passes them on as MCP image content. They are kept only while
  the answer is written, never in the chat or the log.
- Mail an app's tool sends while askcat runs it is marked "Sent with askcat" in the recipient's mailbox.
- Outside MCP servers in askcat: Settings → MCP servers adds one by its address (streamable HTTP), or finds it in the official MCP
  Registry. Before it's added you see what it says of itself and every tool it has, with what each tool will be sent; a key it needs
  is kept as your provider keys are, locked with your vault, and never shown again or written to the server's log. In a chat, the Apps
  menu lists your MCP servers after the apps, each off until you turn it on, then "Read only" (the tools that say they only read) or
  "All", as the apps are. A tool that changes something asks first, on a card that names the server and shows exactly what is sent. Calls have a
  time and a size limit, and long results are cut. The admin can turn MCP servers off for the whole server (Server settings).
- Questions from your other apps' ask boxes (corecat 1.11's AskBox) get what the box reads: each approval card carries the exact words
  of what will run, what's under way is said in a few words, and an answer that stops says why. askcat works with corecat 1.11 and
  your files in My files there as before.
- `askcat login` shows the address of your server's own askcat when the server has its own site, and askcat.ghyeok.com only when it
  has none (ASKCAT_WEB still wins).
- The terminal app is a full screen now: the answer drawn as it's written (headings, lists, tables, links, code coloured in your
  terminal's own colours), the model's thinking and each tool it used folded to one line (Ctrl+O opens them), permission cards asked
  in the screen ([y] once, [a] for this chat, [n] no, [e] no and say why), a message box with history, Alt+Enter or Shift+Enter for a new
  line, long pastes kept whole and `@FILE` to attach, slash commands with completion (/new, /resume, /chats, /model, /mode, /apps with
  read only or all, /skills, /files, /title, /help, /quit), and a status line with the server, the model, the mode, the apps on and
  how much of the context the last question took. `askcat -c` goes on with your newest chat and `askcat -r` picks one (newest first,
  type to search). Into a pipe, or with `--plain`, it's lines in and out as before.
- `askcat code --with opencode --web [--port 8096] [DIR]`: OpenCode's web screen with askcat's setup, on 127.0.0.1 only, with a password
  made for the run and printed once with the address to open (through Tailscale serve, when it points at the port).
- Outside MCP servers that are programs (stdio), run only in askcat's sandbox, the one a chat's workspace uses, and only when the
  admin turns them on (Server settings; off by default). Only a package from PyPI or npm, at an exact version: it's installed in the
  sandbox within the workspace's limits, and before it's added you see the package, its version and the command it runs, with its
  tools. Each answer that uses it starts it once and ends it when the answer ends. It never sees the server's files, and has no network
  unless the admin allows it for that package. Its key is given to it as an environment variable, kept as other MCP keys are.
- A token allowed in a browser (`askcat login`, askcat-mcp, `askcat code`) carries the MCP servers' keys opened there, as it does the
  provider keys. The terminal's /apps lists your MCP servers after the apps, each off, Read only or All, and askcat-mcp's chats say
  which apps and MCP servers each chat has on, and how. Keys are never written to the log.
- In the terminal app, a drag with the mouse selects text (drawn reversed) and copies it as you let go, and a double-click selects and
  copies a word, by OSC 52, the terminal's clipboard, which works over SSH and in tmux (with `set -g set-clipboard on`). The wheel still
  scrolls, Shift-drag is the terminal's own selection, and /mouse still gives the mouse to the terminal.
- THIRD_PARTY_NOTICES.txt also names the Rust crates the terminal app is linked with, with their versions, licences and licence texts,
  written from its Cargo.lock by tools/crate_notices.py (a test fails when the lock changes and the file isn't written again).
- Embeddings: an OpenAI-compatible `POST /api/askcat/v1/embeddings` (a text or a list of them; float or base64), for any embedding model
  of the server's Ollama, its other servers or your own providers (with your key, as chats use it), with the same tokens as chats. At
  most 256 texts and 1,000,000 characters a call. Embedding models are marked in /v1/models and kept out of chats; requests that name
  no model get the admin's choice in Server settings, else the server's first. The server's other apps ask the same way (`embed`).
  No model is ever pulled for it.
- Pages of a PDF given with a question from another app's ask box say which pages they are, of how many, and that the app's own tools
  (reading a page, searching, its outline) get the others ("Page 1 of 12 of report.pdf; use pdfcat's tools for the others").
- Maths in answers is drawn by KaTeX 0.19.1 (was 0.16), one copy for the whole page. askcat works with corecat 1.11.0-dev.3, which marks
  mail an app's tool sends while askcat runs it as sent with askcat by itself.

## 1.0.0-dev.34 (a development build, 2026-12-23)

- Your other apps' tools in askcat's chats: the Apps menu in the message box turns on, for that chat, the tools of the other apps on
  your server (off until you do). A tool that only reads runs as the chat's mode allows; one that changes something asks first, on a
  card that names the app and what it reaches.
- Ask askcat from your other apps: an app's page can send a question with what you were looking at (a selection, a picture, a file,
  tabs). It's answered by "Model for questions from the apps" (a new choice in Settings; else the model that reads pictures), with that
  app's tools and the web, asking before every change. Each question is a chat of yours in askcat, marked with the app it came from;
  a temporary one keeps nothing.
- Server settings: for each account, which apps' tools it may use (all, by default). A chat that tried one it may not use says so,
  and that only the admin can change it.
- Programs with an askcat token (askcat-mcp, the terminal app) can use the apps' tools too, as their token's scopes allow. Tools the
  token doesn't allow are still listed, marked so, and calling one says exactly which scope is needed and how to get it (Settings →
  Tokens for agents, or `askcat login` again). A chat refused for a token's scope shows a link there.
- Fixed: an answer could now and then be sent again by the page as if it were its own, just as it was kept on the server.

## 1.0.0-dev.33 (a development build, 2026-12-22)

- A long chat with one of the server's own models keeps its early part as a summary instead of losing it: where the chat no longer fits
  in what the model reads at once, the oldest exchanges are summarised by the chat's own model, on your server (facts, decisions, names,
  numbers, your wishes, open questions; pictures, web pages and tools' results left out), and the summary is read in their place. It's
  made after an answer when the chat is near its limit, so the next question rarely waits for it; when it has to be made then, the
  answer says "Summarising the early part of the chat…". It's kept with the chat and made again only when more falls out; editing a
  message it covers makes a new one. Under the answer, "Read the summary" shows what the model read. Temporary chats keep theirs only
  as long as the chat; exports leave summaries out (they're made again when needed). Outside models still get the whole chat.
- `askcat`, a terminal app (Linux, macOS, Windows): chat with your server's models, your chats the same as on the web (made here, opened
  from there), files attached, chats listed and searched, the model asked what your chat's mode asks you about. `askcat login` shows a
  code to type in askcat's Settings, where you see who asked and choose what it may do; `--password` signs in with your password
  instead. It keeps a token for askcat only, never the password.
- Settings → Tokens for agents: make a token for a program (shown once), choosing what it may do (read; change; things that can't be
  undone), see each one's scopes and last use, end it; and connect a device by the code it shows.
- `askcat code`: OpenCode, Claude Code or Codex (`--with`, and a default you choose), with askcat-mcp; OpenCode and Codex on your askcat
  server's models (`--own-model` keeps Codex on its own). Their own settings and sign-ins untouched.
- The endpoint for agents speaks OpenAI's Responses API too (`/api/askcat/v1/responses`), so Codex can use any of your models: text,
  reasoning, function and free-text tool calls, streamed or not.
- askcat-mcp: an MCP server over askcat for any MCP client (stdio, or streamable HTTP on your computer): ask your models, search and
  read your chats, read what askcat remembers, search the web through your server; the apps' tools will come through it as they're made,
  only those the token may use, marked so your client asks before one that changes something.
- The server: your chats, your memories and the web search readable with a token for askcat (read only).
- `askcat code --with codex` tells Codex your model's context window (`/v1/models` now says each model's: for your server's models, what
  askcat really has them read at once; for others', what their provider says), so Codex compacts its conversation in time. `--model`
  names the askcat model; without it, your default, else the server's default as askcat-web picks it (gemma4:e4b on a usual server).

## 1.0.0 (not yet released)

The first release: LLMs in CSW Studio, on your own server.

**In it so far** (development builds; the full notes at the release)
- Chat with any model your keys reach (OpenAI, Claude, Gemini, Mistral, …), or with the server's own (Ollama), the answer
  written as it comes; Markdown and maths; a model's reasoning, folded; pictures made by a model, the server's own too.
- Keys are locked with your vault: the server can't read them.
- Your chats are on your server, the same in all your browsers: groups, branches, favourites, search; a trash that keeps what you
  move there for 30 days (Restore, Delete permanently, Empty the trash).
- Each chat has an address of its own: a reload, a bookmark or Back comes to it, where you were reading. A question edited in place
  or an answer asked for again
  (Undo brings back the conversation it replaced), or as a new branch; words of the chat quoted in a question; an answer's model, time and how long it took; code and formulas copied.
- A small model of the server's own, if the admin sets one (`[askcat] light_model`): names chats and marks where a long chat turned to
  something new, along its bar and in a list beside the chat; the server's chat model suggests what you might say next. Milestones can be
  made and removed by hand, with no small model too.
- The server's own models read up to 32768 tokens at once (`[askcat] context`); a chat longer than that loses its oldest part, and says so.
  An answer that reaches the model's limit says so, and Continue carries it on.
- A message sent while an answer is being written interrupts it: what was written stays, and the next answer takes it into account.
- Finding in a chat, in a panel beside it: each place the words are in, by message; one pressed goes to the very words.
- Several people asking the server's models at once take turns, and each is told how many come first.
- Looking things up: a model searches the web and reads pages when an answer needs it (or always, or never), about three at once and each of another site, so an answer says where they agree or differ; each step shown as it's taken, with
  numbers in the answer that open the pages. Off until the server's admin turns it on.
- How far a model may act by itself, for each chat: asks before each search and page, reads by itself, or only plans. What it would do is shown whole before it's
  allowed, once or for the chat, in any of your browsers. The server's admin can set the furthest an account may go.
- The model knows the date and time where you are, that it's askcat, which model is answering, and what the Cats Save the World apps are.
- A formula asked about by itself, from its menu.
- A picture made in a chat can be changed: pressed, it opens large, with markup (pen, shapes, arrow, eraser), notes pinned to places, and words for the whole picture. The
  result is a new picture in the chat; Undo goes back over all of it. A picture can be copied, downloaded, or saved to a folder of My files, where it's yours.
- A picture asked for in words is drawn in the answer by the server's picture model, or changed by it, and the chat goes on with its own model. A picture or a sound the chat's model can't take
  is answered by one that can, for that prompt only. Which model does what is chosen in Settings; by itself, only ever one of the server's own.
- Charts and figures in an answer, drawn from code the model writes: bars, lines, plotted functions, diagrams; some charts with sliders or choices to try values. They're drawn shut off from askcat's page and the
  internet, and can be enlarged, copied, downloaded (PNG, SVG) or saved to My files; the code is there to see.
- Charts in 3D, for what needs a third dimension: a surface of z = f(x, y), points or lines in space, a solid. Turned by a drag or a finger, zoomed with Ctrl and the wheel, set back with a button; downloaded as PNG
  and as their data (JSON). A browser that can't draw in 3D says so in the chart's place, its data still there.
- Memory: askcat remembers short facts about you that help in later chats, when you ask it to and, unless you switch that off, by itself after an answer. "Memory updated" under an answer shows what, with Undo. In Settings you see,
  search, change and delete them. Only what you write yourself counts, never a page or a file; passwords and card numbers are never kept, and health, religion, politics and the like only when you ask. One of the server's own models does it, never an
  outside one. A temporary chat never makes or changes any; whether its answers use what's there is a button in it, on by default: askcat's cat, its eyes closed when they aren't used and open when they are, with only a very slight darkening under the pointer.
  A wish for one answer ("in one sentence") isn't remembered by itself, only one you say is for good ("always", "from now on"); a new wish takes the place of an older one on the same matter.
- Workspaces: turned on for a chat, the model writes, changes and deletes files for it, in My files (AppData/askcat/workspaces), with a way back beside each step. It can name the chat, sum it up and pin notes to it too.
- Running code: a model runs the programs it writes in the chat's workspace, on the server, in a sandbox with no network; what it printed, its files and its pictures are in the answer. Off until the server's admin allows it for an
  account; it needs Linux and bubblewrap, and Server settings says what's missing. Where it's off, the chat says why. Python packages are installed only once you've allowed each, shown with all that comes along.
  A program that needs a GPU asks for it and gets one of its own: on a server with several, the one with the most memory free, and programs on different GPUs run at once; on the same GPU a second waits (and says so),
  and none starts while too little of its memory is free (`[askcat] gpu_floor`, MiB, and `gpu_wait`, seconds). A program may ask for more than one, up to `[askcat] gpu_most` (1 at first).
  A model with no GPU to use is told to write for the processor.
- "All by itself", one more step in how far a model may act: it runs programs without asking. A package new to you is asked about even so.
- The message box's Workspace and Permissions buttons say only what they are; what's chosen, and why something can't be, shows once one is pressed.
- Each chat is also kept as a file to read (AppData/askcat/chats), written when the chat has been quiet for ten minutes, and gone with it.
- Chats exported from ChatGPT or Claude can be imported (Settings, or the button beside the chat list): each conversation a chat, with its branches, pictures and times, marked with where it came from.
  The server reads the export alone; nothing of it goes to any model or into the memories. Importing a newer export again brings chats up to date without doubling them. The largest export read: `[askcat] import_most`, MB.
  Whatever an import brings goes in one new group of the chat list, named by where it came from and the day, never among your chats; one brought up to date stays where it is. Chats that are
  here already are said, and brought again as copies in another group only if you say so.
- Exporting chats: one from its menu, as Markdown to read (with its pictures and files, a zip), downloaded or saved to dbcat; all of them from Settings, as one zip with their groups and files
  (each file once) and, unless you leave them out, your memories, put in My files (AppData/askcat/Exports) and downloaded from there. Another askcat imports that zip as it was, in a group of
  its own, its memories marked with where they came from; the same zip twice is said, and brought again only if you say so. Keys, providers, settings, usage, sign-ins, the trash and
  the server's own folders are never in it.
- Your own ChatGPT plan, by signing in with ChatGPT (Settings, "Continue with ChatGPT"): its models in the picker, answered with your plan, "Using ChatGPT plan" beside the
  model and Manage usage, a usage limit said as it is. Only you use it; the server keeps the sign-in locked as your keys are. From another device, the address the sign-in ends
  on is pasted into askcat. The server's admin decides who may (`[askcat] chatgpt_signin`: off, admin, all; admin until OpenAI has answered about servers run for others).
  Claude and Gemini subscriptions can't be used this way: their makers don't allow it.
- Temporary chats: nothing of one is saved, in the browser or on the server, and leaving it ends it. Any time before, it can be kept as an ordinary chat.
- What you attach and what models draw is in My files, under AppData/askcat, as the other apps' files are; files of My files are attached from there.
- Files and pictures attached to a question.
- A model that ends without an answer after looking something up is asked once more; if nothing comes then either, the page says so, with the pages found and a way to try again.
- An account deleted: what askcat kept of it goes with it.
- A model going round in circles is stopped. What you've used, and what's left where a provider tells it.
- For the server's admin: web search turned on with a press (askcat installs SearXNG on the server and runs it, Wikipedia among its sources), models got from Ollama's library and Hugging Face, searched together, the most popular ones shown first, the settings file, a default model for everyone.
- Other computers' models: the server's admin adds another computer's Ollama, or another OpenAI-compatible server, in Server settings. A model on several of them can be used as one, a group:
  each request goes to the one with the fewest under way, one that doesn't answer is left out for a minute and the request goes to the next, and an answer once begun is never asked again elsewhere.
  A chat stays on the same Ollama when it can. An answer's Info says which server wrote it. Anyone can group their own providers of the same model too, in Settings.
- The server's own picture model (stable-diffusion.cpp's sd-server): `[askcat] image_url`, and `image_model_name` to name its model.
