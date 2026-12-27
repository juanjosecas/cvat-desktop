# Dataset format compatibility

## 2D formats

The tables are generated from `cvat/apps/dataset_manager/formats/capabilities.py`, which is also
the source of the loss warnings in the application. `test_interchange.py` exports each kind of annotation
to each format, imports it back, and compares the result with the table. After changing the capabilities,
update the tables with `cvat-desktop/interchange.sh list --markdown`.

- **yes**: the geometry and the class are the same after exporting and importing.
- **Another kind**, like "mask": the annotation is converted to it.
- **Empty**: the annotations are not exported, or the property is lost. The application warns about it.
- **Instances**: objects of the same class stay separate.
- **Package**: the format is disabled if this optional Python package is not installed.
  They are listed in `cvat-desktop/requirements-formats.txt`.

"CVAT for video" is only tested with boxes and tracks, by `apps/desktop/tests/test_interchange_api.py`.

| Format                                       | Tag | Box  | Rotated box | Ellipse | Polygon | Polyline | Points | Mask    | Skeleton |
| -------------------------------------------- | --- | ---- | ----------- | ------- | ------- | -------- | ------ | ------- | -------- |
| CVAT for images 1.1[^1]                      | yes | yes  | yes         | yes     | yes     | yes      | yes    | yes     | yes      |
| CVAT for video 1.1[^2]                       |     | yes  | yes         | yes     | yes     | yes      | yes    | yes     | yes      |
| Datumaro 1.0                                 | yes | yes  | yes         | yes     | yes     | yes      | yes    | yes     | yes      |
| COCO 1.0[^4]                                 |     | yes  | yes         | mask    | yes     |          |        | yes     |          |
| COCO Keypoints 1.0                           |     |      |             |         |         |          |        |         | yes      |
| COCO Panoptic 1.0[^6]                        |     | mask | mask        | mask    | mask    |          |        | yes     |          |
| PASCAL VOC 1.1[^7]                           | yes | yes  | yes         | mask    |         |          |        | yes     |          |
| LabelMe 3.0[^8]                              |     | yes  | yes         | mask    | yes     |          |        | yes     |          |
| LabelMe JSON 1.0                             | yes | yes  | polygon     | polygon | yes     | yes      | yes    | yes     |          |
| Label Studio JSON 1.0                        | yes | yes  | yes         | yes     | yes     |          | yes    | yes     |          |
| VGG Image Annotator 1.0[^11]                 | yes | yes  | polygon     | yes     | yes     | yes      | yes    | polygon |          |
| Supervisely 1.0[^12]                         | yes | yes  | polygon     | polygon | yes     | yes      | yes    | yes     |          |
| Open Images V6 1.0[^13]                      | yes | yes  | mask        | mask    | mask    |          |        | yes     |          |
| TFRecord 1.0                                 |     | yes  | box         | box     | box     |          |        | box     |          |
| FiftyOne Image Detection 1.0                 |     | yes  | box         | box     | box     |          |        | box     |          |
| YOLO 1.1                                     |     | yes  |             |         |         |          |        |         |          |
| Ultralytics YOLO Detection 1.0               |     | yes  |             |         |         |          |        |         |          |
| Ultralytics YOLO Detection Track 1.0         |     | yes  |             |         |         |          |        |         |          |
| Ultralytics YOLO Segmentation 1.0[^19]       |     |      |             | polygon | yes     |          |        | polygon |          |
| Ultralytics YOLO Oriented Bounding Boxes 1.0 |     | yes  | yes         |         |         |          |        |         |          |
| Ultralytics YOLO Pose 1.0                    |     |      |             |         |         |          |        |         | yes      |
| Ultralytics YOLO Classification 1.0          | yes |      |             |         |         |          |        |         |          |
| MOT 1.1[^23]                                 |     | yes  | box         |         |         |          |        |         |          |
| MOTS PNG 1.0[^24]                            |     | mask | mask        | mask    | mask    |          |        | yes     |          |
| KITTI 1.0                                    |     | yes  | mask        | mask    | mask    |          |        | yes     |          |
| BDD100K 1.0                                  |     | yes  | polygon     | polygon | yes     | yes      |        | yes     |          |
| Frame JSON 1.0                               | yes | yes  | yes         | yes     | yes     | yes      | yes    | yes     | yes      |
| CSV Table 1.0                                | yes | yes  | yes         | yes     | yes     | yes      | yes    | yes     | yes      |
| TSV Table 1.0                                | yes | yes  | yes         | yes     | yes     | yes      | yes    | yes     | yes      |
| Parquet Table 1.0                            | yes | yes  | yes         | yes     | yes     | yes      | yes    | yes     | yes      |
| Segmentation mask 1.1[^31]                   |     | mask | mask        | mask    | mask    |          |        | yes     |          |
| Binary PNG Masks 1.0                         |     | mask | mask        | mask    | mask    |          |        | yes     |          |
| Indexed PNG Masks 1.0[^33]                   |     | mask | mask        | mask    | mask    |          |        | yes     |          |
| CamVid 1.0[^34]                              |     | mask | mask        | mask    | mask    |          |        | yes     |          |
| Cityscapes 1.0[^35]                          |     | mask | mask        | mask    | mask    |          |        | yes     |          |
| Instance PNG Masks 1.0                       | yes | mask | mask        | mask    | mask    | yes      | yes    | yes     | yes      |
| Instance TIFF Masks 1.0                      | yes | mask | mask        | mask    | mask    | yes      | yes    | yes     | yes      |
| OME-TIFF Masks 1.0                           | yes | mask | mask        | mask    | mask    | yes      | yes    | yes     | yes      |
| NumPy Masks 1.0                              | yes | mask | mask        | mask    | mask    | yes      | yes    | yes     | yes      |
| HDF5 Annotations 1.0                         | yes | mask | mask        | mask    | mask    | yes      | yes    | yes     | yes      |
| Zarr Annotations 1.0                         | yes | mask | mask        | mask    | mask    | yes      | yes    | yes     | yes      |
| ImageJ ROI 1.0                               |     | yes  | yes         | yes     | yes     | yes      | yes    | yes     |          |
| QuPath GeoJSON 1.0[^43]                      |     | yes  | yes         | yes     | yes     | yes      | yes    | yes     |          |
| napari Layers 1.0                            |     | yes  | yes         | yes     | yes     | yes      | yes    | yes     |          |
| ImageNet 1.0                                 | yes |      |             |         |         |          |        |         |          |
| LFW 1.0[^46]                                 | yes |      |             |         |         |          |        |         |          |
| Market-1501 1.0[^47]                         | yes |      |             |         |         |          |        |         |          |
| VGGFace2 1.0[^48]                            | yes | yes  | box         |         |         |          | tag    |         |          |
| WiderFace 1.0[^49]                           | yes | yes  | box         |         |         |          |        |         |          |
| ICDAR Localization 1.0[^50]                  |     | yes  | box         |         | yes     |          |        |         |          |
| ICDAR Recognition 1.0[^51]                   | yes | tag  | tag         | tag     | tag     | tag      | tag    | tag     | tag      |
| ICDAR Segmentation 1.0[^52]                  |     | mask | mask        | mask    | mask    |          |        | yes     |          |

