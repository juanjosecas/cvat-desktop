// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';
import Button from 'antd/lib/button';
import Progress from 'antd/lib/progress';
import Text from 'antd/lib/typography/Text';

import { CreationProgress } from './dataset-actions';

interface Props {
    progress: CreationProgress;
    cancelling: boolean;
    onCancel: () => void;
}

function CreationProgressView({ progress, cancelling, onCancel }: Readonly<Props>): JSX.Element {
    const {
        current, total, message, fraction,
    } = progress;

    return (
        <div className='cvat-desktop-creation-progress'>
            <Progress percent={Math.floor(fraction * 100)} status='active' />
            <Text>
                {cancelling ? 'Cancelling and removing what was created' : message}
            </Text>
            {total > 1 && <Text type='secondary'>{`Part ${current} of ${total}`}</Text>}
            <Button onClick={onCancel} loading={cancelling}>Cancel</Button>
        </div>
    );
}

export default React.memo(CreationProgressView);
