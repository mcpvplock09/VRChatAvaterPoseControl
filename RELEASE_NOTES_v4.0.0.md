# Minito_OSCPOSE v4.0.0

Minito_OSCPOSE 4 is a full restructuring of the pose library, preview stage,
animation pipeline, OSC engine, and Unity receiver workflow.

## Highlights

- Unified `.anim`, `.json`, `.vmd`, `.vpd`, `.fbx`, and `.bvh` parsing into the
  93-channel VRChat Humanoid model.
- Stage-first PyQt6 workspace with a searchable pose library, persistent splitters,
  gallery views, custom covers, light/dark themes, and responsive narrow layouts.
- 17-joint 3D Gizmo, Pose Studio, all-channel tuning, mirroring, natural-rest
  behavior, root orientation/height, and Unity `.anim` export.
- Typed configuration, atomic settings writes, English/Traditional Chinese
  catalogues, RAM/SQLite/disk caching, and deterministic parser serialization.
- NDMF + Modular Avatar receiver package with installer/removal flow, generated
  parameters, FX/Action layers, expression menu, and Unity verification tools.
- Separate Windows portable and Unity release artifacts.

## Downloads

- `Minito_OSCPOSE_Portable_v4.0.0.zip`: desktop application, bundled proxy VRM,
  language packs, and a copy of the Unity package.
- `Minito_OSCPOSE_Unity_v3.1.1.unitypackage`: standalone Unity receiver.

The v4 desktop rewrite does not change the current Unity receiver package format;
the receiver remains versioned 3.1.1.

The Windows executable is not Authenticode-signed. Verify the SHA-256 values below
before running the downloaded files.

```text
4CC0CAB90E38D8BAAB745189680C7725F48C14DAAA5162637BA630197DAA75A2  Minito_OSCPOSE_Portable_v4.0.0.zip
1AA36BE8A35E86D02D6A1720CA7740683111C4C17E095E0A286C3D8636A4FE8B  Minito_OSCPOSE_Unity_v3.1.1.unitypackage
1ED110FABB8D1945D2A10DE9F49F443D912580FF2C78D21F9A1B88F1996B3528  Minito_OSCPOSE.exe (inside the portable ZIP)
```

## Requirements

- Windows 10 or Windows 11, 64-bit.
- Optional Unity receiver: Unity 2022.3, VRChat Avatars SDK 3.5.0+, NDMF 1.14.1+
  below 2.0, and Modular Avatar 1.17.1+ below 2.0.

## Verification

- Automated suite: 34 passed.
- Offscreen UI smoke suite: 3 passed.
- Headless self-test: parser, 93-channel model, and three-tab library scan passed.
- Windows portable application and Unity package are built by the checked-in
  release scripts.

Gemini assisted with the initial framework and feature completion. DeepSeek assisted
with subsequent feature development. Released functionality was manually reviewed
and tested. See the README's AI Assistance section for review cautions.

## Upgrade notes

- Start with `start.py` or `python -m minito_oscpose`; the old single-file sender
  entry point is no longer present.
- v4 does not migrate `minito_oscpose_config.json`. Current settings use
  `settings.json`.
- Existing pose folders remain compatible under `AvaterPose/UnityAnim`,
  `AvaterPose/MMDAnim`, and `AvaterPose/AdobeMixamo`.

See `README.md` for complete first-time setup, controls, troubleshooting, project
structure, contributor information, AI disclosure, changelog, and license status.
