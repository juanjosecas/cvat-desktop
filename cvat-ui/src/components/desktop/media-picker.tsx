// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React, { useRef, useState } from 'react';
import Alert from 'antd/lib/alert';
import Button from 'antd/lib/button';
import Space from 'antd/lib/space';
import Text from 'antd/lib/typography/Text';
import Upload, { RcFile } from 'antd/lib/upload';
import { FileImageOutlined, FolderOpenOutlined, InboxOutlined } from '@ant-design/icons';

import {
    addFiles, describeMedia, EMPTY_MEDIA, SelectedMedia,
} from './media';

const MAX_LISTED_FILES = 5;

interface Props {
    media: SelectedMedia;
    onChange: (media: SelectedMedia) => void;
}

function listNames(names: string[]): string {
    const rest = names.length - MAX_LISTED_FILES;
    return names.slice(0, MAX_LISTED_FILES).join(', ') + (rest > 0 ? ` and ${rest} more` : '');
}

function MediaPicker({ media, onChange }: Readonly<Props>): JSX.Element {
    const [unsupported, setUnsupported] = useState<string[]>([]);
    const pendingFiles = useRef<File[]>([]);
    const latestMedia = useRef(media);
    latestMedia.current = media;

    // The upload component reports files of a dropped folder one by one
    const onSelect = (file: RcFile): string => {
        if (!pendingFiles.current.length) {
            setTimeout(() => {
                const result = addFiles(latestMedia.current, pendingFiles.current);
                pendingFiles.current = [];
                // one dropped folder may come in several batches
                setUnsupported((names) => [...new Set([...names, ...result.unsupported])]);
                onChange(result.media);
            });
        }
        pendingFiles.current.push(file);
        return Upload.LIST_IGNORE;
    };

    const files = [...media.images, ...media.videos];
    const commonProps = { multiple: true, showUploadList: false, beforeUpload: onSelect };

    return (
        <div className='cvat-desktop-media-picker'>
            <Upload.Dragger {...commonProps} directory openFileDialogOnClick={false}>
                <p className='ant-upload-drag-icon'><InboxOutlined /></p>
                <p className='ant-upload-text'>Drag images, folders or videos here</p>
            </Upload.Dragger>
            <Space>
                <Upload {...commonProps} className='cvat-desktop-select-files' accept='image/*,video/*'>
                    <Button icon={<FileImageOutlined />}>Select files</Button>
                </Upload>
                <Upload {...commonProps} className='cvat-desktop-select-folder' directory>
                    <Button icon={<FolderOpenOutlined />}>Select folder</Button>
                </Upload>
                {!!files.length && (
                    <Button
                        type='link'
                        onClick={() => {
                            setUnsupported([]);
                            onChange(EMPTY_MEDIA);
                        }}
                    >
                        Clear selection
                    </Button>
                )}
            </Space>
            {!!files.length && (
                <div className='cvat-desktop-selected-media'>
                    <Text strong>{describeMedia(media.images.length, media.videos.length)}</Text>
                    <Text type='secondary'>{listNames(files.map((file) => file.name))}</Text>
                </div>
            )}
            {!!unsupported.length && (
                <Alert
                    type='warning'
                    showIcon
                    message={`Not images or videos, skipped: ${listNames(unsupported)}`}
                />
            )}
        </div>
    );
}

export default React.memo(MediaPicker);
