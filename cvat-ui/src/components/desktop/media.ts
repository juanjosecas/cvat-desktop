// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import { getContentTypeRemoteFile, getFileContentType } from 'utils/files';

type MediaKind = 'image' | 'video';

export interface SelectedMedia {
    images: File[];
    videos: File[];
}

export const EMPTY_MEDIA: SelectedMedia = { images: [], videos: [] };

function getMediaKind(file: File): MediaKind | null {
    // The browser does not know the type of some formats, then it is empty
    const kind = file.type ? getFileContentType(file) : getContentTypeRemoteFile(file.name);
    return kind === 'image' || kind === 'video' ? kind : null;
}

function getRelativePath(file: File): string {
    return file.webkitRelativePath || file.name;
}

function getFileKey(file: File): string {
    return [getRelativePath(file), file.size, file.lastModified].join('|');
}

/** Adds files that are not selected yet, returns names of the files that can not be annotated */
export function addFiles(media: SelectedMedia, files: File[]): { media: SelectedMedia; unsupported: string[] } {
    const result = { images: [...media.images], videos: [...media.videos] };
    const keys = new Set([...media.images, ...media.videos].map(getFileKey));
    const unsupported: string[] = [];

    for (const file of files) {
        const kind = getMediaKind(file);
        if (kind === null) {
            unsupported.push(getRelativePath(file));
        } else if (!keys.has(getFileKey(file))) {
            keys.add(getFileKey(file));
            result[kind === 'image' ? 'images' : 'videos'].push(file);
        }
    }

    return { media: result, unsupported };
}

/**
 * The server stores files of a task by their base names, so files with the same name
 * from different folders would overwrite each other. Such files are renamed after their folders.
 */
export function makeFileNamesUnique(files: File[]): File[] {
    const count: Record<string, number> = {};
    files.forEach(({ name }) => { count[name] = (count[name] ?? 0) + 1; });
    const usedNames = new Set(Object.keys(count).filter((name) => count[name] === 1));

    return files.map((file) => {
        if (count[file.name] === 1) {
            return file;
        }

        const baseName = getRelativePath(file).replaceAll('/', '_');
        let name = baseName;
        for (let idx = 2; usedNames.has(name); idx++) {
            const extension = baseName.split('.').pop();
            name = `${baseName.slice(0, -`.${extension}`.length)}_${idx}.${extension}`;
        }
        usedNames.add(name);
        return new File([file], name, { type: file.type, lastModified: file.lastModified });
    });
}

export function describeMedia(imagesCount: number, videosCount: number): string {
    const describe = (count: number, name: string): string[] => (
        count ? [`${count} ${name}${count === 1 ? '' : 's'}`] : []
    );
    return [...describe(imagesCount, 'image'), ...describe(videosCount, 'video')].join(', ') || 'No media';
}
