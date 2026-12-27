// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import { useEffect, useRef, useState } from 'react';

import { OperationError, OperationProgress, runOperation } from './interchange';

export interface Operation<Result> {
    /** Set while the operation is running */
    progress: OperationProgress | null;
    result: Result | null;
    error: OperationError | null;
    run: (params: object) => Promise<void>;
    cancel: () => void;
    reset: () => void;
}

/** State of an operation. Starting it again, or leaving the page, cancels the previous run. */
export function useOperation<Result>(name: Parameters<typeof runOperation>[0]): Operation<Result> {
    const [progress, setProgress] = useState<OperationProgress | null>(null);
    const [result, setResult] = useState<Result | null>(null);
    const [error, setError] = useState<OperationError | null>(null);
    const controllerRef = useRef<AbortController | null>(null);

    const reset = (): void => {
        controllerRef.current?.abort();
        controllerRef.current = null;
        setProgress(null);
        setResult(null);
        setError(null);
    };

    useEffect(() => () => controllerRef.current?.abort(), []);

    const run = async (params: object): Promise<void> => {
        reset();
        const controller = new AbortController();
        controllerRef.current = controller;
        const isCurrent = (): boolean => controllerRef.current === controller;
        setProgress({ message: 'Starting', progress: 0 });
        try {
            const received = await runOperation<Result>(name, params, (value) => {
                if (isCurrent()) {
                    setProgress(value);
                }
            }, controller.signal);
            if (isCurrent()) {
                setResult(received);
            }
        } catch (exception) {
            if (isCurrent()) {
                setError(exception instanceof OperationError ? exception : new OperationError(String(exception)));
            }
        } finally {
            if (isCurrent()) {
                setProgress(null);
            }
        }
    };

    return {
        progress, result, error, run, cancel: () => controllerRef.current?.abort(), reset,
    };
}
