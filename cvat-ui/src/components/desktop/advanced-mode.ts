// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import { useSyncExternalStore } from 'react';

const STORAGE_KEY = 'cvat.desktop.advancedMode';
const listeners = new Set<() => void>();

export function isAdvancedMode(): boolean {
    return localStorage.getItem(STORAGE_KEY) === 'true';
}

/** Chooses between the original CVAT navigation and the simplified one */
export function setAdvancedMode(enabled: boolean): void {
    localStorage.setItem(STORAGE_KEY, String(enabled));
    listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
}

export function useAdvancedMode(): boolean {
    return useSyncExternalStore(subscribe, isAdvancedMode);
}
