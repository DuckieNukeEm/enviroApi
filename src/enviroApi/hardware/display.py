from fonts.ttf import RobotoMedium as UserFont
from PIL import Image, ImageDraw, ImageFont
from st7735 import ST7735  # for the display

from enviroApi.config import load_display_config

FONT_SIZE = 10
COLUMNS = 2
MARGIN = 2
FAILED_COLOUR = (128, 128, 128)
# Short enough to fit half the screen
LABELS = {
    "temperature": "temp",
    "pressure": "pres",
    "humidity": "hum",
    "redux": "red",
}
UNIT_LABELS = {"kOhms": "k\u03a9", "ug/m3": "\u00b5g"}


class Display:
    """Shows readings on the Enviro+'s 0.96" LCD"""

    def __init__(self):
        self.st7735 = ST7735(
            port=0,
            cs=1,
            dc="GPIO9",
            backlight="GPIO12",
            rotation=270,
            spi_speed_hz=10000000,
        )
        self.st7735.begin()
        self.width = self.st7735.width
        self.height = self.st7735.height
        self.font = ImageFont.truetype(UserFont, FONT_SIZE)
        self.limits, self.colours = load_display_config()

    def _colour(self, name: str, value: float) -> tuple:
        """Blue is very low, green is normal and red is very high"""
        level = sum(value > limit for limit in self.limits.get(name, ()))
        return self.colours[level]

    def draw(self, items: list) -> Image.Image:
        """Draws (name, value, unit) items in columns. A value of None shows as --"""
        image = Image.new("RGB", (self.width, self.height), color=(0, 0, 0))
        draw = ImageDraw.Draw(image)
        rows = max(-(-len(items) // COLUMNS), 1)
        for i, (name, value, unit) in enumerate(items):
            x = MARGIN + (self.width // COLUMNS) * (i // rows)
            y = self.height / rows * (i % rows)
            label = LABELS.get(name, name)
            if value is None:
                text, colour = f"{label}: --", FAILED_COLOUR
            else:
                number = f"{value:.0f}" if abs(value) >= 100 else f"{value:.1f}"
                text = f"{label}: {number} {UNIT_LABELS.get(unit, unit)}"
                colour = self._colour(name, value)
            draw.text((x, y), text, font=self.font, fill=colour)
        return image

    def show(self, items: list) -> None:
        self.st7735.display(self.draw(items))

    def turn_off(self) -> None:
        self.st7735.display(Image.new("RGB", (self.width, self.height)))
        self.st7735.set_backlight(False)
