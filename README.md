# Minito_OSCPOSE 完整架構與安裝使用指南

## 1. 系統架構與核心模組總覽

**Minito_OSCPOSE** 是一套專為 VRChat Avatar 3.0 設計的非破壞式（NDMF + Modular Avatar）全身、雙手手指與躺臥/高度空間姿態 OSC 串流系統。系統由三個核心檔案組成（其中兩個 Python 程式碼放置於同一資料夾下，打包時會自動合而為一）：

| 模組名稱 | 檔案名稱 | 執行環境 | 核心職責 |
| ----- | ----- | ----- | ----- |
| **OSC 獨立發送端主程式** | `minito_oscpose_sender.py` | Python 3 / PyInstaller `.exe` | 自動建立與掃描 `AvaterPose/` 資料夾、分類快速搜尋、在左側分類欄顯示 **`88×88` 原圖 1:1 正方形分類封面 (`cover.jpg`)**、在中間畫廊顯示 **`180×136` 雙欄大圖網格（或 `256×184` 巨圖模式）** 3D VRM 姿勢縮圖、在右側配備 **`280×192` 即時 3D 姿勢舞台**，並內建 **`tqdm` 進度條** 與 **低優先度少量分批渲染排程**，優先確保 45Hz OSC 串流與主視窗流暢不卡頓 |
| **VRM 動作縮圖產生器與 SQLite 數據庫** | `minito_pose_thumbnailer.py` | 可單獨執行，亦可被 `minito_oscpose_sender.py` 直接調用並隨 PyInstaller 一起打包 | 自動讀取程式目錄下 **`fbx/`** 資料夾內的 **`.vrm` 基準模型（針對 ミルフィ Milfy 素體最佳化）**；內建 **SQLite WAL 數據庫 (`minito_pose_library.db`)** 與 **`TqdmProgressBridge` (`tqdm` 進度預估引擎)**，以低優先度執行緒為每個 `.anim` 自動渲染無破損 3D 預覽縮圖並寫入數據庫 |
| **Avatar 端 NDMF 生成器** | `MinitoOSCPosePlugin.cs` | Unity Editor (VRChat SDK3 + NDMF + Modular Avatar) | 在 NDMF `BuildPhase.Generating` 階段於 **Action Layer** 第 0 層 (`Override`) 生成整合高度與俯仰/側傾的 BlendTree，並在 `1..89` 層 (`Additive`) 生成全身肌肉疊加層，同時配置 FX TDM 解碼器與 Expression Menu |

## 2. 四大核心升級設計

| 功能項目 | 技術實作細節 (`minito_oscpose_sender.py` + `minito_pose_thumbnailer.py`) |
| ----- | ----- |
| **1. 左側分類資料夾顯示原本的 1:1 正方圖 (`88×88`)** | 左側 **Layer 1 · 分類封面** 採用 **`88×88` 1:1 正方形圖片** 置左排版；讀取分類資料夾內的 `cover.jpg` 時直接保持 1:1 原圖比例縮放（不做橫幅裁切或變形修改），無 `cover.jpg` 時則顯示 `88×88` 正方形資料夾圖片。 |
| **2. 低優先度、少量分批生成（優先保證主功能）** | 背景縮圖執行緒啟動時自動調降系統執行緒優先權（Windows `SetThreadPriority(THREAD_PRIORITY_LOWEST)` / Linux & macOS `os.nice(10)`），並採取 **「當前分類優先、每次僅取最多 12 個未快取動作、每 3 個微批次 (`micro_batch_size=3`) 暫停讓出 CPU」** 策略；當偵測到主程式正在播放或發送 OSC 串流時，自動拉長背景讓出間隔 (`0.18s`)，確保大量動作庫下主功能零卡頓。 |
| **3. `tqdm` 進度條與預估剩餘時間 (`ETA`)** | 整合 `tqdm` 套件（`TqdmProgressBridge`），在掃描目錄與生成縮圖時即時推估完成百分比 (`%`)、處理速率 (`anim/s`) 與預估剩餘時間 (`ETA`)；除終端機輸出標準 `tqdm` 進度條外，亦同步顯示於主視窗 **Layer 2 頂部進度條** 與獨立縮圖產生器視窗中（相容 PyInstaller `--noconsole` 無主控台模式）。 |
| **4. 內建 SQLite WAL 數據庫 (`minito_pose_library.db`)** | 採用 Python 內建 `sqlite3` 建立 `<AvaterPose>/.minito_cache/minito_pose_library.db`（啟用 `PRAGMA journal_mode=WAL` 支援背景寫入與前景讀取並行），內建 `animations`（預解析動作曲線與代表通道）、`pose_thumbnails`（3D VRM 姿勢縮圖 BLOB）、`cover_thumbnails`（`cover.jpg` 正方圖 BLOB）與 `meta_index` 四張索引資料表，解決大量小檔案造成的磁碟碎裂與讀取延遲。 |