| Format                                       | Import                            | Attributes | Tracks | Groups | Z order | Occluded | Instances | Package  |
| -------------------------------------------- | --------------------------------- | ---------- | ------ | ------ | ------- | -------- | --------- | -------- |
| CVAT for images 1.1                          | as CVAT 1.1                       | yes        |        | yes    | yes     | yes      | yes       |          |
| CVAT for video 1.1                           | as CVAT 1.1                       | yes        | yes    | yes    | yes     | yes      | yes       |          |
| Datumaro 1.0                                 | yes                               | yes        | yes    | yes    | yes     | yes      | yes       |          |
| COCO 1.0                                     | yes                               | yes        | yes    |        |         | yes      | yes       |          |
| COCO Keypoints 1.0                           | yes                               | yes        | yes    |        |         | yes      | yes       |          |
| COCO Panoptic 1.0                            | yes                               |            |        |        |         |          | yes       |          |
| PASCAL VOC 1.1                               | yes                               | yes        | yes    |        |         | yes      | yes       |          |
| LabelMe 3.0                                  | yes                               | yes        | yes    | yes    |         | yes      | yes       |          |
| LabelMe JSON 1.0                             | yes                               | yes        | yes    | yes    | yes     | yes      | yes       |          |
| Label Studio JSON 1.0                        | yes                               | yes        | yes    | yes    | yes     | yes      | yes       |          |
| VGG Image Annotator 1.0                      | yes                               | yes        |        |        |         |          | yes       |          |
| Supervisely 1.0                              | yes                               | yes        |        |        |         |          | yes       |          |
| Open Images V6 1.0                           | yes                               |            |        |        |         | yes      | yes       |          |
| TFRecord 1.0                                 | yes                               |            |        |        |         |          | yes       |          |
| FiftyOne Image Detection 1.0                 | yes                               | yes        | yes    |        |         | yes      | yes       |          |
| YOLO 1.1                                     | yes                               |            |        |        |         |          | yes       |          |
| Ultralytics YOLO Detection 1.0               | yes                               |            |        |        |         |          | yes       |          |
| Ultralytics YOLO Detection Track 1.0         | as Ultralytics YOLO Detection 1.0 |            | yes    |        |         |          | yes       |          |
| Ultralytics YOLO Segmentation 1.0            | yes                               |            |        |        |         |          | yes       |          |
| Ultralytics YOLO Oriented Bounding Boxes 1.0 | yes                               |            |        |        |         |          | yes       |          |
| Ultralytics YOLO Pose 1.0                    | yes                               |            |        |        |         |          | yes       |          |
| Ultralytics YOLO Classification 1.0          | yes                               |            |        |        |         |          | yes       |          |
| MOT 1.1                                      | yes                               |            | yes    |        |         | yes      | yes       |          |
| MOTS PNG 1.0                                 | yes                               |            | yes    |        |         |          | yes       |          |
| KITTI 1.0                                    | yes                               |            |        |        |         | yes      | yes       |          |
| BDD100K 1.0                                  | yes                               | yes        | yes    |        |         | yes      | yes       |          |
| Frame JSON 1.0                               | yes                               | yes        | yes    | yes    | yes     | yes      | yes       |          |
| CSV Table 1.0                                | yes                               | yes        | yes    | yes    | yes     | yes      | yes       |          |
| TSV Table 1.0                                | yes                               | yes        | yes    | yes    | yes     | yes      | yes       |          |
| Parquet Table 1.0                            | yes                               | yes        | yes    | yes    | yes     | yes      | yes       | pyarrow  |
| Segmentation mask 1.1                        | yes                               |            |        |        |         |          | yes       |          |
| Binary PNG Masks 1.0                         | yes                               |            |        |        |         |          | yes       |          |
| Indexed PNG Masks 1.0                        | yes                               |            |        |        |         |          |           |          |
| CamVid 1.0                                   | yes                               |            |        |        |         |          |           |          |
| Cityscapes 1.0                               | yes                               |            |        |        |         |          | yes       |          |
| Instance PNG Masks 1.0                       | yes                               | yes        | yes    | yes    | yes     | yes      | yes       |          |
| Instance TIFF Masks 1.0                      | yes                               | yes        | yes    | yes    | yes     | yes      | yes       | tifffile |
| OME-TIFF Masks 1.0                           | yes                               | yes        | yes    | yes    | yes     | yes      | yes       | tifffile |
| NumPy Masks 1.0                              | yes                               | yes        | yes    | yes    | yes     | yes      | yes       |          |
| HDF5 Annotations 1.0                         | yes                               | yes        | yes    | yes    | yes     | yes      | yes       | h5py     |
| Zarr Annotations 1.0                         | yes                               | yes        | yes    | yes    | yes     | yes      | yes       | zarr     |
| ImageJ ROI 1.0                               | yes                               | yes        | yes    | yes    | yes     | yes      | yes       | roifile  |
| QuPath GeoJSON 1.0                           | yes                               | yes        | yes    | yes    | yes     | yes      | yes       |          |
| napari Layers 1.0                            | yes                               |            |        |        |         |          | yes       | tifffile |
| ImageNet 1.0                                 | yes                               |            |        |        |         |          |           |          |
| LFW 1.0                                      | yes                               |            |        |        |         |          |           |          |
| Market-1501 1.0                              | yes                               |            |        |        |         |          |           |          |
| VGGFace2 1.0                                 | yes                               |            |        |        |         |          |           |          |
| WiderFace 1.0                                | yes                               |            |        |        |         | yes      | yes       |          |
| ICDAR Localization 1.0                       | yes                               |            |        |        |         |          | yes       |          |
| ICDAR Recognition 1.0                        | yes                               |            |        |        |         |          |           |          |
| ICDAR Segmentation 1.0                       | yes                               |            |        |        |         |          | yes       |          |

