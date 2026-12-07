import config as cfg

# ==========================================
#  Sample Credit Data (Dummy)
# ==========================================
# 使い方: このファイルを credits_data.py にコピーして内容を編集してください。

CREDITS_DATA = [
    {
        "text": ["Taro & Hanako\n2026.1.1"],
        "fonts": [90],
        "font_path": cfg.Paths.FONT_SCRIPT,
        "effect": {"start": 5.0, "duration": 7, "fadein": 1, "fadeout": 1, "interval": cfg.Effect.INTERVAL},
    },
    {
        "text": ["本日はお越しいただき\nありがとうございました"],
        "fonts": [60],
        "effect": {"start": 13.0, "duration": 7, "fadein": 1, "fadeout": 1, "interval": cfg.Effect.INTERVAL},
    },
    {
        "text": ["本日ご列席いただいた皆さま"],
        "fonts": [50],
        "effect": {"start": 21.0, "duration": 7, "fadein": 1, "fadeout": 1, "interval": cfg.Effect.INTERVAL},
    },
    {
        "text": [
            "新郎友人の皆さま",
            "佐藤 一郎 様　鈴木 二郎 様\n高橋 三郎 様　田中 四郎 様",
        ],
        "effect": {"start": 29.0, "duration": cfg.Effect.DURATION, "fadein": cfg.Effect.FADEIN, "fadeout": cfg.Effect.FADEOUT, "interval": cfg.Effect.INTERVAL},
    },
    {
        "text": [
            "新婦友人の皆さま",
            "伊藤 花子 様　渡辺 太郎 様\n山本 健太 様　中村 美咲 様",
        ],
        "effect": {"start": 50.0, "duration": cfg.Effect.DURATION, "fadein": cfg.Effect.FADEIN, "fadeout": cfg.Effect.FADEOUT, "interval": cfg.Effect.INTERVAL},
    },
    {
        "text": [
            "家族の皆さま",
            "山田 太郎 様\n山田 花子 様",
        ],
        "effect": {"start": 100.0, "duration": cfg.Effect.DURATION, "fadein": cfg.Effect.FADEIN, "fadeout": cfg.Effect.FADEOUT, "interval": cfg.Effect.INTERVAL},
    },
    {
        "text": ["会場スタッフの皆さま\n関係者の皆さま\nこれまで支えてくださったすべての皆さま"],
        "effect": {"start": 150.0, "duration": cfg.Effect.DURATION, "fadein": cfg.Effect.FADEIN, "fadeout": cfg.Effect.FADEOUT, "interval": 3.0},
    },
    {
        "text": ["これからもどうぞよろしくお願いいたします\n\n太郎　花子"],
        "fonts": [60],
        "effect": {"start": 175.0, "duration": 10, "fadein": 1, "fadeout": 1, "interval": 3.0},
    },
    {
        "text": ["fin.", "Movie Produced by Sample Studio."],
        "fonts": [120, 30],
        "font_paths": [cfg.Paths.FONT_SCRIPT, cfg.Paths.FONT_SCRIPT],
        "effect": {"start": 195.5, "duration": 15, "fadein": 1.0, "fadeout": 2.0, "interval": cfg.Effect.INTERVAL},
    },
]
