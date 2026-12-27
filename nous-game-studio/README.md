# Nous Game Studio · 0.7.1

**Where is that in my engine?** Start with the Godot doorway lighting card in the workbook. Compare matched engine renders, then extract the embedded editable project to a fresh folder. Only change `DoorwayLight` → Light → Energy, not global exposure or the face light. Before/After in the card shows captures, not a running editor.

**Keep this part** carries the directions you approve into later drafts for the same project. Open a named project notebook and pin the actual sentence, e.g. “Don’t send the other fighter farther.” Review changes against it before copying the brief. If a request conflicts with a supported pin, revise the request or explicitly change the note; neither produces a game edit. The first conflict checks cover outward knockback and face readability versus silhouette. Other notes still travel with the brief for human review, not as guarantees.

The workbook stores intentional pins in this browser. Export a `.crew-pins.json` copy to back it up or use it with the Hermes crew. Chat’s `studio_pins` uses only the chosen file; it does not read your browser notebook, open an engine or silently sync the two. Re-import a fresh copy to move updated notes back. Local workbook text is not sent to Hermes. Notes you choose to review in chat are visible to that chat’s configured model.

**None of these** lets you reject the suggestions without restarting. Answer one question about what the player should notice, then edit or copy the crew brief. The original request stays with the draft. Workbook answers and edits stay in this tab only; nothing is saved, sent, or applied automatically.

**Show me the difference: lighting** opens a visual chooser in the offline workbook. Pick a thumbnail to compare it against a neutral Blender render of the same original scene. Choose **That’s the one** to reveal the technical term and edit the brief. It does not launch Blender, change a game, or send the brief. Lighting searches also open the chooser automatically; explicitly excluded effects are not offered.

## What's that called?

Describe the symptom, not just the effect name: “the camera makes me seasick,” “my jumps feel floaty,” or “the walls look like plastic toys.” The local workbook and crew tool share the same sets of related phrases, contrast questions and starter briefs. These are suggestions, not diagnoses; an unknown description is better than an invented technical term.

Ask **“What's that called? My punch needs more weight.”** Hermes offers distinct meanings instead of applying changes. Choose one to see a before/after example and a brief you can edit or hand to another agent. To browse privately, open **studio-words.html** from the distribution in any modern browser. Type or use your device’s dictation; the page does not record audio. No editor, server, game project, or account needed for the local workbook. Asking in chat shares the description with the configured chat model. Nothing is automatically sent or built.

