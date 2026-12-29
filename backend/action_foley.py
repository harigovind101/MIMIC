
from pathlib import Path
import random

sound_library = Path("sound_library")

# Map recognized actions to Foley categories
action_mapping = {
    "walking": "footsteps",
    "walking the dog": "footsteps",
    "running": "footsteps",
    "jogging": "footsteps",

    "kicking soccer ball": "objects",
    "juggling soccer ball": "objects",
    "dribbling basketball": "objects",
    "bouncing ball": "objects",

    "opening door": "doors",
    "closing door": "doors",
}

def select_action_foley(action_name):

    action_name = action_name.lower()

    category = action_mapping.get(action_name)

    if category is None:
        print(f"No Foley mapping available for: {action_name}")
        return None

    folder = sound_library / category

    audio_files = (
        list(folder.glob("*.mp3")) +
        list(folder.glob("*.wav"))
    )

    if not audio_files:
        print(f"No audio files found in {category}!")
        return None

    selected_audio = random.choice(audio_files)

    print(f"Action: {action_name}")
    print(f"Foley category: {category}")
    print(f"Selected sound: {selected_audio.name}")

    return selected_audio


if __name__ == "__main__":

    test_actions = [
        "walking",
        "running",
        "kicking soccer ball",
        "opening door"
    ]

    for action in test_actions:
        print("\n--------------------")
        select_action_foley(action)
