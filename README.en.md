<p align="center">
  <img src="apc_logo.png" width="180" alt="VRChatAvaterPoseControl logo">
</p>

<h1 align="center">VRChatAvaterPoseControl</h1>

<p align="center">
  Convert Unity and MMD animation into a VRChat Humanoid 93-channel pose.<br>
  Preview, tune full-body and hand poses, control gaze, and stream from one desktop workspace.
</p>

<p align="center">
  <a href="README.md">繁體中文</a> |
  <strong>English</strong> |
  <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <img alt="Version 4.4.2" src="https://img.shields.io/badge/version-4.4.2-6f42c1">
  <img alt="GPL-3.0-only" src="https://img.shields.io/badge/license-GPL--3.0--only-blue">
</p>

<p align="center">
  <img src="docs/images/main-window.png" width="960" alt="VRChatAvaterPoseControl main workspace">
</p>

<p align="center">
  <sub>Milfy Original 3D Model ©有坂みと (@Mito_Arisaka) · The model is not packaged or distributed.</sub>
</p>

> Development used Gemini and DeepSeek assistance. Released features were reviewed
> and tested by a human. Review cautions are documented in
> [AI Assistance](#ai-assistance).

> [!IMPORTANT]
> VRChatAvaterPoseControl is an independent third-party tool. It is not affiliated
> with, endorsed by, or sponsored by VRChat Inc., Unity Technologies, FaceEmo,
> Lume Optic, or the original Milfy creator.

> [!TIP]
> For now, **asynchronous local-only parameters (`APC/Muscle/*`)** generally
> provide the best local responsiveness and stability. For local preview, disable
> `Parameter Synchronization` in the APC Receiver. Enable the TDM synchronization
> buses only when other players need to see the pose.

## What this project does

**VRChatAvaterPoseControl**, abbreviated **APC**, is a Windows desktop application
for a workflow that is usually split across several tools: reading an animation
file, previewing it on an avatar, adjusting the pose, and sending the result to
VRChat over OSC.

APC reads Unity `.anim` / `.json` and MikuMikuDance `.vmd` / `.vpd` files into one
shared animation model. It maps that model onto 89
Unity Humanoid muscle channels and four root channels, then displays the result on a
VRM/GLB stage.

The optional Unity receiver uses NDMF and Modular Avatar to generate parameters,
FX/Action animator layers, and an in-game expression menu during Avatar build.

## Features

| Area | Capability |
| --- | --- |
| Input formats | Unity `.anim` / `.json`, MMD `.vmd` / `.vpd` |
| Humanoid channels | 89 muscles plus root pitch, roll, yaw, and height; includes 40 finger channels |
| OSC | Direct `APC/...` parameters and optional TDM synchronized buses |
| 3D stage | VRM/GLB loading, GPU acceleration, adaptive quality, and software fallback |
| Pose library | Unity and MMD tabs with mixed-format category folders, search, sorting, covers, thumbnails, and three gallery views |
| Pose editing | 17-joint Gizmo, all-channel tuning, left/right mirroring, and `.anim` export |
| Precision hands | Side-by-side hand stages, wrist plus 15 phalanges per hand, curl/spread Gizmos, hand mirroring, and export |
| Gaze | Persistent native VRChat Eye Look lock with optional FaceEmo-safe override |
| Lume Optic | **Developer-only, experimental** blendshape compatibility route |
| Language | Application UI: English and Traditional Chinese. README: Chinese, English, Japanese |
| Distribution | Windows installer, portable ZIP, and a separate Unity `.unitypackage` |

## Requirements

### Installed or portable release

- Windows 10 or Windows 11, 64-bit.
- Desktop preview only: Unity is not required.
- VRChat and a VRChat Avatar 3.0 project are required for streaming to VRChat.
- Unity Receiver: Unity 2022.3 and VRChat Avatars SDK 3.5.0 or newer.
- Unity Receiver: NDMF 1.14.1 or newer, below 2.0.
- Unity Receiver: Modular Avatar 1.17.1 or newer, below 2.0.

The installer and portable release include Python. End users do not need to
install it separately.

### Source checkout

- Python 3.10 or newer.
- A 64-bit desktop environment with a working PyQt6 installation.
- Packages from `requirements.txt`.

## Install APC

### Windows installer: recommended

1. Open [GitHub Releases](https://github.com/mcpvplock09/VRChatAvaterPoseControl/releases).
2. Download `VRChatAvaterPoseControl-4.4.2-Setup.exe`.
3. Run the installer, choose whether to create a desktop shortcut, and finish.

Installation behavior:

- Installs to `%LOCALAPPDATA%\Programs\VRChatAvaterPoseControl`.
- Does not require administrator access or a separate Python installation.
- Keeps `settings.json`, `AvaterPose/`, and `VRM/` during upgrades.
- Interactive uninstall keeps user data unless the user explicitly chooses to
  remove those folders.

> [!WARNING]
> The installer is not Authenticode-signed. SmartScreen may show an unknown
> publisher. Verify the GitHub Release source and SHA-256 before running it.

### Portable ZIP

1. Download `VRChatAvaterPoseControl_Portable_v4.4.2.zip`.
2. Extract the complete archive to a local folder.
3. Run `VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe`.

Do not launch the executable from inside the ZIP preview.

### Unity receiver

Download `VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage` separately when the
streamed pose needs to be applied to a VRChat Avatar.

## First-time setup

### Step 1: Get the release files

Download these files from
[GitHub Releases](https://github.com/mcpvplock09/VRChatAvaterPoseControl/releases):

- `VRChatAvaterPoseControl-4.4.2-Setup.exe`
- `VRChatAvaterPoseControl_Portable_v4.4.2.zip`
- `VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage`

Desktop v4.4.2 pairs with Unity receiver v3.1.1.

### Step 2: Install or extract

The installer handles program files and Start Menu shortcuts. The portable build
must be extracted manually.

1. Verify the downloaded file against `SHA256SUMS.txt`.
2. Run the installer, or extract the ZIP to a writable folder.
3. Keep the entire portable folder together.

```powershell
Get-FileHash .\VRChatAvaterPoseControl_Portable_v4.4.2.zip -Algorithm SHA256
```

The executable is not Authenticode-signed. If SmartScreen warns, verify the file
source and SHA-256 before running it.

### Step 3: Start the application

Installed version, from the Start Menu or desktop shortcut:

```text
%LOCALAPPDATA%\Programs\VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe
```

Portable version:

```text
VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe
```

On first launch, APC creates `AvaterPose` and `settings.json` beside the executable.
If that directory is not writable, settings use
`%APPDATA%\VRChatAvaterPoseControl`.

The historical folder spelling `AvaterPose` is intentional.

### Step 4: Add animation files

```text
VRChatAvaterPoseControl/
├── VRChatAvaterPoseControl.exe
├── AvaterPose/
│   ├── Standing/
│   │   ├── Smile.anim
│   │   └── Relaxed.vpd
│   └── Dance/
│       ├── Routine.vmd
│       └── Wave.json
└── VRM/
    └── 8590256991748008892.vrm
```

- Unity: `.anim`, `.json`
- MMD: `.vmd`, `.vpd`

Legacy root folders named `UnityAnim/` and `MMDAnim/` remain supported; the wrapper
folder is omitted from the displayed category name. `.fbx` and `.bvh` are no longer
scanned or loaded as animation formats.

Use `cover.jpg`, `cover.jpeg`, or `cover.png` for a category cover. A sidecar
`<pose-name>.preview.png` can provide a custom pose thumbnail.

### Step 5: Scan and load

1. Select a source tab.
2. Click scan or refresh.
3. Select a category.
4. Double-click a pose or apply it from the gallery.
5. Check the result on the 3D stage.

The first parse and thumbnail can take longer. Later loads use SQLite and disk
caches.

No pose is selected at startup. The stage shows a manually streamable T-pose, and
playback controls stay disabled until a pose is selected. The stream bar shows
`Not selected` or `Selected: filename`.

### Step 6: Choose a VRM

The release includes VRoid `AvatarSample_A`
(`8590256991748008892.vrm`) as its sample model. To use another avatar, click
`VRM`, select a `.vrm` or `.glb`, and use `Fit` when needed.

### Step 7: Tune the pose

| Input | Action |
| --- | --- |
| Left-click a joint | Select it |
| Left-drag a ring | Tune an axis |
| Shift + drag | Fine adjustment |
| Ctrl + drag | Snap to 5-degree steps |
| Right-drag or Alt + left-drag | Orbit |
| Middle-drag | Pan |
| Wheel | Zoom |
| `F` | Fit |
| `R` | Reset view |
| `G` | Toggle Gizmo |
| `X`, `Y`, `Z` | Lock an axis |
| `H` | Precision Hand Studio |
| `P` | Pose Studio |
| `E` | Gaze Control |
| `Esc` | Cancel drag or axis lock |

Pose Studio exposes all 93 channels, joint resets, left/right mirroring, and Unity
`.anim` export.

Precision Hand Studio shows the Avatar's left and right hands side by side. Each
hand stage follows the palm automatically and has its own orbit, pan, zoom, Fit,
and Gizmo state. Every wrist has three rings; each of the 15 finger phalanges can
be selected, with curl/spread at the proximal joint and curl at the intermediate
and distal joints. It also provides joint/hand resets, left/right copying, and
export of the complete tuned pose.

### Step 8: OSC setup

The normal same-computer configuration is:

```text
Host: 127.0.0.1
Port: 9000
```

1. Open `Playback`.
2. Apply the target.
3. Enable `OSC Stream`.
4. In VRChat, open the Avatar expression menu.
5. Enter `APC` and enable `OSC 動作開關 (Enable)`.

The menu also provides Freeze, Height, Reset Height, and, when supported, a gaze
override toggle.

### Step 9: Install the Unity receiver

1. Open the VRChat Avatar project in Unity 2022.3.
2. Install VRChat Avatars SDK, NDMF, and Modular Avatar through VRChat Creator
   Companion.
3. Import `VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage`.
4. Select the Avatar or a child object.
5. Open `Tools > APC > Install or Remove Prefab`.
6. Click `Install Prefab`.
7. Build with NDMF and upload through the VRChat SDK.

Keep exactly one APC receiver on an Avatar. Use the same window to uninstall, then
rebuild the Avatar.

### Step 10: Stop

Use Freeze to hold a pose temporarily. Disable APC Enable in VRChat to release the
pose. Disable desktop OSC streaming and close the app normally when finished.

## Streaming and synchronization

- `APC/Muscle/*` provides fast local channel updates.
- `APC/OSC/Index` and `APC/OSC/Value` carry TDM updates through synchronized
  parameter buses.

The default receiver uses two buses and includes finger muscles. These settings can
be changed on the receiver component before building.

For current daily use, prefer the asynchronous local-parameter path. TDM
synchronization consumes additional parameters and network resources and may add
latency depending on the Avatar, network, or platform state. Enable it only when
remote players need to see the streamed pose.

## Eye gaze control

Press `E` to open Gaze Control.

<p align="center">
  <img src="docs/images/gaze-control.png" width="560" alt="Gaze Control window">
</p>

- Gaze is locked persistently until released.
- APC sends native `/tracking/eye/CenterPitchYaw` at 30 Hz.
- No eyelid data is sent.
- Yaw positive is right; pitch positive is down.
- Software range is `±50°` yaw and `±40°` pitch.
- `Game Yaw` and `Game Pitch` map the control range to the Avatar's actual VRChat
  Eye Look angles.
- Native eye-bone avatars need no skeleton change.
- FaceEmo can consume the native gaze through Eye Tracking.
- A weight-zero expression-safe override is available when FaceEmo controls the
  eyes through animation.
- Capability discovery listens to VRChat OSC output on UDP `9001` by default.

### Developer-only: Lume Optic compatibility

**Lume Optic control is a developer-only, experimental feature. It is not required
for normal users.**

Use it only when debugging Lume Optic/Triturbo eye shapes such as
`eye_look_up`, `eye_look_down`, `eye_look_left`, and `eye_look_right`, or when
native Eye Look forwarding does not reach the target shapes.

The developer switch sends local-only `APC/Gaze/LumeOptic` and activates a
shape-only animator layer. Prefer native Eye Look for ordinary use. The optional
override includes an `MA MMD Layer Control` marker so MMD worlds can disable it.

## Configuration and caches

- Settings: `settings.json`
- Pose library: `AvaterPose`
- Parse cache: `AvaterPose\.apc_cache`
- Thumbnail cache: derived data in `.apc_cache`
- VRChat OSC output listener: UDP `9001`
- Startup errors: `apc_startup_error.log`

APC attempts to import old settings on first launch. The OSC namespace changed from
`Minito/...` to `APC/...`; upgrade the desktop app and Unity receiver together.
Remove the old prefab, install `APC.prefab`, and rebuild the Avatar.

Derived caches can be deleted safely.

## Run from source

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start.py
```

Module entry point:

```powershell
.\.venv\Scripts\python.exe -m apc
```

Diagnostics:

```powershell
.\.venv\Scripts\python.exe start.py --version
.\.venv\Scripts\python.exe start.py --headless-self-test
.\.venv\Scripts\python.exe start.py --stage-benchmark --benchmark-output stage.json
```

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest tests.ui_smoke -v
```

Current v4.4.2 verification:

```text
70 passed
Ran 8 UI smoke tests: OK
Headless self-test: parser=ok channels=ok library=ok
```

Automated tests do not replace testing with a real VRChat Unity project, custom
Avatars, tracking hardware, GPU drivers, and MMD worlds.

## Build release artifacts

```powershell
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

The portable folder includes `LICENSE`, `THIRD_PARTY_NOTICES.md`, and all three
README editions before it is compressed.

Expected outputs:

```text
dist/VRChatAvaterPoseControl/VRChatAvaterPoseControl.exe
dist/installer/VRChatAvaterPoseControl-4.4.2-Setup.exe
dist/VRChatAvaterPoseControl_Portable_v4.4.2.zip
dist/VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage
```

Building the installer requires Inno Setup 6 on the build machine. End users do
not need Inno Setup or Python.

Unity-only build:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_unitypackage.ps1
```

Real Unity/NDMF verification:

```powershell
powershell -ExecutionPolicy Bypass -File .\verify_unitypackage.ps1 `
  -ReferenceProject "D:\Unity\AvatarProject" `
  -UnityPath "C:\Program Files\Unity 2022.3.22f1\Editor\Unity.exe"
```

## Repository layout

```text
VRChatAvaterPoseControl/
├── apc/                          # desktop application package
├── unity/VRChatAvaterPoseControl/ # NDMF + Modular Avatar receiver
├── unity/VRChatAvaterPoseControlTests/
├── tests/                        # unit, golden, OSC, gaze, and UI smoke tests
├── docs/                         # guide and release notes
├── VRM/                          # released sample VRM
├── lang/                         # en_US and zh_TW UI catalogues
├── build_release.ps1
├── build_unitypackage.ps1
├── verify_unitypackage.ps1
└── VRChatAvaterPoseControl.spec
```

## Troubleshooting

### Application does not start

Read `apc_startup_error.log`, verify the extracted folder is complete, check Python
3.10+, and reinstall `requirements.txt`.

### Poses are missing

Verify the source tab path and extension, then rescan. Unity binary serialization is
not the same as a Force Text `.anim`.

### VRChat Avatar does not move

- Use `127.0.0.1:9000`.
- Apply the OSC target and enable the stream.
- Enable `APC > OSC 動作開關 (Enable)`.
- Rebuild and upload the Avatar with exactly one APC receiver.
- Remove any old `Minito/...` prefab.

### Gaze lock does not work

- Rebuild the Avatar with the current receiver.
- Wait for capability detection.
- Confirm eye bones or an EyeLook shape route exist.
- Confirm the OSC output port in `settings.json`.
- Disable developer-only Lume Optic options before testing the native route.

## Third-party sample model

The release includes
[AvatarSample_A](https://hub.vroid.com/en/characters/2843975675147313744/models/5644550979324015604)
as `VRM/8590256991748008892.vrm`.

- It is not CC0; copyright is not waived.
- Current conditions allow personal/corporate use, redistribution, and alteration.
- Attribution is not required.
- Do not mark the model as CC0.
- Do not redistribute the model or VRM data for a fee.
- The official
  [sample model conditions](https://vroid.pixiv.help/hc/en-us/articles/4402394424089)
  take precedence and may change.

The README screenshot depicts Milfy Original 3D Model,
`©有坂みと (@Mito_Arisaka)`. Under the supplied
[Milfy Terms of Use](https://drive.google.com/file/d/1futusfV2vqdKY4ZTz78atFxGWHw0SZW1/view),
the image may be used in electronic publications, while redistribution of the
original or modified digital model files is not allowed. The Milfy VRM itself is
**not included** in the repository, Windows package, Unity package, or Release.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Contributors

Maintainer: **mcpvplock09** ([@mcpvplock09](https://github.com/mcpvplock09)).

Project work includes the multi-format parser, Humanoid mapping, PyQt6 stage,
pose/Gaze studios, VRM renderer, Unity receiver, FaceEmo/Lume compatibility
research, localization, tests, and release verification.

Issues and pull requests are welcome. Include a minimal reproducible sample,
versions, operating system, and relevant hardware or Unity packages. Do not upload
assets that cannot be redistributed.

## AI Assistance

- **Gemini: initial framework and feature completion.**
- **DeepSeek: subsequent AI-assisted feature development.**

Released features were manually reviewed and tested. No per-file AI labels are
used.

Review AI-assisted code for plausible but untested branches, duplicate logic,
missing error handling, weak tests, stale VRChat/Unity assumptions, narrow
performance claims, documentation drift, and unverified third-party licensing.
Lume Optic compatibility should be treated as experimental until validated on the
specific Avatar and world stack.

## Changelog

### v4.4.2 - 2026-12-21

- Gallery paint no longer performs synchronous disk, SQLite, or thumbnail decoding;
  missing images show a placeholder while a background worker resolves them.
- Thumbnail work prioritizes the visible range plus one page of prefetch and defers
  expensive parsing/rendering during active scrolling.
- Visible-range lookup uses binary search and coalesces scroll events instead of
  scanning every row in large pose libraries.
- The list model now uses path indexes so a completed thumbnail refreshes only its
  own row and affected icons.
- Added bounded in-memory PIL and QPixmap thumbnail caches with oldest-entry eviction.

### v4.4.1 - 2026-12-12

- Moved `lang/` and the bundled VRM from `_internal` to the portable and installed
  application root.
- Upgrades update `lang/` while preserving an existing user-selected `VRM/` model.
- Removed obsolete known language files and sample VRM from `_internal` during upgrade.
- Stopped PyInstaller from duplicating these resources and fixed packaged language loading.

### v4.4.0 - 2026-12-12

- Added Precision Hand Studio with independent left/right camera and Gizmo controls.
- Each hand provides three wrist axes and 15 selectable finger joints; proximal joints
  support curl/spread, while intermediate and distal joints support curl.
- Added per-joint and per-hand resets, left/right mirrored copying, both-hand reset,
  and export of the complete hand-tuned pose.
- Hand framing follows the current pose and reports missing Humanoid finger bones.

### v4.3.1 - 2026-12-12

- Startup now loads a persisted pose-library index before refreshing it in the background.
- Manual rescans keep the current workspace visible and coalesce repeated requests.
- Cached visible thumbnails use an mtime/size fast path without rehashing file contents.
- Second-process verification reports zero thumbnail generations while preserving PNG mtimes.

### v4.3.0 - 2026-12-04

- The pose library now separates Unity and MMD by file extension while allowing
  both formats in the same category folder.
- Legacy root folders `UnityAnim/` and `MMDAnim/` remain supported; `AdobeMixamo/`
  is no longer scanned.
- Removed Mixamo `.fbx` / `.bvh` animation parsing, tests, and current documentation.
- Startup no longer auto-selects a pose; the stage shows a manually streamable T-pose.
- Gallery cards preserve original filenames, while the stream bar shows
  `Not selected` or `Selected: filename`.

### v4.2.3 - 2026-11-27

- Moved VRM models from `fbx/` to `VRM/`; `.fbx` remains an Adobe Mixamo
  animation format.
- Added regression coverage to ensure the model loader does not use the legacy
  `fbx/` directory.
- Relicensed the project as `GPL-3.0-only` and added the full GPLv3 license.
- Added `LICENSE`, `THIRD_PARTY_NOTICES.md`, and the three README editions to the
  portable release package.
- Documented PyQt6's GPLv3 terms and the corresponding source location.
- Added real main-workspace and Gaze Control screenshots. The illustrated Milfy
  model is not included in distributed files.

### v4.2.2 - 2026-11-27

- Renamed the application to `VRChatAvaterPoseControl` and the Python package to
  `apc`.
- Moved all pose/gaze parameters to the `APC/...` namespace.
- Renamed the Unity receiver and prefab and added local gaze capability publishing.
- Added persistent native gaze lock, FaceEmo-safe override, and gaze diagnostics.
- Added Triturbo/Lume Optic compatibility as a developer-only experimental route.
- Added updated branding, resource icons, cached gaze preview, and settings
  migration.
- Adopted the licensed VRoid sample model for packaged previews.
- Added Chinese-first documentation with English and Japanese editions.
- Expanded the suite to 48 automated tests and 6 offscreen UI tests.

The untagged 4.1.0 through 4.2.1 builds were development iterations consolidated
into this release.

### v4.0.0 - 2026-11-25

- Split the application into core, format, library, rendering, and UI packages.
- Added the parser registry, caches, typed settings, Pose Studio, and test suite.

### Earlier releases

- v3.1.1: GPU skinning and OpenGL compatibility fixes.
- v3.1.0: Windows portable build and 3D stage improvements.
- v3.0: MMD, Mixamo, and three-source pose library support.
- v2.0: Redesigned multi-format UI and preview workflow.
- v1/pre-release: Initial Humanoid OSC sender and Unity integration.

## License

The project's original source code, documentation, and branding assets are
licensed under the **GNU General Public License version 3 only
(`GPL-3.0-only`)**. The complete terms are in the root [LICENSE](LICENSE).

Copyright (C) 2026 mcpvplock09 and project contributors.

You may use, study, modify, and redistribute the project under GPLv3. If you
distribute a modified version or object-code build, you must satisfy GPLv3's
source-code, notice, and copyleft requirements. Corresponding source is available
from this repository.

PyQt6 is used under its GPLv3 open-source option; no PyQt commercial license is
held by this project. Third-party components retain their own licenses; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

The VRoid sample `VRM/8590256991748008892.vrm` remains governed by its VRoid Hub
conditions. It is **not covered by this project's GPLv3 license** and is not CC0.
