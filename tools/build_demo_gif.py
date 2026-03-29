from __future__ import annotations

import sys
from pathlib import Path


def main():
    try:
        from PIL import Image
    except ImportError as error:  # pragma: no cover - helper script only
        raise SystemExit("Pillow is required for GIF generation. Install it in the repo venv first.") from error

    if len(sys.argv) != 3:
        raise SystemExit("Usage: build_demo_gif.py <screenshots_dir> <output_gif>")

    screenshots_dir = Path(sys.argv[1])
    output_gif = Path(sys.argv[2])
    frames = [Image.open(path).convert("P", palette=Image.ADAPTIVE) for path in sorted(screenshots_dir.glob("*.png"))]

    if not frames:
        raise SystemExit("No PNG frames found.")

    output_gif.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        output_gif,
        save_all=True,
        append_images=frames[1:],
        duration=[1200, 1200, 1400, 1200, 1400][: len(frames)],
        loop=0,
    )


if __name__ == "__main__":
    main()
