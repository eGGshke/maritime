"""Recreate adapted reference SDF files under build, leaving the working scene intact."""
import re
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVES = ROOT.parents[1] / "chat-bpla/files/maritime"
DEST = ROOT / "build/reference"
FUEL = "https://fuel.gazebosim.org/1.0/openrobotics/models/"


def save(name, text):
    target = DEST / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text.replace(FUEL, "model://"))


def main():
    with ZipFile(ARCHIVES / "ground_station.zip") as archive:
        save("fuel/ground_station/model.sdf", archive.read("model.sdf").decode())
    with ZipFile(ARCHIVES / "gz_maritime_ws.zip") as archive:
        for name in ("worlds/sydney_regatta.sdf", "models/wam-v/model.sdf",
                     "models/coast_waves/model.sdf"):
            text = archive.read("gazebo_maritime_ws/src/gazebo_maritime/" + name).decode()
            text = text.replace("<!-- <include>", "<include>").replace("</include> -->", "</include>")
            text = text.replace("<!-- <plugin", "<plugin").replace("</plugin> -->", "</plugin>")
            text = re.sub(r'filename="lib(\w+)\.so"', r'filename="\1"', text)
            text = text.replace('0.1" </size>', '0.1</size>')
            text = text.replace("wam-V</name>", "wamv</name>")
            text = text.replace("-478.1 148.2 13.2 0 0.25 2.94", "-526.5 161 3.05 0 0.435 2.96")
            save("sim/" + name, text)
    print(DEST)


if __name__ == "__main__":
    main()
