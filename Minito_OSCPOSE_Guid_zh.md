# Minito_OSCPOSE 4 使用指南

## 第一次使用

1. 執行 `python start.py`。
2. 在左側姿勢庫選擇來源分頁，雙擊姿勢載入；預設會自動播放並串流。
3. 中央舞台採 Unity Scene View 操作：左鍵選取關節並拖曳三軸旋轉環、右鍵環繞、中鍵平移、滾輪縮放。
4. 底部 Playback 工作台設定 OSC 目標、串流、鏡像與播放；Pose Tuning 可對 93 頻道直接調整。
5. Settings 可切換深淺色、語系、畫質上限與目標 FPS。

所有面板皆可用分隔線調整尺寸並於重啟後恢復。姿勢資料庫與畫廊可切換列表／圖示／圖上字下，並依名稱、修改時間、格式、數量或最近使用排序。窄視窗會自動把資料庫與畫廊合併為分頁。

## 姿勢庫

- `AvaterPose/UnityAnim`、`AvaterPose/MMDAnim`、`AvaterPose/AdobeMixamo` 三個來源分頁。
- 支援 `.anim`、`.json`、`.vmd`、`.vpd`、`.fbx`、`.bvh`。
- 每個資料夾可使用 `cover.jpg`／`cover.jpeg`／`cover.png` 作為封面。

## 舞台操作

| 操作 | 動作 |
| :--- | :--- |
| 左鍵單擊 | 選取關節或骨骼 |
| 左鍵拖曳控制球／X-Y-Z 環 | 微調關節 |
| 右鍵拖曳／Alt+左鍵 | 環繞相機 |
| 中鍵拖曳 | 平移 |
| 滾輪（Shift 精細） | 縮放 |
| 雙擊關節 | 重置該關節 |
| Shift + 拖曳 | 精細微調 |
| Ctrl + 拖曳 | 5° 角度吸附 |
| 單擊關節 | 選取 |
| 雙擊關節 | 重置該關節 |
| 雙擊空白／R | 重置視角 |
| F | fit 相機 |
| G | Gizmo 開關 |
| X／Y／Z | 鎖定調整軸 |
| Esc | 取消拖曳 |

## 快取

解析結果採 L1 RAM、L2 資料庫與 L3 `.mcache` 三層快取；命中與未命中輸出完全相同。清除快取不會影響原始姿勢檔。

## 疑難排除

- OpenGL 初始化失敗時自動切換軟體舞台，功能不中斷。
- `python -m minito_oscpose --stage-benchmark` 會輸出各畫質檔的延遲，可用於判斷是否調降畫質上限。
- 啟動錯誤會寫入應用程式同目錄的 `minito_oscpose_startup_error.log`。