[^1]: Coordinates are rounded to 2 decimal places.
[^2]: Coordinates are rounded to 2 decimal places. Separate shapes become tracks with one frame.
[^4]: The shapes of a group are merged into one object. The rotation is only stored as an attribute, so other applications can ignore it.
[^6]: Where objects overlap, only the top one is kept.
[^7]: The rotation is only stored as an attribute, so other applications can ignore it.
[^8]: The rotation is only stored as an attribute, so other applications can ignore it.
[^11]: Holes in masks are filled, and each part of a mask becomes a polygon. Each point becomes a separate object.
[^12]: Each point becomes a separate object.
[^13]: The shapes of a group are merged into one object.
[^19]: Holes in masks are filled, and each part of a mask becomes a polygon.
[^23]: Tracks get new numbers. Rotated boxes are exported without the rotation. Convert the shapes to get enclosing boxes.
[^24]: Only the shapes of tracks are exported.
[^31]: The shapes of a group are merged into one object. Where objects overlap, only the class of the top one is kept.
[^33]: Where objects overlap, only the class of the top one is kept.
[^34]: Where objects overlap, only the class of the top one is kept.
[^35]: The shapes of a group are merged into one object. Where objects overlap, only the class of the top one is kept.
[^43]: QuPath shows ellipses as polygons.
[^46]: Only one tag per image is kept.
[^47]: Only the tags of the class "market-1501" with its specific attributes are exported.
[^48]: An image can only have one box. Only the points of facial landmarks are kept. Rotated boxes are exported without the rotation. Convert the shapes to get enclosing boxes.
[^49]: Rotated boxes are exported without the rotation. Convert the shapes to get enclosing boxes.
[^50]: The classes are replaced with "icdar". Of the attributes, only "text" is kept. Rotated boxes are exported without the rotation. Convert the shapes to get enclosing boxes.
[^51]: Only the attribute "text" of the annotations that have it is exported.
[^52]: The classes are replaced with "icdar". Objects need the attributes of the format.

