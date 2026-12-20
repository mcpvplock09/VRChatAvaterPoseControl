<p align="center">
  <img src="apc_logo.png" width="180" alt="VRChatAvaterPoseControl logo">
</p>

<h1 align="center">VRChatAvaterPoseControl</h1>

<p align="center">
  Unity、MMD のモーションを VRChat Humanoid の 93 チャンネル姿勢へ変換し、<br>
  プレビュー、全身・手指の調整、視線制御、OSC 配信を 1 つの画面で行います。
</p>

<p align="center">
  <a href="README.md">繁體中文</a> |
  <a href="README.en.md">English</a> |
  <strong>日本語</strong>
</p>

<p align="center">
  <img alt="Version 4.4.2" src="https://img.shields.io/badge/version-4.4.2-6f42c1">
  <img alt="GPL-3.0-only" src="https://img.shields.io/badge/license-GPL--3.0--only-blue">
</p>

<p align="center">
  <img src="docs/images/main-window.png" width="960" alt="VRChatAvaterPoseControl メインワークスペース">
</p>

<p align="center">
  <sub>Milfy Original 3D Model ©有坂みと (@Mito_Arisaka) · モデル本体は同梱・配布していません。</sub>
</p>

> 本プロジェクトは Gemini と DeepSeek の支援を利用して開発されています。
> 公開機能は人間による確認とテストを行っています。詳細は
> [AI Assistance](#ai-assistance) を参照してください。

> [!IMPORTANT]
> VRChatAvaterPoseControl は独立したサードパーティツールです。VRChat Inc.、
> Unity Technologies、FaceEmo、Lume Optic、Milfy 原作者との公式な提携、
> 承認、推奨関係はありません。

> [!TIP]
> 現時点では**非同期のローカル限定パラメーター（Local Only／`APC/Muscle/*`）**
> を使用すると、ローカルでの応答性と安定性が最も良くなる傾向があります。
> ローカルプレビューでは APC Receiver の `Parameter Synchronization` を無効にし、
> 他のプレイヤーに姿勢を見せる場合だけ TDM 同期バスを有効にしてください。

## プロジェクト概要

**VRChatAvaterPoseControl**（略称 **APC**）は、モーション形式の変換、VRM 上での
確認、姿勢調整、VRChat への OSC 配信をまとめる Windows デスクトップアプリです。

対応入力：

- Unity `.anim` / `.json`
- MikuMikuDance `.vmd` / `.vpd`

読み込んだデータは、89 個の Unity Humanoid 筋肉チャンネルと Root の Pitch、
Roll、Yaw、Height を合わせた 93 チャンネルへ変換されます。

任意の Unity Receiver を導入すると、NDMF と Modular Avatar が Avatar Build 時に
パラメーター、FX/Action アニメーター、ゲーム内メニューを生成します。

## 主な機能

| 機能 | 内容 |
| --- | --- |
| モーション入力 | Unity `.anim` / `.json`、MMD `.vmd` / `.vpd` |
| 姿勢制御 | 89 Humanoid 筋肉＋4 Root、指 40 チャンネルを含む |
| OSC | `APC/...` の直接パラメーターと TDM 同期バス |
| 3D ステージ | VRM/GLB、GPU 加速、自動画質、ソフトウェア描画フォールバック |
| ポーズライブラリ | Unity/MMD タブ、混在カテゴリ、検索、並べ替え、カバー、サムネイル |
| 調整機能 | 17 関節 Gizmo、93 チャンネル、左右ミラー、`.anim` 出力 |
| 手指の精密制御 | 左右の手を並べて近景表示、手首と 15 指節、曲げ・開き、左右コピー、出力 |
| 視線制御 | VRChat 標準 `/tracking/eye` の持続ロック、FaceEmo 用安全オーバーライド |
| Lume Optic | **開発者専用・実験的**なブレンドシェイプ互換機能 |
| 言語 | アプリ UI は繁体字中国語と英語。README は中国語・英語・日本語 |
| 配布形式 | Windows インストーラー、ポータブル ZIP、Unity `.unitypackage` |

## 必要環境

### インストール版・ポータブル版

- Windows 10 / Windows 11 64-bit
- デスクトップでプレビューするだけなら Unity は不要です。
- VRChat へ配信する場合は VRChat と Avatar 3.0 プロジェクトが必要です。
- Unity Receiver には Unity 2022.3 と VRChat Avatars SDK 3.5.0 以上が必要です。
- Unity Receiver には NDMF 1.14.1 以上、2.0 未満が必要です。
- Unity Receiver には Modular Avatar 1.17.1 以上、2.0 未満が必要です。

インストール版とポータブル版には Python が含まれます。

### ソースから実行

- Python 3.10 以上
- PyQt6 が動作する 64-bit デスクトップ環境
- `requirements.txt` の依存パッケージ

## APC のインストール

### Windows インストーラー：一般利用に推奨

1. [GitHub Releases](https://github.com/mcpvplock09/VRChatAvaterPoseControl/releases)
   を開きます。
2. `VRChatAvaterPoseControl-4.4.2-Setup.exe` をダウンロードします。
3. インストーラーを実行し、必要ならデスクトップショートカットを選びます。

インストール先は
`%LOCALAPPDATA%\Programs\VRChatAvaterPoseControl` です。管理者権限や別途の
Python インストールは不要です。アップグレード時は `settings.json`、
`AvaterPose/`、`VRM/` を保持します。

> [!WARNING]
> インストーラーには Authenticode 署名がありません。SmartScreen が未知の発行元
> を表示する場合があります。GitHub Releases からのダウンロードと SHA-256 を
> 確認してから実行してください。

### ポータブル ZIP

1. `VRChatAvaterPoseControl_Portable_v4.4.2.zip` をダウンロードします。
2. ZIP 全体をローカルフォルダーへ展開します。
3. `VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe` を実行します。

ZIP プレビュー内から直接起動しないでください。

## 初回セットアップ

### 1. Release ファイルを取得

[GitHub Releases](https://github.com/mcpvplock09/VRChatAvaterPoseControl/releases)
から次を取得します。

- `VRChatAvaterPoseControl-4.4.2-Setup.exe`
- `VRChatAvaterPoseControl_Portable_v4.4.2.zip`
- `VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage`

デスクトップ版 4.4.2 と Unity Receiver 3.1.1 を組み合わせます。

### 2. インストールまたは展開

1. `SHA256SUMS.txt` でダウンロードファイルを確認します。
2. インストーラーを実行するか、書き込み可能なフォルダーへ ZIP を展開します。
3. ポータブル版ではフォルダー全体を保持し、EXE だけを移動しません。

```powershell
Get-FileHash .\VRChatAvaterPoseControl_Portable_v4.4.2.zip -Algorithm SHA256
```

EXE には Authenticode 署名がありません。SmartScreen が表示された場合、
配布元と SHA-256 を確認してください。

### 3. アプリを起動

インストール版はスタートメニューまたはデスクトップショートカットから起動します。
既定のインストール先は次のとおりです。

```text
%LOCALAPPDATA%\Programs\VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe
```

ポータブル版：

```text
VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe
```

初回起動時に `AvaterPose` と `settings.json` が作成されます。書き込みできない
場合は `%APPDATA%\VRChatAvaterPoseControl` が使用されます。

`AvaterPose` の綴りは旧版から引き継いだ仕様です。

### 4. モーションを配置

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

- Unity: `.anim`, `.json`
- MMD: `.vmd`, `.vpd`

旧ルートの `UnityAnim/`、`MMDAnim/` も引き続き読み込めます。表示されるカテゴリ名
からは、このラッパーフォルダーを除きます。`.fbx` と `.bvh` はモーション形式として
スキャン・読み込みしません。

カテゴリには `cover.jpg`、`cover.jpeg`、`cover.png` を使用できます。個別の
ポーズには `<pose-name>.preview.png` を置けます。

### 5. スキャンと読み込み

1. 左側で入力タブを選びます。
2. スキャンまたは更新を押します。
3. カテゴリを選びます。
4. ポーズをダブルクリックします。
5. 中央の 3D ステージで結果を確認します。

最初の解析とサムネイル生成には時間がかかる場合があります。

起動時はポーズを選択しません。ステージには手動配信できる T-pose が表示され、
ポーズを選ぶまで再生コントロールは無効になります。配信バーは「未選択」または
「選択済み：ファイル名」を表示します。

### 6. VRM を選択

Release には VRoid の `AvatarSample_A`
（`8590256991748008892.vrm`）が含まれます。

別のモデルを使う場合は `VRM` を押して `.vrm` または `.glb` を選択し、必要に応じ
て `Fit` を押します。

### 7. 姿勢を調整

| 操作 | 動作 |
| --- | --- |
| 左クリック | 関節を選択 |
| 左ドラッグ | 回転リングを調整 |
| Shift + ドラッグ | 微調整 |
| Ctrl + ドラッグ | 5 度単位 |
| 右ドラッグ / Alt + 左ドラッグ | 視点回転 |
| 中ドラッグ | パン |
| ホイール | ズーム |
| `F` | Fit |
| `R` | 視点リセット |
| `G` | Gizmo 切替 |
| `X/Y/Z` | 軸ロック |
| `H` | 手指の精密制御 |
| `P` | Pose Studio |
| `E` | Gaze Control |

Pose Studio では全 93 チャンネル、関節リセット、左右ミラー、Unity `.anim`
出力を利用できます。

手指の精密制御では左右の手を並べて表示し、それぞれ独立した視点回転、パン、
ズーム、Fit、Gizmo 操作を行えます。手首は 3 軸、各指の 15 指節は個別に選択でき、
近節は曲げと開き、中節と末節は曲げを調整できます。関節・片手・両手のリセット、
左右コピー、手の調整を含む全身 `.anim` の出力にも対応します。

### 8. OSC 設定

通常は次の設定を使用します。

```text
Host: 127.0.0.1
Port: 9000
```

1. `Playback` を開きます。
2. `Apply Target` を押します。
3. `Enable OSC Stream` を有効にします。
4. VRChat の Avatar メニューを開きます。
5. `APC` に入り、`OSC 動作開關 (Enable)` を有効にします。

メニューには Freeze、Height、Reset Height、対応時の Gaze Override があります。

### 9. Unity Receiver

1. Unity 2022.3 で VRChat Avatar プロジェクトを開きます。
2. VRChat Creator Companion で Avatars SDK、NDMF、Modular Avatar を導入します。
3. `VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage` を Import します。
4. Avatar または子オブジェクトを選びます。
5. `Tools > APC > Install or Remove Prefab` を開きます。
6. `Install Prefab` を押します。
7. NDMF で Build し、VRChat SDK でアップロードします。

1 つの Avatar に APC Receiver は 1 個だけ配置してください。削除する場合は同じ
ウィンドウから Uninstall し、再度 Build します。

### 10. 終了

Freeze で一時固定できます。VRChat 側の APC Enable を切ると姿勢を解放できます。
最後にデスクトップ側の OSC 配信を停止し、アプリを通常終了してください。

## 配信と同期

- `APC/Muscle/*`: ローカルで高速な直接更新
- `APC/OSC/Index`、`APC/OSC/Value`: 同期パラメーターバス経由の TDM 更新

既定では 2 本の TDM バスと指チャンネルを使用します。Receiver Component で
変更できます。

現在の通常利用では、非同期のローカルパラメーター経路を優先してください。TDM
同期は追加のパラメーターとネットワークリソースを使用し、Avatar、ネットワーク、
プラットフォームの状態によって遅延が増える場合があります。遠隔のプレイヤーに
姿勢を見せる必要がある場合だけ有効にしてください。

## 視線制御

`E` キーで Gaze Control を開きます。

<p align="center">
  <img src="docs/images/gaze-control.png" width="560" alt="Gaze Control 視線制御ウィンドウ">
</p>

- ロック中は VRChat 標準 `/tracking/eye/CenterPitchYaw` を 30 Hz で送信します。
- 目の開閉データは送信しません。
- Yaw の正値は右、Pitch の正値は下です。
- ソフトウェア上の範囲は Yaw `±50°`、Pitch `±40°` です。
- `Game Yaw` / `Game Pitch` で Avatar の Eye Look 角度へ対応付けます。
- FaceEmo が Eye Tracking を使う場合は標準視線をそのまま利用できます。
- FaceEmo がアニメーションで目を制御する場合は、初期 weight 0 の安全な
  Override を選択できます。
- VRChat OSC 出力は既定で UDP `9001` を監視します。

### 開発者専用: Lume Optic

**Lume Optic 制御は開発者専用・実験的な機能です。通常利用には必要ありません。**

`EyeLook` ブレンドシェイプの mapping を開発・検証する場合だけ使用してください。
通常は標準 Eye Look を優先します。

開発者スイッチは local-only の `APC/Gaze/LumeOptic` を送信し、シェイプのみを
制御するレイヤーを有効にします。`MA MMD Layer Control` により MMD ワールドから
無効化できます。

## 設定とキャッシュ

- 設定: `settings.json`
- ポーズライブラリ: `AvaterPose`
- 解析キャッシュ: `AvaterPose\.apc_cache`
- サムネイルキャッシュ: `.apc_cache` 内
- OSC 出力監視: UDP `9001`
- 起動エラー: `apc_startup_error.log`

旧設定の取り込みを試行しますが、OSC 名前空間は `Minito/...` から `APC/...` へ
変更されています。デスクトップ版と Unity Receiver を同時に更新し、古い Prefab
を削除して `APC.prefab` を入れ直してください。

派生キャッシュは削除しても再生成されます。

## ソースから実行

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start.py
```

モジュールとして起動する場合：

```powershell
.\.venv\Scripts\python.exe -m apc
```

診断：

```powershell
.\.venv\Scripts\python.exe start.py --version
.\.venv\Scripts\python.exe start.py --headless-self-test
.\.venv\Scripts\python.exe start.py --stage-benchmark --benchmark-output stage.json
```

## テスト

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest tests.ui_smoke -v
```

現在の確認結果：

```text
70 passed
Ran 8 UI smoke tests: OK
Headless self-test: parser=ok channels=ok library=ok
```

実際の VRChat Unity プロジェクト、独自 Avatar、Face Tracking、GPU、MMD ワールド
での確認は別途必要です。

## Release のビルド

```powershell
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

ポータブルフォルダーには圧縮前に `LICENSE`、`THIRD_PARTY_NOTICES.md`、3 言語の
README が含まれます。

出力：

```text
dist/VRChatAvaterPoseControl/VRChatAvaterPoseControl.exe
dist/installer/VRChatAvaterPoseControl-4.4.2-Setup.exe
dist/VRChatAvaterPoseControl_Portable_v4.4.2.zip
dist/VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage
```

インストーラーのビルドには Inno Setup 6 が必要です。エンドユーザーは
Inno Setup や Python を別途インストールする必要はありません。

Unity パッケージだけをビルド：

```powershell
powershell -ExecutionPolicy Bypass -File .\build_unitypackage.ps1
```

## 主な構成

```text
VRChatAvaterPoseControl/
├── apc/                          # デスクトップアプリ
├── unity/VRChatAvaterPoseControl/ # NDMF + Modular Avatar Receiver
├── tests/
├── docs/
├── VRM/                          # 公開用サンプル VRM
├── lang/
├── build_release.ps1
├── build_unitypackage.ps1
└── VRChatAvaterPoseControl.spec
```

## トラブルシューティング

### 起動しない

`apc_startup_error.log` を確認し、展開フォルダー全体が残っていること、Python
3.10 以上と `requirements.txt` を確認してください。

### ポーズが表示されない

`AvaterPose/<source-tab>/...` の配置、拡張子、入力タブを確認して再スキャンして
ください。

### VRChat で動かない

- `127.0.0.1:9000` を確認
- `Apply Target` と OSC 配信を有効化
- VRChat の `APC > OSC 動作開關 (Enable)` を有効化
- APC Receiver が 1 個だけある状態で再 Build
- 古い `Minito/...` Prefab を削除

### 視線ロックが使えない

最新 Receiver で再 Build し、能力検出を待ち、Eye ボーンまたは EyeLook
ブレンドシェイプがあることを確認してください。Lume Optic の開発者オプションを
切った状態で標準 Eye Look を先に確認します。

## サードパーティモデル

Release の `VRM/8590256991748008892.vrm` は VRoid Hub の
[AvatarSample_A](https://hub.vroid.com/en/characters/2843975675147313744/models/5644550979324015604)
です。

- CC0 ではなく、著作権は放棄されていません。
- 現在の条件では個人・法人利用、再配布、改変、Avatar 利用が許可されています。
- クレジット表記は必須ではありません。
- CC0 として表示してはいけません。
- モデルまたは VRM データを有料で再配布してはいけません。
- 最新条件は
  [VRoid 公式案内](https://vroid.pixiv.help/hc/en-us/articles/4402394424089)
  を確認してください。

README の画像は Milfy Original 3D Model、`©有坂みと (@Mito_Arisaka)` を使用して
います。提供された
[Milfy 利用規約](https://drive.google.com/file/d/1futusfV2vqdKY4ZTz78atFxGWHw0SZW1/view)
では電子出版物での画像利用が許可される一方、原本・改変済みデジタルファイルの再配布は
許可されていません。Milfy の VRM 本体は Repository、Windows 版、Unity パッケージ、
Release のいずれにも**含まれていません**。

詳細は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) に記載しています。

## コントリビューター

メンテナー：**mcpvplock09**
（[@mcpvplock09](https://github.com/mcpvplock09)）

Parser、Humanoid 変換、PyQt6 UI、Gizmo、VRM 描画、Unity Receiver、
FaceEmo/Lume 互換性、翻訳、テスト、Release 検証を担当しています。

Issue と Pull Request を歓迎します。再現可能な最小サンプル、OS、バージョン、
Unity 依存関係、必要なハードウェア情報を添えてください。再配布できない素材は
添付しないでください。

## AI Assistance

- **Gemini：初期フレームワークと機能補完**
- **DeepSeek：その後の AI 支援機能開発**

公開機能は人間が確認・テストしています。ファイルごとの AI 表記は行っていません。

AI 支援コードでは、未検証の分岐、重複ロジック、エラー処理不足、テストの盲点、
VRChat/Unity の古い前提、単一環境だけの性能評価、文書と実装のずれ、第三者ライセンス
の確認漏れに注意してください。Lume Optic 互換層は特に実験的な開発者向け機能です。

## 更新履歴

### v4.4.2 - 2026-12-21

- ギャラリー描画から同期のディスク／SQLite 参照とサムネイルデコードを分離し、
  未生成時はプレースホルダーを表示してバックグラウンド処理へ委ねます。
- サムネイル処理は可視範囲と前後 1 ページを優先し、スクロール中の高コストな
  解析・描画を一時的に遅延します。
- 可視範囲を二分探索し、スクロールイベントを短時間で集約して全行走査を回避。
- 一覧モデルにパス索引を追加し、サムネイル完了時は該当行と関連アイコンだけ更新。
- メモリ内 PIL／QPixmap サムネイルキャッシュに上限を設け、古い項目から削除。

### v4.4.1 - 2026-12-12

- `lang/` と同梱 VRM を `_internal` から Portable／インストール版のルートへ移動。
- アップグレード時は `lang/` を更新し、既存のユーザー `VRM/` を上書きしません。
- 旧 `_internal` 内の既知の言語ファイルとサンプル VRM をアップグレード時に削除。
- PyInstaller での重複同梱を止め、パッケージ版の言語読み込みを修正。

### v4.4.0 - 2026-12-12

- 左右の手を並べて個別に視点と Gizmo を操作できる手指精密制御を追加。
- 片手ごとに手首 3 軸と選択可能な指節 15 個を用意し、近節は曲げ・開き、
  中節と末節は曲げを調整できます。
- 関節／片手単位のリセット、左右コピー、両手リセット、全身 `.anim` 出力に対応。
- 現在の姿勢へ追従する手元フレーミングと、欠けている Humanoid 指骨の表示を追加。

### v4.3.1 - 2026-12-12

- 起動時に永続化済みのポーズライブラリ索引を先に表示し、更新をバックグラウンド化。
- 手動再スキャン中も既存画面を維持し、連続要求を実行中 1 件と待機 1 件へ集約。
- キャッシュ済み縮図は mtime/size の高速照合を使い、内容 SHA-1 を再計算しません。
- 2 回目の起動では縮図生成 0 回、PNG 更新なしを確認。

### v4.3.0 - 2026-12-04

- ポーズライブラリを拡張子で Unity／MMD に分け、同じカテゴリ内の混在配置に対応。
- 旧 `UnityAnim/`、`MMDAnim/` は引き続き互換対象ですが、`AdobeMixamo/` はスキャンしません。
- Mixamo `.fbx` / `.bvh` の解析、テスト、現行ドキュメントの対応を削除。
- 起動時にポーズを自動選択せず、手動配信できる T-pose を表示。
- ギャラリーは元のファイル名を表示し、配信バーは「未選択」または
  「選択済み：ファイル名」を表示。

### v4.2.3 - 2026-11-27

- VRM モデルフォルダーを `fbx/` から `VRM/` へ変更しました。`.fbx` は
  Adobe Mixamo のアニメーション形式として引き続き対応します。
- 旧 `fbx/` モデルフォルダーを読み込まないことを確認する回帰テストを追加。
- プロジェクトを `GPL-3.0-only` とし、完全な GPLv3 `LICENSE` を追加。
- Windows ポータブル版へ `LICENSE`、`THIRD_PARTY_NOTICES.md`、3 言語の README を同梱。
- PyQt6 の GPLv3 条件と対応するソースコードの場所を明記。
- 実際のメイン画面と Gaze Control の画像を追加。画像内の Milfy モデル本体は
  配布ファイルに含めていません。

### v4.2.2 - 2026-11-27

- アプリ名を `VRChatAvaterPoseControl`、Python パッケージを `apc` に変更。
- OSC 名前空間を `APC/...` に統一。
- Unity Receiver と Prefab を改名し、視線能力情報の公開を追加。
- 持続的な標準 Gaze Lock、FaceEmo 用 Override、診断機能を追加。
- Triturbo/Lume Optic 互換層を開発者専用・実験的機能として追加。
- 新しいロゴ、設定移行、キャッシュ名、UI 改善を反映。
- VRoid `AvatarSample_A` を Release 用サンプルモデルに採用。
- README を中国語中心に再構成し、英語・日本語版を追加。
- 自動テスト 48 件、UI Smoke テスト 6 件を確認。

`4.1.0` から `4.2.1` は個別 Tag を作っていない開発ビルドで、4.2.2 に統合され
ました。

### v4.0.0 - 2026-11-25

- core / formats / library / rendering / UI のパッケージ構成へ変更。
- Parser Registry、キャッシュ、Pose Studio、テストを追加。

それ以前は、v3.1.1 の GPU 描画、v3.1.0 の Windows 版、v3.0 の MMD/Mixamo
対応、v2.0 の UI 再設計、v1 の初期 OSC Sender として発展しました。

## License

本プロジェクトの独自ソースコード、文書、ブランド素材は
**GNU General Public License version 3 only（`GPL-3.0-only`）** で提供されます。
完全な条項はルートの [LICENSE](LICENSE) にあります。

Copyright (C) 2026 mcpvplock09 and project contributors.

GPLv3 に従って使用、調査、改変、再配布できます。改変版やオブジェクトコードを
配布する場合は、ソースコード提供、通知、同一ライセンスなどの GPLv3 条件を満たす
必要があります。対応ソースはこのリポジトリから取得できます。

PyQt6 は GPLv3 のオープンソース条件で使用しており、PyQt の商用ライセンスは保有して
いません。その他の依存関係は各自のライセンスに従います。詳細は
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を参照してください。

VRoid サンプル `VRM/8590256991748008892.vrm` は VRoid Hub の利用条件に従い、
**本プロジェクトの GPLv3 ライセンスの対象外**です。CC0 でもありません。
