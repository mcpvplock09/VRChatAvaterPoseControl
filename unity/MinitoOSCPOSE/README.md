# Minito_OSCPOSE Unity Package

This package contains the optional VRChat Avatar 3.0 receiver used by the
Minito_OSCPOSE desktop application.

## Requirements

- Unity 2022.3
- VRChat Avatars SDK 3.5.0 or newer
- NDMF 1.14.1 or newer, below 2.0
- Modular Avatar 1.17.1 or newer, below 2.0

Install NDMF and Modular Avatar through VRChat Creator Companion before using
the installer. They are intentionally not bundled.

## Installation

1. Import `Minito_OSCPOSE_Unity_v3.1.1.unitypackage`.
2. Select the Avatar and open `Tools/Minito_OSCPOSE/Install or Remove Prefab`.
3. Choose **Install Prefab** or leave the Avatar unchanged.
4. Build the Avatar with NDMF and upload it through the VRChat SDK.

The Minito prefab is a linked prefab instance containing an editor-only NDMF
marker. During build, NDMF creates Modular Avatar parameters, FX and Action
merge animators, and the expression menu. The marker is removed from the
generated avatar.

## Uninstall

Open the same installer and choose **Remove / Uninstall**, or delete the
`Minito_OSCPOSE` prefab instance under the Avatar and rebuild. Only Minito's
own marker objects are removed.

FaceEmo remains responsible for facial expressions. The 93-channel receiver
does not animate Eyes, Jaw, or blendshapes.