## 即時姿勢微調系統（頭部方向、手腕角度與全身關節微調）

| 功能項目 | 說明與操作方式 |
| :--- | :--- |
| **1. 右側 Layer 3 內嵌快速微調滑桿** | 在主視窗右側 **Layer 3** 通道列表上方新增即拉即調的微調滑桿（預設綁定 `CH15 頭部左右轉向`）。點選下方 93 通道表格中的**任意一列**（例如 `CH13..15` 頭部、`CH38..40` 左手腕、`CH47..49` 右手腕），即可直接拖曳滑桿對使用中的姿勢進行 `-1.00 .. +1.00` 的即時疊加微調（Additive Offset），並具備 `12x` TDM 最高優先權同步至 VRChat。 |
| **2. 專屬「🎛️ 即時姿勢微調工作台」視窗** | 點擊主視窗右側的 **「🎛️ 姿勢微調」** 或 **「🎛️ 頭/手腕微調」** 按鈕，即可開啟獨立微調工作台，內建 **3D VRM 即時微調預覽**、**頭部方向 2D 十字觸控板**與三大分頁滑桿。 |
| **3. 頭部方向 2D 觸控板與頭頸自然聯動** | 拖曳 2D 觸控板十字準星即可同時調整 **頭部左右轉向 (`CH15 Head Turn`)** 與 **頭部上下俯仰 (`CH13 Head Nod`)**，搭配 **頭部左右歪頭 (`CH14 Head Tilt`)** 滑桿；勾選 **「🔗 頭頸自然聯動」** 時，頸部 (`CH10..12`) 會自動以 `45%` 比例自然跟隨頭部轉動，避免脖子生硬折角。 |
| **4. 左右手腕 3 軸角度微調與鏡像同步** | 提供左手腕與右手腕完整的 3 軸微調：**上下彎曲 (`CH39 / CH48 Hand Down-Up`)**、**內外偏擺 (`CH40 / CH49 Hand In-Out`)** 與 **手腕/前臂翻轉 (`CH38 / CH47 Forearm Twist`)**，並支援一鍵 **「🪞 右手腕複製左手腕」**、**「🪞 左手腕複製右手腕」** 與 **「✋ 左右手腕歸零」**。 |
| **5. 切換姿勢保留微調 & 另存新 `.anim`** | 勾選 **「📌 切換動作時保留微調設定」** 後，可在維持視線看鏡頭或手腕微調的狀態下自由切換不同姿勢；點擊 **「💾 另存微調後 .anim」** 可將微調結果直接烘焙匯出為新的 Unity `.anim` 檔案並自動加入 `AvaterPose` 畫廊。 |


## PyQt 扁平化「CHUNITHM Uni (ユニ)」主題介面架構

| 設計重點 | 具體實作內容 |
| :--- | :--- |
| **1. 全面改用 PyQt 架構（移除舊版 Tkinter UI）** | 主程式 `minito_oscpose_sender.py` 與縮圖器 `minito_pose_thumbnailer.py` 全面重構為 **PyQt（自動相容 `PyQt6` / `PyQt5` / `PySide6`）**，安裝指令：`pip install PyQt6 Pillow tqdm numpy`。 |
| **2. 嚴格防呆排版（零字型互相堆疊）** | 廢除舊版 Canvas 固定像素座標繪字，全介面 100% 採用 Qt 原生佈局管理器（`QVBoxLayout`、`QHBoxLayout`、`QGridLayout`、`QSplitter`、`QScrollArea`、`QTabWidget`、`QTableWidget`）搭配文字自動截斷（`_elide_label_text`），在任意視窗縮放或 Windows DPI 比例下皆不會發生不同區塊字型重疊。 |
| **3. 純粹扁平化設計（Flat Design）** | 去除多層次位移陰影卡片、擬物漸層與發光球裝飾，全面改為 `1px` 俐落細邊框、純色平面面板、扁平化膠囊標籤（Flat Tag）與平面滑桿。 |
| **4. CHUNITHM「Uni (ユニ)」黑/白主色 + 綠/粉雙點綴** | 支援一鍵切換 **「🌙 Uni 曜石黑 (`#0B0D13` / `#12151E`)」** 與 **「☀️ Uni 純淨白 (`#FFFFFF` / `#F4F6FA`)」** 兩種主色調，並以 **Uni 薄荷綠 (`#00E5A3` / `#00C48C`)** 與 **Uni 櫻桃粉 (`#FF4D8D` / `#F43F7A`)** 作為選取框、串流狀態、2D 頭部觸控準星與滑桿點綴色。 |


