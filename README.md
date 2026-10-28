# Minito_OSCPOSE 完整架構與安裝使用指南

## 1. 系統架構與核心機制總覽

**Minito_OSCPOSE** 是一套專為 VRChat Avatar 3.0 設計的非破壞式（NDMF + Modular Avatar）全身、雙手手指與躺臥/高度空間姿態 OSC 串流系統。系統由兩個核心模組組成：

| 模組名稱 | 檔案名稱 | 執行環境 | 核心職責 |
| :--- | :--- | :--- | :--- |
| **OSC 獨立發送端** | `minito_oscpose_sender.py` | Python 3 (貼合 `46-dimensional-layering.html` 設計 + 自動深色模式切換 + 內建 OSC 1.0 編碼器) | 自動掃描所在目錄下 `AvaterPose/` 資料夾並按子資料夾分類；自動讀取各分類資料夾內的 **`cover.jpg`** 作為分類封面（無 `cover.jpg` 時自動顯示立體資料夾圖片）；自動偵測電腦深色/淺色模式並即時切換；解析 Booth 各類 `.anim` 姿勢包並將 93 個通道串流至 VRChat |
| **Avatar 端 NDMF 生成器** | `MinitoOSCPosePlugin.cs` | Unity Editor (VRChat SDK3 + NDMF + Modular Avatar) | 在 NDMF `BuildPhase.Generating` 階段於 **Action Layer** 第 0 層 (`Override`) 生成整合高度與俯仰/側傾的 BlendTree，並在 `1..89` 層 (`Additive`) 生成全身肌肉疊加層，同時配置 FX TDM 解碼器與 Expression Menu |

## 2. 完整貼合 `46-dimensional-layering.html` 介面與系統深色模式自動切換

Python 發送端介面一比一還原 **`46-dimensional-layering.html` (#46 Dimensional Layering — Design in Depth)** 的四大視覺區塊，並支援系統深色模式自動偵測：

1. **自動偵測電腦深色模式 (`detect_system_dark_mode`) 並即時切換**：
   - **Windows 10 / 11**：透過內建 `winreg` 即時讀取系統登錄檔 `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize\AppsUseLightTheme`（`0` 為深色模式、`1` 為淺色模式）。
   - **macOS / Linux**：自動讀取 `AppleInterfaceStyle` 或 GNOME `gsettings color-scheme` / `GTK_THEME`。
   - **動態跟隨與手動切換**：程式運行期間每 1.2 秒自動檢測系統主題變化，當您在系統設定切換深色／淺色模式時，介面會**自動無縫切換**（淺色模式採用 `bg-slate-100` 與純白卡片；深色模式自動切換為 `bg-slate-950` 與深石板藍 `#111827` 卡片）；您也可點擊頂部導覽列右側的 **`🌗 自動跟隨系統`** 按鈕手動切換「自動跟隨 / 強制深色 / 強制淺色」。
2. **四層次 `46-dimensional-layering.html` 標誌性視覺設計**：
   - **Hero「Stacked Perspectives」三層漸層堆疊橫幅**：還原 `from-indigo-500 to-purple-600`（底層）、`from-violet-500 to-indigo-600`（中層）與 `from-blue-500 to-violet-600`（前景）三層錯位漸層卡片，內建白色圓角主按鈕 **`▶ 啟用 OSC 串流`** 與 **`❄ 凍結姿勢 (APS Lock)`**。
   - **三欄錯位漸層背板卡片 (`translate-x-2 translate-y-2`)**：
     - **Layer 1（粉紅至玫瑰紅漸層 `from-pink-500 to-rose-500`）**：分類封面畫廊，自動顯示資料夾內的 **`cover.jpg`**，若無 `cover.jpg` 則自動顯示 3D 分層資料夾圖片。
     - **Layer 2（琥珀至橘紅漸層 `from-amber-500 to-orange-500`）**：動作卡片清單，滑鼠懸停時錯位漸層背板自動擴展，點擊卡片立即切換 VRChat 姿勢。
     - **Layer 3（翠綠至青綠漸層 `from-emerald-500 to-teal-500`）**：93 通道前景即時數據監控。
   - **底部「Floating Elements」深色毛玻璃控制台 (`from-slate-900 to-slate-800 rounded-3xl`)**：左側整合 **`📏 高度調整 Height Radial`** 與時間軸滑桿，右側還原帶有紅/黃/綠三色圓點的毛玻璃卡片（即時顯示通道 `90..93` 趴姿/臥姿傾角進度條）與右下角藍紫漸層高度浮動徽章。

## 3. Booth Pose Set 全面相容解析機制（93 通道含趴姿/臥姿與高度）

在 Booth 上購買的 VRChat 姿勢包（Pose Set）通常由不同工具產出，`minito_oscpose_sender.py` 內建四層自動解析引擎：

1. **Unity `m_FloatCurves` 與 `m_EditorCurves`**：
   - 支援讀取 89 個身體與雙手手指肌肉通道，以及 `RootT.y`、`RootQ.x/y/z/w` 與 Hips 骨骼位移／旋轉曲線。
2. **FBX 抽取／烘焙型 `m_MuscleClip`（精確解碼 `ValueConstant 0..129`）**：
   - 自動解碼 `m_ConstantClip`、`m_DenseClip`、`m_StreamedClip` 與 `m_StartX`，精確對應 Unity 底層屬性索引（`0..2` 為 `RootT.xyz`、`3..6` 為 `RootQ.xyzw`、`7..101` 為 95 條肌肉，並自動忽略 `102..129` 的手腳 IK Goal 通道），確保趴姿（`+90°`）與仰臥（`-90°`）完整還原。
3. **Generic 骨骼旋轉曲線（`m_RotationCurves` 四元數與 `m_EulerCurves` 歐拉角）**：
   - 自動將骨骼路徑（含 VRoid `J_Bip_...` 與雙手 30 個指節路徑）轉換為對應的 93 個通道數值。
4. **Unity 內建批次轉出工具**：
   - 若遇到 Binary 二進位格式封裝或內嵌於 `.fbx` 的姿勢包，可在 Unity 點擊上方選單 **`Tools -> Minito_OSCPOSE -> 將 Project 選取的動畫或資料夾匯出至 AvaterPose...`** 一鍵轉出。
