// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import {
    useCallback, useEffect, useRef, useState,
} from 'react';
import { useDispatch } from 'react-redux';
import { useHistory } from 'react-router';

import { Job } from 'cvat-core-wrapper';
import { ThunkAction, ThunkDispatch } from 'utils/redux';
import { CreationProgress } from './dataset-actions';

type CreateAction = (
    options: { onProgress: (progress: CreationProgress) => void; signal: AbortSignal },
) => ThunkAction<Promise<Job>>;

interface DatasetCreation {
    /** null when nothing is being created */
    progress: CreationProgress | null;
    cancelling: boolean;
    error: string | null;
    start: (createAction: CreateAction) => Promise<void>;
    cancel: () => void;
}

const INITIAL_PROGRESS: CreationProgress = {
    current: 1, total: 1, message: 'Creating the project', fraction: 0,
};

/** Runs a creation action, then opens the job it returns. Leaving the page cancels the creation */
export function useDatasetCreation(): DatasetCreation {
    const dispatch = useDispatch<ThunkDispatch>();
    const history = useHistory();
    const controller = useRef<AbortController | null>(null);
    const [progress, setProgress] = useState<CreationProgress | null>(null);
    const [cancelling, setCancelling] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const creating = progress !== null;

    useEffect(() => () => controller.current?.abort(), []);

    useEffect(() => {
        if (!creating) {
            return undefined;
        }
        const preventUnload = (event: BeforeUnloadEvent): void => event.preventDefault();
        window.addEventListener('beforeunload', preventUnload);
        return () => window.removeEventListener('beforeunload', preventUnload);
    }, [creating]);

    const start = useCallback(async (createAction: CreateAction): Promise<void> => {
        controller.current = new AbortController();
        const { signal } = controller.current;
        setError(null);
        setProgress(INITIAL_PROGRESS);

        try {
            const job = await dispatch(createAction({ onProgress: setProgress, signal }));
            history.push(`/tasks/${job.taskId}/jobs/${job.id}`);
        } catch (creationError) {
            if (!signal.aborted) {
                setError(creationError instanceof Error ? creationError.message : String(creationError));
            }
        } finally {
            setProgress(null);
            setCancelling(false);
        }
    }, []);

    const cancel = useCallback((): void => {
        setCancelling(true);
        controller.current?.abort();
    }, []);

    return {
        progress, cancelling, error, start, cancel,
    };
}
