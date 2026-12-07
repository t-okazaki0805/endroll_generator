import importlib.util
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import numpy as np
from moviepy import AudioFileClip, CompositeAudioClip, VideoClip
from PIL import Image, ImageDraw, ImageFont, ImageOps

from config import AppConfig, DEFAULT_CONFIG

# ==========================================
#  Data Structures & Constants
# ==========================================
@dataclass
class TextOverlay:
    """テキスト描画情報を保持するデータクラス"""
    pre_mul_rgb: np.ndarray
    alpha: np.ndarray
    x: int
    y: int
    w: int
    h: int
    start: float
    end: float
    fadein: float
    fadeout: float

_DUMMY_DRAW = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
_EMPTY_RGBA = np.zeros((1, 1, 4), dtype=np.uint8)
_ESTIMATED_IMAGE_WIDTH = 600
logger = logging.getLogger(__name__)

# ==========================================
#  Utility Functions
# ==========================================

def is_target_single(path_obj, singles_set):
    """パスオブジェクトを受け取り、シングル指定リストに含まれるか判定する"""
    return path_obj.name in singles_set or path_obj.stem in singles_set


def process_single_image(image_task, config: AppConfig = DEFAULT_CONFIG):
    """並列処理用: 画像読み込み・リサイズ・パディング"""
    path, height_ratio = image_task
    try:
        with Image.open(path) as img:
            new_h = int(config.video.HEIGHT * height_ratio)
            new_w = int(img.width * new_h / img.height)
            img = img.resize((new_w, new_h), Image.Resampling.BICUBIC)

            if any(config.layout.PADDING):
                return ImageOps.expand(img, border=config.layout.PADDING, fill=config.style.BG_COLOR)
            return img
    except Exception as e:
        logger.warning("Error loading %s: %s", path, e)
        return None


