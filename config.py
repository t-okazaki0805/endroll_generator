from dataclasses import dataclass, field


# ==========================================
#  Settings Categories
# ==========================================

@dataclass(frozen=True)
class DebugConfig:
    """デバッグガイド線設定"""
    SHOW_LINES: bool = False       # True: ガイド線を表示, False: 本番用
    COLOR_BOX: str = "blue"        # テキスト枠の色
    COLOR_SAFE_AREA: str = "red"   # セーフティエリア(10%)の色
    COLOR_CENTER: str = "yellow"   # 中心線の色
    LINE_WIDTH_SAFE_AREA: int = 3
    LINE_WIDTH_CENTER: int = 2
    LINE_WIDTH_BOX: int = 2


@dataclass(frozen=True)
class PreviewConfig:
    """プレビュー出力設定"""
    START: float | None = None     # 部分プレビュー開始秒 (例: 175.0 / Noneで全体)
    END: float | None = None       # 部分プレビュー終了秒 (例: 200.0 / Noneで末尾まで)
    SCALE: float = 1.0             # 解像度スケール (例: 0.5で半分の解像度)


@dataclass(frozen=True)
class VideoConfig:
    """動画の基本・エンコード設定"""
    WIDTH: int = 1920
    HEIGHT: int = 1080
    FPS: int = 60
    OUTPUT_PREFIX: str = "endroll_movie"
    CODEC: str = "h264_videotoolbox"
    AUDIO_CODEC: str = "aac"
    THREADS: int = 8
    BITRATE: str = "12M"

    @property
    def ffmpeg_params(self) -> list[str]:
        return ["-b:v", self.BITRATE]


@dataclass(frozen=True)
class PathsConfig:
    """ファイルパス設定"""
    IMAGES: str = "image"
    IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png"})
    MUSIC_DIR: str = "music"

    # --- 利用環境・素材に合わせて変更する項目 ---
    CREDITS_FILE: str = "credits_data.py"          # クレジットデータ（サンプルで試す場合は "credits_data.example.py"）
    MUSIC_FILE: str = "bgm.mp3"                    # music/ 内に配置したBGMファイル名に変更
    FONT_MAIN: str = "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc"
    FONT_SCRIPT: str = "/System/Library/Fonts/Supplemental/SnellRoundhand.ttc"


@dataclass(frozen=True)
class StyleConfig:
    """デザイン・色設定"""
    BG_COLOR: str = "black"
    TEXT_COLOR: str = "white"
    FONT_SIZE_DEFAULT: int = 40
    TEXT_BOX_PADDING: int = 40


@dataclass(frozen=True)
class LayoutConfig:
    """レイアウト・配置設定"""
    SAFE_AREA_RATIO: float = 0.1
    TWO_COL_SPLIT_RATIO: float = 0.4

    IMAGE_GAP: int = 100
    PADDING: tuple[int, int, int, int] = (0, 0, 0, 0)  # Left, Top, Right, Bottom
    HEIGHT_RATIO_SINGLE: float = 0.60
    HEIGHT_RATIO_NORMAL: float = 0.35
    TOP_MARGIN_OFFSET: int = 20
    PAIR_ADJUSTMENT_OFFSET: int = -80

    TEXT_MARGIN: int = 50
    TEXT_PAD_H: int = 0

    @property
    def horizontal_gap(self) -> int:
        return self.IMAGE_GAP * 2


@dataclass(frozen=True)
class ScrollConfig:
    """画像スクロール設定"""
    SPEED: int = 186                       # px/sec (END_TIME=None のときに使用)
    PAUSE_DEFAULT: float = 8.0             # seconds
    START_DELAY: int = 20
    END_TIME: float | None = None          # 指定秒数でスクロール完了 (例: 195.0 / NoneでSPEED基準)
    AUTO_CLEAR_END: bool = True            # True: 最後の画像が画面外へ抜け切る余白を自動確保

    # 特殊な画像（1枚表示）とその前後の余白時間 (前秒数, 後秒数)
    SINGLE_IMAGE_PAUSES: dict[str, tuple[float, float]] = field(
        default_factory=lambda: {
            "12": (8.0, 0.0),
            "13": (8.0, 9.5),
            "DSC01234": (8.0, 8.0),
        }
    )


@dataclass(frozen=True)
class TimelineConfig:
    """動画全体のタイムライン・尺・余白設定"""
    MARGIN_INTRO: int = 5
    MARGIN_OUTRO: int = 10
    DELAY_MUSIC: int = 0
    DELAY_CREDITS: int = 0
    USE_MUSIC_BASE: bool = True
    MUSIC_MARGIN_AFTER: float = 22.32  # 音楽終了後の余白時間(秒)


@dataclass(frozen=True)
class EffectConfig:
    """デフォルトのエフェクト設定"""
    DURATION: float = 11
    FADEIN: float = 0.6
    FADEOUT: float = 0.6
    INTERVAL: float = 1.0

    @property
    def DEFAULT(self) -> dict[str, float]:
        return {
            "duration": self.DURATION,
            "fadein": self.FADEIN,
            "fadeout": self.FADEOUT,
            "interval": self.INTERVAL,
        }


@dataclass(frozen=True)
class AppConfig:
    """アプリケーション全体の設定をまとめるルートデータクラス"""
    debug: DebugConfig = field(default_factory=DebugConfig)
    preview: PreviewConfig = field(default_factory=PreviewConfig)
    video: VideoConfig = field(default_factory=VideoConfig)
    paths: PathsConfig = field(default_factory=PathsConfig)
    style: StyleConfig = field(default_factory=StyleConfig)
    layout: LayoutConfig = field(default_factory=LayoutConfig)
    scroll: ScrollConfig = field(default_factory=ScrollConfig)
    timeline: TimelineConfig = field(default_factory=TimelineConfig)
    effect: EffectConfig = field(default_factory=EffectConfig)

    @property
    def output_file(self) -> str:
        base_name = f"{self.video.OUTPUT_PREFIX}_{self.video.FPS}"
        return f"{base_name}_debug.mp4" if self.debug.SHOW_LINES else f"{base_name}.mp4"

    @property
    def top_margin(self) -> int:
        return int(self.video.HEIGHT * self.layout.SAFE_AREA_RATIO) + self.layout.TOP_MARGIN_OFFSET

    @property
    def pair_adjustment(self) -> int:
        return int(self.video.HEIGHT * self.layout.SAFE_AREA_RATIO) + self.layout.PAIR_ADJUSTMENT_OFFSET

    @property
    def scroll_initial_offset(self) -> int:
        return self.video.WIDTH

    @property
    def music_start(self) -> int:
        return self.timeline.MARGIN_INTRO + self.timeline.DELAY_MUSIC


DEFAULT_CONFIG = AppConfig()
Paths = DEFAULT_CONFIG.paths
Effect = DEFAULT_CONFIG.effect
