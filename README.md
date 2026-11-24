# Minito_OSCPOSE

English | [繁體中文](README.zh-TW.md)

**Minito_OSCPOSE is a Windows desktop tool that turns Unity, MikuMikuDance (MMD), and
Mixamo animation files into a shared 93-channel VRChat Humanoid pose stream.**

It provides a pose library, a live VRM 3D preview, an interactive joint Gizmo, OSC
playback controls, and an optional Unity receiver that can be installed on a
VRChat Avatar 3.0 model.

> AI assistance was used during development. The released features have been
> manually reviewed and tested by a human before publication. See
> [AI Assistance](#ai-assistance).

## What problem does it solve?

Animation tools often produce poses in different formats. Unity uses `.anim` or
editor-exported JSON, MMD uses `.vmd` and `.vpd`, and Mixamo commonly provides
`.fbx` or `.bvh`. Previewing those files and applying the resulting full-body pose
to a VRChat avatar normally requires separate tools and manual Unity work.

Minito_OSCPOSE solves that workflow by:

1. Reading the supported animation formats into one internal animation model.
2. Mapping the result onto 89 Unity Humanoid muscle channels and 4 root channels.
3. Showing the pose on a VRM avatar before it is sent to VRChat.
4. Sending the pose over OSC, either directly or through time-division multiplexed
   (TDM) parameters for synchronized playback.
5. Providing an installable Unity receiver that converts those parameters into
   Avatar Action animator layers and an in-game expression menu.

Minito_OSCPOSE is not an avatar creator, a facial-expression system, or a
replacement for FaceEmo. It intentionally avoids eye, jaw, and blend-shape channels
so another face system can remain in control.

## Main features

| Area | What it does |
| --- | --- |
| Animation input | Unity `.anim` / `.json`, MMD `.vmd` / `.vpd`, Mixamo binary or ASCII `.fbx`, and `.bvh` |
| Pose model | 89 Humanoid muscle channels plus root pitch, roll, yaw, and height (`CH90`-`CH93`) |
| OSC output | VRChat OSC addresses under `/avatar/parameters/...`, with optional TDM synchronization |
| Pose library | Separate `UnityAnim`, `MMDAnim`, and `AdobeMixamo` tabs, search, sorting, three gallery views, zoom, and custom cover images |
| Live preview | VRM/GLB 3D stage with a built-in proxy model, camera controls, GPU acceleration, and a software fallback |
| Pose tuning | Interactive 17-joint Gizmo, direct control of all 93 channels, head/neck and chest/upper-chest coupling, left/right mirroring, and reset tools |
| Workflow | Playback timeline, speed, loop, freeze, mirror, natural rest pose, height control, and `.anim` export |
| Interface | English and Traditional Chinese, light/dark/automatic themes, persistent panel layout, and narrow-window tab layout |
| Unity integration | VRChat Avatars SDK, NDMF, and Modular Avatar receiver with an installer window, generated parameters, animator layers, and menu |
| Performance | Cached parsing and thumbnails, adaptive render quality, and a configurable target frame rate |

## Requirements

### For the portable release

- Windows 10 or Windows 11, 64-bit.
- VRChat and a VRChat Avatar 3.0 project only when streaming into VRChat.
- Unity 2022.3 for the optional Unity receiver.
- VRChat Avatars SDK 3.5.0 or newer.
- NDMF 1.14.1 or newer, below 2.0.
- Modular Avatar 1.17.1 or newer, below 2.0.

The bundled Windows application includes its Python runtime. End users do not need
to install Python.

### For running from source

- Python 3.10 or newer.
- A 64-bit desktop environment with PyQt6 support.
- The packages in `requirements.txt`.

## Beginner guide: use the Windows release

This section assumes you have never used Minito_OSCPOSE before. Follow the steps in
order.

### Step 1: Download the correct files

Open the repository's **Releases** page and download:

- `Minito_OSCPOSE_Portable_v4.0.0.zip` for the desktop application.
- `Minito_OSCPOSE_Unity_v3.1.1.unitypackage` for a VRChat avatar.

The Unity package version is separate from the desktop application version. The v4
desktop rewrite does not change the Unity receiver's format; its current receiver
package version is 3.1.1.

The portable ZIP also contains a copy of the Unity package in its `Unity` folder.

### Step 2: Verify and extract the ZIP

1. Compare the downloaded file's SHA-256 hash with the value in the Release notes.
2. Extract the ZIP to a normal writable folder such as `D:\Tools\Minito_OSCPOSE`.
3. Do not run the executable from inside the ZIP preview.

In PowerShell, the hash can be checked with:

```powershell
Get-FileHash .\Minito_OSCPOSE_Portable_v4.0.0.zip -Algorithm SHA256
```

The portable build is not an installer. Keep the whole extracted folder together;
the executable depends on its neighboring `_internal` folder. The current Windows
executable is not Authenticode-signed.

If Windows SmartScreen displays a warning, verify that the file came from this
repository and that its SHA-256 matches the Release notes before choosing to run it.

### Step 3: Start the application

Run:

```text
Minito_OSCPOSE\Minito_OSCPOSE.exe
```

On first launch, the application creates an `AvaterPose` folder beside the
executable and writes `settings.json` there. If that directory is read-only, the
settings fall back to `%APPDATA%\Minito_OSCPOSE`.

> The folder name is intentionally `AvaterPose` with an `e`. This is the legacy
> project spelling and is used consistently by the scanner.

### Step 4: Put animation files in the library

Create category folders inside the matching source tab. For example:

```text
Minito_OSCPOSE/
├── Minito_OSCPOSE.exe
├── AvaterPose/
│   ├── UnityAnim/
│   │   ├── Standing/
│   │   │   └── Smile Pose.anim
│   │   └── Actions/
│   │       └── Wave.json
│   ├── MMDAnim/
│   │   ├── Dance/
│   │   │   └── Routine.vmd
│   │   └── Poses/
│   │       └── Relaxed.vpd
│   └── AdobeMixamo/
│       ├── Waves/
│       │   └── Cheerful Wave.fbx
│       └── Motion Capture/
│           └── Dance.bvh
└── fbx/
    └── Milfy_Standard_Proxy.vrm
```

Supported extensions are:

- `UnityAnim`: `.anim`, `.json`
- `MMDAnim`: `.vmd`, `.vpd`
- `AdobeMixamo`: `.fbx`, `.bvh`

Files placed directly in a source tab appear in a root category. Empty folders are
not displayed.

Optional category cover images may be named `cover.jpg`, `cover.jpeg`, or
`cover.png` inside the category folder. An optional per-pose image can be placed
beside a pose as `<pose-name>.preview.png`.

### Step 5: Scan and load a pose

1. In the left side of the application, choose `UnityAnim`, `MMDAnim`, or
   `AdobeMixamo`.
2. Click the scan or refresh button after adding files.
3. Select a category.
4. Double-click a pose, or use the gallery's apply action.
5. The pose should appear on the center 3D stage and begin playing when it has a
   duration longer than a single frame.

Browsing and preview generation are cached. A newly added file may take a little
longer on its first load.

### Step 6: Choose your own VRM model

The application includes a proxy model so it can start without additional files.
To preview with your avatar:

1. Click `VRM` in the stage toolbar.
2. Select a `.vrm` or `.glb` file.
3. Use `Fit` to reframe the camera if needed.

For best results, use a Humanoid-compatible VRM with standard hips, spine, chest,
head, arm, hand, leg, and foot bones.

### Step 7: Tune the pose

The center stage behaves like a Unity Scene view:

| Input | Action |
| --- | --- |
| Left-click a joint | Select it |
| Left-drag a selected rotation ring | Tune the associated muscle channel |
| Shift + drag | Make tuning slower and more precise |
| Ctrl + drag | Snap to 5-degree increments |
| Right-drag, or Alt + left-drag | Orbit the camera |
| Middle-drag | Pan the camera |
| Mouse wheel | Zoom |
| Shift + mouse wheel | Zoom more precisely |
| `F` | Fit the avatar in view |
| `R` | Reset the camera |
| `G` | Toggle the joint Gizmo |
| `X`, `Y`, `Z` | Toggle an axis lock |
| `Esc` | Cancel the current drag or axis lock |

Use the `Pose Studio` button, or press `P`, for the larger tuning workspace. It
provides direct sliders for all 93 channels, joint reset controls, left/right limb
copying, full-pose mirroring, and export of the current result as a Unity `.anim`
file.

The `Face Studio` entry is a placeholder in v4. Facial expressions and blend shapes
remain the responsibility of FaceEmo or another face system.

### Step 8: Configure OSC

The default OSC target is:

```text
Host: 127.0.0.1
Port: 9000
```

For the usual same-computer VRChat setup:

1. Open the `Playback` tab in the bottom dock.
2. Leave the host as `127.0.0.1` and the port as `9000`.
3. Click `Apply Target`.
4. Click `Enable OSC Stream` in the stream bar or Playback tab.

The receiver's `Minito/OSC/Enable` parameter is disabled by default. In VRChat,
open the avatar's expression menu, enter `Minito OSC Pose`, and enable
`OSC 動作開關 (Enable)`.

The menu also provides:

- `Freeze`: holds the current pose, useful when another pose or Avatar Pose System
  tool needs to take control.
- `Height`: a radial control for root height.
- `Reset Height`: returns the height control to 50%.

### Step 9: Connect the Unity receiver to your avatar

Skip this section if you only want the desktop preview.

1. Open your VRChat avatar project in Unity 2022.3.
2. Install VRChat Avatars SDK, NDMF, and Modular Avatar through VRChat Creator
   Companion.
3. In Unity, choose `Assets > Import Package > Custom Package`.
4. Select `Minito_OSCPOSE_Unity_v3.1.1.unitypackage`.
5. Select the Avatar root, or a child object inside the Avatar.
6. Open `Tools > Minito_OSCPOSE > Install or Remove Prefab`.
7. Review the dependency status and click `Install Prefab`.
8. Build the Avatar with NDMF and upload it through the VRChat SDK.

NDMF creates the Modular Avatar parameters, FX and Action merge animators, and the
expression menu during the Avatar build. Keep exactly one Minito receiver under an
avatar. The installer reports an error if more than one is present.

To remove the integration, open the same window and choose
`Remove / Uninstall Prefab`, then rebuild the avatar. The installer removes only
Minito marker or prefab objects.

### Step 10: Stop or disconnect

- Click `Freeze` to hold the current pose without cutting the stream.
- Disable `Minito OSC Pose > OSC 動作開關 (Enable)` in VRChat to release the pose.
- Disable `Enable OSC Stream` in the desktop application when you are finished.
- Close the application normally so its worker threads and OSC socket can shut down.

## Important behavior

### Direct parameters and TDM

The receiver can use two mechanisms:

- Direct local parameters such as `Minito/Muscle/15` update the local avatar quickly.
- TDM parameters such as `Minito/OSC/Index` and `Minito/OSC/Value` carry channel
  updates through synchronized parameter buses so other users can see the pose.

The default receiver configuration uses two TDM buses and includes finger muscles.
These settings can be changed on the receiver component before building the avatar.

### FaceEmo compatibility

The 93-channel model covers body and finger muscles plus root orientation and
height. It does not drive Eyes, Jaw, or blend-shape parameters. FaceEmo can continue
to control facial expressions while Minito controls the body pose.

### Settings and caches

- Main settings: `settings.json` beside the executable, or the AppData fallback.
- Pose library: `AvaterPose` beside the executable unless `library.root` is changed
  in `settings.json`.
- Parsed animation cache: `AvaterPose\.minito_cache`.
- Thumbnail cache: also stored under the library's `.minito_cache` hierarchy.
- Startup failure log: `minito_oscpose_startup_error.log` beside the executable.

Derived caches are safe to delete. The application will rebuild them. The legacy
`minito_oscpose_config.json` file is deliberately not migrated in v4.

## Run from source

Use PowerShell from the repository root:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start.py
```

You can also launch with:

```powershell
.\.venv\Scripts\python.exe -m minito_oscpose
```

On Windows, `start.bat` checks `.venv` and `.build_venv` first, then tries `py` and
`python`. The `start.py` launcher can also switch to an existing local environment
when the default Python does not have PyQt6.

Useful diagnostics:

```powershell
.\.venv\Scripts\python.exe start.py --version
.\.venv\Scripts\python.exe start.py --headless-self-test
.\.venv\Scripts\python.exe start.py --stage-benchmark --benchmark-output stage.json
```

## Tests

The repository contains parser golden tests, OSC/stream tests, cache and settings
tests, mirror/eye logic tests, core/Qt isolation checks, and offscreen UI smoke
tests.

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest tests.ui_smoke -v
```

The v4.0.0 verification performed for this release completed with:

```text
34 passed
Ran 3 UI smoke tests: OK
Headless self-test: parser=ok channels=ok library=ok
```

Passing automated tests does not replace testing with your own avatar, animation
files, VRChat SDK version, GPU, and VRChat menu setup.

## Build the release

Install the pinned build environment and create the Windows application, portable
ZIP, and Unity package:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

The script creates an isolated `.build_venv` when needed, installs
`requirements-build.txt`, runs PyInstaller, builds the Unity package, copies it into
the portable folder, and creates the release ZIP.

Expected outputs:

```text
dist/Minito_OSCPOSE/Minito_OSCPOSE.exe
dist/Minito_OSCPOSE_Portable_v4.0.0.zip
dist/Minito_OSCPOSE_Unity_v3.1.1.unitypackage
```

To rebuild the Unity package alone:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_unitypackage.ps1
```

To import and verify the package against a real VRChat Unity project:

```powershell
powershell -ExecutionPolicy Bypass -File .\verify_unitypackage.ps1 `
  -ReferenceProject "D:\Unity\AvatarProject" `
  -UnityPath "C:\Program Files\Unity 2022.3.22f1\Editor\Unity.exe"
```

The reference project must already contain the VRChat Avatars SDK, NDMF, and
Modular Avatar required by the package.

## Project structure

```text
Minito_OSCPOSE/
├── start.py                      # source launcher
├── start.bat                     # Windows launcher
├── minito_oscpose/
│   ├── core/                     # animation model, OSC, stream engine (no Qt)
│   ├── formats/                  # parser registry and six format parsers
│   ├── library/                  # scanner, SQLite/disk cache, serialization
│   ├── rendering/                # VRM loading, skinning, rasterization, thumbnails
│   ├── ui/                       # PyQt6 stage, library, docks, Gizmos, themes
│   ├── config.py                 # typed settings and atomic save
│   ├── i18n.py                   # English / Traditional Chinese translations
│   └── paths.py                  # portable and AppData path resolution
├── unity/MinitoOSCPOSE/          # NDMF + Modular Avatar receiver package
├── tests/                        # unit, contract, golden, and UI smoke tests
├── lang/                         # external translation catalogues
├── fbx/                          # built-in proxy VRM
├── build_release.ps1             # full Windows + Unity release build
├── build_unitypackage.ps1        # Unity package archive builder
├── verify_unitypackage.ps1       # Unity import and NDMF verification
└── Minito_OSCPOSE.spec           # PyInstaller configuration
```

The `_legacy.py` modules in `formats` and `rendering` are deliberate compatibility
boundaries around the migrated renderer and parser code. New work should enter
through the typed registry, repository, controller, and UI modules rather than
adding more behavior to the legacy files without a specific reason.

## Troubleshooting

### The application does not start

1. Read `minito_oscpose_startup_error.log` beside the executable.
2. Confirm that the full extracted folder was kept together.
3. For a source checkout, verify the Python version and reinstall
   `requirements.txt`.
4. If PyQt6 is missing, use `start.bat` or install the requirements into `.venv`.

### No poses appear

- Confirm that files are below `AvaterPose/<source-tab>/...`.
- Confirm that the extension matches the selected tab.
- Click the scan or refresh button.
- Check that the animation file is valid and not a Unity binary-serialized asset
  with an unsupported wrapper.

### The pose plays locally but does not appear in VRChat

- Confirm that the OSC host and port are `127.0.0.1:9000` unless you changed them.
- Click `Apply Target` after changing either value.
- Enable the desktop OSC stream.
- Enable `Minito OSC Pose > OSC 動作開關 (Enable)` in VRChat.
- Rebuild and upload the avatar after installing or changing the Unity receiver.
- Keep exactly one Minito receiver under the avatar.

### The model looks wrong or has jitter

- Use a standard Humanoid-compatible VRM.
- Try `Native` or `Balanced` quality, then lower the cap if the primary thread is
  overloaded.
- Disable hardware acceleration to test the software fallback.
- Delete derived caches and reload the pose.
- Check whether the source animation depends on unsupported Generic bone paths or
  nonstandard skeleton proportions.

### Unity reports a dependency problem

- Use Unity 2022.3.
- Install VRChat Avatars SDK 3.5.0 or newer.
- Install NDMF 1.14.1 or newer and below 2.0.
- Install Modular Avatar 1.17.1 or newer and below 2.0.
- Reopen `Tools > Minito_OSCPOSE > Install or Remove Prefab` after the packages
  finish importing.

## Contributors

### Project maintainer

- **mcpvplock09** (`@mcpvplock09`) is the project maintainer. Git history also uses
  the display names `Minito` and `湊しずむ` for the same project work.

### Contributions recorded at v4.0.0

- Core application design and implementation.
- Multi-format parser integration.
- PyQt6 stage, library, Gizmo, and tuning workspaces.
- VRM preview and thumbnail pipeline.
- VRChat/Unity receiver integration.
- English and Traditional Chinese interface text.
- Automated regression tests and manual release verification.

No other human Git authors are recorded in the repository history at the time of
v4.0.0. New contributions are welcome through issues and pull requests.

Useful contributions include:

- Reproducible parser fixtures for files that currently fail.
- Regression tests for Unity, MMD, Mixamo, cache, OSC, and UI behavior.
- Unity receiver verification against newer VRChat SDK and NDMF releases.
- Translation corrections and accessibility improvements.
- Performance measurements with the avatar, hardware, and file sizes included.
- Documentation fixes based on actual first-time-user testing.

Please include reproduction steps, operating system, Python or release version,
animation format, Unity/VRChat dependency versions, and a minimal non-confidential
sample when reporting a bug. Do not upload avatars, purchased assets, or other
third-party files unless their licenses allow redistribution.

## AI Assistance

This project was developed with substantial AI assistance:

- **Gemini: initial framework and feature completion.**
- **DeepSeek: subsequent AI-assisted feature development.**

The maintainer manually reviewed and tested the released functionality. The tests
in this repository cover core parsing, OSC behavior, caching, configuration, UI
smoke behavior, and Gizmo interaction. Release package construction is exercised
separately by the build scripts. The project does not add AI-generated labels to
individual source files; this section records the project-level development
context instead.

Contributors should still treat the code as normal project code and review it
critically. Common risks in AI-assisted code include:

- Plausible-looking APIs or branches that are not exercised by real files.
- Duplicated logic, over-general abstractions, or dead compatibility code.
- Incomplete error handling and edge cases in binary or malformed input.
- Tests that confirm the implementation rather than the intended behavior.
- Assumptions about Unity, VRChat, Humanoid bone mapping, or third-party APIs that
  may change.
- Performance conclusions that depend on one GPU, driver, avatar, or test asset.
- Documentation that can drift from the actual implementation.
- Third-party code or asset provenance that needs explicit review before reuse.

When reviewing AI-assisted changes, prefer a reproducible test case, compare parser
output against a trusted reference, test the Unity receiver with a real VRChat
project, and verify licensing before adding external files or dependencies.

## Changelog

### v4.0.0 - 2026-11-25

- Split the former single-file sender, thumbnailer, and Unity source into typed
  `core`, `formats`, `library`, `rendering`, and `ui` packages.
- Added a unified parser registry for `.anim`, `.json`, `.vmd`, `.vpd`, `.fbx`, and
  `.bvh`.
- Added a stage-first PyQt6 workspace with persistent splitters, dock tabs,
  searchable pose library, three gallery views, zoom, custom covers, and
  light/dark/automatic themes.
- Added Pose Studio, 93-channel tuning, 17-joint Gizmo, head/neck and chest coupling,
  mirroring, reset controls, and Unity `.anim` export.
- Added a typed atomic settings store and separated English/Traditional Chinese
  catalogues.
- Added three-tier animation caching, SQLite metadata, deterministic serialization,
  and reusable thumbnails.
- Added an NDMF + Modular Avatar Unity receiver package, installer window, generated
  parameters, Action/FX layers, menu controls, removal flow, and verification tools.
- Added golden parser tests, OSC/stream tests, cache/settings tests, mirror/eye tests,
  core isolation checks, and offscreen UI smoke tests.
- Added separate Windows portable and Unity release artifacts.
- Replaced the old entry points with `start.py` and `python -m minito_oscpose`.
  The legacy `minito_oscpose_config.json` is not migrated.

### v3.1.1 - 2026-11-12

- Fixed PyQt6 6.7 OpenGL element-buffer compatibility in packaged builds.
- Moved real-time VRM skinning to the GPU with static bone weights, normals, and
  indexed triangles.
- Deduplicated repeated skeleton and inverse-bind slots.
- Reduced preview stutter while retaining the CPU fallback.

### v3.1.0 - 2026-11-12

- Added the Windows portable release workflow.
- Improved real-time 3D rendering, mesh quality, pose thumbnail loading, and
  persistent cache behavior.
- Added the 17-joint interactive Gizmo and localized UI polish.

### v3.0 - 2026-11-09

- Added MMD `.vmd` / `.vpd` and Mixamo `.fbx` / `.bvh` support.
- Added the three-source library layout and format tabs.
- Expanded Humanoid channel conversion and pose-editing features.

### v2.0 - 2026-11-02

- Introduced the redesigned multi-format pose workflow, preview renderer, mirroring,
  external language catalogues, and early 3D stage improvements.

### v1 / pre-release - 2026-10-28 to 2026-10-29

- Initial VRChat Humanoid OSC sender and Unity integration prototype.

## License

At v4.0.0, this repository does **not** contain a `LICENSE` file, and no separate
open-source license has been declared. Copyright remains with the respective
authors. Without an explicit license, there is no additional permission to copy,
modify, redistribute, or commercially use the project beyond rights provided by
applicable law or the hosting platform's terms.

Third-party libraries bundled or required by the project retain their own licenses.
Avatar models, animations, Unity packages, and other test assets keep the terms of
their respective creators and are not relicensed by this repository.

If you need to reuse the project under a specific license, contact the repository
owner before distributing it. Adding an OSI-approved license is a copyright-holder
decision and should be accompanied by a root `LICENSE` file.
