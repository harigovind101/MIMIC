import cv2
from pathlib import Path

def extract_frames(video_path):
    video = cv2.VideoCapture(str(video_path))

    if not video.isOpened():
        print("Error: Could not open video.")
        return

    output_folder = Path("extracted_frames")
    output_folder.mkdir(exist_ok=True)

    fps = video.get(cv2.CAP_PROP_FPS)
    total_frames = int(video.get(cv2.CAP_PROP_FRAME_COUNT))

    print("Video FPS:", fps)
    print("Total frames:", total_frames)

    frame_number = 0
    saved_count = 0

    while True:
        success, frame = video.read()

        if not success:
            break

        if fps > 0 and frame_number % max(1, int(fps * 2)) == 0:
            filename = output_folder / f"frame_{saved_count}.jpg"
            cv2.imwrite(str(filename), frame)
            print("Saved:", filename)
            saved_count += 1

        frame_number += 1

    video.release()

    print("Frame extraction completed!")
    print("Total frames saved:", saved_count)


if __name__ == "__main__":
    videos = list(Path("uploads").glob("*"))

    if videos:
        extract_frames(videos[0])
    else:
        print("No uploaded video found in uploads folder.")