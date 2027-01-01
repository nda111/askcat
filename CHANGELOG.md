# Changelog

What changed in each release of askcat. Its web app, its plugin for the server (`askcat-server`), its MCP server and its command have one
version together.

## 1.0.1 (2027-01-01)

- **A server on Windows loads askcat.** askcat's plugin no longer fails to start where the system has no file locks of Linux's kind:
  chat and the apps' tools work there, and the sandbox, MCP servers that are programs, and the GPU's lanes between several servers say
  what they can't do instead.

## 1.0.0 (2027-01-01)

The first release of askcat: LLMs on your own CSW Studio server, for everyone who has an account there.

- **Chat with your own and outside models.** Use the models your server runs itself with Ollama, which need no key, or add your own keys
  for OpenAI, Claude, Gemini, Mistral or any OpenAI-compatible service; a ChatGPT plan can be used by signing in, where the admin allows
  it. The server keeps keys sealed, and opens one only for your own browsers and agents. Your chats stay on your server, the same in all
  your browsers, with groups, branches, search, a trash, temporary chats, memory, web search, workspaces that run code in a sandbox,
  charts and pictures, Markdown, text, CSV and PDF files askcat makes for you to download, and import and export of ChatGPT's and
  Claude's chats.
- **Your apps' tools and cards.** Ask about the paper you were reading or the tabs you saved, and askcat uses bibcat's, pdfcat's,
  tabcat's and your other apps' tools, with no setting to turn on. A change is shown first as a card, often a plan you can edit, and
  done only when you approve it; an app's change can be undone from the answer. In an app's command window, the changes of one answer
  come as one card, where you approve all, some or none, and are undone as one step; cards come in the language you asked in. The
  window's history lists your askcat chats, and you can go on with any of them there.
- **Small changes at once.** A change an app marks as small is made right away in your own pages and command windows, shown as done
  with one Undo for the answer; deleting, sharing, sending data out and anything that can't be undone are still asked first, and
  agents and outside programs are always asked. Turn it off in Settings ("Apply small changes at once").
- **Skills.** Instructions for kinds of task, in the Agent Skills format: your own, kept in your files and made or imported from GitHub
  in Settings, and those that come with your apps. A skill can only narrow what a chat may do, never widen it.
