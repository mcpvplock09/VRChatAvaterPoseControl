# Minito_OSCPO# Minito_OSCPOSE (Official Release) — 多格式動作庫（Unity / MMD / Mixamo）、3 分頁選單與 3D 旋轉 Gizmo 指南

## 1. 正式版核心升級重點

本次更新在正式版 `minito_oscpose_sender.py` 與 `minito_pose_thumbnailer.py` 中新增了 **MikuMikuDance (`.vmd` / `.vpd`) 與 Adobe Mixamo (`.fbx` / `.bvh` / `.dae` / `mixamorig:` `.anim`) 跨格式動作解析引擎**、**`AvatarPose` 三大來源資料夾自動分流**，以及 **動作選單三大分頁（`UnityAnim` / `MMDAnim` / `AdobeMixamo`）**：

| 功能模組 | 正式版實作細節 |
| :--- | :--- |
| **三大動作來源資料夾 (`AvatarPose/`)** | 啟動或掃描時自動於 `AvatarPose`（或相容舊名 `AvaterPose`）下建立並維護 3 個頂層來源分類資料夾：<br>• **`UnityAnim/`**：存放 Unity `.anim`（Muscle 肌肉曲線、Euler 歐拉曲線、RootT/RootQ、Generic 骨骼路徑）與 `.json` 姿勢檔。<br>• **`MMDAnim/`**：存放 MikuMikuDance **`.vmd`**（二進位 Vocaloid Motion Data 0002 / file 動作與姿勢）與 **`.vpd`**（Vocaloid Pose Data 文字姿勢檔）。<br>• **`AdobeMixamo/`**：存放 Adobe Mixamo **`.fbx`**（Kaydara Binary FBX v7100–v7700 32/64-bit 壓縮節點與 ASCII FBX）、**`.bvh`**（Biovision Hierarchy 動作捕捉檔）、**`.dae`**（Collada）及含 `mixamorig:` 骨架之 `.anim`。 |
| **動作選單 3 分頁對應切換** | • 在左側「動作分類欄」與中間「動作網格欄」上方同步配備 **`UnityAnim` / `MMDAnim` / `AdobeMixamo`** 三個膠囊分頁按鈕，並即時顯示各來源下的有效分類數與動作總數徽章。<br>• 切換分頁時自動過濾對應來源資料夾下的子資料夾與動作卡片，並將當前分頁記憶於 `config.json` (`active_source_tab`)。<br>• 每張動作卡片右上角自動顯示格式徽章（`ANIM`、`VMD`、`VPD`、`FBX`、`BVH`、`DAE`）。 |
| **MMD `.vmd` / `.vpd` 93 通道轉換引擎** | • 自動解碼 Shift-JIS / CP932 / UTF-8 日文與英文標準骨骼名稱（`全ての親`、`センター`、`グルーブ`、`下半身`、`上半身`、`上半身2`、`首`、`頭`、左右`肩/腕/ひじ/手首/親指〜小指`、左右`足/ひざ/足首/つま先`）。<br>• 內建 **MMD 35° A-Pose 雙臂基準角自動補償**（轉換至 Unity Humanoid T-Pose 基準）與左右軸鏡像校正，無論單幀靜態姿勢或多幀舞蹈 `.vmd` 皆可流暢預覽與透過 OSC 發送。 |
| **Adobe Mixamo 93 通道轉換引擎** | • 純 Python 內建 Kaydara Binary FBX（支援 `v7100`–`v7700` 32/64-bit 節點樹與 `zlib` 陣列解壓縮）與 ASCII FBX 解析器，讀取 `Lcl Rotation` / `PreRotation` 與 `AnimCurveNode` 關鍵幀。<br>• 自動識別 `mixamorig:Hips` 至全身 52 個主幹與手指關節並透過局部四元數映射為 93 個 VRChat Humanoid 肌肉與根部通道。 |
| **17 個主要關節微調與 3D 旋轉 Gizmo** | • 支援全身 17 個主要關節微調（頭、頸、胸腔、腰椎、骨盆根部、左右肩／上臂、手肘、手腕、大腿、膝蓋、腳踝），並在實時 3D 舞台與微調工作台內建 **X/Y/Z 三軸 3D 旋轉環 Gizmo**。 |

## 2. `AvatarPose` 資料夾結構說明

```text
AvatarPose/ (或 AvaterPose/)
├── UnityAnim/                # [分頁 1: UnityAnim] Unity .anim / .json 動作與姿勢
│   ├── 01_Standing/
│   ├── 02_Sitting/
│   └── 03_Prone_And_Lying/
├── MMDAnim/                  # [分頁 2: MMDAnim] MikuMikuDance .vmd 動作 / .vpd 姿勢
│   ├── 01_MMD_Dance_VMD/
│   └── 02_MMD_Poses_VPD/
└── AdobeMixamo/              # [分頁 3: AdobeMixamo] Adobe Mixamo .fbx / .bvh / .dae
    ├── 01_Mixamo_FBX_Poses/
    └── 02_Mixamo_Mocap_BVH/
```

## 3. 檔案清單與啟動方式

