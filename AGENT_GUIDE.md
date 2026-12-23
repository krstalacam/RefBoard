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
{{FALLBACK}}

Board commands need `-p <project_id>`. `projects` lists projects, most recently used first, and marks the one open in the app ("this board" = that one).

## First time (only if the CLI says "RefBoard seni tanımıyor")
Introduce yourself once: `& $PY $CLI register --actor <short-id> --name "<Your Name>" [--skills-dir <dir>]`.
`--skills-dir` = the user-level folder your app loads SKILL.md skills from, if it supports them;
RefBoard then installs and updates its skill there. Claude Code, Gemini CLI, Codex and Kiro need nothing.

## New board (aim: ≤ 5 tool calls)
1. `& $PY $CLI project-create "Ad"` (empty board) — or pick an id from `projects`.
2. Get images; each command prints `ast_…` ids **and a sheet PNG path** — open that image to sort by visual content:
   - Pinterest search (supports multiple queries in 1 call): `pin-search "zen garden" "moss stone" -n 10 [--random] [--offset 10]`
   - Pinterest board: `pin-board <url> [-n 10] [--random] [--offset 20] [--section "Ad"] [--sheet|--no-sheet]`
   - Single pins: `pin <pin_url|pin.it|i.pinimg.com…>`; local images: `import-file <paths…>`
   - Library browse: `assets --all --sheet-size 25 [--page N]` (paginated 5×5 sheets with ratio & palette), `--unused`, `--used`, `--dupes`
3. One `batch` (atomic; `--dry-run` checks schema + lint without saving). End each frame with `pack_frame` + `"fit":true` (automatically reflows overlapping frames below), or finish with `layout_frames`.
4. Only set `is_primary: true` when the user explicitly asks for a primary/hero reference.
5. Then do the check loop below before you answer.

## Check, fix, check again (required after every layout change)
Never tell the user it is done from the command output alone; look at the result yourself.
1. `snapshot -p <id>` and **open the PNG** (it also prints the lint warnings). For a small edit, `view <changed ids…>` or `view --region x,y,w,h` is enough.
2. Fix every lint warning about something you placed (exact `dx`/`dy` are printed; usually `pack_frame` + `"fit":true`, then `layout_frames`).
3. Judge the picture, not only the numbers: does each image fit its frame's title and what the user asked, is anything a duplicate, cropped, watermarked or unreadably small, is one frame crowded and another nearly empty, does any note or arrow cover a picture? Replace or move what is wrong.
4. Look again after fixing. Stop when lint is clean and nothing looks wrong, at most 3 rounds; if something still remains, say what it is.
Things the user placed are theirs: report problems there, don't rearrange them unasked. Text-only edits and marks (rename, note text, like/dislike) need no snapshot.

## Follow-ups while chatting with the user
Don't re-run `board`/`snapshot` on turns where you changed nothing — the ids you created are in your context.
- "this image", "I changed/selected it", "how does it look?" → run `changes -p <id> --view` first (`changes` = user steps since your last action + app selection; `history` = full log).
- Find items by visual state (grayscale, flipped, primary, note, feedback) → `board -p <id> --where grayscale` or `items -p <id> --grayscale --flip-x --feedback reject`.
- Look closely at anything: `view <id…>`, `view sel`, `view --region x,y,w,h` (`--max-dim 600` = cheaper).

## Likes — what the user approved / rejected
The user marks pictures in the app (two thumb buttons at the top of the right-click menu, or keys `J` = liked / `K` = disliked; pressing the same mark again removes it) instead of sending you screenshots.
The app has no filter or reset buttons for this: **you** list, filter and reset marks with the commands below.
A mark belongs to the board item: `feedback` = `approve` (liked), `reject` (disliked), `star`, or none. Learn from the liked ones, avoid what was disliked.
- `likes -p <id>` → counts (board + per frame, cheap). `likes -p <id> --liked | --disliked | --unrated | --starred [--frame <fid>] [--per 25] [--page N]` → item list (item id, asset id, title, frame, note) **and one clean contact-sheet PNG per page** (25 unobstructed pictures each, only compact item id underneath; 100 likes = 4 pages). Open the PNGs, not each image.
- When the user says "I liked some / look at what I picked" → `likes` first; "what did I just mark?" → `changes -p <id>` (it ends with a "Beğeni: …" line).
- `like|dislike|unlike <item_id…>` set marks yourself. `feedback-reset [--liked|--disliked|--all] [--frame <fid>]` clears them (undoable); reset when the user asks (e.g. "I accepted those, start over") — it is the only way to reset.
- Also: `board --json` (item `feedback`, per-frame `feedback_counts`), `board --where feedback=approve|reject|none`, `items --feedback approve|reject|none`, `assets -p <id> --liked|--disliked`, `export-brief` (liked/disliked flags).
- GIF, animated WebP and short videos (`.mp4`, `.webm`, ≤ 200 MB) import with `import-file` / drag-drop and play in the app; in sheets and PNGs a video shows one still frame (tagged VİDEO).