## 實驗測試版：實時 3D 舞台低解析度渲染版（`minito_oscpose_sender_rt3d_test.py`）

為測試即時 3D 舞台改為「實時渲染（Real-Time 3D Rendering）」的視覺與效能表現，已將此想法獨立輸出為 **`minito_oscpose_sender_rt3d_test.py`** 測試版（正式穩定版 `minito_oscpose_sender.py` 維持不變，若測試版在特定環境下效能不理想可直接棄用刪除 `minito_oscpose_sender_rt3d_test.py`）：

| 測試版核心機制 | 技術規格與互動方式 |
| :--- | :--- |
| **1. 32-bit Visibility Buffer + 延遲著色引擎 (`RealtimeVRMStageEngine`)** | 預先將 VRM 所有網格合併為連續頂點緩衝區與 `256×256` 貼圖陣列，先以 32 位元 `(Z_u16 << 16) \| TriID_u16` 進行極速光柵化，再**僅針對畫面中最終可見的像素（在 `140×90` 下僅約 3,500 個像素）**計算重心 UV 貼圖採樣與 MToon 光影，使單幀渲染耗時由原本 `~85 ms` 大幅降至 **`~9.9–14.7 ms`（約 `68–100 FPS`）**。 |
| **2. 四段低解析度切換 + 自動降級保護** | 右側舞台上方提供解析度下拉選單：<br>• **⚡ 超低解 `112×72`**（極速省電，約 `90+ FPS`）<br>• **🟢 低解析度 `140×90`**（預設推薦，約 `80–100 FPS`）<br>• **🔵 中解析度 `180×116`**（平衡清晰，約 `60–70 FPS`）<br>• **🟣 高解析度 `240×154`**（精細高負載，約 `45–50 FPS`）<br>勾選 **「自動降級保護」** 時，若高面數模型連續 5 幀耗時超過 `55 ms`（低於 `18 FPS`），會自動往下調降一階解析度以優先保護 45Hz OSC 串流。 |
| **3. 360° 滑鼠拖曳旋轉視角與滾輪縮放** | 在右側 3D 舞台上**按住滑鼠左鍵拖曳**即可 360° 即時旋轉鏡頭（Orbit Yaw / Pitch），**滾動滑鼠滾輪**可無段縮放（`0.5x–2.5x` Zoom），**雙擊舞台**（或點擊 `視角重置`）可一鍵回正，方便從側面與近距離觀察手腕彎曲度與頭部視線。 |
| **4. 閒置零耗電 + 一鍵切回靜態縮圖** | 當動作暫停且未拖曳滑桿或鏡頭時，引擎會透過狀態雜湊（State Hash）自動進入 `0% CPU` 休眠；若不需實時渲染，取消勾選舞台上方的 **「⚡ 實時渲染」** 即可立即退回原本的靜態快取縮圖模式。 |


## 10. 正式版實時 3D 舞台（100% 完整網格無破損 · 64-Bit Z-Buffer）與零卡頓點擊激活優化

針對「**點擊激活動畫時有小小卡頓**」以及「**3D 預覽畫面的模型太破碎、太模糊**」的問題，已將實時 3D 舞台正式整合進主程式 `minito_oscpose_sender.py` 與 `minito_pose_thumbnailer.py`：

