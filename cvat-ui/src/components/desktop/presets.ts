// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import type { AdvancedConfiguration } from 'components/create-task-page/advanced-configuration-form';
import {
    LabelType, MLModel, ModelKind, ObjectType, SerializedLabel, ShapeType,
} from 'cvat-core-wrapper';
import { ActiveControl, Workspace } from 'reducers';
import { createPersonSkeleton } from './pose-skeleton';

export enum PresetId {
    DETECTION = 'detection',
    INSTANCE_SEGMENTATION = 'instance_segmentation',
    SEMANTIC_SEGMENTATION = 'semantic_segmentation',
    CLASSIFICATION = 'classification',
    TRACKING = 'tracking',
    POSE = 'pose',
    SCIENTIFIC = 'scientific',
    CUSTOM = 'custom',
}

export interface AnnotationPreset {
    title: string;
    description: string;
    /** Used for labels that do not restrict the shape type. CVAT chooses when it is not set */
    shapeType?: ShapeType;
    /** CVAT annotates images with shapes and videos with tracks when it is not set */
    objectType?: ObjectType;
    workspace?: Workspace;
    /** Shown first in the sidebar, the other tools stay after them */
    recommendedControls: ActiveControl[];
    labels: SerializedLabel[];
    exportFormats: string[];
    /** Kinds of objects that a compatible detector returns */
    inferenceTypes: LabelType[];
    taskSettings: Partial<AdvancedConfiguration>;
    needsSequence?: boolean;
}

const OBJECT_LABEL: SerializedLabel = { name: 'object', type: LabelType.ANY, attributes: [] };

export const PRESETS: Record<PresetId, AnnotationPreset> = {
    [PresetId.DETECTION]: {
        title: 'Object Detection',
        description: 'Rectangles around objects',
        shapeType: ShapeType.RECTANGLE,
        recommendedControls: [ActiveControl.DRAW_RECTANGLE],
        labels: [OBJECT_LABEL],
        exportFormats: ['Ultralytics YOLO Detection 1.0', 'COCO 1.0', 'PASCAL VOC 1.1'],
        inferenceTypes: [LabelType.RECTANGLE],
        taskSettings: {},
    },
    [PresetId.INSTANCE_SEGMENTATION]: {
        title: 'Instance Segmentation',
        description: 'A polygon or mask for each object',
        shapeType: ShapeType.POLYGON,
        recommendedControls: [ActiveControl.DRAW_POLYGON, ActiveControl.DRAW_MASK],
        labels: [OBJECT_LABEL],
        exportFormats: ['COCO 1.0', 'Ultralytics YOLO Segmentation 1.0', 'Segmentation mask 1.1'],
        inferenceTypes: [LabelType.POLYGON, LabelType.MASK],
        taskSettings: {},
    },
    [PresetId.SEMANTIC_SEGMENTATION]: {
        title: 'Semantic Segmentation',
        description: 'Every pixel belongs to a class',
        shapeType: ShapeType.MASK,
        recommendedControls: [ActiveControl.DRAW_MASK, ActiveControl.DRAW_POLYGON],
        labels: [OBJECT_LABEL],
        exportFormats: ['Segmentation mask 1.1', 'CamVid 1.0', 'Cityscapes 1.0'],
        inferenceTypes: [LabelType.MASK, LabelType.POLYGON],
        taskSettings: {},
    },
    [PresetId.CLASSIFICATION]: {
        title: 'Image Classification',
        description: 'Tags for whole images',
        workspace: Workspace.TAGS,
        recommendedControls: [],
        labels: [],
        exportFormats: ['ImageNet 1.0', 'Ultralytics YOLO Classification 1.0'],
        inferenceTypes: [LabelType.TAG],
        taskSettings: {},
    },
    [PresetId.TRACKING]: {
        title: 'Object Tracking',
        description: 'Objects followed through the frames',
        shapeType: ShapeType.RECTANGLE,
        objectType: ObjectType.TRACK,
        recommendedControls: [ActiveControl.DRAW_RECTANGLE, ActiveControl.MERGE, ActiveControl.SPLIT],
        labels: [OBJECT_LABEL],
        exportFormats: ['MOT 1.1', 'CVAT for video 1.1', 'Ultralytics YOLO Detection Track 1.0'],
        inferenceTypes: [LabelType.RECTANGLE],
        taskSettings: {},
        needsSequence: true,
    },
    [PresetId.POSE]: {
        title: 'Pose Estimation',
        description: 'Skeletons with named keypoints',
        recommendedControls: [ActiveControl.DRAW_SKELETON, ActiveControl.DRAW_POINTS],
        // CVAT hides the other tools when all labels are skeletons
        labels: [createPersonSkeleton(), OBJECT_LABEL],
        exportFormats: ['COCO Keypoints 1.0', 'Ultralytics YOLO Pose 1.0'],
        inferenceTypes: [LabelType.SKELETON],
        taskSettings: {},
    },
    [PresetId.SCIENTIFIC]: {
        title: 'Scientific Imaging',
        description: 'Points, lines, polygons and masks at the best image quality',
        shapeType: ShapeType.POINTS,
        recommendedControls: [
            ActiveControl.DRAW_POINTS, ActiveControl.DRAW_POLYLINE, ActiveControl.DRAW_POLYGON, ActiveControl.DRAW_MASK,
        ],
        labels: [OBJECT_LABEL],
        exportFormats: ['CVAT for images 1.1', 'Datumaro 1.0', 'COCO 1.0'],
        inferenceTypes: [LabelType.POINTS, LabelType.POLYGON, LabelType.MASK],
        taskSettings: { imageQuality: 100 },
    },
    [PresetId.CUSTOM]: {
        title: 'Custom',
        description: 'All tools in the usual order',
        recommendedControls: [],
        labels: [],
        exportFormats: [],
        inferenceTypes: [],
        taskSettings: {},
    },
};

const STORAGE_KEY = 'cvat.desktop.projectPresets';

function readProjectPresets(): Record<string, PresetId> {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}');
}

export function getProjectPresetId(projectId: number | null): PresetId {
    const presetId = projectId === null ? undefined : readProjectPresets()[projectId];
    return presetId && presetId in PRESETS ? presetId : PresetId.CUSTOM;
}

export function getProjectPreset(projectId: number | null): AnnotationPreset {
    return PRESETS[getProjectPresetId(projectId)];
}

export function setProjectPreset(projectId: number, presetId: PresetId): void {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...readProjectPresets(), [projectId]: presetId }));
}

export function isModelCompatible(preset: AnnotationPreset, model: MLModel): boolean {
    return model.kind === ModelKind.DETECTOR && (
        !preset.inferenceTypes.length ||
        model.returnType === LabelType.ANY ||
        preset.inferenceTypes.includes(model.returnType)
    );
}