The starter catalog includes Lauren Tan’s design list and a curated selection from Ziwen’s technical sheet, with original explanations and examples, not every rendering term. Sources: [Lauren Tan](https://x.com/poteto/status/2131783153215766591), [Ziwen](https://x.com/ziwenxu_/status/2132028116604178724), and [Maddy Thorson on jump forgiveness](https://www.mattmakesgames.com/articles/celeste_and_forgiveness/index.html).

## Check the folder a player receives (Windows Godot)

Use a trusted, unpacked Windows export: one game `.exe` with its matching `.pck` and intended companion files. Do **not** use a source project, installer or untrusted download. The checker actually executes the game. A temporary copy, redirected saves and process cleanup are not a security sandbox or a clean Windows VM. A present EXE and pack do not establish that an export command passed.

For a one-off offline run, `python delivery_check.py --help` shows the local options. For repeat runs from Hermes, authorize one exact delivery locally from the installed plugin folder, e.g.:

```text
python delivery_plan.py --folder "D:/Shipping/MyGame" --exe MyGame.exe --probe res://qa/check.gd --out "D:/PrivateQA/approved.json"
```

The probe must already be in the shipped PCK. Omit `--probe` for a launch-only check; it cannot certify a gameplay action. Put the **printed path and hash** in the `delivery_plan_path` and `delivery_plan_sha256` fields of `hermes plugins config nous-game-studio`; select the matching trusted Godot editor in `godot_path`. Ask Hermes **“Run the approved delivery check.”** Changing a file, adding a sidecar or switching the action requires new local approval. No chat argument can choose an executable. The result separates shipping artifacts, release startup, gameplay evidence on the same pack, and cleanup. A forced shutdown is not a clean pass.

## Check work you already made

For Beach Fishing, configure `delivery_node_path` and `delivery_showdown_path` only if that offline runtime is part of the intended setup. The game's adapter must still ship beside the pack. External dependencies are reported, not installed. See `delivery_templates/README.md` for the receipt and the generic gameplay-test format.

- **Check this Blender prop in my Godot scene.** Give `studio_asset_check` the absolute paths to a text `.tscn`, the original static `.glb`, and the revised `.glb`, plus the original model’s `res://` reference from the scene. The check does not execute game scripts or duplicate the project. Open the returned comparison and look at visual and collision bounds separately. This is not a general physics simulator. For supported geometry, open the separate `bounds_proxy` project in Godot and run it: **1/2** original/revision, **C** collision, **E** drop at the visible edge. It uses boxes, not your source scripts or art.
- **Did Unreal preserve my edits?** Use the bundled `ue_change_templates/` snapshot exporter before and after a reimport in a disposable editor copy. Give the two snapshots to `studio_unreal_change`. It does not operate Unreal for you or change either snapshot.
- **Why did packaging fail?** Give `studio_build_doctor` a local Godot or Unreal `.log` or `.txt`. Open its report; follow the specific diagnosis in your own project, run the build again, and pass the second log as `followup_log`. An unrecognized log or a missing error is not proof the fix worked.

**Privacy:** these checks never upload input files, train a model, or apply changes to a source game. In Hermes chat, the paths you type and the tool receipt are visible to the configured model; detailed findings stay on disk unless you opt into `share_findings`. To keep even filenames out of chat, run the included CLI directly with Python; it needs no account or Hermes SDK. It prints to the terminal, writes no report by default, and accepts absolute local paths only:

```text
python -B studio_local.py godot SCENE.tscn ORIGINAL.glb REVISION.glb res://props/platform.glb
python -B studio_local.py unreal BEFORE.json AFTER.json
python -B studio_local.py doctor FAILED.log REBUILD.log
```

For the Godot comparison, add `--html` and redirect stdout to a **new** `.html` in a private review folder. Opening this local file does not launch the game. A review finding is a reason to inspect, not permission to replace the original.

## Compare a real level edit

Point `studio_stage_edit` at the **trusted local v0.7.6 Legends** `project.godot` (not a shared/half-merged checkout). The first supported edit targets the **left marble side platform on Hermes Weaver**. The tool builds two independent snapshots from files on disk, including your unrelated hand edits, and returns a unified diff. This costs roughly two project copies. It never opens or writes the source project. The returned `Review platform.cmd` starts a private local comparison page; Play opens a native Teknium vs Doge Man match. Close that window before starting the other. Keep original / Keep wider changes only the private working-copy selection. Both remain available and can be opened in Godot for further editing. `studio_stage_choice(run_id, "show")` returns the selected project. No automatic merge, deletion, or public release.


A private Hermes Agent workbench for making a playable idea and carrying the same art between Blender, Godot and Unreal. This is the **maker's tool**, not the player-facing Hermes Arcade. It doesn't modify an existing game or publish a cabinet.

## Try it in a chat

- **“Build me a private 2.5D jump test. Give me the Godot project, Blender source and what actually passed.”**
- **“Make a second version with 15% more jump speed. Keep my first build.”** This regenerates a recipe with a parent receipt. It does not clone manual edits from your parent project.
- **“Export the static mesh `Scoreboard` from my trusted `D:/Art/Set.blend` and show me the Godot preview project.”** Supply your actual file and exact object name. The original stays untouched.
- **“Take that run's GLB into a fresh Unreal project. Run the editor import check.”** Specify that the editor should run; without that request the default is staging only.
- **“Inspect this GLB before we bring it into the game. How many triangles, materials, skins and named animations does it have?”** Metadata is not a rendering benchmark.

## Tools and evidence

| Tool | What you get | What it does not prove |
|---|---|---|
| `studio_status` | Installed engine paths and profile-local output root | That an editor can launch |
| `studio_inspect` | Bounded read of one GLB, `project.godot` or `.uproject`; never executes project code | Working scripts, deform quality or frame rate |
| `studio_export_prop` | Exact static mesh, binary glTF, editable Godot viewer, headless mesh-instance check | Cosmetic or rig approval |
| `studio_build` | Original editable Blender art; a playable Godot starter; recipe checks; optional jump scale | A general natural-language game compiler |
| `studio_unreal` | New UE project and import procedure for the same asset, optional real editor check | Godot gameplay converted to Unreal, a cooked build or browser play |
| `studio_runs` | Last 30 runs, or the full receipt and absolute outputs of a specific run | An interrupted build completed |

Open the returned `.blend` in Blender, `project.godot` in Godot, or `.uproject` in Unreal. On build failures, use the error and per-run logs. A `started` receipt is not success. Blender/Godot/Unreal keep their own caches. Keep enough disk space for native import, particularly Unreal. Source is never sent to an AI asset service by these tools.

## Installation

Requires a Hermes Agent version with the Python plugin SDK. Unzip the `nous-game-studio` directory under the **intended profile's** `plugins/`; do not overwrite another installation. From that profile run `hermes plugins enable nous-game-studio`, then start a fresh chat. Remove access with `hermes plugins disable nous-game-studio`. Runs live in the SDK's profile-local plugin data directory separately from the plugin. `hermes plugins config nous-game-studio` sets trusted absolute executable paths (`blender_path`, `godot_path`, `unreal_path`) if discovery misses a local install. Settings are operator configuration, not shell commands. Windows is the exercised environment; other platforms may need manual paths and are not certified.

Use your installed engines; no provider credential, editor marketplace plugin or paid generation call is needed. Don't give this tool untrusted `.blend` downloads. Disabling embedded auto-execution is a precaution, not an OS sandbox. Use packed local textures for portable props. This revision handles rigid props, not a round-trip character rig editor.

## Development

`python -m unittest discover -s qa -v` runs the core SDK checks. Set `STUDIO_ENGINE_TESTS=1` to include a real static prop export and import. `hermes plugins manifest . --check`, `hermes plugins validate . --require-sdk` and `hermes plugins doctor . --ci` check the package. `python qa/package_plugin.py NEW_DIRECTORY` builds a source-only private distribution from an explicit allowlist; no external builds, research caches or production assets go into it.
