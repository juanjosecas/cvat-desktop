// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import { deleteProjectAsync, createProjectAsync } from 'actions/projects-actions';
import { createTaskAsync, deleteTaskAsync } from 'actions/tasks-actions';
import { FrameSelectionMethod } from 'components/create-job-page/job-form';
import {
    AdvancedConfiguration, CV_ADVANCED_CONFIGURATION_SECTIONS, getAdvancedConfigurationInitialValues,
} from 'components/create-task-page/advanced-configuration-form';
import { CreateTaskData } from 'components/create-task-page/create-task-content';
import { ValidationMode } from 'components/create-task-page/quality-configuration-form';
import { LabelOptColor } from 'components/labels-editor/common';
import {
    Job, JobType, Project, Task,
} from 'cvat-core-wrapper';
import { ThunkAction } from 'utils/redux';
import { makeFileNamesUnique, SelectedMedia } from './media';
import { PresetId, setProjectPreset } from './presets';

export interface CreationProgress {
    /** One-based number of the media group being created */
    current: number;
    total: number;
    message: string;
    fraction: number;
}

interface CreationOptions {
    advanced?: Partial<AdvancedConfiguration>;
    onProgress: (progress: CreationProgress) => void;
    signal: AbortSignal;
}

interface MediaGroup {
    name: string;
    files: File[];
}

/** A task holds either images or one video */
function splitMedia(projectName: string, media: SelectedMedia): MediaGroup[] {
    const images = media.images.length ? [{ name: projectName, files: makeFileNamesUnique(media.images) }] : [];
    return [...images, ...media.videos.map((file) => ({ name: file.name, files: [file] }))];
}

function getTaskData(projectId: number, group: MediaGroup, advanced?: Partial<AdvancedConfiguration>): CreateTaskData {
    return {
        projectId,
        basic: { name: group.name },
        subset: '',
        advanced: {
            ...getAdvancedConfigurationInitialValues(CV_ADVANCED_CONFIGURATION_SECTIONS),
            ...advanced,
        },
        quality: {
            validationMode: ValidationMode.NONE,
            validationFramesPercent: 0,
            validationFramesPerJobPercent: 0,
            frameSelectionMethod: FrameSelectionMethod.RANDOM,
        },
        labels: [],
        files: {
            local: group.files, share: [], remote: [], cloudStorage: [],
        },
        activeFileManagerTab: 'local',
        cloudStorageId: null,
    };
}

/** Creates tasks for the media in an existing project, returns the first job to annotate */
export function addMediaAsync(
    project: Project, media: SelectedMedia, options: CreationOptions,
): ThunkAction<Promise<Job>> {
    return async (dispatch): Promise<Job> => {
        const { advanced, onProgress, signal } = options;
        const groups = splitMedia(project.name, media);
        const tasks: Task[] = [];

        try {
            for (const [idx, group] of groups.entries()) {
                signal.throwIfAborted();
                const reportProgress = (message: string, fraction = 0): void => onProgress({
                    current: idx + 1, total: groups.length, message, fraction,
                });
                tasks.push(await dispatch(
                    createTaskAsync(getTaskData(project.id, group, advanced), reportProgress, signal),
                ));
            }
            signal.throwIfAborted();

            const [firstJob] = tasks
                .flatMap((task) => task.jobs)
                .filter((job) => job.type === JobType.ANNOTATION);
            if (!firstJob) {
                throw new Error('The server has not created any annotation jobs');
            }
            return firstJob;
        } catch (error) {
            await Promise.all(tasks.map((task) => dispatch(deleteTaskAsync(task))));
            throw error;
        }
    };
}

/** Creates a project with the media, returns the first job to annotate. Leaves nothing behind on failure */
export function createDatasetAsync(
    name: string, labels: LabelOptColor[], media: SelectedMedia, options: CreationOptions & { presetId?: PresetId },
): ThunkAction<Promise<Job>> {
    return async (dispatch): Promise<Job> => {
        const project = await dispatch(createProjectAsync({ name, labels }));
        try {
            const job = await dispatch(addMediaAsync(project, media, options));
            if (options.presetId) {
                setProjectPreset(project.id, options.presetId);
            }
            return job;
        } catch (error) {
            await dispatch(deleteProjectAsync(project));
            throw error;
        }
    };
}