## JSON schema (`--json`)
- `board --json`: `{project, grayscale_all, feedback_counts:{approve,reject,star,none}, frames:[{id, title, subtitle, rect:[x,y,w,h], color, feedback_counts, items:[{id, asset_id, title, z, is_primary, grayscale, flip_x, opacity, feedback, note, rect:[x,y,w,h]}]}], unassigned_items, notes, arrows}`

## Batch format
A JSON array (file path, inline string, or `-` for stdin). Each object = `type` + only the allowed fields below. Ids you set can be used later in the same batch.
```json
[
 {"type":"create_heading","text":"Bölüm 1: Mimari","x":0,"y":-130,"w":2100},
 {"type":"create_frame","id":"f_arch","title":"01 · Mimari","subtitle":"Dor düzeni","x":0,"y":0,"w":1100,"h":760},
 {"type":"create_frame","id":"f_light","title":"02 · Işık"},
 {"type":"place_asset","asset_id":"ast_…","frame_id":"f_arch","note":"sütun oranı"},
 {"type":"pack_frame","frame_id":"f_arch","fit":true},
 {"type":"layout_frames","gap_x":180,"gap_y":220},
 {"type":"create_note","text":"Kurallar…","x":0,"y":-300,"w":300,"h":"auto"},
 {"type":"create_arrow","from":"f_arch","to":"f_light","label":"geçiş","style":"elbow"}
]
```
| type | fields |
|---|---|
| create_frame | id, title, subtitle, x, y, w(960), h(680), color, bg_opacity(0) — no x/y ⇒ right of existing frames |
| update_frame / move_frame / delete_frame | frame_id + fields (`with_items:true` on update_frame, or `move_frame` dx/dy/x/y moves contents too) |
| layout_frames | gap_x(180), gap_y(220), frame_ids — aligns rows/columns cleanly with contents |
| clear_board | keep_frames(false), keep_notes(false) — clears board items/frames/notes/arrows (assets stay; undoable) |
| place_asset | asset_id, frame_id (auto-packs) or x/y, w(280), h(auto), z, is_primary, grayscale, flip_x, opacity, note, feedback, auto_pack |
| update_item | item_id + x, y, w, h, z, is_primary, grayscale, flip_x, opacity, note, feedback(approve/reject/star/none) |
| set_feedback | item_ids, feedback (`approve`=Beğen / `reject`=Beğenme / `star` / `none`) |
| reset_feedback | mode (`all`/`liked`/`disliked`/`starred`), frame_id or item_ids (optional scope) — clears marks |
| move_items / delete_items | item_ids, frame_id or x/y or dx/dy / item_ids (library asset stays) |
| pack_frame | frame_id, gap(20), fit(false), reflow(true) |
| create_note / create_heading / update_note / delete_note | id/note_id, text, x, y, w(280), h(170 or `"auto"`), color, kind(`note`/`heading`) |
| create_arrow / update_arrow / delete_arrow | from, to (**frame ids only**), label, style(`curve`/`straight`/`elbow`), from_side/to_side(`auto`/`top`/`bottom`/`left`/`right`) / arrow_id |
| set_grayscale_all | enabled |

## Geometry
- A frame's title floats ~45 px **above** its `y`; keep ≥140 px between frames. In multi-row layouts, build/pack top row first or end with `layout_frames`.
- A note at (x,y) covers down to y+h — above a frame at y=0 use y ≤ −230, or use `"h":"auto"`.
- An item belongs to the frame that contains its center. `lint -p <id>` lists every problem with exact `dy`/`dx` offsets.

## Safety & housekeeping
- One agent per project at a time: if a write returns (423), another agent holds it — don't loop. Run `release -p <id>` when done.
- Every batch is undoable (`history`, `undo`, `redo`). Take ONE `backup "pre-reorg" -p <id>` before reorganizing a user-built board.
- Never delete library assets or projects unless the user asks.
- Extra tools: `export-brief --frame <id>`, `palette [--frame <id>] [--place]`, `export-png`, `export-folders`, `--json`.
