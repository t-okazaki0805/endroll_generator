# make_endroll

画像・クレジットテキスト・BGM から横スクロールのエンドロール動画を自動生成する Python ツールです。

## 特徴
- フォルダ内の画像を自動で横スクロール背景に結合（`pair` / `top_only` / `single` 配置に対応）
- スライドごとの表示時刻（`start`）・表示時間（`duration`）・フェード・2カラム／`fin.` レイアウト対応
- 実行開始時に動画予定時間・スクロール時間・テキスト終了時刻・音楽時間を事前計算して表示
- 部分プレビュー切り出し（`PreviewConfig.START` / `END`）、解像度スケール（`PreviewConfig.SCALE`）、ガイド線表示（`DebugConfig.SHOW_LINES`）に対応
- 個人情報を含む `credits_data.py` を Git 管理から分離できる構成

## 動作環境・前提
- Python 3.12+
- `ffmpeg`（macOS のハードウェアエンコーダ `h264_videotoolbox` をデフォルト使用。Windows / Linux 等では `VideoConfig.CODEC` を `"libx264"` 等に変更してください）
- 必要な Python パッケージ（`requirements.txt`）:
  - `numpy>=2.0.0`
  - `Pillow>=10.0.0`
  - `moviepy>=2.0.0`

## セットアップ
1. リポジトリをクローン
   ```bash
   git clone <repository-url>
   cd make_endroll
   ```
2. 仮想環境を作成して依存パッケージをインストール
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. クレジットデータのサンプルをコピーして編集
   ```bash
   cp credits_data.example.py credits_data.py
   ```
   ※ `credits_data.py` は `.gitignore` 対象のため、実名や個人情報を含めても Git には追跡されません。

## 使い方
1. **画像・BGM を配置**
   - `image/` ディレクトリに画像（`.jpg` / `.jpeg` / `.png`）をファイル名順に配置
   - `music/` ディレクトリに BGM（任意）を配置
   ※ 両ディレクトリの中身は `.gitignore` 対象です（空ディレクトリ維持用の `.gitkeep` のみ追跡）。
2. **設定を調整（[config.py](config.py)）**
   - まずは `PathsConfig` 内の以下を自分の環境・素材に合わせて変更してください：
     - `PathsConfig.CREDITS_FILE`: デフォルトは `"credits_data.py"`（サンプルで試す場合は `"credits_data.example.py"` に変更）
     - `PathsConfig.MUSIC_FILE`: `music/` に配置した BGM ファイル名（デフォルト: `"bgm.mp3"`）
     - `PathsConfig.FONT_MAIN` / `FONT_SCRIPT`: 環境に合わせてフォントパスを変更
   - 必要に応じて `ScrollConfig.SINGLE_IMAGE_PAUSES`（1枚表示にしたい画像のファイル名と余白秒数）や `VideoConfig` / `LayoutConfig` / `TimelineConfig` / `EffectConfig` / `PreviewConfig` / `DebugConfig` を調整
3. **動画を生成**
   ```bash
   python main.py
   ```
   デフォルトではルート直下に `endroll_movie_60.mp4`（`DebugConfig.SHOW_LINES = True` の場合は `endroll_movie_60_debug.mp4`）が出力されます。

## ディレクトリ構成
```text
make_endroll/
├── main.py                    # エントリーポイント
├── config.py                  # 設定データクラス定義 (AppConfig)
├── credits_data.example.py    # クレジットデータ雛形（ダミーデータ）
├── credits_data.py            # 本番用クレジットデータ（.gitignore 対象・要作成）
├── requirements.txt           # 必要な Python パッケージ
├── README.md                  # このファイル
├── image/                     # 画像データ格納ディレクトリ（.gitkeep のみ追跡）
├── music/                     # BGM 格納ディレクトリ（.gitkeep のみ追跡）
└── src/
　   └── make_endroll.py        # 動画生成ロジック本体
```
