// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import { getCore } from 'cvat-core-wrapper';

const core = getCore();
const API_URL = '/api/desktop/interchange';
const POLLING_INTERVAL = 300; // ms, the server is local

export const KIND_TITLES = {
    tag: 'Tags',
    rectangle: 'Boxes',
    rotated_rectangle: 'Rotated boxes',
    ellipse: 'Ellipses',
    polygon: 'Polygons',
    polyline: 'Polylines',
    points: 'Points',
    mask: 'Masks',
    skeleton: 'Skeletons',
    cuboid: 'Cuboids',
};

export type Kind = keyof typeof KIND_TITLES;

export interface FormatInfo {
    name: string;
    import_format: string | null;
    enabled: boolean;
    package: string | null;
    /** What each kind of annotation becomes. The missing kinds are not exported. */
    kinds: Partial<Record<Kind, Kind>>;
    properties: string[];
    notes: string[];
}

export interface Issue {
    kind: 'dropped' | 'converted' | 'property' | 'invalid';
    message: string;
    count: number;
}

export interface DatasetSummary {
    images: number;
    images_with_media: number;
    unannotated_images: number;
    subsets: Record<string, number>;
    labels: Record<string, number>;
    kinds: Partial<Record<Kind, number>>;
    tracks: number;
}

export interface PreviewImage {
    name: string;
    subset: string;
    width: number;
    height: number;
    thumbnail: string | null;
    shapes: { type: Kind; label: string; rings: [number, number][][] }[];
}

export interface Inspection {
    detected_formats: string[];
    format: string | null;
    summary?: DatasetSummary;
    issues?: Issue[];
    preview?: PreviewImage[];
}

export interface OperationReport {
    format: string;
    summary: DatasetSummary;
    issues: Issue[];
    target?: string | null;
    project_id?: number;
    task_id?: number;
}

export interface PipelineOptions {
    label_mapping?: Record<string, string | null>;
    labels?: string[];
    kinds?: Kind[];
    subsets?: string[];
    images?: string[];
    first_frame?: number;
    last_frame?: number;
    skip_unannotated?: boolean;
    split?: Record<string, number>;
    seed?: number;
    convert_shapes?: boolean;
    pixel_centers?: boolean;
}

interface JobState<Result> {
    status: 'running' | 'finished' | 'failed';
    message: string;
    progress: number;
    result?: Result;
    error?: string;
    issues?: Issue[];
}

export interface OperationProgress {
    message: string;
    progress: number;
}

export class OperationError extends Error {
    constructor(message: string, public readonly issues: Issue[] = []) {
        super(message);
    }
}

async function request<Response>(path: string, method = 'GET', data?: object): Promise<Response> {
    const response = await core.server.request(`${API_URL}/${path}`, { method, data }) as { data: Response };
    return response.data;
}

export function getFormats(): Promise<FormatInfo[]> {
    return request('formats');
}

/** Runs an operation in the background worker. Aborting the signal cancels the operation. */
export async function runOperation<Result>(
    operation: 'inspect' | 'import' | 'export' | 'convert',
    params: object,
    onProgress: (progress: OperationProgress) => void,
    signal: AbortSignal,
): Promise<Result> {
    const { id } = await request<{ id: string }>('jobs', 'POST', { operation, ...params });
    let cancelled = false;
    for (;;) {
        if (signal.aborted && !cancelled) {
            cancelled = true;
            await request(`jobs/${id}`, 'DELETE');
        }
        const state = await request<JobState<Result>>(`jobs/${id}`);
        if (state.status === 'finished') {
            return state.result as Result;
        }
        if (state.status === 'failed') {
            throw new OperationError(state.error ?? 'Unknown error', state.issues);
        }
        onProgress(state);
        await new Promise((resolve) => { setTimeout(resolve, POLLING_INTERVAL); });
    }
}
