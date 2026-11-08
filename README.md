# Minito_OSCPOSE

VRChat Humanoid Avatar Full-Body Pose & Animation OSC Controller (93-Channel Muscle & Root Pose Streaming, 3D VRM Stage Preview, 17-Joint 3D Rotation Gizmo, and Multi-Format `.anim` / `.vmd` / `.vpd` / Mixamo `.fbx` & `.bvh` Support).

## Core Features

- **93-Channel VRChat Humanoid OSC Streaming**: Streams 89 Unity Humanoid Muscle channels (`CH1..CH89`) + 4 Root Pose channels (`CH90..CH93`) over OSC (`127.0.0.1:9000`) via Direct `/avatar/parameters/CH1..CH93` or Time-Division Multiplexing (`PoseHub_Idx` + `PoseHub_Val`).
- **Multi-Format Pose & Motion Engine**:
  - **UnityAnim (`.anim`, `.json`)**: Parses Unity YAML `MuscleClip`, `m_FloatCurves`, `m_EditorCurves`, `RootT`/`RootQ`, and generic humanoid bone curves.
  - **MMDAnim (`.vmd`, `.vpd`)**: Parses MikuMikuDance binary `Vocaloid Motion Data 0002` (`.vmd`) and text `Vocaloid Pose Data` (`.vpd`) with Shift-JIS/CP932/UTF-8 bone decoding and automatic 35-degree MMD A-Pose to T-Pose arm compensation.
  - **AdobeMixamo (`.fbx`, `.bvh`, `.dae`)**: Built-in Kaydara Binary FBX (`v7100..v7700` 32/64-bit node reader with `zlib` decompression), ASCII FBX, and `.bvh` mocap parser mapping `mixamorig:` skeletons into 93 Humanoid channels.
