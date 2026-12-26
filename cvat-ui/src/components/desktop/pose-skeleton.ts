// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import { LabelType, SerializedLabel } from 'cvat-core-wrapper';

/** COCO keypoints with their positions in the 100x100 skeleton template */
const KEYPOINTS: [string, number, number][] = [
    ['nose', 50, 10],
    ['left_eye', 53, 7],
    ['right_eye', 47, 7],
    ['left_ear', 57, 9],
    ['right_ear', 43, 9],
    ['left_shoulder', 62, 24],
    ['right_shoulder', 38, 24],
    ['left_elbow', 69, 38],
    ['right_elbow', 31, 38],
    ['left_wrist', 73, 51],
    ['right_wrist', 27, 51],
    ['left_hip', 57, 53],
    ['right_hip', 43, 53],
    ['left_knee', 59, 73],
    ['right_knee', 41, 73],
    ['left_ankle', 60, 93],
    ['right_ankle', 40, 93],
];

/** Pairs of one-based keypoint numbers */
const EDGES = [
    [16, 14], [14, 12], [17, 15], [15, 13], [12, 13], [6, 12], [7, 13], [6, 7], [6, 8], [7, 9], [8, 10],
    [9, 11], [2, 3], [1, 2], [1, 3], [2, 4], [3, 5], [4, 6], [5, 7],
];

function createSVG(): string {
    const edges = EDGES.map(([from, to]) => {
        const [, x1, y1] = KEYPOINTS[from - 1];
        const [, x2, y2] = KEYPOINTS[to - 1];
        return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="black" data-type="edge" ` +
            `data-node-from="${from}" stroke-width="0.5" data-node-to="${to}"></line>`;
    });
    const nodes = KEYPOINTS.map(([name, x, y], idx) => (
        `<circle r="1.5" stroke="black" fill="#b3b3b3" cx="${x}" cy="${y}" stroke-width="0.1" ` +
        `data-type="element node" data-element-id="${idx + 1}" data-node-id="${idx + 1}" ` +
        `data-label-name="${name}"></circle>`
    ));
    return [...edges, ...nodes].join('');
}

export function createPersonSkeleton(): SerializedLabel {
    return {
        name: 'person',
        type: LabelType.SKELETON,
        attributes: [],
        svg: createSVG(),
        sublabels: KEYPOINTS.map(([name]) => ({ name, type: LabelType.POINTS, attributes: [] })),
    };
}