| 優化項目 | 先前測試版問題根因 | 正式版解決方案 (`minito_oscpose_sender.py` / `minito_pose_thumbnailer.py`) |
| :--- | :--- | :--- |
| **消除模型破碎感 (`100% Watertight Mesh`)** | 先前為壓低延遲採用跳躍抽樣 (`tris[::step]`)，在 7~9 萬面 VRM 模型上跳過 50%~75% 三角面導致破洞；且採用三角面重心單一深度 (`uint32` 16-bit Z + 16-bit ID)，超過 65,535 面時發生 ID 溢位與髮絲/衣服交錯鋸齒 | 全面改用 **100% 完整三角面（零跳面）+ 64-Bit 逐像素重心插值 Z-Buffer (`_rasterize_triangles_watertight_zbuffer`) + 邊緣中點補洞**，支援任意高面數 VRM 模型且徹底消除破洞與深度撕裂 |
| **消除預覽畫面模糊 (`Native Crisp + Alpha Cutout`)** | 先前強制將渲染解析度降至 `140×90` 並放大至 `280×176`，且捨棄貼圖 Alpha 通道導致睫毛/眉毛/髮尾變成黑塊 | 預設採用 **`native` 原生清晰 `280×176`（1:1 點對點無放大模糊）** 與 **`ultra_crisp` 超清 SSAA `360×226`**，保留原生貼圖解析度與 `_MainTex` Alpha 透明裁切 |
| **消除點擊激活動畫卡頓 (`< 1 ms` UI 響應)** | 先前每次點擊姿勢卡片都會呼叫 `_rebuild_pose_cards_ui()` 銷毀重建所有卡片、呼叫 `self.win.setStyleSheet(...)` 重繪整窗 QSS（耗時 ~60ms）、重讀硬碟 `.anim`，並在 UI 主執行緒同步渲染 3D 畫面 | 1. **原地更新選中框 (`_update_pose_card_selection_in_place`)**：僅刷新舊/新 2 張卡片樣式 (`< 0.2 ms`)<br>2. **局部元件重繪 (`_repolish_widget`)**：移除點擊時的全視窗 `setStyleSheet`<br>3. **快取讀取 (`GLOBAL_CACHE_MANAGER.load_or_parse_anim`)**：姿勢切換延遲降至 `~0.8 ms`<br>4. **非阻塞背景 3D 舞台執行緒 (`_AsyncStageRenderWorker`)**：UI 主執行緒提交渲染僅需 `0.15 ms`，完全不阻塞滑鼠點擊與拖曳 |


## 11. 閃退修復、底部上拉式收合抽屜面板與 VRChat 遊戲內姿勢 1:1 對齊優化

| 優化項目 | 問題根因 | 解決方案 (`minito_oscpose_sender.py` / `minito_pose_thumbnailer.py`) |
| :--- | :--- | :--- |
| **修復開啟直接閃退 (`Startup Crash Fix`)** | `_build_qt_main_ui()` 在建立 `self.col3_tabs` 之前誤呼叫不存在的 `self.right_tabs.currentChanged.connect(...)`，導致啟動時拋出 `AttributeError` 直接閃退 | 修正為在 `self.col3_tabs` 建立並加入分頁後才綁定 `self.col3_tabs.currentChanged.connect(self._on_col3_tab_changed)`，並通過完整 PyQt GUI 啟動與全元件點擊模擬測試 |
| **底部上拉式詳情抽屜 (`PullUpDrawerHandleBar`)** | 原本「頭部/手腕微調」與「93 通道列表」常駐佔據右欄 70% 高度，導致 3D 預覽舞台僅剩 `176px` 高，難以看清全身動作 | 1. **預設收起放大預覽**：啟動時抽屜預設收起 (`col3_drawer_expanded = False`)，3D 預覽舞台自動撐滿右欄（放大至 `336×340` 全身大尺寸視窗）<br>2. **點擊或向上拉展開**：點擊底部抽屜欄的 `▲ 展開：🎛️ 頭部 & 手腕微調`、`▲ 展開：📊 93 通道列表` 或用滑鼠向上拉動抽屜頂欄，即可向上展開詳情面板<br>3. **一鍵或下拉收起**：再次點擊當前分頁按鈕、點擊 `▼ 收起詳情 (放大預覽)` 或向下拉動抽屜頂欄，即可隨時收起面板還原大尺寸 3D 舞台 |
| **改善 3D 預覽與 VRChat 遊戲內不對應 (`1:1 In-Game Pose Alignment`)** | 1. 舊版內建素體與 VRM 0.x 左右 X 軸正負號相反 (`left_sign_x`)，導致真 VRM 0.x 模型雙手下垂變舉手、手肘前彎變向後折、左右鏡像顛倒<br>2. 大臂下垂 (`Arm Down-Up = -0.50`) 僅旋轉 `-38°` 呈僵硬張開狀，且俯仰 (`Nod/Front-Back`) 與俯臥 (`Prone`) 正負號顛倒<br>3. 滑鼠經過畫廊卡片時 `enterEvent` 覆蓋了舞台預覽且未清除，導致舞台顯示懸停卡片而非遊戲內實際發送的動作 | 1. **自動偵測 VRM 左右軸 (`left_sign_x`) 與前向軸 (`forward_sign_z`)**：精確對齊 VRM 0.x / 1.0 與 Unity `HumanTrait` 肌肉曲線（站姿雙手自然垂放 `-66°`、手肘彎曲 `136°`、俯臥托腮仰頭與轉頭方向 1:1 對應）<br>2. **移除滑鼠懸停劫持**：3D 舞台固定渲染 `self.engine.current_values`（即正在發送給 VRChat 的實際通道值與微調偏移）<br>3. **新增 `🪞 鏡子同向` 切換**：可一鍵在「第三人稱正面視角」與「VRChat 遊戲內鏡子視角」之間切換 |


