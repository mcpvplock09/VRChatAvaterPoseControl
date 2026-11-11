# Minito_OSCPOSE v3.1.1

Real-time preview performance and packaged-renderer hotfix.

## Fixes

- Fixed PyQt6 6.7 OpenGL element-buffer compatibility that forced packaged builds back to CPU rasterization.
- Added GPU skinning with static bone weights, normals, and indexed triangles.
- Deduplicated repeated skeleton/IBM slots across VRM skins.
- Removed the recurring multi-frame preview stutter in packaged builds.
- Preserved the CPU fallback for systems without a usable OpenGL context.

## Windows Package

- Download and extract `Minito_OSCPOSE_Portable_v3.1.1.zip`.
- Run `Minito_OSCPOSE\Minito_OSCPOSE.exe`.
- The portable package includes the built-in proxy VRM, language packs, and application icon.
- To use a custom avatar, place a `.vrm` or `.glb` model in the `fbx` folder beside the executable.

## Verification

- Tested with the bundled PyQt6 6.7.1 / PyQt6-Qt6 6.7.3 build environment.
- Full application preview measured about 12.7 ms per frame at a 634×474 stage.
- Windows 10 or Windows 11, 64-bit is required.
