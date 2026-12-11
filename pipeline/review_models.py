"""Model IDs and compatibility for the Ada review worker."""

VIDEO_DETECTORS = {
    "yolov8m": "YOLOv8m",
    "yolov8s": "YOLOv8s",
    "yolov8n": "YOLOv8n",
    "yolov8x": "YOLOv8x",
}
ACTION_PROFILES = {
    "spot_yolov8m": ("yolov8m", ("yolo_v8m", "yolo_v8m_detections")),
    "spot_yolo": ("yolov8s", ("yolo_best", "yolo_best_detections")),
}
AUDIO_CHECKPOINTS = {
    "turbo": "large-v3-turbo.pt",
    "base": "base.pt",
    "small": "small.pt",
    "medium": "medium.pt",
    "large-v3": "large-v3.pt",
}
