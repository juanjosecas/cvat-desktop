// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import Alert from 'antd/lib/alert';
import Button from 'antd/lib/button';
import Progress from 'antd/lib/progress';
import Text from 'antd/lib/typography/Text';

import {
    DatasetSummary, Issue, Kind, KIND_TITLES, OperationError, OperationProgress,
} from './interchange';

export function SummaryText({ summary }: Readonly<{ summary: DatasetSummary }>): JSX.Element {
    const kinds = (Object.entries(summary.kinds) as [Kind, number][])
        .map(([kind, count]) => `${KIND_TITLES[kind].toLowerCase()}: ${count}`);
    const parts = [
        `Images: ${summary.images}`,
        ...kinds,
        ...(summary.tracks ? [`tracks: ${summary.tracks}`] : []),
        ...(summary.unannotated_images ? [`images without annotations: ${summary.unannotated_images}`] : []),
    ];
    return <Text className='cvat-dataset-manager-summary'>{parts.join(', ')}</Text>;
}

export function IssueList({ issues }: Readonly<{ issues: Issue[] }>): JSX.Element {
    if (!issues.length) {
        return <Alert type='success' showIcon message='Nothing will be lost' />;
    }
    return (
        <Alert
            type='warning'
            showIcon
            className='cvat-dataset-manager-issues'
            message='The result will differ from the source'
            description={(
                <ul>
                    {issues.map(({ kind, message, count }) => (
                        <li key={`${kind}-${message}`}>{`${message} (${count})`}</li>
                    ))}
                </ul>
            )}
        />
    );
}

interface OperationStatusProps {
    progress: OperationProgress | null;
    error: OperationError | null;
    onCancel: () => void;
}

export function OperationStatus(props: Readonly<OperationStatusProps>): JSX.Element | null {
    const { progress, error, onCancel } = props;
    if (progress) {
        return (
            <div className='cvat-dataset-manager-progress'>
                <Text>{progress.message}</Text>
                <Progress percent={Math.round(progress.progress * 100)} />
                <Button onClick={onCancel}>Cancel</Button>
            </div>
        );
    }
    return error && (
        <>
            <Alert type='error' showIcon message={error.message} className='cvat-dataset-manager-error' />
            {error.issues.length > 0 && <IssueList issues={error.issues} />}
        </>
    );
}