## Implemented for the desktop application

The numbers in the names are the versions of the adapters. The archives contain `cvat_dataset.json`
with the class definitions and the image list. The importers also accept files without it.

| Format                       | Files                                                        | Read back without the manifest |
| ---------------------------- | ------------------------------------------------------------ | ------------------------------ |
| COCO Panoptic                | `annotations/panoptic_*.json` and PNG                        | not applicable, no manifest    |
| LabelMe JSON                 | one JSON per image                                           | handwritten file               |
| Label Studio JSON            | `annotations.json`, `labeling_config.xml`                    | own files                      |
| VGG Image Annotator          | VIA 2 project                                                | own files                      |
| Supervisely                  | a project of images                                          | own files                      |
| TFRecord                     | TensorFlow Object Detection API features, without TensorFlow | own files                      |
| FiftyOne Image Detection     | `FiftyOneImageDetectionDataset`                              | own files                      |
| BDD100K                      | one list of frames per subset                                | own files                      |
| Frame JSON                   | all frames with interpolated track positions                 | own files                      |
| CSV, TSV and Parquet Table   | one row per object and frame                                 | handwritten CSV with other column names |
| Binary, Indexed, Instance PNG Masks | PNG, and JSON for the properties of instances         | own files                      |
| Instance TIFF, OME-TIFF Masks | 16-bit or 32-bit TIFF                                       | label image made by `tifffile` |
| NumPy Masks                  | NPZ, also reads NPY                                          | own files                      |
| HDF5, Zarr Annotations       | arrays of instance numbers                                   | own files                      |
| ImageJ ROI                   | ROI and ROI ZIP                                              | ROI made by `roifile`          |
| QuPath GeoJSON               | one feature collection per image                             | handwritten file               |
| napari Layers                | shape and point CSV, label TIFF                              | own files                      |

None of these files were opened in the applications they are meant for.

## Other existing formats

| Format                                                      | Status                                                      |
| ----------------------------------------------------------- | ----------------------------------------------------------- |
| CVAT task backup                                            | Existing, tested round trip in the desktop runtime          |
| CVAT project backup                                         | Existing, not tested in the desktop runtime                 |
| Datumaro 3D, Kitti Raw, Sly Point Cloud                     | Existing, only on the original pages, not tested in the desktop runtime |
| Generic TSV (audio)                                         | Existing, only on the original pages, not tested in the desktop runtime |
| CVAT Desktop portable project                               | Planned                                                     |

## Limitations

- CVAT does not store timestamps, pixel sizes, physical units or image axes, so they cannot be exported.
  They are ignored when a file with them is imported, without a warning.
- Export of tracks writes the position in every frame, except for "CVAT for video", which has keyframes.
- "CVAT for video" cannot be written by the file converter, only from a project or a task.
- Cuboids are only exported by the CVAT formats, and not in combination with filters or a split.
- Mask formats without a manifest: binary masks are detected as instance masks. Choose the format by hand.
- ICDAR Recognition, Market-1501 and MOTS are not covered by the detection tests.
- Annotations of a video cannot be imported to a project as a video, the frames have to be in the dataset.
