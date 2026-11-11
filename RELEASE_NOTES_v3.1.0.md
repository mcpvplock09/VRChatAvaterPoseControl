# Minito_OSCPOSE v3.1.0

Windows performance and rendering-correctness update.

## Highlights

- 93-channel VRChat Humanoid OSC pose streaming.
- Unity `.anim`, MMD `.vmd` / `.vpd`, and Mixamo `.fbx` / `.bvh` / `.dae` support.
- Real-time 3D VRM stage with a hardware OpenGL triangle rasterizer.
- Reduced stage render time from roughly 50 ms to roughly 11.5 ms on the tested RTX 3090 system.
- Fixed mesh speckling and pinholes caused by the previous discrete CPU rasterizer.
- Persistent pose-thumbnail cache with content-based invalidation.
- Cached thumbnails are loaded before gallery cards are first painted.
- Interactive 17-joint X/Y/Z rotation Gizmo and Traditional Chinese / English UI.

## Windows Package

- Download and extract `Minito_OSCPOSE_Portable_v3.1.0.zip`.
- Run `Minito_OSCPOSE\Minito_OSCPOSE.exe`.
- The portable package includes the built-in proxy VRM, language packs, and application icon.
- User pose libraries are created in an `AvaterPose` folder beside the executable.
- To use a custom avatar, place a `.vrm` or `.glb` model in the `fbx` folder beside the executable.

## Requirements

- Windows 10 or Windows 11, 64-bit.
- A desktop OpenGL driver for hardware stage rendering.
- CPU rendering remains available as a fallback.