- **"/" skills.** Type / in a chat or an app's command window to run a saved prompt on what you have open: summarize, translate,
  explain, polish, tasks and the ones each app brings, or your own. The Skills page (#skills) finds, filters, pins, turns off, edits,
  duplicates, shares, exports and deletes them (with Undo), installs one from a file after showing it, and makes one in an editor that
  shows its "/" row as you type. Names after / are English; editing a built-in makes your own copy, and says when the built-in changes.
- **Effort and going back.** A model that thinks can be asked to think less or more from an app's command window too; each chat keeps
  its level, and Settings sets the default ("Effort"). Go back to an earlier question, in the command window (/rewind) or on a
  question in askcat's chat page ("Go back to here"): it and everything after it go, the changes they made are undone where they can
  be, and one Undo puts it all back.
- **MCP.** Outside MCP servers can be added and turned on per chat, and askcat-mcp gives Claude Code, Codex, OpenCode and other agents
  your apps' tools, with a token whose scopes you choose.
- **In the terminal.** `askcat` signs you in and starts OpenCode on your askcat models with your apps' tools; `askcat ask` asks one
  question. Its sessions show in askcat web, read-only.
- **Long documents.** A paper attached to a chat stays readable for the whole chat. One too long for your server's own model to read
  at once is read whole, in parts, after its first answer: askcat keeps notes of every part (headings, numbers, tables, captions,
  settings) and gives them with the pages nearest your question. A quiz of the paper, or every section of it, is done part by part over
  the whole paper and put together in one answer, with the pages being read shown as it goes. The same goes for a PDF the model reads
  in pdfcat. The server's own models read up to 65536 tokens at once where the GPU allows it.
- **Security.** Only you, in a browser, approve what a chat would do: tokens for agents can ask, read and use the tools their scopes
  allow, but never approve, change a chat's mode or manage your account. MCP servers that are programs run in the sandbox, only for
  accounts that may run code, and have no network in this release.

Since the last development build (1.0.0-dev.45):

- askcat's own page has the command window every CSW Studio app has: the cat at the bottom right, opened with a click or ⌘K / Ctrl+K.
  Continue in askcat keeps a question as a chat and opens it in the same tab.
- In every app's command window, askcat is told what you're looking at, and what you look at now when it changes; the cat shows what
  askcat is doing, and in which app; a change's card says the app, the tool, what it will change, and when it can't be undone.
- A file askcat makes for a question in an app's command window, or an export an app's tool gives back, can be downloaded there; a file
  attached in a command window is read with the question.
- A chat is given the apps' tools its question needs, not all of them at once, and can ask for more.
- askcat's own settings can be read and changed in a chat, on one card, and undone in one step: also those only your browser keeps
  (language, default model, text size), through the askcat page open in it.
- A password typed on a card goes to the tool alone: it is never kept, logged or shown to the model.
- A file askcat made in a chat can be read again there, and a long attached file no longer pulls every question back to it.
- What's new shows 1.0.0's main features, a page and a picture each.
- A tool call a small model writes out as text is made instead of shown; askcat's notes on a tool's result come after it, on a line of
  their own.
- Papers you untick on a change card no longer come back as a new card in the same answer.
- A PDF askcat makes keeps its headings, bold, lists and tables when a table cell mixes bold and plain words, instead of coming out as
  plain text with its marks showing.
- When something is too long for the model even cut short, askcat says so in your language, in the chat page and in other apps'
  askcat panels.
- Long requests in pdfcat's askcat panel, such as summarising every experiment of a paper, fit instead of stopping, and a file asked
  for there is read from your own question only.
- An answer that says a file was saved when none was made is caught: askcat offers its own card, or tells the model no file was made.
- A long chat's summary keeps each heading once.
- Tables of numbers no longer stop an answer as if the model were repeating itself.
- A change card shows its head once.
- In a chat with a workspace, askcat no longer asks for a file to be made once the workspace's own file tools were used.
- The README shows askcat: a chat, an app's change card and the model picker, in light and dark.
- When a change's card can offer the choices, askcat no longer asks about them first. It asks first only for a value you didn't give
  and only you know, such as a new collection's name.
- Answers, in chats and in every app's command window, no longer show ids, the tools askcat used or couldn't use, or notes said back ("System message:", "No further
  action required"). A paragraph said twice word for word is shown once.
- Tool calls a small model writes as text are also made when they come mid-answer, after a colon, as `app.tool(...)` or `app:tool`,
  or with only the app's name.
- A tool named in an answer but not called is called after one reminder, and tools' names in the text show as the tools' labels.
- An answer that says something was done when nothing was is held back, and replaced if the retry does the change.
- A broken link to one of askcat's files no longer shows as raw text. A well-formed one shows as the file.
- askcat offers to make a file only when you ask for one. "Find this paper's PDF" or "PDF 찾아 줘" is no longer taken as asking for a
  PDF to be made.
- Korean answers stay in Korean after a tool's error too, and use the page's own words (되돌리기, 카드).
- Cards for files askcat makes, outside MCP servers' tools and skill changes are in Korean when the page is: the place "내 파일", and
  "글자 n개 더 있음".
- Asking askcat to remember something, to change a picture you attached, or to run code (in a chat with a workspace) is followed
  through instead of only answered in words.
- Suggestions of what to ask next never hold an id.
- In Server settings' model search, each model found says whether any of its versions runs on this server before you open it. A
  model too big for the server, or with nothing to download, says so and doesn't open; its page on Ollama or Hugging Face still does.
- On a phone, the command window's cat no longer covers the buttons of a card at the end of a chat.
- On a phone, the Back button closes the command window and other open windows instead of leaving the page (corecat 1.13.0-dev.5).
- On a phone, Settings, About and your account, opened from the menu, close the menu and close on Back too; Settings stayed open before.
- On a phone, opening the command window no longer brings up the keyboard, so one Back closes it (corecat 1.13.0-dev.6).
- When you ask for a change, or say yes to one askcat proposed ("제안대로 하자", "go ahead"), the model makes the change's card
  instead of saying it will start, asking "shall I go on?" in words or writing its own list first: the card is where you approve it.
  If it still doesn't, askcat says plainly that nothing was changed yet, instead of a promise that never comes true.
- Placeholders such as "(여기에 목록이 표시됨)" or "(list goes here)" are never shown: the model is asked once more, and if it still
  writes one, it's taken out and askcat says the list couldn't be shown.
- Sorting things into groups puts every item in a group, in as many groups as fit.
- In an app's command window, a skill's change tool is given to the model even when the app's other tools fill the space for them, and
  after a yes the tools are chosen for what you agreed to. A call whose one argument has another name is made with the right one.
- Undo step ids, tool call ids and file ids no longer show in answers, also at the end of a sentence.
- Every app's command window can offer a choice of model (corecat 1.13): askcat lists the models that can answer for you there, the
  server's own that are on, reachable and fit this server, and your ChatGPT plan under its own heading once askcat's page has opened
  it since the server started, with your model for questions from the apps first; models that only embed,
  that the admin doesn't allow, or that make pictures are left out. A model that's gone answers with that default instead, with no error,
  and the window says which model answered. Its models are headed as in the chat page's menu ("This server’s"), in your language. With
  none picked, the model the list marks as its default is the one that answers, also when your model for questions from the apps is no
  longer in it. A model too big for this server no longer shows in the chat page's model menu either.
- On a phone, the model button under the message box shows the model's name (gemma4:e4b, or the last part of a longer one) with its
  arrow, so it reads as a button; the buttons that give way on a narrow row make room for it.
- Built on corecat 1.13.0: its command window's new look and choice of model, and ⌘K (Ctrl+K off a Mac) opens it from the message box
  through corecat itself. The command window's model menu opens over the window, not behind it.
- A question kept with Continue in askcat shows as you asked it, without the note about what you were looking at.
- Answers keep a git commit's or a SHA-256 sum's digits, and code such as `List<Item>` or `[item]`, which were taken out as ids or
  placeholders. After askcat asks the model once more, its next words don't repeat the same opening line or leave an empty line, and
  askcat no longer says nothing was changed when the change was made in that answer.
- Answers name things by their names: an id the model was given with a name, by an app's tool or with what you're looking at, shows as
  that name ("'paper.pdf'", not "pdfcat file id 4ed843…").
- Asking to undo a change ("원래대로 돌려줘", "undo that") undoes it in that answer, on its card, instead of saying it will and waiting
  for a yes.
- Picking a model that runs outside your server (your ChatGPT plan, or a provider's with your key) shows a short warning that what
  you're looking at may leave the server, in the chat page, in Settings and in every app's command window, where such a model is marked.

The development builds that led up to it follow.

## 1.0.0-dev.48 (a development build, 2026-12-30, on corecat 1.13.0-dev.6)

- On a phone, opening the command window no longer brings up the keyboard, so one Back closes it (corecat 1.13.0-dev.6).

## 1.0.0-dev.47 (a development build, 2026-12-30, on corecat 1.13.0-dev.5)

- On a phone, the Back button closes the command window and other open windows instead of leaving the page (corecat 1.13.0-dev.5).
- On a phone, Settings, About and your account, opened from the menu, close the menu and close on Back too; Settings stayed open before.

## 1.0.0-dev.46 (a development build, 2026-12-30, on corecat 1.13.0-dev.4)

- askcat's own page has the command window every CSW Studio app now has (corecat 1.13): the cat at the bottom right, opened with a click
  or ⌘K / Ctrl+K (from the message box too). It asks about the chat open, else about askcat, with a few suggestions; its questions
  aren't kept among your chats unless you press Continue in askcat, which keeps one as a chat and opens it.
- In the other apps' command windows: what you're looking at there is told to the model as a short list of its names and ids, which it
  reads with that app's tools; an app's own words for a thing (a file's path) are shown beside it, cleaned and cut short. While askcat
  works, the cat shows whether it's thinking, reading, searching, writing or changing something, and in which app; a change's card says
  the app, the tool and what it will be run with, which things it would change (for the app to mark them), and when it can't be undone.
- Continue in askcat keeps a question asked in an app's command window as one of your chats, marked with the app, with its questions and
  answers as they were (one still being written is kept as it ends).
- Signing out also clears the commands asked before in this browser's command windows.
- A tool call that a small model writes out as JSON text, in a code block or in the middle of an answer, is no longer shown: askcat
  makes the call (or shows its card), and a file made from such an answer holds the text the call meant, not the JSON.
- A file askcat made in a chat can be read again in that chat: askcat names it after the answer that made it, and reads it by its name
  or number, page by page, as it reads an attached file.
- With a long file attached, askcat's "answer from the pages" note goes only with questions about the file: ones that name it, ask about
  a page, a figure or a table, point at the attachment, come first after it was attached, or follow such a question without turning
  to an app, the library, the web or a file askcat made.
- The attached files' text no longer tells the model to stay out of your apps and library: for other files, your apps and the files
  askcat made, it uses its tools as usual.
- A question that isn't about a long attached file gives fewer of its pages to the model, once askcat's notes of the whole file are
  there, so the chat keeps more room.
- When an app's search finds nothing, askcat asks the model, in one short note, to try once more with other words, or to list what
  there is, before saying it isn't there.
- Each app tool call kept with an answer records the length and a short hash of its arguments, not the arguments themselves; neither is
  shown in the page, an export or a chat's file.
- What's new, in the side's foot, shows 1.0.0's main features, a page and a picture each: your own and outside models, your apps' tools
  and cards, skills, MCP, the terminal, long documents, and approving that stays with you. Its last page links to every release.
- Which of your apps' tools a chat is given is chosen now, so a small model isn't handed dozens of them: all of the tools of the app you
  ask from, and of an app your question names (by its name, or by what it keeps: "papers" and "references" are bibcat's); the apps the
  chat has already used keep theirs; otherwise those nearest the question, or, with no embedding model, each app's tools that read. All
  within a share of what the model reads at once. The model is told in one line what else each app can do, and can ask for more of them
  with askcat's new more_tools for the rest of that answer. An outside model whose apps' tools all fit is still given them all.
- askcat's own settings can be read and changed in a chat: what's set for the chat (model, reasoning, web search, what it may do by
  itself, workspace, skills, MCP servers, tools allowed) and for your account (new chats' mode, memory, skills in new chats, helper
  models, personal settings). Keys and tokens are only ever said to be set or not set. Several settings change at once on one card, a box
  for each, and are undone in one step. A chat's or new chats' mode can only be made stricter this way, a tool allowed in a chat only
  taken back; keys, tokens, the admin's settings and the language stay in the page.
- A file askcat makes for a question asked in an app's command window (with make_file, or a picture it draws) is offered there to
  download, and so is a file an app's own tool gives back (an export). askcat lets the app read a file it made for it.
- A file attached in a command window is read with the question: in askcat's own window, as any file attached to a chat.
- What you're looking at, changed in the middle of a chat in an app's command window, is told to the model as what you look at now,
  instead of what was named with the earlier questions.
- A change that can't be undone says so on its card in every command window ("This can't be undone").
- askcat's settings kept only in your browser (the language, the default model for new chats, the text size) can be read and changed
  in a chat too: read with your other settings, changed on one card (a box for each), through the askcat page open in your browser,
  and undone in one step. With no askcat page open, askcat says so.
- Continue in askcat, in askcat's own command window, opens the chat in the same tab.
- A password you type on a card is given to the tool alone: it is never kept with the chat, its record or its file, never shown to
  the model, and never written to a log.
- askcat's notes on what a tool gave back come after it, on a line of their own, and a result cut short is closed again first, so a
  model doesn't read a note as part of it.
- A tool answered in an app's own page (corecat 1.13) can now have its card shown: before, askcat waited for the page in a way that kept
  the page's answer from coming in.

## 1.0.0-dev.45 (a development build, 2026-12-29)

- Emoji in the PDFs askcat makes are drawn in colour instead of as their names in brackets: families, skin tones, flags and keycaps each
  come out as one emoji, and copying text from the PDF gives them back as written. The font is Noto Color Emoji, shipped as "CSW Emoji"
  under the OFL, with its licence in THIRD_PARTY_NOTICES.
- With the server's own models, a paper too long to read at once is read whole in parts, once a file, with dense notes of each part
  (headings, numbers, table rows, captions, method details). Later questions get the notes of the pages not given in full beside the
  pages nearest the question. A request of the whole paper, such as a quiz of it, is done in steps over every part, the answer saying
  which pages it is reading, and Stop stops it. The same goes for a PDF read through pdfcat's tools.
- A release's files are the ones put on its draft from the build its tests ran on; CI builds its own copies only to check them, and a
  tag publishes the draft only when they match.

## 1.0.0-dev.44 (a development build, 2026-12-29)

- Everyday questions are answered from what the model knows: a recipe, a translation or a summary no longer gets "I can't" or the web
  search notice, which comes only with questions that need the web now. Places to eat and prices get one line that they may have
  changed. "Short" keeps a list, "fix the grammar" gives one corrected text, and "you choose" chooses and goes on.
- Files are offered only when the newest words ask for one. When a model says it saved a file without making it, askcat offers its own
  Make this file? card of the text it wrote, and nothing is made without your word. "저장소" (a repository) and "download link" no longer
  count as asking for a file.
- A file made in a chat asks "Make this file?" with its whole text and opens in askcat (a table for a CSV, text for Markdown, the PDF in
  its own tab); its chip shows its kind and when it was undone. CSV files open in Excel with Korean intact; PDFs draw more formulas and
  bold words, and write emoji the fonts lack as their names.
- When you name bibcat or your own library, the chat keeps to it; BibTeX is exported once, with bibcat's own keys. "Did you read it to
  the end?" is answered from what the chat was really given.
- Tool calls a model writes out as text are run as real calls, asked about on their card and never shown in the answer; askcat's own
  notes stay out of answers. An answer that says it made a change with none made is asked to make it.
- A change that fails after you allow it shows the app's error, and its card isn't offered again. After a reload, each Undo row shows
  whether its step is undone. A report of the work rests on askcat's own record of what was done in the chat.
- App calls and app skills are named in the page's language, and "Continue with ChatGPT" is in Korean in the Korean page.
- Web answers point only to pages that were read, find the newest version themselves when there is no releases page, and list papers
  with their addresses or arXiv IDs.
- Long chats with a paper keep room: the same pages are given each turn, so a summary is made only every few turns, and summaries keep
  what was made (each day of a plan, each row of a table). "Save the chat so far" saves the chat's own messages, and a request about the
  whole of a paper given in part is done instead of refused.

## 1.0.0-dev.43 (a development build, 2026-12-29)

- Settings opens one group at a time (Models, Chats & memory, Tools, Skills, Other programs, Data), each setting with one short line and
  the rest under More; Server settings has its own dialog. Forms and lists open and close smoothly, and dialogs, the sidebar and other
  panes scroll with a soft bounce at the ends. With reduced motion turned on, nothing bounces or slides.
- The chat list's keys (D, F, Shift+D, Shift+N, Ctrl+A, Enter, F2) work only in the list, so a D pressed elsewhere no longer trashes the
  open chat. F2 right after clicking the open chat renames it, every time.
- Escape in Memory, opened from Settings, closes Memory and leaves Settings open.
- An attached PDF is read to its last page, and askcat says its true page count; a table, a figure or an appendix can be found by its
  label. Files are called by their title instead of "File 1".
- Better chat names, also from an attached paper's title, and a chat is named again once after its third question unless you renamed
  it. Follow-up suggestions know what askcat can do in that chat. Auto memory keeps nothing from small talk.
- Asked for the latest version of something, web search reads the project's releases page or registry. Asked for a repository, the
  answer links it. With web search off or not set up, the answer says how to turn it on.
- The temporary chat's empty screen no longer draws its words over each other. Prices with $ stay words instead of becoming maths. The
  view keeps following an answer as it's written. A new branch shows in the chat list. A group's chats can be downloaded as Markdown,
  written in the page's language. Notifications sit above the message box. On a phone, Enter makes a new line and the button sends.
- Answers from the server's own models come in your language, say less of askcat's own words (tool names, ids, notes), and show which
  apps they asked. An answer that says it changed something when nothing changed says so.
- Thinking levels (low, medium, high) now change how much the server's own models think, not only gpt-oss.
- A long chat's summary is made once every several turns and reused, instead of again after nearly every answer.
- askcat can make Markdown, text, CSV and PDF files in My files when you ask, shown first as a card; once approved, the file comes in the
  answer with a download button. PDFs have Korean and Latin letters built in.
- The server keeps your keys sealed, and opens one only for your own browsers and agents (Settings now says so in those words).

## 1.0.0-dev.42 (a development build, 2026-12-28)

- With the server's own models, a paper attached to a chat now stays readable for the whole chat: its text is given to the model once,
  at the start, instead of again with every turn, so it is no longer summarised away after a few questions, and attaching it again
  doesn't put it in twice. Where it was attached, a line says so; attached again, the model is told the question is about it.
- A paper too long for what the model reads at once is given in part: its first pages, the passages of the other pages nearest your
  question (by meaning), and the model can read any other page itself. Under the answer, askcat says which pages it was given.
- The server's own models read 65536 tokens at once instead of 32768 where the GPU allows it (11 GB or more, for models whose memory
  for a long context is small, such as gemma4:e4b), so a long paper fits whole. The README says how.
- Only you, in a browser, can approve what a chat would do: a token for agents can no longer answer a chat's cards, change a chat's
  mode or the tools allowed in it, or the mode new chats start with. A chat asked from the terminal that needs your approval waits for
  you in askcat web; a temporary one gets a no at once.
- MCP servers that are programs have no network in this release: servers run on this server can't reach the network, even a package
  the admin had let on it before (that setting is kept, and not used). Server settings says so.
- askcat now counts the apps' tools and a paper's numbers when it fits a chat to the model, so a long question is no longer cut in its
  middle when it seemed to fit. A chat with a file attached is no longer told to look in the apps first. The time askcat puts above a
  question is taken out of an answer wherever a line of it starts, as it streams, and in answers kept before.
- A token for agents can no longer manage your account: providers and their keys, your ChatGPT sign-in, MCP servers, your profile,
  which models draw, see and hear, groups, imports and exports, and the workspace's undo are for your browsers only. Tokens still ask,
  read, write their own chats, and use the apps' tools their scopes allow. They no longer get the sealed copies of your keys.
- A token for agents can also no longer delete chats for good (the trash still works), save copies of your chats, or use askcat's
  file, share and link routes on the server for anything but reading; it asks in a chat in the strictest of its mode, the chat's and
  your default (where none of them is the strictest, as Ask each time beside Plan only: Ask each time, so every step comes to you),
  also when a temporary chat it started is kept in one of your chats.
- A token for agents can put a chat in the trash only as of now, and the server empties the trash by its own clock, so a chat a token
  trashed stays there the full 30 days. It sends only chat, place, turn and trash changes, as strict JSON: in your own chats it can
  only add a turn, not rename, move, trash or set up the chat, nor write over a turn; it puts its own chats only at the top of the
  list, not into your groups.
- npm packages for MCP servers are fetched only from registry.npmjs.org, through a proxy that refuses any other address before it's
  reached.
- Disconnecting a browser now forgets the keys kept on the server for it, and copies for a browser unseen for 90 days are deleted.
- Signing in a device is also limited for the whole server, not only for each address.
- The server's own models no longer take a picture or sound by its address (only in the request itself), so they never fetch from the
  server's network.
- A provider's or MCP server's address in a number form other than four numbers (127.1, 0x7f000001), or with a name kept for local
  networks, is refused as it's saved.
- SVG figures with any outside address in a style are cleaned of it; askcat's page refuses a `<base>` address.
- The terminal sessions' list is lighter to read, and holds at most 32 MB a person.
- MCP servers that are programs are run only for accounts that may run code, only where the sandbox's limits hold (systemd), with
  so many at once, and each of their tools is asked about first, as a change.
- Their keys are no longer on a command line other users of the computer could read.
- Before one is added, askcat shows what it installs, each package with its hash; a program whose packages have changed since is not
  run until it's looked at again.
- npm packages are resolved first with nothing run, and refused if any dependency comes from somewhere other than the npm registry
  (the error names it); then installed from that lock only. Installs of the same package no longer race, and environments no saved
  server uses are cleared after two days.

## 1.0.0-dev.41 (a development build, 2026-12-28)

- With the server's own small models, a plain question (general knowledge, writing, maths, code, small talk) is now answered directly:
  the model no longer offers or asks about bibcat's, pdfcat's or the other apps' tools when the question only sounds a little like them.
- In a chat about a paper, a short follow-up ("what are its limits?", "what datasets did they use?") is answered from the chat itself,
  without turning to bibcat or pdfcat.
- Questions about your own things in the apps ("the paper I was reading", "the tabs I saved yesterday") still go to the apps' tools.
- A small handwritten "Beta" by askcat's name, and a line that askcat can be wrong.

## 1.0.0-dev.40 (a development build, 2026-12-28)

- With the server's own small models, an app's skill picked for your question is now followed through: its instructions and the tools
  they name are given to the model, and when it stops at words before making the skill's change (a plan written out, or questions asked
  in words), it is asked once more to make the change, a few times at most. The answer's words show first, then the card with the plan.
- The server's own small models now ask you with the small form (options, rows, fields) instead of asking in words, when they have it.
- When the model's server sends back a tool call that can't be read, askcat asks for it again, also after some words were already
  shown.

## 1.0.0-dev.39 (a development build, 2026-12-28)

- `askcat` in the terminal is now a small launcher: it signs you in, and starts OpenCode on your askcat models with your apps' tools
  (askcat-mcp), as `askcat code --with opencode` did. `askcat code` and `askcat --web` work as before. `askcat -c` goes on with
  OpenCode's last session (OpenCode's own `--continue`); `askcat -r SESSION` opens one by its id (OpenCode's `--session`). OpenCode has
  no flag to pick a session from a list, so `askcat -r` alone says so and points to `askcat session list`.
- askcat's own full-screen chat in the terminal is gone, with `askcat chat`, `chats`, `open` and `--plain`: they now say so. The
  terminal file is smaller: 51 Rust crates in it instead of 125.
- `askcat ask "QUESTION"` is back as a plain command: one question to your askcat server, the answer printed as it's written, the chat
  kept in askcat web's list (`--temp`: nothing kept; `-m MODEL`; the question from stdin with `-` or a pipe). If it needs your approval,
  it says where to open the chat in askcat web and ends with 3.
- OpenCode's sessions show in askcat web, in their own group "In the terminal" with their folder and time: after each OpenCode run,
  `askcat` sends a read-only copy of the sessions that changed (their titles, times, the last name of their folder, never its path, and
  their words, each tool as one line, with no tool output and no files; at most 200 turns and 200 KB each). Open one to read it, copy
  "Continue in the terminal: askcat -r …", or delete askcat's copy. The list's search finds them too. `askcat --no-sync` skips it for
  a run, `askcat code --sync off` for good (docs/outwards.md).
- Settings has "Claude Code and Codex": the lines to add askcat-mcp to them for good (`claude mcp add …`, `codex mcp add …`), to copy,
  with a token's place marked for you to fill in. The same is in docs/outwards.md.
- A card asking to make a change can now show a plan to work with, under its first line: rows you untick to leave them out, choices,
  fields to fill in (for apps whose tools give one; corecat 1.12). Only what you keep is done; unticking everything is the same as
  Don't. In an app's askcat box it works the same way.
- A model can ask you with a small form when what you asked is unclear (`ask_person`): options, rows, fields, with Send and Skip. Your
  answer goes back to it; Skip tells it you skipped. No mode answers a question for you. Outside models always have it; the server's own
  get it when the question is about choosing or planning. It isn't given where it can't be shown (a program with an agent's token).
- Through askcat-mcp (OpenCode, Claude Code, Codex), a change with such a plan first answers with it in plain words, numbered; your typed
  reply goes back with the next call (docs/outwards.md).
- The askcat box in other apps can show a chat's earlier turns again: only your own chats begun from that app's box.
- Skills that come with your apps (corecat 1.12): an app can carry skills of its own, and askcat uses them in every chat, temporary
  ones and the apps' askcat boxes too, named `<app>:<name>`. The chat's Skills menu lists them under "From apps", with the app's name,
  and you can turn one off for that chat; Settings → Skills lists them too. They can't be edited, and a model can't change them. With
  the server's own models only those near your question are offered (by meaning, as the apps' tools are); outside models see them all.
- When an app's tool makes a change it can undo at once (corecat 1.12's steps: a plan of many changes is one step), the finished answer
  shows Undo with what it did, then Redo. If it was undone already (in another tab, the app's own Undo or the box's), it says so. The
  steps are kept with the answer, so they're still there after a reload, for as long as the server keeps them (a week). The model can
  undo one too (`<app>_undo`): it asks you first as the chat's mode says, and it stays offered in a chat that has a step of that app.

## 1.0.0-dev.38 (a development build, 2026-12-23)

- The workspace button opens a small menu, On or Off, like the web search button beside it, instead of switching at a press and
  showing a long message. It stays lit while the workspace is on. Where code can't run, the menu says so in one short line; in a
  temporary chat, or with a model that can't use tools, it says why in a few words and neither can be chosen. On a narrow screen the
  same two choices are in the permissions menu.

## 1.0.0-dev.37 (a development build, 2026-12-23)

- Your other apps on the server no longer need turning on in a chat: every app your account may use is there in every chat (temporary
  ones too), unless the admin keeps it from you. Ask about "the paper I was reading" or "the tabs I saved yesterday" without naming an
  app, and askcat uses the app's tools. The Apps menu's apps, and their "Read only" and "All", are gone from the page and the terminal
  app (/apps is gone; outside MCP servers keep their own switch, now in the message box's MCP servers menu and the terminal's /mcp).
  What chats had set there is ignored.
- With the server's own models, each question is given only the tools that fit it, chosen by meaning with the server's embedding
  model (bge-m3): the one or two apps nearest the question, their tools that read and their nearest that change, at most 12, and the
  apps the chat has used. Outside models get every tool. Without an embedding model, every tool that reads is given. Any change still
  asks first, as the mode says.
- Settings has "What askcat can reach": your apps on the server and their tools, by what reads and what changes.
- Other apps' embeddings no longer slow chats: each batch waits until nobody's answer is going or waiting, the server's Ollama lets the
  embedding model go 30 seconds after (an app may ask for more, up to 10 minutes), and each answer says how many chats and tool runs are
  going, for an app to go slower.
- Answers in a long chat no longer start with "[Summary of the earlier part of this conversation, written by askcat. …]". The summary
  of a long chat's early part is now given to the model at the end of its one system message, under a plain heading ("Earlier in this
  chat (summary):"), not as a second system message, which some models (gemma's among them) read as part of the chat and copied. If a
  model writes that line or the old one out anyway, in English or Korean, askcat takes it out before the answer is shown and kept, and
  answers kept before this are shown, and read by the model again, without it. A new summary never carries the line on from an answer
  or an earlier summary.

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

## Development builds before 1.0.0-dev.33

What the first development builds brought, before each had notes of its own.

**In them**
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
