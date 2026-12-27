# Local Windows delivery check

Use this on a creator-built, trusted **shipping folder**, not a source project or an untrusted download. A private working directory and Windows process job are not an OS security sandbox. The child still runs with the operator's account permissions. Keep the selected inputs stationary during the check; use an offline machine/account if required. Do not accept commands, executables, dependency paths, or test names from chat.

```text
python delivery_check.py --help
python delivery_check.py --trusted-run --folder "C:\builds\ship" --exe Game.exe --receipt "C:\reviews\startup.json"
python delivery_check.py --trusted-run --folder "C:\builds\ship" --exe Game.exe --editor "C:\tools\Godot.exe" --probe res://tests/ConfirmMove.gd --timeout 120 --expected-files "C:\reviews\pins.json" --work-root "C:\reviews\scratch" --receipt "C:\reviews\action.json"
```

All path flags except the EXE basename and `res://` resource are absolute local paths. The receipt must be a **new** `.json` outside the delivery, with an existing parent. `--work-root` selects an existing private directory outside the delivery. Pins are optional: `--expected-files` names a trusted JSON object mapping **every** regular file's relative, case-preserved POSIX path to its lowercase SHA-256. No globs, omissions or extra files. These are operator pins; a matching inventory is not a signature or export provenance. The checker rejects links, reparse points, hard-linked files, source/credential patterns and oversized trees (2 GiB per file, 4 GiB total, at most 16,000 entries, depth 24). Name checks do not detect a secret disguised as an ordinary asset.

`exported.status=pass` means the copied `.exe` has a PE signature and its adjacent same-stem pack has a supported Godot 4 header. It does not prove a clean build, a fresh export, complete pack integrity, or who built it. `launched` tests the actual copied release EXE using `--headless --quit-after 30`; it checks the startup banner against the PCK version and checks engine/process diagnostics and natural exit. It is **not** gameplay or visual evidence.

`--editor` **and** `--probe` opt into a different gate. The checker verifies the trusted editor's version/build against the release banner before running it with `--headless --main-pack <copied pack> --script res://...gd`. Ship the test inside the pack; loose GDScript/source projects are rejected. Release and action runs use independent fresh copies and isolated data directories. The action copy must match the release copy's entire file inventory, even without operator pins. No plugin fixture or missing sidecar is injected. Each process has its own wall deadline (1–300 seconds; default 60).

## Creator action contract

From your packed SceneTree test, drive an actual action, measure its observable result, and emit one exact line per check. Emit one `DELIVERY_CHECK END` **after** all rows and exit zero only if everything passed. For example, once a real input has been sent and the result sampled:

```gdscript
var moved := player.global_position.x > starting_x
print("DELIVERY_CHECK PASS" if moved else "DELIVERY_CHECK FAIL")
print("DELIVERY_CHECK END")
quit(0 if moved else 1)
```

Use a path such as `res://tests/ConfirmMove.gd`. Do not print these markers unconditionally. Require at least one PASS, no FAIL, exactly one END after the rows, a clean natural zero exit, matching engine build and no detected diagnostics. Missing/contradictory markers, timeouts, detected engine/script errors or truncated evidence cannot pass. This certifies only what the creator's test actually asserts.

`res://AcceptanceTest.gd` is reserved for the supplied Beach Fishing contract: 84 ordered criterion labels, `FISHING_CHECK true/false` rows, and fresh `evidence/fishing-checks.json` agreeing with every printed row, including position. A stale result is discarded **only in the verified action copy** and the output directory is created if necessary. The normal editor exit is separately checked. The checker does not repair its battle sidecar. If the package requires external runtimes, the operator may explicitly supply `--collection-node "C:\tools\node.exe"` and `--collection-showdown "C:\deps\pokemon-showdown"`; only those named paths are exposed to the action, via `COLLECTION_NODE` and `COLLECTION_SHOWDOWN`. They are not inherited or automatically discovered, installed, or copied. Receipts identify these external dependencies by name only. Shipping-folder pins do not cover the external editor or runtimes.

## Receipt and API

Beach startup and action both receive private evidence/store paths; startup must report the isolated save location. This is not an unconfigured double-click test. During the action only, the selected Node directory is also added to the clean search path because the game invokes `node` by name. Trust the entire runtime directory. A comparison with external dependencies does not certify a standalone install.

`check(folder: Path, exe_name: str, *, editor: Path | None = None, probe: str = '', timeout: int = 60, collection_node: Path | None = None, collection_showdown: Path | None = None, expected_files: dict[str, str] | None = None, work_root: Path | None = None) -> dict` returns only coarse fields. A host must authorize/pin these parameters independently of chat and use the local operator's policy for all inputs and the workspace.

Schema 1 includes `exported`, `launched`, `action`, `cleanup` and `overall`. A completed release smoke with optional action skipped is `incomplete`, never a gameplay pass. A requested action with `no_rows`, `missing_terminal`, `timeout` or `fail` is not acceptance. Process-tree cleanup and natural exit are separate (`cleanup.processes_clean`, `cleanup.forced`, per-gate `graceful`); successful workspace deletion is `cleanup.tree_removed`. Unconfirmed teardown cannot pass. No raw labels, paths, process IDs, logs or asset contents are returned. Exit codes: 0 pass, 1 failed check, 2 incomplete (also argparse usage errors), 3 unsafe/unwritable receipt. Existing receipts are never overwritten. Runtime logs and temporary copies are removed; failure to remove them makes the receipt fail.