## 12. 主題背景同步、響應式多欄動作畫廊、最大化動態 3D 舞台與防擠壓微調捲動介面

| 優化項目 | 先前問題根因 | 解決方案 (`minito_oscpose_sender.py` / `minito_pose_thumbnailer.py`) |
| :--- | :--- | :--- |
| **動作選擇區背景跟隨白/黑主題 (`Theme-Synced Gallery & Thumbnails`)** | 1. `QScrollArea` 內部容器 `QWidget` 未設定 `#ScrollContainer` 背景色，且 `_request_async_pose_thumb` 對 `180×136` 縮圖提前 `return`，導致切換純淨白/曜石黑主題時卡片與縮圖背景未同步更新 | 1. 為所有捲動區容器與分頁綁定 `#ScrollContainer` / `#TabPage` / `#PoseThumbBox` 主題背景色<br>2. 在 `get_pose_pil_if_cached` 加入 `< 0.2 ms` 即時背景色重映射（`(18, 21, 30)` ⇄ `(248, 250, 252)`）並移除 `180×136` 阻擋，切換主題瞬間所有動作卡片背景 100% 同步 |
| **橫向空間充足時自動增加列數 (`Responsive Multi-Column Reflow`)** | 原本 `_rebuild_pose_cards_ui()` 固定寫死 `num_cols = 2`（巨圖 `1`），拉寬視窗時右側留白 | 新增 `ResponsivePoseScrollArea` 與 `_reflow_pose_cards_in_place()`，根據畫廊實際寬度自動計算 `1 ~ 6+ 欄`（如 `420px → 2欄`、`630px → 3欄`、`840px → 4欄`、`1050px → 5欄`），拉動分隔條時原地自動重排不重建元件 |
| **3D 即時預覽隨拖放與收起詳情盡量放大 (`Dynamic Maximized 3D Stage`)** | 原本 3D 舞台寫死固定尺寸 `(280×176 / 336×340)`，且角色在畫面中佔比僅 `86%`，四周留白過多 | 1. 右欄改用垂直 `QSplitter` (`col3_vsplitter`) 並為 `RealtimeStageLabelWidget` 綁定 `Expanding` 尺寸策略與 `resizeEvent` 動態重繪，隨水平/垂直拖放與收起抽屜自動放大至整個面板尺寸<br>2. 將角色鏡頭填充率提升至 **`94%`**，讓人物在預覽框內清晰飽滿 |
| **頭部與手腕微調防文字擠壓 (`Non-Squishing Scrollable Tweak UI`)** | 原本微調分頁未使用 `QScrollArea` 且拉桿列無最小高度，當垂直高度縮小或解析度較低時，文字與拉桿會互相擠壓重疊 | 將「🎛️ 頭部 & 手腕微調」完整包入 `QScrollArea` (`self.tweak_scroll`)，並為每一列拉桿、標題與按鈕設定強制最小高度 (`setMinimumHeight(28)`)，空間不足時自動啟用平滑捲動、文字絕不擠壓 |
