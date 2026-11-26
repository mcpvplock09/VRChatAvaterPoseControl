# VRChatAvaterPoseControl Unity Package

This package contains the optional VRChat Avatar 3.0 receiver used by the
VRChatAvaterPoseControl desktop application.

## Requirements

- Unity 2022.3
- VRChat Avatars SDK 3.5.0 or newer
- NDMF 1.14.1 or newer, below 2.0
- Modular Avatar 1.17.1 or newer, below 2.0

Install NDMF and Modular Avatar through VRChat Creator Companion before using
the installer. They are intentionally not bundled.

## Installation

1. Import `VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage`.
2. Select the Avatar and open `Tools/APC/Install or Remove Prefab`.
3. Choose **Install Prefab** or leave the Avatar unchanged.
4. Build the Avatar with NDMF and upload it through the VRChat SDK.

The APC prefab is a linked prefab instance containing an editor-only NDMF
marker. During build, NDMF creates Modular Avatar parameters, FX and Action
merge animators, and the expression menu. The marker is removed from the
generated avatar.

## Uninstall

Open the same installer and choose **Remove / Uninstall**, or delete the
`VRChatAvaterPoseControl` prefab instance under the Avatar and rebuild. Only APC's
own marker objects are removed.

FaceEmo remains responsible for facial expressions. The 93-channel receiver does
not animate Eyes, Jaw, or blendshapes.

## Eye gaze compatibility

**Lume Optic compatibility is a developer-only, experimental route. Normal users
should use VRChat's native Eye Look and should not enable developer overrides
without checking the Avatar's shape mapping.**

The receiver exposes local-only `APC/Gaze/*` parameters. APC pulses
`APC/Gaze/Probe` so the FX capability publisher writes `APC/Gaze/Caps`
without relying on initial OSC parameter output. APC normally controls gaze through VRChat's
native `/tracking/eye` endpoint. If FaceEmo eye-animation states are detected, or
`Always Generate Gaze Override` is enabled, NDMF also creates a weight-zero FX
override. Its control layers:

- follow `APC/Gaze/Force`, `Pitch`, and `Yaw`;
- animate only humanoid eye muscles and optional
  `Up` / `eye_down` / `Left` / `Right` blendshapes;
- never change `trackingEyes` or `trackingMouth`;
- carry `MA MMD Layer Control` so MMD worlds can disable them;
- use FX layer priority `100`, while remaining inert when Force is false.

For Triturbo/Lume Optic shape-driven eyes, use Face Tracking Eye Gaze Mode `Both`
and verify that automatic Eye Look forwarding reaches the Unified Expressions eye
keys. The optional override accepts the right-eye source mapping shown by Triturbo
because APC emits one shared gaze direction.

Lume Optic assets using `eye_look_up` / `eye_look_down` / `eye_look_left` /
`eye_look_right` are detected automatically. The app's developer-only
`Lume Optic control` switch sends the local-only `APC/Gaze/LumeOptic` parameter,
which activates an override layer containing shape curves only. This route does
not depend on Eye Look forwarding and leaves eye-bone control on the native path.
When MA Blendshape Sync maps a body source to a Lume target, both complete
EyeLook meshes are animated directly so the result does not depend on plugin
execution order.
