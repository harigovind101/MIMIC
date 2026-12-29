
import cv2
from pathlib import Path
from ultralytics import YOLO
from auto_select_foley import select_foley

print("Loading YOLO model...")

model = YOLO("yolov8n.pt")

frames_folder = Path("extracted_frames")
output_folder = Path("detected_frames")
output_folder.mkdir(exist_ok=True)

frames = sorted(
    frames_folder.glob("*.jpg"),
    key=lambda path: int(path.stem.split("_")[1])
)

if not frames:
    print("No extracted frames found!")
    exit()

# Store unique detected objects
detected_objects = set()

for frame_path in frames:
    print(f"\nAnalysing: {frame_path.name}")

    results = model.predict(
        source=str(frame_path),
        imgsz=640,
        conf=0.25,
        device=0,
        verbose=False
    )

    for result in results:
        if result.boxes is not None:
            for box in result.boxes:
                class_id = int(box.cls[0])
                confidence = float(box.conf[0])
                object_name = model.names[class_id]

                detected_objects.add(object_name.lower())

                print(
                    f"Detected: {object_name} "
                    f"| Confidence: {confidence:.2f}"
                )

        annotated_frame = result.plot()
        output_path = output_folder / frame_path.name
        cv2.imwrite(str(output_path), annotated_frame)

print("\nYOLO detection completed!")

print("\nObjects detected:")
print(detected_objects)

print("\nMIMIC is selecting Foley sounds...")

selected_sounds = select_foley(detected_objects)

print("\nAutomatic Foley selection completed!")

for sound in selected_sounds:
    print("Selected:", sound)
