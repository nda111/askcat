# Skills (task 41): the design

Status: built on branch `next-2c-skills` (2026-12-23). The format is the Agent Skills specification (agentskills.io/specification,
read 2026-12-23): a folder with a SKILL.md whose YAML frontmatter has `name` (1-64 lowercase letters, digits and single hyphens, the
folder's own name) and `description` (1-1024 characters), and may have `license`, `compatibility` (up to 500), `metadata` (text to text)
and `allowed-tools` (experimental: tools named with spaces between); scripts/, references/ and assets/ beside it. This design doc is new:
`tools-and-ask.md` (step 1) is on branch `next-1-design`, not on this one, so skills got a file of their own rather than a section there.

## 1. Where skills are kept

In the account's files, **My files, AppData/askcat/skills/<name>/**, not in a folder of its own at the top of My files ("My
files/askcat/skills"). corecat gives each app one folder it may write in, AppData/<app>, and nothing else of My files: askcat
(`Who(user, 'askcat', picks=True)`) can read what the person picks, but making "My files/askcat" would need a grant askcat doesn't have,
and asking for one would make askcat the only app that writes outside its own folder. AppData/askcat is where askcat already keeps the
person's chats as files, its workspaces, exports and pictures, so skills sit with the rest of askcat's files, in the same storage: they
sync with the account, take versions and the trash like every file, and the person sees and changes them in dbcat. What askcat adds
about a skill (where an import came from, the commit) is kept in its own table, never written into the person's SKILL.md.

## 2. In a chat
- A chat's Skills menu (in the message box, beside Apps) turns the account's skills on: all (`'*'`), or some by name. A new chat has them
  as Settings → Skills → "In new chats" says (all on by default, the user's word of 2026-12-23). A temporary chat uses them but has no
  `change_skill`.
- The model is told each skill's name and description, and nothing more (`skills.told`, one block in the system prompt, right after the apps' tools). The
  `skill` tool loads one: its body, and the list of its files (scripts marked); with `file`, one of its files (references/…).
- Scripts: askcat never runs a skill's script itself. With a workspace that may run programs, and a mode that lets askcat change the
  workspace by itself, loading a skill copies its files into the workspace (skills/<name>/), where only the `run` tool runs them, in the
  sandbox, as any program there. Otherwise the model is told the scripts can't be run, and why.
- `allowed-tools` only narrows: after a skill that names some is loaded, the rest of the answer has only those of the chat's own tools
  (and `skill`). A name is the askcat tool's, or another harness's (Read, Bash(…), WebSearch, …) mapped onto askcat's. Nothing is
  pre-approved by it: what asks first still asks.
- `change_skill` writes one file of a skill (or makes one), and always asks first, whatever the mode and whatever was allowed for the
  chat; its card shows all of what would be written. Settings → Skills makes and edits a SKILL.md too.

## 3. Importing
- A GitHub repository (all its SKILL.md folders found; several: the person picks), a folder of one (…/tree/<ref>/<path>, or a SKILL.md's
  …/blob/ address), owner/repo, or a skills.sh page (skills.sh/<owner>/<repo>/<skill>: the folder of that name, else the SKILL.md whose
  `name` it is).
- Fetched at one commit through GitHub's API (the commit, the tree) and its raw files, without a sign-in, by net.py's public client.
  Caps: SKILL.md 256 KB, any other file 2 MB, 10 MB and 200 files in all, checked against the tree before anything is fetched.
- Nothing is kept by looking: the page shows all of SKILL.md and every file (each opened to read; scripts marked, with a warning; one
  from skills.sh with a warning that its listings have been malicious and install counts are no trust). Kept only when the person says,
  over one of the same name only when told it's there. An update is the same look at the place it came from, never by itself.

## 4. The CSW Studio skill
`askcat_server/bundled/csw-studio/SKILL.md` (English): which app holds what, read before change, scopes and how to get more (the
words of task 37). Settings downloads it as a zip of its folder. `askcat code` puts it for the run where each harness reads a project's
skills in the working folder (Claude Code `.claude/skills/`, OpenCode `.opencode/skills/`, Codex `.agents/skills/`, as their docs say),
never over a file or folder that's there, and takes it away after the run if it's still as it was put.

## 4b. The apps' own skills (corecat 1.12.0)
- An app ships `skills/<name>/SKILL.md` (and text under `references/`; no scripts) in its plugin's package. corecat reads them once as
  the server starts and lists them for an account (`core.tools.skills(user)`: the running apps the admin hasn't turned off); askcat
  leaves out those of apps its own admin keeps from the account (askcat_app_tools), and names each `<app>:<name>`.
- On in every chat, temporary ones and AskBox questions too; the chat's Skills menu turns one off with `-<app>:<name>` in the chat's
  `skills` (no new field, no table). Settings lists them read-only (GET /skills: `apps`).
- The `skill` tool loads one's body (corecat gives it without its frontmatter) and reads a file of it through
  `core.tools.skill_file`, which answers only for the files it lists. `change_skill` refuses `<app>:` names.
- corecat gives only `name` and `description` of the frontmatter, so an app's `allowed-tools` doesn't narrow anything.
- The server's own models: `apppicks.pick_skills` tells only those near the question (SKILL_LOW 0.50, within SKILL_NEAR 0.05 of the
  nearest, 3 at most; tests/real_skill_picks.py, bge-m3); the others on in the chat can still be loaded by name. No embedding model:
  all are told. Outside models: all.

## 5. Limits
- The frontmatter is read by a small YAML reader of askcat's (the server has no YAML library): plain, quoted and block values, a map,
  a list. Anything else is said as a problem, never guessed.
- `Bash(git:*)` narrows to the `run` tool as a whole: askcat can't hold a program to one command.
- GitHub only (no GitLab, no private repositories); GitHub's limit of requests without a sign-in is per server address.
