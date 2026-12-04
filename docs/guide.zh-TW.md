# VRChatAvaterPoseControl 4 使用指南

## 啟動

### 可攜版

1. 解壓縮 `VRChatAvaterPoseControl_Portable_*.zip`。
2. 保持整個資料夾完整，不要只複製 `VRChatAvaterPoseControl.exe`。
3. 執行 `VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe`。

### 原始碼版

```powershell
python start.py
```

`start.py` 會在系統 Python 缺少 PyQt6 時，嘗試改用專案內的 `.venv` 或
`.build_venv`。

## 主工作區

主視窗由三個可調區域組成：

- 左側姿勢庫：Categories 與姿勢 Gallery。
- 中央舞台：即時 3D 模型、骨骼與旋轉控制球。
- 底部工作台：姿勢微調、資料庫與快取、設定。

所有分隔線都可拖曳，尺寸會寫入 `settings.json`。視窗寬度低於 1320px 時，
Categories 與 Gallery 會切換成同一面板的兩個分頁。

## 姿勢庫

- 來源分頁：Unity、MMD。
- 支援格式：Unity `.anim`／`.json`、MMD `.vmd`／`.vpd`。
- 分類資料夾可混放兩種格式；掃描器依副檔名自動分頁。
- 舊版根目錄 `UnityAnim/`、`MMDAnim/` 會透明相容，不會顯示為分類名稱前綴。
- 檢視：列表、圖示、圖上字下。
- 排序：名稱、修改時間、格式、姿勢數量、最近使用。
- 封面：分類資料夾中的 `cover.jpg`、`cover.jpeg` 或 `cover.png`。
- 縮圖：缺少快取時會在低優先背景執行緒產生姿勢預覽。
- 縮放：游標移到分類或畫廊後，按住 `Ctrl` 滾動滑鼠滾輪。

啟動時不選取任何姿勢，舞台顯示可手動串流的 T-pose；播放控制要選取姿勢後才啟用。
串流列顯示「未選擇」或「已選擇：不含副檔名的檔名」，畫廊則保留原始檔名。

單擊姿勢會顯示於舞台。若 OSC 串流已啟用且「點選套用」開啟，載入姿勢時
會立即送出 OSC；串流關閉時只進行本機預覽。

## 舞台操作

| 操作 | 動作 |
| --- | --- |
| 左鍵單擊關節 | 選取關節 |
| 左鍵拖曳控制球／X-Y-Z 環 | 微調關節 |
| 右鍵拖曳／Alt+左鍵 | 環繞相機 |
| 中鍵拖曳／Ctrl+左鍵 | 平移 |
| 滾輪 | 縮放 |
| Shift + 拖曳 | 精細微調 |
| Ctrl + 拖曳 | 5 度角度吸附 |
| 雙擊關節 | 重設該關節 |
| 雙擊空白／R | 重設視角 |
| F | 自動 Fit |
| G | Gizmo 開關 |
| X／Y／Z | 鎖定調整軸 |
| Space | 播放／暫停 |
| Esc | 取消拖曳與軸鎖 |
| P | 開啟 Pose Studio |

## Pose Studio

Pose Studio 是非模態獨立視窗，與主舞台共用同一個串流引擎與選取關節。

- 左側提供 3D 舞台、17 個主要關節與軸鎖。
- 右側提供頭部／手腕、手臂、軀幹、腿部與全部 93 頻道。
- 支援單軸歸零、關節重設、左右鏡像、全部重設與 `.anim` 匯出。
- 主舞台與 Pose Studio 的關節選取會雙向同步。

## 播放與 OSC

- `啟用串流`：控制 OSC 是否輸出。
- `點選套用`：控制單擊姿勢時是否立即套用；串流開啟時也會立即送出。
- `凍結`：停止姿勢更新，適合切換 VRChat 設定。
- `鏡像`：左右鏡像輸出。
- `重發全部`：清除差異快取並重新傳送目前狀態。
- 播放時間軸支援播放、暫停、停止、循環、速度與角色高度。

## 瞳孔方向鎖定

