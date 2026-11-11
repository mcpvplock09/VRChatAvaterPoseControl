# Minito_OSCPOSE

[English](README.md) | [繁體中文](README.zh-TW.md)

VRChat Humanoid Avatar Full-Body Pose & Animation OSC Controller (93-Channel Muscle & Root Pose Streaming, 3D VRM Stage Preview, 17-Joint 3D Rotation Gizmo, and Multi-Format `.anim` / `.vmd` / `.vpd` / Mixamo `.fbx` & `.bvh` Support).

## Core Features

- **93-Channel VRChat Humanoid OSC Streaming**: Streams 89 Unity Humanoid Muscle channels (`CH1..CH89`) + 4 Root Pose channels (`CH90..CH93`) over OSC (`127.0.0.1:9000`) via Direct `/avatar/parameters/CH1..CH93` or Time-Division Multiplexing (`PoseHub_Idx` + `PoseHub_Val`).
- **Multi-Format Pose & Motion Engine**:
  - **UnityAnim (`.anim`, `.json`)**: Parses Unity YAML `MuscleClip`, `m_FloatCurves`, `m_EditorCurves`, `RootT`/`RootQ`, and generic humanoid bone curves.
  - **MMDAnim (`.vmd`, `.vpd`)**: Parses MikuMikuDance binary `Vocaloid Motion Data 0002` (`.vmd`) and text `Vocaloid Pose Data` (`.vpd`) with Shift-JIS/CP932/UTF-8 bone decoding and automatic 35-degree MMD A-Pose to T-Pose arm compensation.
  - **AdobeMixamo (`.fbx`, `.bvh`, `.dae`)**: Built-in Kaydara Binary FBX (`v7100..v7700` 32/64-bit node reader with `zlib` decompression), ASCII FBX, and `.bvh` mocap parser mapping `mixamorig:` skeletons into 93 Humanoid channels.
- **3-Category Folder & 3-Tab Pose Selection UI**:
  - Automatically organizes `<AvaterPose>/UnityAnim`, `<AvaterPose>/MMDAnim`, and `<AvaterPose>/AdobeMixamo`.
  - Dedicated **`UnityAnim` / `MMDAnim` / `AdobeMixamo`** tabs in the UI with live category/pose counters and format badges (`ANIM`, `VMD`, `VPD`, `FBX`, `BVH`, `DAE`).
- **17-Joint Fine-Tuning & Interactive 3D Rotation Gizmo**:
  - Real-time 3D VRM stage preview with interactive X/Y/Z 3D rotation rings (`#EC4899` Pitch, `#10B981` Yaw/Roll, `#38BDF8` Tilt) across 17 major humanoid joints (`Head`, `Neck`, `Chest`, `Spine`, `Hips`, `L/R Shoulder & UpperArm`, `L/R Elbow`, `L/R Wrist`, `L/R Thigh`, `L/R Knee`, `L/R Ankle & Toes`).
  - Natural neck/upper-chest follow-through and one-click Left/Right full-body symmetry copy & pose mirroring.
- **External Localization (`lang/`)**: Runtime switching between Traditional Chinese (`lang/zh_TW.json`) and English (`lang/en_US.json`) with zero hardcoded CJK strings in Python source files.
- **High-Performance 3D Preview**: The main stage uses offscreen OpenGL triangle rasterization with a CPU fallback. Pose thumbnails use a persistent cache that is loaded before gallery cards are first painted.

## Directory Structure

```text
Minito_OSCPOSE/
├── minito_oscpose_sender.py      # Official GUI & OSC controller application
├── minito_pose_thumbnailer.py    # 3D VRM thumbnail & real-time stage renderer
├── minitooscposeplugin.cs        # Unity NDMF / Modular Avatar 93-channel FX generator
├── minito_oscpose_icon.ico       # Application icon
├── Minito_OSCPOSE_Guid_zh.md     # Detailed usage & feature guide
├── Minito_OSCPOSE.spec           # Reproducible PyInstaller build
├── build_release.ps1             # One-command Windows release build
├── lang/
│   ├── zh_TW.json                # Traditional Chinese language pack
│   └── en_US.json                # English language pack
└── AvaterPose/
    ├── UnityAnim/                # Unity .anim / .json poses & motions
    ├── MMDAnim/                  # MikuMikuDance .vmd / .vpd motions & poses
    └── AdobeMixamo/              # Adobe Mixamo .fbx / .bvh / .dae motions & poses
```

## Quick Start

```bash
pip install -r requirements.txt
python minito_oscpose_sender.py
```

## Windows Release

Download the latest portable executable from
[GitHub Releases](https://github.com/mcpvplock09/Minito_OSCPOSE/releases).

## Build Windows EXE

```powershell
pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

The portable application is written to `dist/Minito_OSCPOSE/`, and the release
script creates `dist/Minito_OSCPOSE_Portable_v3.1.0.zip`. The release build excludes
optional PyTorch/CUDA packages; Qt OpenGL hardware rasterization and the CPU
fallback remain available.
