
from pathlib import Path
import random

sound_library = Path("sound_library")

# YOLO object names and their Foley categories
sound_mapping = {
    "person": "footsteps",
    "car": "vehicles",
    "bus": "vehicles",
    "truck": "vehicles",
    "motorcycle": "vehicles",
    "door": "doors"
}

def select_foley(detected_objects):
    selected_sounds = []

    for object_name in detected_objects:
        category = sound_mapping.get(object_name.lower())

        if category:
            folder = sound_library / category
            audio_files = list(folder.glob("*.mp3")) + list(folder.glob("*.wav"))

            if audio_files:
                chosen_audio = random.choice(audio_files)
                selected_sounds.append(chosen_audio)
                print(f"{object_name} -> {chosen_audio.name}")
            else:
                print(f"No audio files found in {category}")

    return selected_sounds


if __name__ == "__main__":
    detected_objects = ["person", "car", "door"]

    sounds = select_foley(detected_objects)

    print("\nSelected Foley sounds:")
    for sound in sounds:
        print(sound)
