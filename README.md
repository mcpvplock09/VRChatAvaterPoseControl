<p align="center">
  <img src="apc_logo.png" width="180" alt="VRChatAvaterPoseControl logo">
</p>

<h1 align="center">VRChatAvaterPoseControl</h1>

<p align="center">
  將 Unity 與 MMD 動作轉成 VRChat Humanoid 93 頻道姿勢，<br>
  在同一個工作區完成預覽、全身與手部微調、瞳孔方向控制與 OSC 播放。
</p>

<p align="center">
  <strong>繁體中文</strong> |
  <a href="README.en.md">English</a> |
  <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <img alt="Version 4.4.2" src="https://img.shields.io/badge/version-4.4.2-6f42c1">
  <img alt="Windows 10/11" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D4">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776AB">
  <img alt="VRChat OSC" src="https://img.shields.io/badge/VRChat-OSC-ff4d8d">
  <img alt="GPL-3.0-only" src="https://img.shields.io/badge/license-GPL--3.0--only-blue">
</p>

<p align="center">
  <img src="docs/images/main-window.png" width="960" alt="VRChatAvaterPoseControl 主工作區">
</p>

<p align="center">
  <sub>Milfy Original 3D Model ©有坂みと（@Mito_Arisaka）· 模型本體不隨專案打包或發佈。</sub>
</p>

