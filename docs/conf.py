"""Sphinx settings. To build the documentation, see docs/developers.md"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

project = "enviroApi"
extensions = ["myst_parser", "sphinx.ext.autodoc", "sphinx.ext.napoleon"]
exclude_patterns = ["_build"]
html_theme = "furo"
html_title = "enviroApi"
html_extra_path = ["llms.txt"]
myst_heading_anchors = 3
# The drivers only install on a Raspberry Pi, and aren't needed to read docstrings
autodoc_mock_imports = ["st7735", "fonts", "PIL", "numpy", "sounddevice"]
autodoc_member_order = "bysource"
