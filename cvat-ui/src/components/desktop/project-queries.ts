// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import {
    getCore, Job, JobState, JobType, Project, Task,
} from 'cvat-core-wrapper';
import { PaginatedResource } from 'cvat-core/src/core-types';

const core = getCore();
const TASKS_PAGE_SIZE = 100;

export interface ProjectSummary {
    imagesCount: number;
    videosCount: number;
    completedJobs: number;
    totalJobs: number;
}

export function getRecentProjects(
    page: number, pageSize: number, search?: string,
): Promise<PaginatedResource<Project>> {
    return core.projects.get({
        page, pageSize, sort: '-updated_date', ...(search ? { search } : {}),
    });
}

export async function getProjectSummary(projectId: number): Promise<ProjectSummary> {
    const tasks: Task[] = [];
    let count = 0;
    let page = 1;
    do {
        const received = await core.tasks.get({ projectId, page, pageSize: TASKS_PAGE_SIZE });
        tasks.push(...received);
        count = received.count;
        page++;
    } while (tasks.length < count);

    const videos = tasks.filter((task) => task.mode === 'interpolation');
    const sum = (values: number[]): number => values.reduce((acc, value) => acc + value, 0);
    return {
        imagesCount: sum(tasks.filter((task) => task.mode === 'annotation').map((task) => task.size)),
        videosCount: videos.length,
        completedJobs: sum(tasks.map((task) => task.progress.completedJobs)),
        totalJobs: sum(tasks.map((task) => task.progress.totalJobs)),
    };
}

async function getFirstJob(conditions: object[]): Promise<Job | null> {
    const [job] = await core.jobs.get({
        page: 1,
        sort: 'id',
        filter: JSON.stringify({ and: conditions }),
    });
    return job ?? null;
}

/** The first job that is not completed, or the first job when all of them are completed */
export async function getJobToContinue(projectId: number): Promise<Job | null> {
    const annotationJobs = [
        { '==': [{ var: 'project_id' }, projectId] },
        { '==': [{ var: 'type' }, JobType.ANNOTATION] },
    ];
    const notCompleted = { '!': { '==': [{ var: 'state' }, JobState.COMPLETED] } };
    return await getFirstJob([...annotationJobs, notCompleted]) ?? getFirstJob(annotationJobs);
}
