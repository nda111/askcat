# Changelog

What changed in each release of askcat. Its web app, its plugin for the server (`askcat-server`), its MCP server and its command have one
version together.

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