* `minito_oscpose_sender.py`：正式版主程式（內建 Unity / MMD / Mixamo 多格式解析、3 分頁選單、93 通道 OSC 串流與 3D 旋轉 Gizmo）
* `minito_pose_thumbnailer.py`：3D VRM 姿勢縮圖與實時舞台渲染引擎（支援 `.anim` / `.vmd` / `.vpd` / `.fbx` / `.bvh` / `.dae` 批次縮圖生成）
* `lang/zh_TW.json`、`lang/en_US.json`：繁體中文與英文外部語言包
* `minito_oscpose_icon.ico`：應用程式圖標

```bash
pip install PyQt6 Pillow tqdm numpy
python minito_oscpose_sender.py
```SE (Official Release) — 多格式動作庫（Unity / MMD / Mixamo）、3 分頁選單與 3D 旋轉 Gizmo 指南

## 1. 正式版核心升級重點

本次更新在正式版 `minito_oscpose_sender.py` 與 `minito_pose_thumbnailer.py` 中新增了 **MikuMikuDance (`.vmd` / `.vpd`) 與 Adobe Mixamo (`.fbx` / `.bvh` / `.dae` / `mixamorig:` `.anim`) 跨格式動作解析引擎**、**`AvatarPose` 三大來源資料夾自動分流**，以及 **動作選單三大分頁（`UnityAnim` / `MMDAnim` / `AdobeMixamo`）**：

| 功能模組 | 正式版實作細節 |
| :--- | :--- |
| **三大動作來源資料夾 (`AvatarPose/`)** | 啟動或掃描時自動於 `AvatarPose`（或相容舊名 `AvaterPose`）下建立並維護 3 個頂層來源分類資料夾：<br>• **`UnityAnim/`**：存放 Unity `.anim`（Muscle 肌肉曲線、Euler 歐拉曲線、RootT/RootQ、Generic 骨骼路徑）與 `.json` 姿勢檔。<br>• **`MMDAnim/`**：存放 MikuMikuDance **`.vmd`**（二進位 Vocaloid Motion Data 0002 / file 動作與姿勢）與 **`.vpd`**（Vocaloid Pose Data 文字姿勢檔）。<br>• **`AdobeMixamo/`**：存放 Adobe Mixamo **`.fbx`**（Kaydara Binary FBX v7100–v7700 32/64-bit 壓縮節點與 ASCII FBX）、**`.bvh`**（Biovision Hierarchy 動作捕捉檔）、**`.dae`**（Collada）及含 `mixamorig:` 骨架之 `.anim`。 |
| **動作選單 3 分頁對應切換** | • 在左側「動作分類欄」與中間「動作網格欄」上方同步配備 **`UnityAnim` / `MMDAnim` / `AdobeMixamo`** 三個膠囊分頁按鈕，並即時顯示各來源下的有效分類數與動作總數徽章。<br>• 切換分頁時自動過濾對應來源資料夾下的子資料夾與動作卡片，並將當前分頁記憶於 `config.json` (`active_source_tab`)。<br>• 每張動作卡片右上角自動顯示格式徽章（`ANIM`、`VMD`、`VPD`、`FBX`、`BVH`、`DAE`）。 |
| **MMD `.vmd` / `.vpd` 93 通道轉換引擎** | • 自動解碼 Shift-JIS / CP932 / UTF-8 日文與英文標準骨骼名稱（`全ての親`、`センター`、`グルーブ`、`下半身`、`上半身`、`上半身2`、`首`、`頭`、左右`肩/腕/ひじ/手首/親指〜小指`、左右`足/ひざ/足首/つま先`）。<br>• 內建 **MMD 35° A-Pose 雙臂基準角自動補償**（轉換至 Unity Humanoid T-Pose 基準）與左右軸鏡像校正，無論單幀靜態姿勢或多幀舞蹈 `.vmd` 皆可流暢預覽與透過 OSC 發送。 |
| **Adobe Mixamo 93 通道轉換引擎** | • 純 Python 內建 Kaydara Binary FBX（支援 `v7100`–`v7700` 32/64-bit 節點樹與 `zlib` 陣列解壓縮）與 ASCII FBX 解析器，讀取 `Lcl Rotation` / `PreRotation` 與 `AnimCurveNode` 關鍵幀。<br>• 自動識別 `mixamorig:Hips` 至全身 52 個主幹與手指關節並透過局部四元數映射為 93 個 VRChat Humanoid 肌肉與根部通道。 |
| **17 個主要關節微調與 3D 旋轉 Gizmo** | • 支援全身 17 個主要關節微調（頭、頸、胸腔、腰椎、骨盆根部、左右肩／上臂、手肘、手腕、大腿、膝蓋、腳踝），並在實時 3D 舞台與微調工作台內建 **X/Y/Z 三軸 3D 旋轉環 Gizmo**。 |

## 2. 檔案清單與啟動方式

* `minito_oscpose_sender.py`：正式版主程式（內建 Unity / MMD / Mixamo 多格式解析、3 分頁選單、93 通道 OSC 串流與 3D 旋轉 Gizmo）
* `minito_pose_thumbnailer.py`：3D VRM 姿勢縮圖與實時舞台渲染引擎（支援 `.anim` / `.vmd` / `.vpd` / `.fbx` / `.bvh` / `.dae` 批次縮圖生成）
* `lang/zh_TW.json`、`lang/en_US.json`：繁體中文與英文外部語言包
* `minito_oscpose_icon.ico`：應用程式圖標

```bash
pip install PyQt6 Pillow tqdm numpy
python minito_oscpose_sender.py
```