> **Lume Optic 控制與相容層屬於開發者專屬、實驗性功能。** 一般使用者只需要原生
> Eye Look；不確定 Avatar mapping 時不要開啟開發者選項。

- 按串流列 `視線控制` 或鍵盤 `E` 開啟獨立視線視窗。
- 這不是按住模式：啟用 `鎖定視線` 後會持續維持方向，直到再次解除或關閉視窗。
- APC 以 30 Hz 傳送 `/tracking/eye/CenterPitchYaw`，不會送出眨眼數值。
- 視線視窗直接顯示主舞台目前載入的模型，但使用固定正面的中性站姿，因此角色目前
  即使躺下或轉向，仍可清楚檢查瞳孔方向。
- 視窗剛開啟時會先顯示「正在偵測角色眼部能力」，並每 750 ms 重試一次；只有在
  超過 6 秒仍收不到結果時，才會提示 prefab 能力中繼資料不可用。
- 預覽採獨立的頭部高解析取景，不會先渲染全身再放大。若遊戲內看起來比預覽小，
  請把 `遊戲 Yaw`／`遊戲 Pitch` 調成角色 Avatar Descriptor 的 Eye Look 旋轉角度。
  本專案的 Airi 預設值為兩軸 `10°`。
- 圓盤、預覽瞳孔與 OSC 都採用相同座標：Yaw 正值向右、Pitch 正值向下。控制範圍為
  Yaw `±50°`、Pitch `±40°`；角色本身的眼睛活動範圍仍可能較小。
- 控制圓盤只顯示方向點，不顯示眼球圖示。Blend Tree 的 Pitch 固定對應 X 軸、Yaw
  對應 Y 軸；若舊 prefab 出現上下控制左右，請使用新版套件重新建置。
- FaceEmo 眼部表情若接管 Tracking，可勾選 `啟用表情安全覆寫`。覆寫層預設
  weight 為 0，解除鎖定會交還 FaceEmo。
- Triturbo/Lume Optic 需要 EyeLook 形態鍵；請確認 Face Tracking 的 Eye Gaze
  Mode 為 `Both`，且自動 Eye Look forwarding 有送到 EyeLook keys。
- 若使用 Lume Optic 的 `eye_look_up/down/left/right`，新版 APC 會直接偵測並顯示
  `Lume Optic` 能力。開發者可開啟 `Lume Optic 控制`；鎖定時會用 local-only
  `APC/Gaze/LumeOptic` 啟用 shape-only 圖層，不需要 Eye Look forwarding。
- 使用 MA Blendshape Sync 的 Lume 模型會同時收到來源 Mesh 與 Lume 目標 Mesh 的
  EyeLook 曲線，避免 APC 圖層在 MA 同步處理後加入時失去目標形態鍵。
- Face Tracking、非標準骨架或未完整設定的 Lume mapping 會顯示警告並要求確認。
- 進 MMD 世界前請解除強制覆寫；相容層已標記 `MA MMD Layer Control`，世界可將其
  停用。若仍看到眼部凍結，請確認 Avatar 的 Write Defaults 與 MMD 相容設定。
- 能力輸出監聽使用本機 UDP 9001，可用 `settings.json` 的 `osc.output_port` 變更。

## 快取與設定

- 設定檔：應用程式同目錄的 `settings.json`；不可寫時使用 `%APPDATA%`。
- VRM／GLB 模型目錄：應用程式同目錄的 `VRM/`。
- 姿勢解析快取：RAM、SQLite WAL 與 `.mcache`。
- 姿勢縮圖：`.apc_cache/pose_thumbs` 與 SQLite。
- 清除衍生快取不會刪除原始姿勢檔。

## 疑難排除

- OpenGL 無法使用時，主舞台與 Pose Studio 會切換至軟體舞台。
- 姿勢庫沒有內容時，先按「掃描」並確認 `AvaterPose` 路徑。
- 姿勢縮圖尚未產生時會先顯示格式色塊，背景完成後自動替換。
- 啟動錯誤會記錄在應用程式同目錄的
  `apc_startup_error.log`。
- 若介面仍是舊版本，請關閉所有 VRChatAvaterPoseControl 程序後重新啟動。
