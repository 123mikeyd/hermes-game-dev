# Studio Preview · Unreal Engine 5

`SourceArt/Studio.glb` is the original model. This project starts as a recipe: there is no map until the editor builds it. Target: UE 5.8 with the bundled Python and Interchange plugins. No Python wheels, C++ compiler, game project or marketplace assets required.

## Build on another workstation

Copy the whole freshly staged folder. Close any editor using it. From a terminal replace the three absolute paths below (PowerShell: prefix the command with `&`). On macOS/Linux use your installed `UnrealEditor` executable instead of `.exe`.

```text
"/path/to/UnrealEditor-Cmd.exe" "/path/to/StudioPreview.uproject" -run=pythonscript -script="/path/to/Automation/build_preview.py" -unattended -nop4 -nosplash -nullrhi -nosound
```

Alternatively, in the freshly staged project only, use **File > Execute Python Script** and choose `Automation/build_preview.py`. It refuses to replace previously imported assets or maps. If converting or retrying a failed build, use a new staged copy. Do not point the script at an existing game. A missing startup-map warning before the first build is expected.

After success open `StudioPreview.uproject` and `/Game/Studio/Maps/StudioPreview`. Select **Studio Overview** in the Outliner and pilot the camera, or press Play to view the scene. This is an asset preview, not a packaged game. The GLB scene import preserves mesh placements. Imported packages are under `/Game/Studio/Imported`.

`unreal-receipt.json` records the host staging/verification state; a standalone manual editor run writes `editor-result.json` separately. Inspect that result for a saved/reloaded map, mesh instances and actual engine version; process exit alone is not proof. Headless verification does not test rendered appearance, PIE or packaging. See `Saved/Logs` for editor diagnostics.
