
import subprocess
from pathlib import Path

# Input video
video = Path("uploads/7ca0579337c64786976e5056c8c607da.mp4")

# Automatically selected Foley sound
selected_sound = Path("sound_library/objects/sfxmint-soccer-ball-kick-03.wav")

# Output video
output = Path("mimic_final_output.mp4")

if not video.exists():
    print("Video not found!")
    exit()

if not selected_sound.exists():
    print("Selected Foley sound not found!")
    exit()

print("MIMIC is adding the selected Foley sound...")

command = [
    "ffmpeg",
    "-y",
    "-i", str(video),
    "-i", str(selected_sound),
    "-filter_complex",
    "[0:a]volume=1.0[original];"
    "[1:a]volume=0.7[foley];"
    "[original][foley]amix=inputs=2:duration=first:dropout_transition=2[mix]",
    "-map", "0:v:0",
    "-map", "[mix]",
    "-c:v", "copy",
    "-c:a", "aac",
    str(output)
]

subprocess.run(command, check=True)

print("\nSUCCESS! MIMIC created the final video!")
print("Output:", output.resolve())
