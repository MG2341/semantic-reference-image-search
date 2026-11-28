"""Diverse text queries shared by the baseline and comparison scripts."""
from __future__ import annotations

SUBJECTS = [
    "a woman reading by a window", "portrait of a man in armor", "ship at sea in a storm",
    "mountain landscape", "a cat sleeping", "horse and rider", "still life with fruit",
    "flowers in a vase", "a child playing", "a bridge over a river", "a city street at night",
    "a farmer in a field", "a violin player", "dancers on stage", "a bowl of oranges",
    "a lighthouse", "a winter village", "a forest path", "a harbor with sailboats",
    "a medieval castle", "a battle scene", "a mother and baby", "a self portrait",
    "a skull on a table", "a banquet", "a cathedral interior", "an old man with a beard",
    "a nude figure reclining", "birds in flight", "a garden with a fountain",
    "a dog by the fire", "a fisherman", "a quiet cafe", "a train station",
    "angels in the clouds", "a bullfight", "the crucifixion", "a market scene",
    "a woman with a parasol", "rolling hills and a lone tree", "a waterfall",
    "a desert caravan", "a snowy mountain peak", "a stormy sky over a field",
    "hands holding a book", "a sleeping child", "a knight on horseback",
    "a still life with a dead pheasant", "a sailor at the helm", "a lamp lit room",
]
MOODS = [
    "serene", "melancholy", "joyful", "eerie", "dramatic", "peaceful", "lonely", "chaotic",
    "romantic", "mysterious", "tense", "nostalgic", "triumphant", "gloomy", "playful",
    "somber", "ethereal", "festive", "foreboding", "tender", "wistful", "stormy mood",
    "calm morning light", "dreamlike atmosphere", "heavy silence", "warm and cozy",
    "cold and distant", "restless energy", "quiet contemplation", "ominous twilight",
]
COLORS = [
    "red", "deep blue", "golden yellow", "emerald green", "purple dusk", "black and white",
    "pastel pink", "burnt orange", "turquoise water", "muted earth tones", "crimson robe",
    "ivory and gold", "grey fog", "bright magenta", "sepia tones", "teal and coral",
    "olive green", "scarlet sunset", "silver moonlight", "brown and ochre",
    "lavender field", "vivid colors", "monochrome", "pale blue sky", "rich red velvet",
    "blue and white porcelain", "dark green forest", "rose pink clouds", "amber glow",
    "cobalt blue",
]
STYLES = [
    "impressionist painting", "baroque chiaroscuro", "japanese woodblock print", "cubism",
    "watercolor sketch", "oil on canvas", "pencil drawing", "renaissance fresco",
    "art nouveau poster", "expressionist", "realist portrait", "pointillism", "ink wash",
    "romanticism", "surrealist dreamscape", "dutch golden age", "rococo", "abstract",
    "charcoal study", "miniature painting", "stained glass", "etching", "lithograph",
    "pre-raphaelite", "folk art", "minimalist composition", "gothic altarpiece",
    "classical sculpture", "ukiyo-e wave", "post-impressionist landscape",
]
NON_ENGLISH = [
    "une femme lisant près d'une fenêtre", "paisaje de montaña", "ein Schiff auf dem Meer",
    "gatto che dorme", "风景画", "夕焼けの海", "портрет старика", "natureza morta com frutas",
    "אישה קוראת ספר", "pintura de flores",
]
SPECIAL = [
    "",
    "   ",
    "A",
    "?!?!?!",
    "...",
    "\"quoted text\" -- and (parentheses) [brackets] {braces}",
    "cat & dog / bird | fish",
    "100% oil on canvas #1 @museum",
    "snake_case_query and CamelCaseQuery",
    "emoji 🌅 sunset 🎨",
    "naïve café résumé coöperate",
    "MONA LISA SMILE",
    "The Starry Night BY VAN GOGH",
    "ALL UPPERCASE LANDSCAPE WITH MOUNTAINS AND RIVERS",
    "MiXeD CaSe PoRtRaIt",
    "tabs\tand\nnewlines\r\nin text",
    "a" * 400,
    "a very long description of a sunlit landscape with rolling hills, a winding river, "
    "small villages, tall poplar trees, farmers in the fields, grazing sheep, distant "
    "mountains covered in snow, dramatic clouds, flocks of birds, a stone bridge, "
    "a small church with a tall steeple, wildflowers in the foreground, and a golden "
    "evening light spreading across the whole valley " * 2,
    "dog " * 100,
]

QUERIES: list[str] = [
    *SUBJECTS,
    *(f"a {mood} scene" for mood in MOODS),
    *(f"{color} painting" for color in COLORS),
    *STYLES,
    *(f"{style} of {subject}" for style, subject in zip(STYLES[:20], SUBJECTS[:20])),
    *(f"{mood} {subject}" for mood, subject in zip(MOODS[:15], SUBJECTS[20:35])),
    *NON_ENGLISH,
    *SPECIAL,
]
assert len(QUERIES) >= 200, len(QUERIES)
