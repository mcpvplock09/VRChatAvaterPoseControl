# Minito_OSCPOSE

[English](README.md) | [繁體中文](README.zh-TW.md)

VRChat Humanoid 虛擬角色全身姿勢與動作 OSC 控制器，支援 93 頻道肌肉／根姿勢串流、3D VRM 主舞台預覽、17 關節 3D 旋轉 Gizmo，以及多格式 `.anim`、`.vmd`、`.vpd`、Mixamo `.fbx` 與 `.bvh` 動作。

## 核心功能

- **93 頻道 VRChat Humanoid OSC 串流**：透過 OSC（`127.0.0.1:9000`）傳送 89 個 Unity Humanoid 肌肉頻道（`CH1..CH89`）與 4 個根姿勢頻道（`CH90..CH93`）。可選擇直接傳送 `/avatar/parameters/CH1..CH93`，或使用分時多工 `PoseHub_Idx` 與 `PoseHub_Val`。
- **多格式姿勢與動作引擎**：
  - **UnityAnim（`.anim`、`.json`）**：解析 Unity YAML `MuscleClip`、`m_FloatCurves`、`m_EditorCurves`、`RootT`／`RootQ` 與通用 Humanoid 骨骼曲線。
  - **MMDAnim（`.vmd`、`.vpd`）**：解析 MikuMikuDance 二進位 `Vocaloid Motion Data 0002`（`.vmd`）與文字格式 `Vocaloid Pose Data`（`.vpd`），支援 Shift-JIS／CP932／UTF-8 骨骼名稱，並自動補償 MMD 35 度 A-Pose 至 T-Pose 的手臂基準角。
  - **AdobeMixamo（`.fbx`、`.bvh`、`.dae`）**：內建 Kaydara Binary FBX（支援 `v7100..v7700` 32／64 位元節點與 `zlib` 解壓縮）、ASCII FBX 與 `.bvh` 動作捕捉解析器，可將 `mixamorig:` 骨架映射至 93 個 Humanoid 頻道。
- **三來源資料夾與三分頁動作選擇介面**：
  - 自動整理 `<AvaterPose>/UnityAnim`、`<AvaterPose>/MMDAnim` 與 `<AvaterPose>/AdobeMixamo`。
  - 介面提供獨立的 **`UnityAnim`／`MMDAnim`／`AdobeMixamo`** 分頁、即時分類與動作數量，以及格式標籤（`ANIM`、`VMD`、`VPD`、`FBX`、`BVH`、`DAE`）。
- **17 關節微調與互動式 3D 旋轉 Gizmo**：
  - 即時 3D VRM 主舞台具備互動式 X／Y／Z 旋轉環（`#EC4899` Pitch、`#10B981` Yaw／Roll、`#38BDF8` Tilt），涵蓋頭、頸、胸、脊椎、骨盆、左右肩／上臂、手肘、手腕、大腿、膝蓋、腳踝與腳趾等 17 個主要 Humanoid 關節。
  - 支援自然的頸部與上胸跟隨動作，以及一鍵左右全身對稱複製與姿勢鏡像。
- **外部語系檔（`lang/`）**：可在繁體中文（`lang/zh_TW.json`）與英文（`lang/en_US.json`）之間即時切換；Python 原始碼不直接寫死 CJK 文案。
- **高效能 3D 預覽**：主舞台使用離屏 OpenGL 三角形光柵化，並保留 CPU 回退。預覽縮圖使用持久快取，啟動時會在卡片第一次繪製前載入既有圖片。

## 目錄結構

```text
Minito_OSCPOSE/
├── minito_oscpose_sender.py      # 主要 GUI 與 OSC 控制器
├── minito_pose_thumbnailer.py    # 3D VRM 縮圖與即時主舞台渲染器
├── minitooscposeplugin.cs        # Unity NDMF／Modular Avatar 93 頻道 FX 產生器
├── minito_oscpose_icon.ico       # 應用程式圖示
├── Minito_OSCPOSE_Guid_zh.md     # 完整使用與功能指南
├── Minito_OSCPOSE.spec           # 可重現的 PyInstaller 建置設定
├── build_release.ps1             # 一鍵 Windows Release 建置腳本
├── lang/
│   ├── zh_TW.json                # 繁體中文語系
│   └── en_US.json                # 英文語系
└── AvaterPose/
    ├── UnityAnim/                # Unity .anim／.json 姿勢與動作
    ├── MMDAnim/                  # MikuMikuDance .vmd／.vpd 動作與姿勢
    └── AdobeMixamo/              # Adobe Mixamo .fbx／.bvh／.dae 動作與姿勢
```

## 快速開始

```bash
pip install -r requirements.txt
python minito_oscpose_sender.py
```

## Windows 發佈版

請從 [GitHub Releases](https://github.com/mcpvplock09/Minito_OSCPOSE/releases) 下載最新的 Windows 可攜式版本。

## 建置 Windows EXE

```powershell
pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

可攜式應用程式會輸出至 `dist/Minito_OSCPOSE/`，建置腳本同時建立 `dist/Minito_OSCPOSE_Portable_v3.1.1.zip`。Release 建置不包含選用的 PyTorch／CUDA 套件，但仍保留 Qt OpenGL 硬體光柵化與 CPU 回退。
