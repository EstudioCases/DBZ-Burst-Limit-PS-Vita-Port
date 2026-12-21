"""Build the native Ad Hoc backdrop from the PAL UIVNT animation."""
import argparse
from pathlib import Path
from PIL import Image
from front import Cpk, layer, load_ui, screen

ROOT = Path(__file__).resolve().parents[1]


def room(cpk, lang="SP"):
    top, bank = load_ui(cpk, "UIVNT_TOP", lang)
    # 57 introduces the 1280x720 sky. Root 0 animates the characters with
    # independent loops. Tick 646 captures the room composition at rest.
    background = top.sample(57, 0)
    actors = top.sample(0, 646)
    # 10 and 9 are Goku and Vegeta. 5 and the black mattes border the sky.
    # No captions (7, 8), Xbox blade or other title art enter this image.
    quads = [q for q in actors if q.slot in (10, 9, 5, None) and q.rgba[3] > 0]
    if [q.slot for q in background] != [23] or [q.slot for q in quads] != [
        None, 10, 5, 5, None, None, 9
    ]:
        raise ValueError("Unexpected UIVNT_TOP layout")
    image = Image.new("RGBA", screen, "black")
    layer(image, bank, background)
    layer(image, bank, quads)
    if image.size != (960, 544) or image.getextrema()[3] != (255, 255):
        raise ValueError("Invalid RGBA backdrop")
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cpk", type=Path, help="LONG2DATA_EU.CPK")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    image = room(Cpk(args.cpk))
    output = ROOT / "build/data/room.rgba"
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_bytes(image.tobytes())
    if args.preview:
        image.save(ROOT / "room.png")
    print(output.name, image.size, output.stat().st_size)


if __name__ == "__main__":
    main()