def create_text_data(text, font, width, height=None, align="center", config: AppConfig = DEFAULT_CONFIG):
    """テキスト画像を生成し、NumPy配列とオフセットを返す"""
    if not text:
        return _EMPTY_RGBA, 0, 0

    left, top, right, bottom = _DUMMY_DRAW.multiline_textbbox((0, 0), text, font=font, align=align)
    text_w, text_h = right - left, bottom - top

    final_h = height or (text_h + config.style.TEXT_BOX_PADDING)
    if width <= 0 or final_h <= 0:
        return _EMPTY_RGBA, 0, 0

    img = Image.new("RGBA", (width, final_h), (0, 0, 0, 0))
    base_x = {"left": 0, "right": width - text_w}.get(align, (width - text_w) // 2)

    ImageDraw.Draw(img).multiline_text(
        (base_x - left, (final_h - text_h) // 2 - top),
        text, font=font, fill=config.style.TEXT_COLOR, align=align,
    )

    if bbox := img.getbbox():
        return np.array(img.crop(bbox)), bbox[0], bbox[1]
    return _EMPTY_RGBA, 0, 0


def layout_group_generator(items, image_paths, singles_set):
    """要素とパスを走査し、配置パターン(single/pair/top_only)を生成するジェネレータ"""
    i = 0
    n = len(items)
    while i < n:
        item, path = items[i], image_paths[i]

        if is_target_single(path, singles_set):
            yield "single", item, path.name
            i += 1
            continue

        if i + 1 < n:
            next_item, next_path = items[i + 1], image_paths[i + 1]
            if not is_target_single(next_path, singles_set):
                yield "pair", (item, next_item), path.name
                i += 2
                continue

        yield "top_only", item, path.name
        i += 1

# ==========================================
#  Core Logic Modules
# ==========================================

def _get_single_pauses(name, config: AppConfig = DEFAULT_CONFIG):
    """シングル画像の前後の余白時間（前秒数, 後秒数）を返す"""
    stem = Path(name).stem
    default_pair = (config.scroll.PAUSE_DEFAULT, config.scroll.PAUSE_DEFAULT)
    return config.scroll.SINGLE_IMAGE_PAUSES.get(
        name,
        config.scroll.SINGLE_IMAGE_PAUSES.get(stem, default_pair),
    )


def _calculate_resized_width(img_w, img_h, height_ratio, config: AppConfig = DEFAULT_CONFIG):
    """高さ基準のリサイズ・パディング後の幅を計算する"""
    new_h = int(config.video.HEIGHT * height_ratio)
    new_w = int(img_w * new_h / img_h)
    if any(config.layout.PADDING):
        new_w += config.layout.PADDING[0] + config.layout.PADDING[2]
    return new_w


def _advance_scroll_offset(offset_x, mode, width_or_pair, name, config: AppConfig = DEFAULT_CONFIG):
    """レイアウトパターンに応じてスクロールX座標を進める"""
    if mode == "single":
        pre_pause, post_pause = _get_single_pauses(name, config)
        return (
            offset_x
            + (config.scroll.SPEED * pre_pause)
            + width_or_pair
            + (config.scroll.SPEED * post_pause)
            + config.layout.horizontal_gap
        )
    if mode == "pair":
        top_w, bottom_w = width_or_pair
        return offset_x + max(top_w, bottom_w) + config.layout.horizontal_gap
    return offset_x + width_or_pair + config.layout.horizontal_gap


def _get_image_end_x(offset_x, mode, width_or_pair, name, config: AppConfig = DEFAULT_CONFIG):
    """現在のグループの画像右端X座標を返す"""
    if mode == "single":
        pre_pause, _ = _get_single_pauses(name, config)
        return offset_x + (config.scroll.SPEED * pre_pause) + width_or_pair
    if mode == "pair":
        return offset_x + max(width_or_pair)
    return offset_x + width_or_pair


def _resolve_final_scroll_width(offset_x, last_image_end_x, config: AppConfig = DEFAULT_CONFIG):
    """末尾クリア設定を反映したスクロール画像の総横幅(px)を返す"""
    final_width = int(offset_x)
    if config.scroll.AUTO_CLEAR_END and last_image_end_x is not None:
        final_width = max(final_width, int(last_image_end_x) + config.video.WIDTH)
    return final_width


def _resolve_scroll_duration(max_scroll, scroll_start, config: AppConfig = DEFAULT_CONFIG):
    """END_TIME または SPEED に基づいてスクロール所要時間(秒)を返す"""
    if config.scroll.END_TIME is not None:
        return max(0.0, config.scroll.END_TIME - scroll_start)
    return max_scroll / config.scroll.SPEED


def estimate_scroll_timing(image_files, singles_set, config: AppConfig = DEFAULT_CONFIG):
    """画像ヘッダのみからスクロール開始時刻・所要時間・終了時刻を事前計算する"""
    widths = []
    valid_files = []
    for path in image_files:
        ratio = config.layout.HEIGHT_RATIO_SINGLE if is_target_single(path, singles_set) else config.layout.HEIGHT_RATIO_NORMAL
        try:
            with Image.open(path) as img:
                widths.append(_calculate_resized_width(img.width, img.height, ratio, config))
                valid_files.append(path)
        except Exception as e:
            logger.warning("Skipping invalid image header %s: %s", path, e)
            continue

    scroll_start = config.scroll.START_DELAY + config.timeline.MARGIN_INTRO
    if not valid_files:
        return scroll_start, 0.0, float(scroll_start)

    offset_x = config.scroll_initial_offset
    last_image_end_x = None
    for mode, content, name in layout_group_generator(widths, valid_files, singles_set):
        last_image_end_x = _get_image_end_x(offset_x, mode, content, name, config)
        offset_x = _advance_scroll_offset(offset_x, mode, content, name, config)

    final_width = _resolve_final_scroll_width(offset_x, last_image_end_x, config)
    max_scroll = max(0, final_width - config.video.WIDTH)
    scroll_duration = _resolve_scroll_duration(max_scroll, scroll_start, config)
    return scroll_start, scroll_duration, scroll_start + scroll_duration


def _resolve_slide_timing(slide, current_time, config: AppConfig = DEFAULT_CONFIG):
    """スライドの開始時刻・終了時刻・次の基準時刻を計算する"""
    effect = config.effect.DEFAULT | slide.get("effect", {})
    duration = effect["duration"]
    start_time = effect["start"] if effect.get("start") is not None else current_time
    interval = slide.get("interval", effect.get("interval"))
    next_time = start_time + duration + interval
    return effect, start_time, start_time + duration, next_time


def estimate_credits_end_time(credits_data, config: AppConfig = DEFAULT_CONFIG):
    """クレジット設定からテキスト終了時刻を事前計算する"""
    current_time = config.timeline.MARGIN_INTRO + config.timeline.DELAY_CREDITS
    max_end = 0.0
    for slide in credits_data:
        texts = slide.get("text", [])
        if not texts:
            continue
        _, _, end_time, current_time = _resolve_slide_timing(slide, current_time, config)
        max_end = max(max_end, end_time)
    return max_end


def _load_valid_images(image_files, singles_set, config: AppConfig = DEFAULT_CONFIG):
    """画像を並列読み込みし、有効な画像とパスのペアを返す"""
    worker = partial(process_single_image, config=config)
    with ThreadPoolExecutor() as executor:
        tasks = [
            (
                path,
                config.layout.HEIGHT_RATIO_SINGLE if is_target_single(path, singles_set)
                else config.layout.HEIGHT_RATIO_NORMAL,
            )
            for path in image_files
        ]
        processed_images = list(executor.map(worker, tasks))

    valid_data = [(img, path) for img, path in zip(processed_images, image_files) if img is not None]
    if not valid_data:
        return [], []
    valid_images, valid_files = zip(*valid_data)
    return list(valid_images), list(valid_files)


def _stitch_scroll_canvas(processed_images, image_files, singles_set, config: AppConfig = DEFAULT_CONFIG):
    """処理済み画像を横スクロール用の背景キャンバスに結合する"""
    est_width = int(config.scroll_initial_offset + config.video.WIDTH + len(image_files) * _ESTIMATED_IMAGE_WIDTH)
    base_canvas = Image.new("RGB", (est_width, config.video.HEIGHT), config.style.BG_COLOR)
    offset_x = config.scroll_initial_offset
    last_image_end_x = None

    for mode, content, name in layout_group_generator(processed_images, image_files, singles_set):
        if mode == "single":
            img = content
            pre_pause, _ = _get_single_pauses(name, config)
            paste_x = int(offset_x + config.scroll.SPEED * pre_pause)
            base_canvas.paste(img, (paste_x, (config.video.HEIGHT - img.height) // 2))
            width_or_pair = img.width

        elif mode == "pair":
            top_img, bottom_img = content
            base_canvas.paste(top_img, (int(offset_x), config.top_margin))

            bottom_y = config.top_margin + top_img.height + config.layout.IMAGE_GAP - config.pair_adjustment
            bottom_x = offset_x + (top_img.width - bottom_img.width) // 2 if bottom_img.width < top_img.width else offset_x
            base_canvas.paste(bottom_img, (int(bottom_x), bottom_y))
            width_or_pair = (top_img.width, bottom_img.width)

        else:
            base_canvas.paste(content, (int(offset_x), config.top_margin))
            width_or_pair = content.width

        last_image_end_x = _get_image_end_x(offset_x, mode, width_or_pair, name, config)
        offset_x = _advance_scroll_offset(offset_x, mode, width_or_pair, name, config)

    final_width = _resolve_final_scroll_width(offset_x, last_image_end_x, config)
    if final_width > base_canvas.width:
        expanded = Image.new("RGB", (final_width, config.video.HEIGHT), config.style.BG_COLOR)
        expanded.paste(base_canvas, (0, 0))
        base_canvas = expanded
    return np.array(base_canvas.crop((0, 0, final_width, config.video.HEIGHT)))


def create_scroll_background(image_files, singles_set, config: AppConfig = DEFAULT_CONFIG):
    """画像の読み込み、レイアウト計算、背景画像の結合を行う"""
    logger.info("1. 背景画像を生成中...")
    processed_images, valid_files = _load_valid_images(image_files, singles_set, config)
    if not valid_files:
        logger.warning("有効な画像がありません。")
        return np.zeros((config.video.HEIGHT, config.video.WIDTH, 3), dtype=np.uint8)

    logger.info("   -> 背景結合中...")
    return _stitch_scroll_canvas(processed_images, valid_files, singles_set, config)


def _resolve_font(font_paths, font_sizes, index, config: AppConfig = DEFAULT_CONFIG):
    """インデックスに対応するフォントオブジェクトを解決する"""
    font_path = font_paths[min(index, len(font_paths) - 1)]
    font_size = font_sizes[index] or config.style.FONT_SIZE_DEFAULT
    return ImageFont.truetype(font_path, font_size)


def _build_fin_layout_specs(texts, font_paths, font_sizes, canvas_w, canvas_h, config: AppConfig = DEFAULT_CONFIG):
    """Fin画面のレイアウト仕様を計算する"""
    safe_ratio = config.layout.SAFE_AREA_RATIO
    safe_max_ratio = 1.0 - safe_ratio
    safe_width_ratio = 1.0 - safe_ratio * 2

    first_text_data = create_text_data(texts[0], _resolve_font(font_paths, font_sizes, 0, config), canvas_w, config=config)

    box_w = int(canvas_w * safe_width_ratio)
    second_text_data = create_text_data(texts[1], _resolve_font(font_paths, font_sizes, 1, config), box_w, align="right", config=config)

    target_y = int(canvas_h * safe_max_ratio) - second_text_data[0].shape[0] - second_text_data[2]
    return [
        (canvas_w, first_text_data[0].shape[0], 0, (canvas_h - first_text_data[0].shape[0]) // 2, False, first_text_data),
        (box_w, second_text_data[0].shape[0], int(canvas_w * safe_max_ratio) - box_w, target_y, False, second_text_data),
    ]


def _build_two_column_layout_specs(canvas_w, canvas_h, config: AppConfig = DEFAULT_CONFIG):
    """2カラム画面のレイアウト仕様を計算する"""
    safe_ratio = config.layout.SAFE_AREA_RATIO
    right_edge_ratio = 1.0 - safe_ratio
    split_x = int(canvas_w * config.layout.TWO_COL_SPLIT_RATIO)
    left_x = int(canvas_w * safe_ratio)
    return [
        (split_x - left_x, canvas_h, left_x, 0, True, None),
        (int(canvas_w * right_edge_ratio) - split_x, canvas_h, split_x, 0, True, None),
    ]


def _build_normal_layout_specs(texts, font_paths, font_sizes, margin, canvas_w, canvas_h, config: AppConfig = DEFAULT_CONFIG):
    """標準1カラム画面のレイアウト仕様を計算する"""
    draw_w = canvas_w - config.layout.TEXT_PAD_H * 2
    rendered_texts = [
        create_text_data(txt, _resolve_font(font_paths, font_sizes, i, config), draw_w, config=config)
        for i, txt in enumerate(texts)
    ]

    total_h = sum(r[0].shape[0] for r in rendered_texts) + margin * (len(texts) - 1)
    curr_y = (canvas_h - total_h) // 2
    layout_specs = []
    for text_data in rendered_texts:
        layout_specs.append((canvas_w, text_data[0].shape[0], 0, curr_y, False, text_data))
        curr_y += text_data[0].shape[0] + margin
    return layout_specs


def _build_text_overlay(text, spec, font, start_time, effect, config: AppConfig = DEFAULT_CONFIG):
    """レイアウト仕様からTextOverlayインスタンスを生成する"""
    box_w, box_h, box_x, box_y, fix_height, precomputed_text_data = spec
    if precomputed_text_data:
        rgba_array, offset_x, offset_y = precomputed_text_data
    else:
        rgba_array, offset_x, offset_y = create_text_data(
            text,
            font,
            box_w - config.layout.TEXT_PAD_H * 2,
            box_h if fix_height else None,
            config=config,
        )

    alpha_norm = (rgba_array[:, :, 3] / 255.0).astype(np.float32)[:, :, np.newaxis]
    return TextOverlay(
        pre_mul_rgb=rgba_array[:, :, :3].astype(np.float32) * alpha_norm,
        alpha=alpha_norm,
        x=box_x + config.layout.TEXT_PAD_H + offset_x,
        y=box_y + offset_y,
        w=rgba_array.shape[1],
        h=rgba_array.shape[0],
        start=start_time,
        end=start_time + effect["duration"],
        fadein=effect["fadein"],
        fadeout=effect["fadeout"],
    )


def create_text_objects(credits_data, config: AppConfig = DEFAULT_CONFIG):
    """設定データからテキスト配置を計算し、TextOverlayオブジェクトのリストを生成する"""
    logger.info("2. テキストデータを生成中...")
    text_objects = []
    current_time = config.timeline.MARGIN_INTRO + config.timeline.DELAY_CREDITS
    canvas_w, canvas_h = config.video.WIDTH, config.video.HEIGHT

    for idx, slide in enumerate(credits_data):
        texts = slide.get("text", [])
        if not texts:
            continue

        font_paths = slide.get("font_paths", [slide.get("font_path", config.paths.FONT_MAIN)])
        font_sizes = slide.get("fonts", []) + [None] * len(texts)

        effect, start_time, _, next_time = _resolve_slide_timing(slide, current_time, config)
        is_fin = (idx == len(credits_data) - 1 and len(texts) >= 2)

        match (len(texts), is_fin):
            case (_, True):
                layout_specs = _build_fin_layout_specs(texts, font_paths, font_sizes, canvas_w, canvas_h, config)
            case (2, False):
                layout_specs = _build_two_column_layout_specs(canvas_w, canvas_h, config)
            case _:
                margin = slide.get("margin", config.layout.TEXT_MARGIN)
                layout_specs = _build_normal_layout_specs(texts, font_paths, font_sizes, margin, canvas_w, canvas_h, config)

        for i, (text, spec) in enumerate(zip(texts, layout_specs)):
            font = _resolve_font(font_paths, font_sizes, i, config)
            text_objects.append(_build_text_overlay(text, spec, font, start_time, effect, config))

        current_time = next_time

    return text_objects

# ==========================================
#  Main Runner
# ==========================================

def _draw_debug_lines(frame, active_overlays, frame_w, frame_h, config: AppConfig = DEFAULT_CONFIG):
    """デバッグ用のガイド線とテキスト枠を描画する"""
    safe_ratio = config.layout.SAFE_AREA_RATIO
    safe_max_ratio = 1.0 - safe_ratio
    debug_image = Image.fromarray(frame)
    draw = ImageDraw.Draw(debug_image)
    draw.rectangle(
        [frame_w * safe_ratio, frame_h * safe_ratio, frame_w * safe_max_ratio, frame_h * safe_max_ratio],
        outline=config.debug.COLOR_SAFE_AREA,
        width=config.debug.LINE_WIDTH_SAFE_AREA,
    )
    draw.line([(0, frame_h / 2), (frame_w, frame_h / 2)], fill=config.debug.COLOR_CENTER, width=config.debug.LINE_WIDTH_CENTER)
    draw.line([(frame_w / 2, 0), (frame_w / 2, frame_h)], fill=config.debug.COLOR_CENTER, width=config.debug.LINE_WIDTH_CENTER)
    for overlay in active_overlays:
        draw.rectangle(
            (overlay.x, overlay.y, overlay.x + overlay.w - 1, overlay.y + overlay.h - 1),
            outline=config.debug.COLOR_BOX,
            width=config.debug.LINE_WIDTH_BOX,
        )
    return np.array(debug_image)


def _resolve_audio_path(config: AppConfig = DEFAULT_CONFIG):
    """音楽ファイルのパスを解決する"""
    if (music_path := Path(config.paths.MUSIC_DIR) / config.paths.MUSIC_FILE).exists():
        return str(music_path)
    if Path(config.paths.MUSIC_FILE).exists():
        return config.paths.MUSIC_FILE
    return None


def get_audio_duration(audio_path):
    """音楽ファイルの長さ（秒）を取得する"""
    if not audio_path:
        return None
    with AudioFileClip(audio_path) as audio_clip:
        return audio_clip.duration


def calculate_total_duration(scroll_end, text_end, music_duration, config: AppConfig = DEFAULT_CONFIG):
    """音楽基準（前後余白付き）またはコンテンツ基準で動画の総尺を計算する"""
    if music_duration is not None and config.timeline.USE_MUSIC_BASE:
        music_total = config.music_start + music_duration + config.timeline.MUSIC_MARGIN_AFTER
        return max(music_total, scroll_end, text_end)
    return max(scroll_end, text_end) + config.timeline.MARGIN_OUTRO


def _apply_preview_options(clip, total_duration, config: AppConfig = DEFAULT_CONFIG):
    """プレビュー用の区間切り出し・解像度スケールを適用する"""
    if config.preview.START is not None or config.preview.END is not None:
        preview_start = max(0.0, config.preview.START or 0.0)
        preview_end = min(total_duration, config.preview.END if config.preview.END is not None else total_duration)
        if preview_start < preview_end:
            logger.info("   -> プレビュー区間: %.2fs - %.2fs", preview_start, preview_end)
            clip = clip.subclipped(preview_start, preview_end)
    if config.preview.SCALE != 1.0:
        logger.info("   -> プレビュー倍率: %.2fx", config.preview.SCALE)
        clip = clip.resized(config.preview.SCALE)
    return clip


def _log_estimated_timings(image_files, singles_set, credits_source, audio_path, config: AppConfig = DEFAULT_CONFIG):
    """開始直後に動画・スクロール・テキスト・音楽の予定時間を計算してログ出力する"""
    _, estimated_scroll_duration, estimated_scroll_end = estimate_scroll_timing(image_files, singles_set, config)
    estimated_credits_end = estimate_credits_end_time(credits_source, config)
    estimated_music_duration = get_audio_duration(audio_path)
    estimated_total_duration = calculate_total_duration(
        estimated_scroll_end, estimated_credits_end, estimated_music_duration, config
    )
    logger.info(
        "   -> 予定動画時間: %.2f秒 (スクロール終了: %.2f秒 [所要 %.2f秒] / テキスト終了: %.2f秒)",
        estimated_total_duration, estimated_scroll_end, estimated_scroll_duration, estimated_credits_end,
    )

    if estimated_music_duration is not None:
        logger.info(
            "   -> 音楽時間: %.2f秒 (前余白: %.2f秒 / 終了: %.2f秒 / 後余白: %.2f秒)",
            estimated_music_duration, config.music_start, config.music_start + estimated_music_duration, config.timeline.MUSIC_MARGIN_AFTER,
        )
    else:
        logger.info("   -> 音楽ファイル: なし")
    return estimated_music_duration


def _compute_scroll_offset(t, scroll_start, max_scroll, scroll_duration):
    """時刻tにおける背景スクロールの横方向オフセット(px)を計算する"""
    if t < scroll_start:
        return 0
    if scroll_duration <= 0:
        return max_scroll
    return int(max_scroll * np.clip((t - scroll_start) / scroll_duration, 0.0, 1.0))


def _composite_overlay(frame_buffer, overlay, t, frame_width, frame_height):
    """時刻tにおける単一テキストオーバーレイをフレームバッファへ合成する"""
    elapsed, remain = t - overlay.start, overlay.end - t
    alpha_factor = 1.0
    if elapsed < overlay.fadein:
        alpha_factor = elapsed / overlay.fadein
    elif remain < overlay.fadeout:
        alpha_factor = remain / overlay.fadeout

    if alpha_factor <= 0:
        return
    if overlay.x >= frame_width or overlay.y >= frame_height or overlay.x + overlay.w <= 0 or overlay.y + overlay.h <= 0:
        return

    frame_y1, frame_y2 = max(0, overlay.y), min(frame_height, overlay.y + overlay.h)
    frame_x1, frame_x2 = max(0, overlay.x), min(frame_width, overlay.x + overlay.w)
    overlay_y1, overlay_y2 = frame_y1 - overlay.y, frame_y2 - overlay.y
    overlay_x1, overlay_x2 = frame_x1 - overlay.x, frame_x2 - overlay.x

    bg_slice = frame_buffer[frame_y1:frame_y2, frame_x1:frame_x2]
    mask = overlay.alpha[overlay_y1:overlay_y2, overlay_x1:overlay_x2]
    rgb = overlay.pre_mul_rgb[overlay_y1:overlay_y2, overlay_x1:overlay_x2]

    if alpha_factor < 1.0:
        mask, rgb = mask * alpha_factor, rgb * alpha_factor

    frame_buffer[frame_y1:frame_y2, frame_x1:frame_x2] = (bg_slice * (1.0 - mask) + rgb).astype(np.uint8)


def _create_make_frame(scroll_image, text_objects, scroll_start, max_scroll, scroll_duration, config: AppConfig = DEFAULT_CONFIG):
    """時刻tに応じたフレーム画像を生成するコールバック関数を返す"""
    frame_width, frame_height = config.video.WIDTH, config.video.HEIGHT
    frame_buffer = np.empty((frame_height, frame_width, 3), dtype=np.uint8)

    def make_frame(t):
        offset = _compute_scroll_offset(t, scroll_start, max_scroll, scroll_duration)

        src_slice = scroll_image[:, offset:offset + frame_width]
        active_overlays = [overlay for overlay in text_objects if overlay.start <= t <= overlay.end]

        if not active_overlays and not config.debug.SHOW_LINES and src_slice.shape[1] == frame_width:
            return src_slice

        if src_slice.shape[1] == frame_width:
            np.copyto(frame_buffer, src_slice)
        else:
            frame_buffer.fill(0)
            frame_buffer[:, :src_slice.shape[1]] = src_slice

        for overlay in active_overlays:
            _composite_overlay(frame_buffer, overlay, t, frame_width, frame_height)

        if config.debug.SHOW_LINES:
            return _draw_debug_lines(frame_buffer, active_overlays, frame_width, frame_height, config)
        return frame_buffer

    return make_frame


def _render_video(make_frame, total_duration, audio_path, config: AppConfig = DEFAULT_CONFIG):
    """VideoClipを組み立てて動画ファイルを書き出し、リソースを解放する"""
    clip = None
    music_clip = None
    composite_audio = None
    try:
        clip = VideoClip(make_frame, duration=total_duration).with_fps(config.video.FPS)
        if audio_path:
            music_clip = AudioFileClip(audio_path).with_start(config.music_start)
            composite_audio = CompositeAudioClip([music_clip]).with_duration(total_duration)
            clip = clip.with_audio(composite_audio)

        clip = _apply_preview_options(clip, total_duration, config)
        clip.write_videofile(
            config.output_file,
            fps=config.video.FPS,
            codec=config.video.CODEC,
            audio_codec=config.video.AUDIO_CODEC,
            threads=config.video.THREADS,
            ffmpeg_params=config.video.ffmpeg_params,
        )
    finally:
        for resource in (clip, composite_audio, music_clip):
            if resource is not None:
                resource.close()


def _load_credits_data(config: AppConfig = DEFAULT_CONFIG):
    """config.paths.CREDITS_FILE から CREDITS_DATA を読み込む"""
    credits_path = Path(config.paths.CREDITS_FILE)
    if not credits_path.exists():
        raise FileNotFoundError(
            f"{credits_path} が見つかりません。credits_data.example.py をコピーするか PathsConfig.CREDITS_FILE を確認してください。"
        )
    spec = importlib.util.spec_from_file_location("credits_data_dynamic", credits_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{credits_path} を読み込めませんでした。")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CREDITS_DATA


def run(config: AppConfig = DEFAULT_CONFIG):
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
    logger.info("=== エンドロール動画作成 (Optimized Clean) ===")

    credits_data = _load_credits_data(config)
    image_dir = Path(config.paths.IMAGES)
    image_files = sorted([f for f in image_dir.iterdir() if f.suffix.lower() in config.paths.IMAGE_EXTENSIONS])
    singles_set = set(config.scroll.SINGLE_IMAGE_PAUSES.keys())
    audio_path = _resolve_audio_path(config)

    estimated_music_duration = _log_estimated_timings(image_files, singles_set, credits_data, audio_path, config)

    # 1. 背景生成
    scroll_background = create_scroll_background(image_files, singles_set, config)
    scroll_start = config.scroll.START_DELAY + config.timeline.MARGIN_INTRO
    max_scroll = max(0, scroll_background.shape[1] - config.video.WIDTH)
    scroll_duration = _resolve_scroll_duration(max_scroll, scroll_start, config)
    effective_speed = (max_scroll / scroll_duration) if scroll_duration > 0 else 0.0
    logger.info("   -> 背景完了: 幅%dpx, スクロール%.1f秒 (実効速度 %.1fpx/s)", scroll_background.shape[1], scroll_duration, effective_speed)

    # 2. テキスト生成
    text_overlays = create_text_objects(credits_data, config)

    # 3. エンコード準備・実行
    logger.info("3. エンコード開始...")
    make_frame = _create_make_frame(scroll_background, text_overlays, scroll_start, max_scroll, scroll_duration, config)
    total_duration = calculate_total_duration(
        scroll_start + scroll_duration,
        max((t.end for t in text_overlays), default=0),
        estimated_music_duration,
        config,
    )
    logger.info("   -> 時間: %.1fs / FPS: %d", total_duration, config.video.FPS)
    _render_video(make_frame, total_duration, audio_path, config)
    logger.info("=== 完了 ===")


if __name__ == "__main__":
    run()
