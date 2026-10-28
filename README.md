# Minito_OSCPOSE 完整架構與安裝使用指南

## 1. 系統架構與核心機制總覽

**Minito_OSCPOSE** 是一套專為 VRChat Avatar 3.0 設計的非破壞式（NDMF + Modular Avatar）全身、雙手手指與躺臥/高度空間姿態 OSC 串流系統。系統由兩個核心模組組成：

| 模組名稱 | 檔案名稱 | 執行環境 | 核心職責 |
| ----- | ----- | ----- | ----- |
| **OSC 獨立發送端** | `minito_oscpose_sender.py` | Python 3 / PyInstaller `.exe` (貼合 `46-dimensional-layering.html` 設計 + 自動深色模式切換 + 內建多層級 `.minito_cache` 快取引擎) | 完整支援 PyInstaller 打包後在 `.exe` 所在本地目錄自動建立與掃描 `AvaterPose/` 資料夾，並支援使用者自訂任意動作庫目錄（自動記憶於 `minito_oscpose_config.json`）；內建分類資料夾快速搜尋與動作清單搜尋；自動建立 **`.minito_cache`** 預解析快取加速啟動與切換；解析 Booth 各類 `.anim` 姿勢包並將 93 個通道串流至 VRChat |
| **Avatar 端 NDMF 生成器** | `MinitoOSCPosePlugin.cs` | Unity Editor (VRChat SDK3 + NDMF + Modular Avatar) | 在 NDMF `BuildPhase.Generating` 階段於 **Action Layer** 第 0 層 (`Override`) 生成整合高度與俯仰/側傾的 BlendTree，並在 `1..89` 層 (`Additive`) 生成全身肌肉疊加層，同時配置 FX TDM 解碼器與 Expression Menu |

## 2. 自動多層級持久化快取引擎 (`MinitoCacheManager` · `.minito_cache/`)

為大幅加快程式啟動、分類封面渲染與 `.anim` 動作點選的響應速度，`minito_oscpose_sender.py` 內建 **`MinitoCacheManager`**，會在動作庫目錄下自動建立隱藏快取資料夾 **`.minito_cache/`**（不會出現在分類列表中）：

| 快取層級 | 自動生成的快取檔案位置 | 加速機制與自動失效策略 |
| ----- | ----- | ----- |
| **1. 動作曲線預解析快取 (`.mcache` + L1 RAM)** | `<AvaterPose>/.minito_cache/anims/<sha1>.mcache` | 將耗時的 Unity YAML 正規表示式解析結果與 93 通道關鍵影格曲線，以 `zlib` 高速壓縮保存為二進位 `.mcache` 檔，並同步建立 **L1 記憶體快取**。再次點選動作時可跳過 YAML 解析，載入耗時由數十毫秒降至 **`< 0.4 ms`（RAM 命中僅 `0.001 ms`）**；若原 `.anim` 檔案的修改時間 (`st_mtime_ns`) 或大小改變，會自動重新解析並更新快取。 |
| **2. 目錄與分類索引快取 (`dir_index_v1.json`)** | `<AvaterPose>/.minito_cache/dir_index_v1.json` | 記錄各子資料夾與 `cover.jpg` 的修改時間特徵碼 (`tree_sig`)。啟動或切換目錄時若資料夾結構未變動，直接秒讀索引檔免除重複磁碟遍歷；一旦新增或刪除檔案即自動更新。 |
| **3. 圓角封面縮圖快取 (`thumbs/*.png`)** | `<AvaterPose>/.minito_cache/thumbs/thumb_<sha1>.png` | 初次讀取高解析度 `cover.jpg` 並完成 2 倍超取樣 RGBA 透明圓角裁切後，自動將 `88×58` 圓角縮圖保存為 `.png` 快取檔；下次啟動或切換深／淺色模式時直接秒載縮圖，免除重複解碼與 Lanczos 縮放。 |
| **4. 背景自動預熱執行緒 (`Background Warmup`)** | 啟動或掃描後自動於背景執行 | 程式開啟後會在背景低優先級執行緒自動將所有 `.anim` 預先解析並寫入 `.minito_cache/anims/`，並在「Layer 2 · 動作清單」標題列即時顯示 **`⚡ 快取就緒 (N/N)`**；亦可隨時點擊 **`⚡ 快取`** 按鈕一鍵清除並重建所有快取。 |

## 3. PyInstaller 打包支援、本地建立 `AvaterPose`、自訂目錄與分類快速搜尋

1. **解決 PyInstaller 打包後不建立／不掃描本地 `AvaterPose` 的問題 (`get_application_base_dir`)**：
   * 當偵測到 `getattr(sys, "frozen", False)` 為 `True` 時，自動定位至 `os.path.dirname(os.path.abspath(sys.executable))`（即 `.exe` 所在的真實本地資料夾），啟動時自動在 `.exe` 旁建立與掃描 **`AvaterPose/`** 資料夾。
   * **推薦 PyInstaller 打包指令**：
     ```bash
     pyinstaller --noconsole --onefile --name Minito_OSCPOSE minito_oscpose_sender.py
     ```

2. **支援一鍵在本地建立 `AvaterPose` 或由用戶自訂資料夾位置 (`minito_oscpose_config.json`)**：
   * **➕ 本地建立**：點擊左側「Layer 1 · 分類封面」搜尋列右側的 **`➕ 本地建立`** 按鈕，立即在 `.exe` 所在本地目錄下建立 `AvaterPose/` 資料夾並切換過去。
   * **📁 選目錄（自訂位置）**：點擊 **`📁 選目錄`** 按鈕，可自由選擇電腦上任何位置的資料夾作為動作庫目錄，並自動記憶於 **`minito_oscpose_config.json`**。

3. **分類資料夾快速搜尋 (`Layer 1` 搜尋列)**：
   * 在左側「Layer 1 · 分類封面」頂端提供 **`🔍` 分類快速搜尋框**，支援輸入分類名稱或動作名稱即時篩選分類資料夾卡片。
