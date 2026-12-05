# RefBoard — Agent Guide

Local PureRef/Miro-style reference board. Drive it with `refboard_cli.py`: every change is one
undoable history step, shows up live in the open app, and the CLI starts the server if it is down.

## Start here
The paths below are exact and already correct. **Do not search for files, do not check Python, do not run `--help`.**
Run this first; it lists the projects:
```
"{{PY}}" "{{CLI}}" projects
```
Every other command has the same shape: `"{{PY}}" "{{CLI}}" <command> …`.
In PowerShell put `&` in front: `& "{{PY}}" "{{CLI}}" projects`.
Below, `$PY $CLI` is short for these two paths: write the full paths, or define them first in the same
PowerShell command (`$PY = "{{PY}}"; $CLI = "{{CLI}}"; & $PY $CLI projects`) — variables don't carry over to the next command.

Board commands need `-p <project_id>`. `projects` lists projects, most recently used first, and marks the one open in the app ("this board" = that one).

## First time (only if the CLI says "RefBoard seni tanımıyor")
Introduce yourself once: `& $PY $CLI register --actor <short-id> --name "<Your Name>" [--skills-dir <dir>]`.
`--skills-dir` = the user-level folder your app loads SKILL.md skills from, if it supports them;
RefBoard then installs and updates its skill there. Claude Code, Gemini CLI, Codex and Kiro need nothing.

## New board (aim: ≤ 5 tool calls)
1. `& $PY $CLI project-create "Ad"` (empty board) — or pick an id from `projects`.
2. Get images; each command prints the new `ast_…` ids **and a sheet PNG path** — open that one image to
   see all of them (labelled with ids) and sort by what they actually show, not by title:
   - Pinterest search: `pin-search "japanese zen garden" -n 12 [--random] [--offset 10]`
   - Pinterest board: `pin-board <url> [-n 10] [--random] [--offset 20] [--section "Ad"]` (no `-n` = all; `pin-sections <url>`)
   - Single pins: `pin <pin_url|pin.it|i.pinimg.com…>`
   - Anything else: download it yourself, then `import-file <paths…>`. Never invent URLs.
   - Already in the library: `assets --unused -p <id> --limit 24` (also prints a sheet).
3. One `batch` (atomic — any error saves nothing and names the op #). End each frame with
   `pack_frame` + `"fit":true` so images fill the frame and the frame hugs them.
4. Read any `UYARI:` lines (overlaps, covered titles, overflow) and fix them in the next batch.
5. `snapshot -p <id>` → open the printed PNG once (ids drawn on it; also prints lint).

## Follow-ups while chatting with the user
Don't re-run `board`/`snapshot` every turn — the ids you created are in your context.
- "this image", "I resized/moved it", "how does it look?", "the one I selected" →
  `changes -p <id> --view`: what the user changed since your last action + what is selected in the
  app, and a PNG of exactly those parts. Open it, judge, fix with one batch if needed.
- Look at anything: `view <item|note|frame id…>`, `view sel` (user's selection), `view --region x,y,w,h`.
  `--max-dim 600` = cheaper image (default 900). Big board: `board --brief` or `board --frame <id>`.
- Small edits need no file: `batch '[{"type":"pack_frame","frame_id":"f1","fit":true}]' -p <id>`,
  or the shortcuts `move`, `update-item`, `pack <frame> --fit`, `note-add`, `frame-update`…

## Batch format
A JSON array (file path, inline string, or `-` for stdin). Each object = `type` + only the fields
below (anything else is rejected with the allowed list). Ids you set can be used later in the same batch.
```json
[
 {"type":"create_frame","id":"f_arch","title":"01 · Mimari","subtitle":"Dor düzeni","x":0,"y":0,"w":1100,"h":760},
 {"type":"create_frame","id":"f_light","title":"02 · Işık"},
 {"type":"place_asset","asset_id":"ast_…","frame_id":"f_arch","is_primary":true,"note":"sütun oranı"},
 {"type":"place_asset","asset_id":"ast_…","frame_id":"f_arch"},
 {"type":"pack_frame","frame_id":"f_arch","fit":true},
 {"type":"create_note","text":"Kurallar…","x":0,"y":-260,"w":300,"h":170},
 {"type":"create_arrow","from":"f_arch","to":"f_light","label":"geçiş"}
]
```
| type | fields |
|---|---|
| create_frame | id, title, subtitle, x, y, w(960), h(680), color, bg_opacity(0) — no x/y ⇒ right of existing frames |
| update_frame / delete_frame | frame_id + fields |
| place_asset | asset_id, frame_id (auto-packs) or x/y, w(280), h(auto), z, is_primary, grayscale, flip_x, opacity, note, auto_pack |
| update_item | item_id + x, y, w, h, z, is_primary, grayscale, flip_x, opacity, note |
| move_items | item_ids, frame_id or x/y or dx/dy |
| delete_items | item_ids (library asset stays) |
| pack_frame | frame_id, gap(20), fit (true = resize images to fill the frame, frame snaps to content) |
| create_note / update_note / delete_note | id/note_id, text, x, y, w(280), h(170), color |
| create_arrow / delete_arrow | from, to (**frame ids only**), label / arrow_id |
| set_grayscale_all | enabled |

## Geometry
- A frame's title floats ~45 px **above** its `y`; keep ≥140 px between frames.
- A note at (x,y) covers down to y+h — above a frame at y=0 use y ≤ −230.
- An item belongs to the frame that contains its center. `lint -p <id>` lists every problem.

## Safety & housekeeping
- One agent per project at a time: if a write returns (423) "Bu projede şu an … çalışıyor", another agent holds that project — tell the user, work on a different project, or retry later. Don't loop on it.
  When you finish a task on a project, run `release -p <id>` so another agent can use it right away.
- Every batch is already undoable (`history`, `undo`, `redo`) — no backup needed for normal edits.
- Take ONE `backup "pre-reorg" -p <id>` before a big reorganization of a board the user built
  (unchanged boards are not re-saved; only the newest 10 agent backups are kept). `backups`, `restore <id>`.
- Never delete library assets or projects unless the user asks.
- Other: `export-png out.png [--frame id]`, `export-folders [--target dir]`, `grayscale-all on|off`,
  `--json` for machine output. REST: `POST /api/projects/{id}/actions` `{"actor","summary","actions":[…]}`.
