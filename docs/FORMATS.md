# Dataset format compatibility

- **Verified**: tested in the desktop runtime, on the stated direction.
- **Existing**: the CVAT adapter is registered and enabled, but has not been tested in the desktop runtime.
- **Planned**: not implemented.

"Verified export" means that a valid archive was produced for a small task.
The geometry in the file was only compared for the CVAT round trip.

| Format                                                | Import   | Export   |
| ----------------------------------------------------- | -------- | -------- |
| CVAT XML for images 1.1                               | Verified round trip: rotated rectangle, polygon, points, mask | Verified |
| CVAT XML for video 1.1                                | Existing | Verified |
| CVAT task backup                                      | Verified round trip: video and track keyframes | Verified |
| CVAT project backup                                   | Existing | Existing |
| COCO 1.0, YOLO 1.1, PASCAL VOC 1.1, Datumaro 1.0      | Existing | Verified |
| Ultralytics YOLO Segmentation 1.0, MOT 1.1            | Existing | Verified |
| COCO Keypoints 1.0                                    | Existing | Existing |
| Ultralytics YOLO Detection, Pose, OBB, Classification | Existing | Existing |
| Ultralytics YOLO Detection Track 1.0                  | Unsupported | Existing |
| MOTS PNG, KITTI, Segmentation mask 1.1                | Existing | Existing |
| LabelMe 3.0 (XML), Open Images V6, Cityscapes, CamVid | Existing | Existing |
| ImageNet, LFW, VGGFace2, WiderFace, Market-1501       | Existing | Existing |
| ICDAR Localization, Recognition, Segmentation         | Existing | Existing |
| Datumaro 3D, Kitti Raw, Sly Point Cloud               | Existing | Existing |
| Generic TSV 1.0 (audio)                               | Existing | Existing |
| COCO Panoptic, LabelMe JSON, Label Studio JSON, VIA, Supervisely (2D), TFRecord, FiftyOne, BDD100K | Planned | Planned |
| Tracks as JSON, CSV and Parquet                       | Planned  | Planned  |
| TIFF, OME-TIFF, NPY/NPZ, HDF5 and Zarr masks          | Planned  | Planned  |
| ImageJ ROI, GeoJSON (QuPath), Napari, CSV/TSV and Parquet tables | Planned | Planned |
| CVAT Desktop portable project                         | Planned  | Planned  |
