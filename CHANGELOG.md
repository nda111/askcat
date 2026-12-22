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
- Memory: askcat remembers short facts about you that help in later chats, when you ask it to and, unless you switch that off, by itself after an answer. "Memory updated" under an answer shows what, with Undo. In Settings you see,
  search, change and delete them. Only what you write yourself counts, never a page or a file; passwords and card numbers are never kept, and health, religion, politics and the like only when you ask. One of the server's own models does it, never an
  outside one. A temporary chat never makes or changes any; whether its answers use what's there is a switch in it, on by default.
  A wish for one answer ("in one sentence") isn't remembered by itself, only one you say is for good ("always", "from now on"); a new wish takes the place of an older one on the same matter.
- Workspaces: turned on for a chat, the model writes, changes and deletes files for it, in My files (AppData/askcat/workspaces), with a way back beside each step. It can name the chat, sum it up and pin notes to it too.
- Running code: a model runs the programs it writes in the chat's workspace, on the server, in a sandbox with no network; what it printed, its files and its pictures are in the answer. Off until the server's admin allows it for an
  account; it needs Linux and bubblewrap, and Server settings says what's missing. Python packages are installed only once you've allowed each, shown with all that comes along.
- "All by itself", one more step in how far a model may act: it runs programs without asking. A package new to you is asked about even so.
- Each chat is also kept as a file to read (AppData/askcat/chats), written when the chat has been quiet for ten minutes, and gone with it.
- Temporary chats: nothing of one is saved, in the browser or on the server, and leaving it ends it. Any time before, it can be kept as an ordinary chat.
- What you attach and what models draw is in My files, under AppData/askcat, as the other apps' files are; files of My files are attached from there.
- Files and pictures attached to a question.
- A model that ends without an answer after looking something up is asked once more; if nothing comes then either, the page says so, with the pages found and a way to try again.
- An account deleted: what askcat kept of it goes with it.
- A model going round in circles is stopped. What you've used, and what's left where a provider tells it.
- For the server's admin: web search turned on with a press (askcat installs SearXNG on the server and runs it), models got from Ollama's library and Hugging Face, searched together, the most popular ones shown first, the settings file, a default model for everyone.
- The server's own picture model (stable-diffusion.cpp's sd-server): `[askcat] image_url`, and `image_model_name` to name its model.