> 本專案使用 Gemini 與 DeepSeek 協助開發，發佈功能均經人工審查與測試。
> 詳細範圍與 AI 程式碼風險請見 [AI Assistance](#ai-assistance)。

> [!IMPORTANT]
> VRChatAvaterPoseControl 是獨立的第三方工具，與 VRChat Inc.、Unity
> Technologies、FaceEmo、Lume Optic 或 Milfy 原作者沒有官方隸屬、合作、贊助或
> 背書關係。

> [!TIP]
> 現階段優先使用**非同步的本地參數（Local Only／`APC/Muscle/*`）**，通常可獲得
> 最好的本機反應速度與穩定度。只做本機預覽時，請在 APC Receiver 關閉
> `Parameter Synchronization`；需要讓其他玩家看到姿勢時，再啟用 TDM 同步匯流排。

## 專案簡介

**VRChatAvaterPoseControl**（簡稱 **APC**）把「整理動作檔、在角色上預覽、微調、
用 OSC 送到 VRChat」收進同一個 Windows 桌面程式。

不同工具產生的動作格式並不一致：

- Unity 常見 `.anim` 或編輯器匯出的 `.json`
- MikuMikuDance 常見 `.vmd` 與 `.vpd`

APC 會把這些檔案解析成共同的 93 頻道 Humanoid 模型，包含 89 個 Unity Humanoid
肌肉頻道，以及 Root Pitch、Roll、Yaw、Height 四個根姿勢頻道。你可以在 VRM／GLB
角色上預覽，使用 17 關節 Gizmo 微調，再透過 OSC 播放到自己的 VRChat Avatar。

```mermaid
flowchart LR
    A["Unity / MMD"] --> B["動作解析"]
    B --> C["93 頻道 Humanoid"]
    C --> D["VRM 3D 預覽與 Gizmo"]
    C --> E["OSC"]
    E --> F["APC Unity Receiver"]
    F --> G["VRChat Avatar"]
    D --> H["微調後匯出 .anim"]
```

要把姿勢直接套用到 VRChat 角色時，可安裝隨附的 Unity Receiver。NDMF 與 Modular
Avatar 會在 Avatar Build 時產生參數、FX／Action 圖層與遊戲內選單。

## 核心功能

| 功能 | 說明 |
| --- | --- |
| 多格式動作 | Unity `.anim`／`.json`、MMD `.vmd`／`.vpd` |
| 93 頻道 | 89 個 Humanoid 肌肉頻道＋4 個 Root 頻道，包含 40 個手指頻道 |
| OSC 播放 | 預設 `127.0.0.1:9000`，支援直接參數與 TDM 同步匯流排 |
| 3D 舞台 | VRM／GLB 即時預覽、GPU 加速、畫質自適應與軟體渲染回退 |
| 姿勢資料庫 | Unity／MMD 兩分頁，分類資料夾可混放格式；支援搜尋、排序、封面、縮圖與三種畫廊視圖 |
| 關節微調 | 17 關節 Gizmo、93 頻道控制、左右鏡像、頭頸與胸／上胸聯動 |
| 手部精細控制 | 左右手並排近景、手腕與 15 個指節 Gizmo、三段彎曲／張合、整手鏡像與匯出 |
| 姿勢匯出 | 將目前微調結果輸出為 Unity `.anim` |
| 瞳孔方向 | 持續鎖定 VRChat 原生 `/tracking/eye`，可選 FaceEmo 安全覆寫 |
| Lume Optic | **開發者專屬、實驗性**的形態鍵相容路線，不是一般使用者必要功能 |
| 雙語介面 | 程式介面目前支援繁體中文與英文；README 另提供日文版本 |
| 安裝與發佈 | Windows 安裝程式、可攜版 ZIP 與獨立 Unity `.unitypackage` |

## 系統需求

### 安裝版與可攜版

- Windows 10 或 Windows 11，64 位元。
- 只做桌面預覽時，不需要安裝 Unity。
- 要傳送到 VRChat 時，需要 VRChat 與 VRChat Avatar 3.0 專案。
- Unity Receiver 使用 Unity 2022.3、VRChat Avatars SDK 3.5.0 以上。
- Unity Receiver 使用 NDMF 1.14.1 以上、2.0 以下。
- Unity Receiver 使用 Modular Avatar 1.17.1 以上、2.0 以下。

安裝版與可攜版都包含 Python 執行環境。一般使用者不需要另外安裝 Python。

### 從原始碼執行

- Python 3.10 以上。
- PyQt6 可運作的 64 位元桌面環境。
- `requirements.txt` 內的套件。

## 安裝 APC

### Windows 安裝程式：推薦給一般使用者

1. 前往 [GitHub Releases](https://github.com/mcpvplock09/VRChatAvaterPoseControl/releases)。
2. 下載 `VRChatAvaterPoseControl-4.4.2-Setup.exe`。
3. 執行安裝程式，依需要勾選桌面捷徑，按完成。

安裝特性：

- 安裝到 `%LOCALAPPDATA%\Programs\VRChatAvaterPoseControl`。
- 不需要管理員權限，也不需要安裝 Python。
- 升級時保留 `settings.json`、`AvaterPose/` 與 `VRM/`。
- 解除安裝預設保留使用者資料；只有互動式解除安裝時明確選擇刪除，才會移除
  `settings.json`、`AvaterPose/` 與 `VRM/`。

> [!WARNING]
> 安裝程式目前沒有 Authenticode 數位簽章。Windows SmartScreen 可能顯示「未知
> 發行者」。請先確認下載自本專案的 GitHub Releases，並比對 SHA-256。

### Windows 可攜版

1. 下載 `VRChatAvaterPoseControl_Portable_v4.4.2.zip`。
2. 完整解壓縮到本機資料夾。
3. 執行 `VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe`。

請不要在 ZIP 預覽視窗中直接啟動 EXE。

### Unity Receiver

桌面程式與 Unity Receiver 分開下載。需要把姿勢套用到 VRChat 角色時，另外下載
`VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage`。

## 第一次啟動與設定

第一次使用時，照下列順序操作即可。

### 1. 取得下載檔

前往
[GitHub Releases](https://github.com/mcpvplock09/VRChatAvaterPoseControl/releases)
下載：

- `VRChatAvaterPoseControl-4.4.2-Setup.exe`：Windows 安裝程式，建議一般使用者使用。
- `VRChatAvaterPoseControl_Portable_v4.4.2.zip`：桌面程式。
- `VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage`：VRChat Avatar 接收器。

桌面程式與 Unity Receiver 分開版本控制。本次桌面版為 `4.4.2`，搭配 Unity
Receiver `3.1.1`。

### 2. 安裝或解壓縮

安裝程式會處理程式檔案與 Start Menu 捷徑。可攜版則需要自行解壓縮。

1. 使用 Release 提供的 `SHA256SUMS.txt` 核對下載檔。
2. 安裝版直接執行 Setup；可攜版解壓縮到可寫入的位置，例如
   `D:\Tools\VRChatAvaterPoseControl`。
3. 可攜版請保留整個資料夾，不要只複製 EXE。

PowerShell 驗證方式：

```powershell
Get-FileHash .\VRChatAvaterPoseControl_Portable_v4.4.2.zip -Algorithm SHA256
```

目前 EXE 沒有 Authenticode 數位簽章。若 Windows SmartScreen 顯示警告，請先確認
下載來源與 SHA-256，再決定是否執行。

### 3. 啟動程式

安裝版從 Start Menu 或桌面捷徑啟動，預設安裝位置為：

```text
%LOCALAPPDATA%\Programs\VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe
```

可攜版執行：

```text
VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe
```

第一次啟動會在程式旁建立 `AvaterPose` 資料夾與 `settings.json`。若程式位置不可
寫入，設定會改存到：

```text
%APPDATA%\VRChatAvaterPoseControl
```

> `AvaterPose` 的拼字是專案沿用名稱，請保留這個資料夾名稱。

### 4. 加入動作檔

檔案可以混放在同一分類資料夾，APC 會依副檔名分入 Unity 或 MMD 分頁：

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

- Unity：`.anim`、`.json`
- MMD：`.vmd`、`.vpd`

舊版的根目錄 `UnityAnim/`、`MMDAnim/` 仍可直接使用，分類名稱會自動省略這一層。
`.fbx`、`.bvh` 已不再作為動作格式掃描或載入。

分類資料夾可以放入 `cover.jpg`、`cover.jpeg` 或 `cover.png` 作為封面。也可以
在單一姿勢旁放置 `<姿勢名稱>.preview.png` 作為自訂預覽圖。

### 5. 掃描與載入姿勢

1. 在左側選擇 Unity 或 MMD 分頁。
2. 加入檔案後按「掃描」。
3. 選擇分類。
4. 雙擊姿勢，或使用畫廊的套用操作。
5. 動作應出現在中央 3D 舞台；多畫格動作會依設定播放。

第一次產生縮圖與解析動作時可能需要稍等。完成後會使用 SQLite 與磁碟快取。

啟動時預設不選取任何動作，舞台顯示可手動串流的 T-pose。播放控制要等選取
動作後才會啟用；串流列會顯示「未選擇」或「已選擇：檔名」。

### 6. 選擇 VRM

Release 附帶 VRoid 的 `AvatarSample_A`
（`8590256991748008892.vrm`）作為預設展示角色。

要改用其他模型：

1. 點擊舞台上的 `VRM`。
2. 選擇 `.vrm` 或 `.glb` 檔案。
3. 使用 `Fit` 重新取景。

建議使用具有標準 Humanoid 骨骼的模型。不同骨架比例、缺少 Eye／Hand 骨骼或非
Humanoid 綁定都可能造成姿勢差異。

### 7. 微調姿勢

舞台操作方式接近 Unity Scene View：

| 操作 | 功能 |
| --- | --- |
| 左鍵單擊關節 | 選取關節 |
| 左鍵拖曳旋轉環 | 微調目前軸向 |
| Shift + 拖曳 | 精細微調 |
| Ctrl + 拖曳 | 5 度吸附 |
| 右鍵拖曳／Alt + 左鍵 | 環繞視角 |
| 中鍵拖曳 | 平移 |
| 滑鼠滾輪 | 縮放 |
| `F` | Fit |
| `R` | 重設視角 |
| `G` | Gizmo 開關 |
| `X`／`Y`／`Z` | 軸向鎖定 |
| `H` | 開啟手部精細控制 |
| `P` | 開啟 Pose Studio |
| `E` | 開啟 Gaze Control |
| `Esc` | 取消拖曳或軸向鎖定 |

Pose Studio 提供頭部／手腕、手臂、軀幹、腿部與全部 93 頻道，可以重設單一關節、
左右鏡像，並將目前結果匯出為 Unity `.anim`。

手部精細控制可同時顯示角色左右手，兩個近景舞台各自環繞、平移、縮放並自動跟隨
手部。左右手腕各有三軸 Gizmo；五根手指的 15 個指節可直接選取，近節提供彎曲與
張合，中節與末節提供彎曲。底部可重設單一關節或整手、左右複製、雙手重設，並匯出
包含手部微調的完整 `.anim` 姿勢。

### 8. 設定 OSC

同一台電腦執行 VRChat 時，預設值通常可直接使用：

```text
Host: 127.0.0.1
Port: 9000
```

操作步驟：

1. 開啟底部 `Playback`。
2. 確認 Host 與 Port。
3. 點擊 `Apply Target`。
4. 點擊 `Enable OSC Stream`。
5. 在 VRChat 打開 Avatar 表達式選單。
6. 進入 `APC`，啟用 `OSC 動作開關 (Enable)`。

選單另有：

- `Freeze`：凍結目前姿勢，讓其他姿勢系統暫時接管。
- `Height`：調整 Root 高度。
- `Reset Height`：高度回到 50%。
- `瞳孔表情覆寫 (Gaze Override)`：只有在 Avatar 具有相容覆寫層時才顯示。

### 9. 安裝 Unity Receiver

只需要桌面預覽時可以跳過本節。

1. 使用 Unity 2022.3 開啟 VRChat Avatar 專案。
2. 用 VRChat Creator Companion 安裝 Avatars SDK、NDMF 與 Modular Avatar。
3. 選擇 `Assets > Import Package > Custom Package`。
4. 匯入 `VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage`。
5. 選取 Avatar 根物件或 Avatar 內的子物件。
6. 開啟 `Tools > APC > Install or Remove Prefab`。
7. 確認相依套件狀態，按 `Install Prefab`。
8. 使用 NDMF 建置 Avatar，再透過 VRChat SDK 上傳。

每個 Avatar 只能保留一個 APC Receiver。若同時存在多個，建置或安裝視窗會顯示
錯誤。

移除時使用同一視窗的 `Remove / Uninstall Prefab`，再重新 Build。安裝器只會移除
APC 自己的標記與 Prefab 物件。

### 10. 關閉與解除

- `Freeze` 適合在 VRChat 設定或切換其他姿勢系統時使用。
- 在 VRChat 關閉 APC 的 Enable，即可釋放身體姿勢。
- 使用完畢後關閉桌面程式的 OSC 串流。
- 正常關閉程式，讓背景執行緒、UDP Socket 與視線輸出完成清理。

## 動作與同步方式

APC 同時提供兩種路徑：

- 直接本機參數，例如 `APC/Muscle/15`：本機反應快。
- TDM 同步匯流排，例如 `APC/OSC/Index` 與 `APC/OSC/Value`：讓其他玩家也能看到
  串流姿勢。

目前建議以非同步的本地參數作為主要操作路徑。TDM 同步需要更多參數與網路資源，
在部分角色、網路或平台狀態下可能增加延遲；只有需要遠端玩家看到姿勢時才啟用
`Parameter Synchronization`。

Unity Receiver 預設使用兩條 TDM 匯流排並包含手指肌肉。可在 Receiver Component
上調整同步、匯流排數量、手指與高度範圍。

## 瞳孔方向控制

按 `E` 或點擊串流列的「視線控制」可開啟 Gaze Control。

<p align="center">
  <img src="docs/images/gaze-control.png" width="560" alt="Gaze Control 瞳孔方向控制視窗">
</p>

一般使用方式：

1. 等待視窗偵測目前 Avatar 的眼部能力。
2. 拖曳方向圓盤，或使用 Yaw／Pitch 滑桿。
3. 按「鎖定視線」開始持續輸出。
4. 完成後解除鎖定，或關閉視窗。

重要行為：

- 使用 VRChat 原生 `/tracking/eye/CenterPitchYaw`，不會傳送眨眼資料。
- 鎖定期間以 30 Hz 持續更新。
- Yaw 正向往右、Pitch 正向往下。
- 控制範圍為 Yaw `±50°`、Pitch `±40°`。
- `遊戲 Yaw`／`遊戲 Pitch` 可對應角色在 VRChat 的實際 Eye Look 角度。
- 原生眼骨角色不需要修改骨架。
- FaceEmo 若透過 Eye Tracking 使用原生視線，可以直接接收。
- FaceEmo 若以眼部動畫接管表情，可選擇權重預設為零的「表情安全覆寫」。
- 能力偵測使用 VRChat OSC 輸出，預設 UDP `9001`。

### 開發者專屬：Lume Optic 相容層

**Lume Optic 控制屬於開發者專屬、實驗性功能，不是一般使用者必要流程。**

只有在下列情況才需要研究這個路線：

- 你正在開發或除錯 Lume Optic／Triturbo 角色的 EyeLook 形態鍵。
- 角色依賴 `eye_look_up`、`eye_look_down`、`eye_look_left`、
  `eye_look_right`。
- 原生 Eye Look forwarding 無法到達目標形態鍵。

這個開關會使用 local-only `APC/Gaze/LumeOptic`，啟用只包含形態鍵曲線的圖層。
一般使用者應優先使用原生 Eye Look；不確定角色 mapping 時，不要開啟開發者選項。

使用 MA Blendshape Sync 的模型會同時處理來源 Body Mesh 與目標 Lume Mesh，避免
因 NDMF 外掛執行順序遺失寫入結果。相容覆寫層附有 `MA MMD Layer Control`，
MMD 世界可停用；進入 MMD 世界前仍建議解除覆寫。

## 設定與快取

- 主設定：`settings.json`
- 姿勢庫：`AvaterPose`
- 解析快取：`AvaterPose\.apc_cache`
- 縮圖快取：`.apc_cache` 下的衍生資料
- OSC 輸出監聽：預設 UDP `9001`
- 啟動錯誤：`apc_startup_error.log`

若 `settings.json` 位於不可寫位置，設定會改用 `%APPDATA%`。新版會嘗試匯入舊版
設定，但 OSC 命名空間已從 `Minito/...` 改成 `APC/...`。升級時必須同時更新桌
面程式與 Unity Receiver，移除舊 Prefab 後重新安裝 `APC.prefab` 並 Build。

衍生快取可安全刪除，不會刪除原始姿勢檔。

## 從原始碼執行

在 Repository 根目錄打開 PowerShell：

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start.py
```

也可使用模組入口：

```powershell
.\.venv\Scripts\python.exe -m apc
```

`start.bat` 會依序檢查 `.venv`、`.build_venv`、`py` 與 `python`。若主要 Python
沒有 PyQt6，`start.py` 會嘗試切換到專案內可用環境。

診斷指令：

```powershell
.\.venv\Scripts\python.exe start.py --version
.\.venv\Scripts\python.exe start.py --headless-self-test
.\.venv\Scripts\python.exe start.py --stage-benchmark --benchmark-output stage.json
```

## 測試

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest tests.ui_smoke -v
```

v4.4.2 目前驗證結果：

```text
70 passed
Ran 8 UI smoke tests: OK
Headless self-test: parser=ok channels=ok library=ok
```

自動測試無法取代真實 VRChat Unity 專案、不同 Avatar、Face Tracking 裝置、GPU
驅動與世界相容性測試。

## 建置 Release

```powershell
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

腳本會：

1. 使用 `.build_venv` 安裝固定版本建置套件。
2. 用 PyInstaller 產生 Windows 可攜程式。
3. 建立 Unity `.unitypackage`。
4. 將 Unity 套件放進可攜版的 `Unity` 子目錄。
5. 複製 `LICENSE`、`THIRD_PARTY_NOTICES.md` 與中英日 README。
6. 使用 Inno Setup 6 產生 Windows 安裝程式。
7. 產生 `VRChatAvaterPoseControl_Portable_v4.4.2.zip`。

預期輸出：

```text
dist/VRChatAvaterPoseControl/VRChatAvaterPoseControl.exe
dist/installer/VRChatAvaterPoseControl-4.4.2-Setup.exe
dist/VRChatAvaterPoseControl_Portable_v4.4.2.zip
dist/VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage
```

只重建 Unity 套件：

```powershell
powershell -ExecutionPolicy Bypass -File .\build_unitypackage.ps1
```

若要在真實 VRChat Unity 專案驗證 import 與 NDMF：

```powershell
powershell -ExecutionPolicy Bypass -File .\verify_unitypackage.ps1 `
  -ReferenceProject "D:\Unity\AvatarProject" `
  -UnityPath "C:\Program Files\Unity 2022.3.22f1\Editor\Unity.exe"
```

Reference Project 必須已安裝 VRChat Avatars SDK、NDMF 與 Modular Avatar。

## 專案結構

```text
VRChatAvaterPoseControl/
├── start.py / start.bat          # 原始碼與 Windows 啟動器
├── apc/
│   ├── core/                     # 動作模型、OSC、串流與 Gaze
│   ├── formats/                  # Parser Registry 與四種格式
│   ├── library/                  # 掃描、SQLite／磁碟快取
│   ├── rendering/                # VRM 載入、蒙皮、渲染與縮圖
│   └── ui/                       # PyQt6 舞台、資料庫、Gizmo、Gaze
├── unity/VRChatAvaterPoseControl/ # NDMF＋Modular Avatar Receiver
├── unity/VRChatAvaterPoseControlTests/
├── tests/                        # 單元、Golden、OSC 與 UI Smoke
├── docs/                         # 使用指南與 Release Notes
├── installer/                    # Inno Setup 安裝程式設定
├── scripts/                      # 安裝程式建置腳本
├── VRM/                          # 發佈用 AvatarSample_A VRM
├── lang/                         # 繁體中文與英文介面語系
├── build_release.ps1
├── build_unitypackage.ps1
├── verify_unitypackage.ps1
└── VRChatAvaterPoseControl.spec
```

建置安裝程式需要本機已安裝 Inno Setup 6。使用者不需要安裝 Inno Setup 或
Python。

## 疑難排解

### 程式無法啟動

- 查看 `apc_startup_error.log`。
- 確認解壓縮後完整資料夾仍在。
- 原始碼版本請確認 Python 3.10 以上，並重新安裝 `requirements.txt`。
- 缺少 PyQt6 時，使用 `start.bat` 或建立 `.venv`。

### 看不到姿勢

- 確認檔案在 `AvaterPose/<來源分頁>/...`。
- 確認格式與目前分頁相符。
- 按掃描／重新整理。
- 確認不是目前不支援的 Unity 二進位序列化格式。

### VRChat 角色沒有反應

- 確認 OSC Host／Port 為 `127.0.0.1:9000`。
- 變更後按 `Apply Target`。
- 啟用桌面程式 OSC 串流。
- 在 VRChat 進入 `APC`，啟用 `OSC 動作開關 (Enable)`。
- 確認只安裝一個 APC Receiver，且已重新 Build／Upload Avatar。
- 舊版 `Minito/...` Prefab 必須先移除，因為命名空間已改為 `APC/...`。

### 3D 模型變形或卡頓

- 使用 Humanoid 相容 VRM。
- 嘗試 `Native`、`Balanced` 或 `Fast` 畫質。
- 關閉 GPU 加速以測試軟體舞台。
- 清除衍生快取後重新載入。
- 檢查原始動作是否依賴 Generic 骨骼或非標準骨架。

### 視線鎖定無法啟用

- 先使用新版 Unity Receiver 重新 Build Avatar。
- 等待最初的能力偵測完成。
- 確認 Avatar 有 Humanoid Eye 骨骼，或有可用的 EyeLook 形態鍵。
- Face Tracking 正在控制眼部時，系統會要求確認。
- 使用自訂 OSC 輸出埠時，修改 `settings.json` 的 `osc.output_port`。
- Lume Optic 設定不正確時，先關閉開發者選項並改測原生 Eye Look。

## 第三方模型與授權

Release 使用的 `VRM/8590256991748008892.vrm` 是 VRoid Hub 的
[AvatarSample_A](https://hub.vroid.com/en/characters/2843975675147313744/models/5644550979324015604)。

- 不是 CC0，著作權未放棄。
- 目前允許個人與企業使用、散布、修改與作為 Avatar。
- 不要求標示作者。
- 不得把模型或 VRM 資料標成 CC0。
- 不得以收費方式再散布模型或 VRM 原始資料。
- 使用條件可能更新，請以官方
  [VRoid sample model 使用條件](https://vroid.pixiv.help/hc/en-us/articles/4402394424089)
  為準。

README 截圖使用 Milfy Original 3D Model，角色版權為
`©有坂みと（@Mito_Arisaka）`。依提供的
[Milfy 使用規約](https://drive.google.com/file/d/1futusfV2vqdKY4ZTz78atFxGWHw0SZW1/view)，
截圖可作為電子出版物內容使用；原檔與修改檔的再散布不在許可範圍內。因此 Milfy VRM
本體**不在 Repository、Windows 套件或 Release 中**。

其他角色、動作與使用者素材仍屬各自作者，本專案不會將其重新授權。完整內容見
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 貢獻者

### 維護者

- **mcpvplock09**（[@mcpvplock09](https://github.com/mcpvplock09)）：專案維護、
  架構、功能整合、人工測試與 Release。

### 專案貢獻範圍

- 多格式動作 Parser 與 93 頻道 Humanoid 轉換。
- PyQt6 姿勢庫、3D 舞台、Gizmo、Pose Studio 與 Gaze Control。
- VRM 載入、蒙皮、縮圖快取與渲染效能。
- VRChat NDMF／Modular Avatar Receiver。
- FaceEmo、Face Tracking 與 Lume Optic 相容性研究。
- 英文／繁體中文介面與中英日文件。
- 自動回歸測試與人工相容性測試。

歡迎透過 Issue 與 Pull Request 提供可重現的 Parser 樣本、Unity 相容性報告、
翻譯修正與效能數據。請勿上傳未經授權的角色、付費素材或其他不能再散布的檔案。

## AI Assistance

本專案使用 AI 協助開發：

- **Gemini：初始框架與功能補全。**
- **DeepSeek：後續 AI 功能開發。**

所有發佈功能均經人工審查與測試。專案不在每個檔案頭部加入 AI 聲明，而是在此集中
記錄開發背景。

AI 協作程式碼仍可能出現：

- 看似合理但未用真實檔案驗證的 API 或分支。
- 重複邏輯、過度抽象或已失效的相容程式碼。
- 損壞輸入、二進位格式與硬體差異的邊界問題。
- 測試只驗證實作，沒有驗證真正需求。
- 對 VRChat、Unity、Humanoid、NDMF、Modular Avatar 或 FaceEmo 的過時假設。
- 只在單一 GPU、模型或版本上成立的效能與相容性結論。
- 文件與程式不一致，或第三方素材授權需要重新確認。

貢獻者應使用可重現測試、實際 Unity 專案與可信參考工具審查變更。Lume Optic
相容層尤其屬於實驗性開發者功能，不應視為所有角色都已驗證的通用保證。

## 更新紀錄

### v4.4.2 - 2026-12-21

- 畫廊繪製不再同步讀取磁碟、SQLite 或解碼縮圖；未命中時先畫佔位圖，再交由背景工作。
- 背景縮圖工作改為可見範圍優先，只預取前後各一頁，並在捲動期間延後高成本解析與渲染。
- 可見範圍改用二分搜尋，並以短時間合併捲動事件，避免大型姿勢庫逐列掃描。
- 清單模型加入路徑索引，縮圖完成時只更新相關資料列與受影響圖示。
- 記憶體內的 PIL 與 QPixmap 縮圖快取加入容量上限，超量時淘汰最舊項目。

### v4.4.1 - 2026-12-12

- 將 `lang/` 與內建 VRM 從 `_internal` 移至 Portable 與安裝版根目錄。
- 安裝版 `lang/` 會隨版本更新；使用者 `VRM/` 已存在時不會被覆寫。
- 升級時清除舊版 `_internal` 中兩個語系檔與已知內建 VRM，避免重複佔用空間。
- PyInstaller 不再重複打包這兩個資源，修正封裝版無法從根目錄讀取語系的問題。

### v4.4.0 - 2026-12-12

- 新增手部精細控制：左右手並排顯示，可分別操作視角、Fit 與 Gizmo。
- 每側包含手腕三軸與 15 個可選指節；近節支援彎曲／張合，其餘指節支援彎曲。
- 支援單一關節與單手重設、左右手鏡像複製、雙手重設及完整 `.anim` 匯出。
- 手部舞台會跟隨目前全身姿勢與手部位置，並提示角色缺少的 Humanoid 手指骨架。

### v4.3.1 - 2026-12-12

- 啟動時優先載入持久化姿勢庫索引，目錄掃描改在背景執行。
- 手動重新掃描不再阻塞目前畫面，連續請求會合併成一個執行中與一個待執行工作。
- 已快取的可見縮圖改用 mtime/size 快速命中，不再重新計算內容 SHA-1。
- 第二次啟動時縮圖生成為 0 次；舊快取會沿用並自動補上快速索引 metadata。

### v4.3.0 - 2026-12-04

- 姿勢庫改為依副檔名分成 Unity／MMD 兩分頁，分類資料夾可混放格式。
- 舊根目錄 `UnityAnim/`、`MMDAnim/` 仍相容；`AdobeMixamo/` 不再掃描。
- 移除 Mixamo `.fbx`／`.bvh` 動作解析、測試與文件說明。
- 啟動時不自動選取動作，舞台保留可手動串流的 T-pose。
- 畫廊保留原始檔名；串流列顯示「未選擇」或「已選擇：檔名」。

### v4.2.3 - 2026-11-27

- 將 VRM 模型目錄由 `fbx/` 改為 `VRM/`；`.fbx` 仍保留為 Mixamo 動畫格式。
- 新增目錄回歸測試，確認程式不再從舊 `fbx/` 模型目錄載入 VRM。
- 專案採用 `GPL-3.0-only`，加入完整 GPLv3 `LICENSE`。
- Windows 可攜包會附上 `LICENSE`、`THIRD_PARTY_NOTICES.md` 與三語 README。
- 將 PyQt6 的 GPLv3 授權來源與專案原始碼位置補進第三方聲明。
- 新增實際主工作區與 Gaze Control 截圖；模型本體仍使用可再散布的 VRoid
  `AvatarSample_A`。

### v4.2.2 - 2026-11-27

- 正式更名為 `VRChatAvaterPoseControl`，Python 套件改名為 `apc`。
- 全面改用 `APC/...` OSC 命名空間與 `APC.prefab` Unity Receiver。
- 新增新版品牌圖示、About／資源圖示與第三方授權通知。
- 新增可持久鎖定的 Gaze Control、Avatar 能力偵測、Face Tracking 狀態與安全確認。
- 新增 FaceEmo 安全覆寫與 Triturbo／Lume Optic 相容層。
- Lume Optic 明確定義為開發者專屬、實驗性功能。
- 新增舊設定遷移、`.apc_cache` 與更新後的錯誤紀錄名稱。
- Release 改用 VRoid `AvatarSample_A`（`8590256991748008892.vrm`）。
- README 改為中文主版本，並提供完整英文與日文版本。
- 測試更新為 48 項自動測試與 6 項離屏 UI Smoke 測試。

此版本整合了 `4.1.0` 至 `4.2.1` 的未封存開發建置，沒有為每個中間 ZIP 建立獨立
Git Tag；歷史正式版本仍以 `v4.0.0`、`v3.1.1`、`v3.1.0`、`v3.0`、`v2.0` 為主。

### v4.0.0 - 2026-11-25

- 將原本的單檔 Sender、Thumbnailer 與 Unity 原始碼拆分成套件架構。
- 新增統一 Parser Registry、三層快取、型別化設定、Pose Studio 與測試套件。
- 新增舞台優先工作區、17 關節 Gizmo、93 頻道微調與 `.anim` 匯出。

### v3.1.1 - 2026-11-12

- 修正 PyQt6 OpenGL Element Buffer 相容性。
- 將即時 VRM 蒙皮改為 GPU 路徑，保留 CPU 回退。

### v3.1.0 - 2026-11-12

- 新增 Windows 可攜版建置與 3D 舞台效能改善。

### v3.0 - 2026-11-09

- 新增 MMD `.vmd`／`.vpd`、Mixamo `.fbx`／`.bvh` 與三來源姿勢庫。

### v2.0 - 2026-11-02

- 重新設計多格式姿勢介面與預覽流程。

### v1 / pre-release - 2026-10-28 至 2026-10-29

- 最初的 VRChat Humanoid OSC Sender 與 Unity 整合原型。

## License

本專案的原始碼、文件與原創品牌資源採用 **GNU General Public License version 3
only（`GPL-3.0-only`）**。完整條文位於根目錄 [LICENSE](LICENSE)。

Copyright (C) 2026 mcpvplock09 and project contributors.

你可以依照 GPLv3 使用、研究、修改與再散布本專案；散布修改版本或執行檔時，必須
遵守 GPLv3 的原始碼、授權通知與相同授權要求。對應原始碼可從本 Repository 取得。

PyQt6 使用 GPLv3 開源授權；本專案沒有購買商業授權，因此不提供與 GPLv3 不相容的
專有授權。其他第三方套件保留各自授權，詳見
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

`VRM/8590256991748008892.vrm` 仍依 VRoid Hub 的模型條件提供，**不適用本專案的
GPLv3 授權**，也不是 CC0。Milfy VRM 未包含在專案或 Release 中。
