# Minito_OSCPOSE

[English](README.md) | 繁體中文

**Minito_OSCPOSE 是一套 Windows 桌面工具，可把 Unity、MikuMikuDance（MMD）與
Mixamo 動作檔，統一轉換成 VRChat Humanoid 的 93 頻道姿勢並透過 OSC 播放。**

它提供姿勢資料庫、VRM 即時 3D 預覽、互動式關節 Gizmo、OSC 播放控制，以及可安裝
到 VRChat Avatar 3.0 模型上的 Unity 接收器。

> 本專案開發期間使用了 AI 協助。發佈功能均經人工審查與測試，詳見
> [AI Assistance](#ai-assistance)。

## 這個專案解決什麼問題？

不同動畫工具會產生不同格式：Unity 常使用 `.anim` 或從編輯器匯出的 JSON，MMD
使用 `.vmd`、`.vpd`，Mixamo 則常匯出 `.fbx` 或 `.bvh`。若要把這些動作套用到
VRChat 角色上，通常需要在多個工具之間轉檔、手動整理，並自行處理 Unity 設定。

Minito_OSCPOSE 把這個流程集中在同一套工具：

1. 將支援的動作格式讀取成統一動畫模型。
2. 對應到 89 個 Unity Humanoid 肌肉頻道與 4 個根姿勢頻道。
3. 先在 VRM 角色上預覽，再送到 VRChat。
4. 透過 OSC 直接傳送，或使用分時多工（TDM）參數進行同步。
5. 由 Unity 接收器產生 Avatar Action 動畫層與遊戲內表情選單。

Minito_OSCPOSE 不是角色建模工具、臉部表情系統，也不是 FaceEmo 的替代品。它刻意
不控制眼睛、下巴與 BlendShape，讓其他臉部系統繼續運作。

## 主要功能

| 範圍 | 功能 |
| --- | --- |
| 動作輸入 | Unity `.anim`／`.json`、MMD `.vmd`／`.vpd`、Mixamo 二進位或 ASCII `.fbx`、`.bvh` |
| 姿勢模型 | 89 個 Humanoid 肌肉頻道，加上根 Pitch、Roll、Yaw、Height（`CH90`-`CH93`） |
| OSC 輸出 | `/avatar/parameters/...` VRChat OSC 位址，可選擇 TDM 同步 |
| 姿勢資料庫 | `UnityAnim`、`MMDAnim`、`AdobeMixamo` 三分頁，支援搜尋、排序、三種畫廊視圖、縮放與自訂封面 |
| 即時預覽 | VRM／GLB 3D 舞台、內建 Proxy 模型、相機操作、GPU 加速與軟體回退 |
| 姿勢微調 | 17 關節 Gizmo、93 頻道直接控制、頭頸與胸／上胸聯動、左右鏡像與重設 |
| 工作流程 | 播放時間軸、速度、循環、凍結、鏡像、自然站姿、高度控制與 `.anim` 匯出 |
| 介面 | 英文／繁體中文、深色／淺色／自動主題、版面記憶與窄視窗分頁 |
| Unity 整合 | VRChat Avatars SDK、NDMF、Modular Avatar 接收器，含安裝視窗、參數、動畫層與選單 |
| 效能 | 動作與縮圖快取、自適應畫質，以及可調整的目標 FPS |

## 系統需求

### 使用 Windows Release

- Windows 10 或 Windows 11，64 位元。
- 只有要串流到 VRChat 時，才需要 VRChat 與 VRChat Avatar 3.0 專案。
- 使用 Unity 接收器時需要 Unity 2022.3。
- VRChat Avatars SDK 3.5.0 以上。
- NDMF 1.14.1 以上、2.0 以下。
- Modular Avatar 1.17.1 以上、2.0 以下。

Windows 可攜版已包含 Python 執行環境，一般使用者不需要安裝 Python。

### 從原始碼執行

- Python 3.10 以上。
- 支援 PyQt6 的 64 位元桌面系統。
- 安裝 `requirements.txt` 中的套件。

## 零基礎使用教學：Windows 可攜版

以下步驟假設你第一次使用 Minito_OSCPOSE，請依序完成。

### 步驟 1：下載正確檔案

前往本專案的 **Releases** 頁面，下載：

- `Minito_OSCPOSE_Portable_v4.0.0.zip`：桌面應用程式。
- `Minito_OSCPOSE_Unity_v3.1.1.unitypackage`：VRChat 角色接收器。

Unity 套件與桌面應用程式的版本是分開的。v4 桌面版重寫沒有改變 Unity 接收器
格式，目前接收器套件版本是 3.1.1。

可攜版 ZIP 的 `Unity` 子資料夾內也包含同一份 Unity 套件。

### 步驟 2：驗證並解壓縮

1. 用 Release 頁面提供的 SHA-256 核對下載檔案。
2. 將 ZIP 解壓縮到可寫入的一般資料夾，例如 `D:\Tools\Minito_OSCPOSE`。
3. 不要在 ZIP 預覽視窗中直接執行 EXE。

可在 PowerShell 核對 SHA-256：

```powershell
Get-FileHash .\Minito_OSCPOSE_Portable_v4.0.0.zip -Algorithm SHA256
```

可攜版不是安裝程式。請保留整個資料夾，不要只複製 EXE；程式需要旁邊的
`_internal` 資料夾。目前 Windows EXE 沒有 Authenticode 數位簽章。

若 Windows SmartScreen 顯示警告，請先確認檔案來自本 Repository、SHA-256 與
Release 記錄一致，再決定是否執行。

### 步驟 3：啟動程式

執行：

```text
Minito_OSCPOSE\Minito_OSCPOSE.exe
```

第一次啟動時，程式會在 EXE 旁建立 `AvaterPose` 資料夾並寫入 `settings.json`。
若該位置不可寫，設定會改存到 `%APPDATA%\Minito_OSCPOSE`。

> 資料夾名稱刻意使用拼字 `AvaterPose`（中間是 `e`）。這是舊版沿用的名稱，
> 目前掃描器也使用相同名稱。

### 步驟 4：把動作檔放進資料庫

在對應的來源分頁下建立分類資料夾，例如：

```text
Minito_OSCPOSE/
├── Minito_OSCPOSE.exe
├── AvaterPose/
│   ├── UnityAnim/
│   │   ├── Standing/
│   │   │   └── Smile Pose.anim
│   │   └── Actions/
│   │       └── Wave.json
│   ├── MMDAnim/
│   │   ├── Dance/
│   │   │   └── Routine.vmd
│   │   └── Poses/
│   │       └── Relaxed.vpd
│   └── AdobeMixamo/
│       ├── Waves/
│       │   └── Cheerful Wave.fbx
│       └── Motion Capture/
│           └── Dance.bvh
└── fbx/
    └── Milfy_Standard_Proxy.vrm
```

支援的副檔名：

- `UnityAnim`：`.anim`、`.json`
- `MMDAnim`：`.vmd`、`.vpd`
- `AdobeMixamo`：`.fbx`、`.bvh`

直接放在來源分頁根目錄的檔案會出現在根分類。空資料夾不會顯示。

分類資料夾可放入 `cover.jpg`、`cover.jpeg` 或 `cover.png` 作為封面。單一姿勢
也可在旁邊放入 `<姿勢名稱>.preview.png` 作為自訂預覽圖。

### 步驟 5：掃描並載入姿勢

1. 在畫面左側選擇 `UnityAnim`、`MMDAnim` 或 `AdobeMixamo`。
2. 加入檔案後，按掃描／重新整理按鈕。
3. 選擇分類。
4. 雙擊姿勢，或使用畫廊的套用操作。
5. 若姿勢長度超過單一畫格，應會在中央 3D 舞台自動播放。

瀏覽與縮圖會使用快取。新加入的檔案第一次載入時可能需要稍等。

### 步驟 6：選擇自己的 VRM 模型

程式內建 Proxy 模型，因此不需額外檔案也能啟動。若要用自己的角色預覽：

1. 點擊舞台工具列的 `VRM`。
2. 選擇 `.vrm` 或 `.glb` 檔案。
3. 若視角不對，按 `Fit` 重新取景。

建議使用具有標準 hips、spine、chest、head、手臂、手、腿與腳骨骼的
Humanoid 相容 VRM。

### 步驟 7：微調姿勢

中央舞台操作方式接近 Unity Scene View：

| 操作 | 功能 |
| --- | --- |
| 左鍵點擊關節 | 選取關節 |
| 左鍵拖曳已選取關節的旋轉環 | 微調對應肌肉頻道 |
| Shift + 拖曳 | 慢速、精細微調 |
| Ctrl + 拖曳 | 以 5 度為單位吸附 |
| 右鍵拖曳，或 Alt + 左鍵拖曳 | 環繞相機 |
| 中鍵拖曳 | 平移相機 |
| 滑鼠滾輪 | 縮放 |
| Shift + 滑鼠滾輪 | 更精細地縮放 |
| `F` | Fit 角色 |
| `R` | 重設相機 |
| `G` | 顯示／隱藏關節 Gizmo |
| `X`、`Y`、`Z` | 切換軸向鎖定 |
| `Esc` | 取消目前拖曳或軸向鎖定 |

按 `Pose Studio` 按鈕或 `P` 鍵可開啟較大的微調工作區。它提供 93 頻道滑桿、
關節重設、左右肢體複製、全身鏡像，以及把目前結果匯出成 Unity `.anim`。

v4 的 `Face Studio` 目前只是預留入口。臉部表情與 BlendShape 仍由 FaceEmo 或
其他臉部系統控制。

### 步驟 8：設定 OSC

預設目標：

```text
Host: 127.0.0.1
Port: 9000
```

最常見的「同一台電腦執行 VRChat」設定：

1. 切換到底部 `Playback`。
2. Host 保持 `127.0.0.1`，Port 保持 `9000`。
3. 點擊 `Apply Target`。
4. 在串流列或 Playback 分頁點擊 `Enable OSC Stream`。

Unity 接收器的 `Minito/OSC/Enable` 預設為關閉。進入 VRChat 後，請打開角色表情
選單，進入 `Minito OSC Pose`，啟用 `OSC 動作開關 (Enable)`。

選單另外提供：

- `Freeze`：凍結目前姿勢，適合讓其他姿勢或 Avatar Pose System 接管。
- `Height`：調整根高度。
- `Reset Height`：把高度控制重設回 50%。

### 步驟 9：把 Unity 接收器安裝到角色

如果只需要桌面預覽，可以跳過本節。

1. 用 Unity 2022.3 開啟 VRChat 角色專案。
2. 透過 VRChat Creator Companion 安裝 VRChat Avatars SDK、NDMF 與 Modular Avatar。
3. 在 Unity 選擇 `Assets > Import Package > Custom Package`。
4. 選擇 `Minito_OSCPOSE_Unity_v3.1.1.unitypackage`。
5. 在 Hierarchy 選取 Avatar 根物件或 Avatar 內的子物件。
6. 開啟 `Tools > Minito_OSCPOSE > Install or Remove Prefab`。
7. 確認相依套件狀態，點擊 `Install Prefab`。
8. 使用 NDMF 建置角色，再透過 VRChat SDK 上傳。

NDMF 會在角色建置時產生 Modular Avatar 參數、FX／Action 合併動畫器與表情選單。
每個角色只能保留一個 Minito 接收器；若發現多個，安裝視窗會顯示錯誤。

若要移除整合，開啟同一視窗並按 `Remove / Uninstall Prefab`，然後重新建置角色。
安裝器只會移除 Minito 自己的標記或 Prefab 物件。

### 步驟 10：停止與中斷連線

- 按 `Freeze` 可保留目前姿勢，不必中斷串流。
- 在 VRChat 關閉 `Minito OSC Pose > OSC 動作開關 (Enable)` 可釋放姿勢。
- 使用完畢後，關閉桌面程式的 `Enable OSC Stream`。
- 正常關閉應用程式，讓背景執行緒與 OSC Socket 完成清理。

## 重要行為

### 直接參數與 TDM

接收器會使用兩種機制：

- `Minito/Muscle/15` 等直接本機參數可快速更新自己的角色。
- `Minito/OSC/Index`、`Minito/OSC/Value` 等 TDM 參數透過同步匯流排傳遞頻道，
  讓其他玩家也能看到動作。

預設接收器使用兩條 TDM 匯流排並包含手指肌肉。建置角色前，可在 Receiver
Component 上修改這些設定。

### FaceEmo 相容性

93 頻道涵蓋身體、手指肌肉、根方向與高度，不會控制眼睛、下巴或 BlendShape
參數。因此 FaceEmo 可以繼續控制臉部，Minito 則控制身體姿勢。

### 設定與快取

- 主設定：EXE 旁的 `settings.json`，不可寫時使用 AppData。
- 姿勢資料庫：預設為 EXE 旁的 `AvaterPose`；可在 `settings.json` 修改
  `library.root`。
- 解析快取：`AvaterPose\.minito_cache`。
- 縮圖快取：同樣位於資料庫的 `.minito_cache` 目錄。
- 啟動錯誤紀錄：EXE 旁的 `minito_oscpose_startup_error.log`。

衍生快取可安全刪除，程式會重新建立。v4 刻意不遷移舊版
`minito_oscpose_config.json`。

## 從原始碼執行

在 Repository 根目錄開啟 PowerShell：

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start.py
```

也可以使用：

```powershell
.\.venv\Scripts\python.exe -m minito_oscpose
```

Windows 上可直接執行 `start.bat`。它會依序檢查 `.venv`、`.build_venv`、`py` 與
`python`。若目前 Python 沒有 PyQt6，`start.py` 也會嘗試改用專案內可用的環境。

診斷指令：

```powershell
.\.venv\Scripts\python.exe start.py --version
.\.venv\Scripts\python.exe start.py --headless-self-test
.\.venv\Scripts\python.exe start.py --stage-benchmark --benchmark-output stage.json
```

## 測試

Repository 包含 Parser Golden 測試、OSC／串流測試、快取與設定測試、
鏡像／眼部邏輯測試、Core 與 Qt 隔離測試，以及離屏 UI Smoke 測試。

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest tests.ui_smoke -v
```

v4.0.0 發佈前驗證結果：

```text
34 passed
Ran 3 UI smoke tests: OK
Headless self-test: parser=ok channels=ok library=ok
```

自動測試通過，不代表所有角色、動作檔、VRChat SDK、GPU 與 VRChat 選單設定都已
涵蓋。實際使用時仍應以自己的環境測試。

## 建置 Release

安裝固定的建置環境，並產生 Windows 應用程式、可攜版 ZIP 與 Unity 套件：

```powershell
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

腳本會在需要時建立獨立的 `.build_venv`、安裝 `requirements-build.txt`、執行
PyInstaller、建立 Unity 套件、複製到可攜版資料夾，最後壓縮成 Release ZIP。

預期輸出：

```text
dist/Minito_OSCPOSE/Minito_OSCPOSE.exe
dist/Minito_OSCPOSE_Portable_v4.0.0.zip
dist/Minito_OSCPOSE_Unity_v3.1.1.unitypackage
```

只重建 Unity 套件：

```powershell
powershell -ExecutionPolicy Bypass -File .\build_unitypackage.ps1
```

在實際 VRChat Unity 專案中匯入並驗證：

```powershell
powershell -ExecutionPolicy Bypass -File .\verify_unitypackage.ps1 `
  -ReferenceProject "D:\Unity\AvatarProject" `
  -UnityPath "C:\Program Files\Unity 2022.3.22f1\Editor\Unity.exe"
```

Reference Project 必須已安裝 VRChat Avatars SDK、NDMF 與 Modular Avatar。

## 專案結構

```text
Minito_OSCPOSE/
├── start.py                      # 原始碼啟動器
├── start.bat                     # Windows 啟動器
├── minito_oscpose/
│   ├── core/                     # 動畫模型、OSC、串流引擎（不依賴 Qt）
│   ├── formats/                  # Parser Registry 與六種格式解析器
│   ├── library/                  # 掃描、SQLite／磁碟快取、序列化
│   ├── rendering/                # VRM 載入、蒙皮、光柵化與縮圖
│   ├── ui/                       # PyQt6 舞台、資料庫、Dock、Gizmo、主題
│   ├── config.py                 # 型別化設定與原子寫入
│   ├── i18n.py                   # 英文／繁體中文
│   └── paths.py                  # 可攜版與 AppData 路徑解析
├── unity/MinitoOSCPOSE/          # NDMF + Modular Avatar 接收器套件
├── tests/                        # 單元、契約、Golden 與 UI Smoke 測試
├── lang/                         # 外部語系檔
├── fbx/                          # 內建 Proxy VRM
├── build_release.ps1             # Windows + Unity 完整 Release 建置
├── build_unitypackage.ps1        # Unity 套件封裝
├── verify_unitypackage.ps1       # Unity 匯入與 NDMF 驗證
└── Minito_OSCPOSE.spec           # PyInstaller 設定
```

`formats` 與 `rendering` 中的 `_legacy.py` 是從舊版搬移程式碼時刻意保留的相容
邊界。新功能應透過型別化 Registry、Repository、Controller 與 UI 模組加入，除非
有明確理由，否則不要繼續把行為塞進 Legacy 檔案。

## 疑難排解

### 程式無法啟動

1. 查看 EXE 旁的 `minito_oscpose_startup_error.log`。
2. 確認解壓縮後的完整資料夾仍在，不要只保留 EXE。
3. 若是原始碼版本，確認 Python 版本並重新安裝 `requirements.txt`。
4. 若缺少 PyQt6，請使用 `start.bat`，或把需求套件安裝到 `.venv`。

### 看不到姿勢

- 確認檔案位於 `AvaterPose/<來源分頁>/...`。
- 確認副檔名與目前分頁相符。
- 按掃描／重新整理。
- 確認動作檔本身有效，且不是目前不支援的 Unity 二進位包裝格式。

### 本機有動作，但 VRChat 角色沒反應

- 除非有修改，確認 OSC Host／Port 為 `127.0.0.1:9000`。
- 修改後要按 `Apply Target`。
- 啟用桌面程式的 OSC 串流。
- 在 VRChat 啟用 `Minito OSC Pose > OSC 動作開關 (Enable)`。
- 安裝或修改 Unity 接收器後，要重新建置並上傳角色。
- 每個角色只能保留一個 Minito Receiver。

### 模型變形、抖動或看起來不正確

- 使用標準 Humanoid 相容 VRM。
- 先試 `Native` 或 `Balanced` 畫質，再視效能調低上限。
- 關閉硬體加速，測試軟體回退是否正常。
- 清除衍生快取後重新載入姿勢。
- 確認原始動作是否依賴不支援的 Generic 骨骼路徑或非標準骨架比例。

### Unity 顯示相依套件錯誤

- 使用 Unity 2022.3。
- 安裝 VRChat Avatars SDK 3.5.0 以上。
- 安裝 NDMF 1.14.1 以上、2.0 以下。
- 安裝 Modular Avatar 1.17.1 以上、2.0 以下。
- 等套件匯入完成後，重新開啟
  `Tools > Minito_OSCPOSE > Install or Remove Prefab`。

## 貢獻者

### 專案維護者

- **mcpvplock09**（`@mcpvplock09`）是專案維護者。Git 歷史中也可看到
  `Minito` 與 `湊しずむ` 作為同一專案工作的顯示名稱。

### v4.0.0 已記錄的工作內容

- 核心應用程式設計與實作。
- 多格式 Parser 整合。
- PyQt6 舞台、資料庫、Gizmo 與微調工作區。
- VRM 預覽與縮圖流程。
- VRChat／Unity 接收器整合。
- 英文與繁體中文介面。
- 自動回歸測試與人工發佈驗證。

v4.0.0 當下，Repository 沒有其他人工 Git 作者紀錄。歡迎透過 Issue 與 Pull
Request 參與。

有價值的貢獻包括：

- 為目前失敗格式提供可重現的 Parser Fixture。
- Unity、MMD、Mixamo、快取、OSC 與 UI 回歸測試。
- 使用較新的 VRChat SDK、NDMF 版本驗證 Unity 接收器。
- 翻譯修正與無障礙使用改善。
- 附上角色、硬體與檔案大小資訊的效能報告。
- 依實際第一次使用經驗修正文件。

回報問題時，請提供重現步驟、作業系統、Python 或 Release 版本、動作格式、
Unity／VRChat 相依版本，以及可公開的最小測試檔。請勿上傳角色、購買素材或其他
不允許再散布的第三方檔案。

## AI Assistance

本專案大量使用 AI 協助開發：

- **Gemini：初始框架與功能補全。**
- **DeepSeek：後續 AI 功能開發。**

維護者已人工審查與測試發佈功能。Repository 中的測試涵蓋核心 Parser、OSC、
快取、設定、UI Smoke 與 Gizmo 互動；Release 套件建置另由建置腳本實際執行。
專案不會在每個檔案開頭加入 AI 聲明，而是在此集中記錄開發背景。

貢獻者仍應把這些程式碼視為一般專案程式碼，並以相同標準審查。AI 協作程式碼
常見風險包括：

- 看似合理、但沒有用真實檔案驗證的 API 或分支。
- 重複邏輯、過度抽象或不再使用的相容程式碼。
- 對二進位、損壞輸入與邊界條件的錯誤處理不完整。
- 測試只證明實作目前的行為，沒有證明真正需求。
- 對 Unity、VRChat、Humanoid 骨骼映射或第三方 API 的假設可能過時。
- 效能結論只依賴單一 GPU、驅動、角色或測試素材。
- 文件可能與實際實作逐漸不一致。
- 第三方程式碼或素材的來源與授權需要另外確認。

審查 AI 協作變更時，建議準備可重現測試、與可信工具比較 Parser 輸出、使用真實
VRChat Unity 專案驗證接收器，並在加入外部檔案或依賴前確認授權。

## 更新紀錄

### v4.0.0 - 2026-11-25

- 將原本的單檔 Sender、Thumbnailer 與 Unity 原始碼拆成型別化的 `core`、
  `formats`、`library`、`rendering` 與 `ui` 套件。
- 新增 `.anim`、`.json`、`.vmd`、`.vpd`、`.fbx`、`.bvh` 統一 Parser Registry。
- 新增舞台優先 PyQt6 工作區，含版面記憶、Dock、可搜尋姿勢庫、三種畫廊視圖、
  縮放、自訂封面與深色／淺色／自動主題。
- 新增 Pose Studio、93 頻道微調、17 關節 Gizmo、頭頸與胸／上胸聯動、鏡像、
  重設與 Unity `.anim` 匯出。
- 新增型別化原子設定，以及英文／繁體中文外部語系。
- 新增三層動畫快取、SQLite 中介資料、確定性序列化與可重用縮圖。
- 新增 NDMF + Modular Avatar Unity 接收器、安裝視窗、產生參數、Action／FX
  圖層、選單控制、移除流程與驗證工具。
- 新增 Parser Golden、OSC／串流、快取／設定、鏡像／眼部、Core 隔離與離屏 UI
  Smoke 測試。
- 新增 Windows 可攜版與 Unity 分開的 Release 產物。
- 舊入口改為 `start.py` 與 `python -m minito_oscpose`。舊
  `minito_oscpose_config.json` 不自動遷移。

### v3.1.1 - 2026-11-12

- 修正 PyQt6 6.7 在打包版本的 OpenGL Element Buffer 相容性。
- 將即時 VRM 蒙皮移到 GPU，使用靜態骨骼權重、法線與索引三角形。
- 去除重複的骨架與 Inverse Bind 資料。
- 降低預覽卡頓，同時保留 CPU 回退。

### v3.1.0 - 2026-11-12

- 新增 Windows 可攜版建置流程。
- 改善即時 3D 渲染、網格品質、姿勢縮圖載入與持久快取。
- 加入 17 關節互動 Gizmo 與介面在地化改善。

### v3.0 - 2026-11-09

- 加入 MMD `.vmd`／`.vpd` 與 Mixamo `.fbx`／`.bvh`。
- 加入三來源資料庫結構與格式分頁。
- 擴充 Humanoid 頻道轉換與姿勢編輯。

### v2.0 - 2026-11-02

- 建立多格式姿勢工作流程、預覽渲染器、鏡像、外部語系與早期 3D 舞台改善。

### v1 / pre-release - 2026-10-28 至 2026-10-29

- 最初的 VRChat Humanoid OSC Sender 與 Unity 整合原型。

## License

截至 v4.0.0，本 Repository **沒有 `LICENSE` 檔案**，也未另外宣告開源授權條款。
著作權仍屬於各作者。沒有明示授權時，除了適用法律或平台條款提供的權利外，不另外
授予複製、修改、再散布或商業使用本專案的權利。

專案使用或附帶的第三方函式庫保留各自授權。角色模型、動作、Unity 套件與其他
測試素材，仍受各自創作者條款約束，不會因為放在本 Repository 而被重新授權。

若需要在特定授權下重用本專案，請先聯絡 Repository Owner。採用 OSI 認可的授權
是著作權人的決定，並應同時在根目錄加入 `LICENSE` 檔案。
