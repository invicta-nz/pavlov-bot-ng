import io

import discord
from PIL import Image, ImageDraw, ImageFont

W_TEXT_PADDING = 40
H_TEXT_PADDING = 80
FONTSIZE = 32
BACKGROUND = (44, 47, 51)  # discord color
TEXT_COLOR = (255, 255, 255)
# Bold with a dotted zero, so 0 and 8 stay distinct when Discord shrinks the image
FONT_FILE = "bot/utils/fonts/DejaVuSansMono-Bold.ttf"
FONT = ImageFont.truetype(FONT_FILE, FONTSIZE)


def text_to_image(text: str, file_name: str) -> discord.File:
    # Measure the whole block as draw.text will lay it out (FONT.getsize was removed in Pillow 10)
    _, _, text_w, text_h = ImageDraw.Draw(Image.new("RGBA", (1, 1))).multiline_textbbox(
        (0, 0), text, font=FONT
    )

    image = Image.new(
        "RGBA", (int(text_w) + W_TEXT_PADDING, int(text_h) + H_TEXT_PADDING), BACKGROUND
    )
    draw = ImageDraw.Draw(image)

    draw.text((W_TEXT_PADDING / 2, 0), text, TEXT_COLOR, font=FONT)
    data = io.BytesIO()
    image.save(data, format="PNG")
    data.seek(0)
    return discord.File(data, file_name)
