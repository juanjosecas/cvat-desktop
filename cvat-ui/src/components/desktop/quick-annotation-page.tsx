// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import './styles.scss';
import React, { useState } from 'react';
import dayjs from 'dayjs';
import Alert from 'antd/lib/alert';
import Button from 'antd/lib/button';
import Steps from 'antd/lib/steps';
import Title from 'antd/lib/typography/Title';

import { LabelOptColor } from 'components/labels-editor/common';
import LabelsEditor from 'components/labels-editor/labels-editor';
import { SerializedLabel } from 'cvat-core-wrapper';
import CreationProgressView from './creation-progress';
import { createDatasetAsync } from './dataset-actions';
import { EMPTY_MEDIA, SelectedMedia } from './media';
import MediaPicker from './media-picker';
import { useDatasetCreation } from './use-dataset-creation';

enum Step {
    MEDIA,
    LABELS,
    START,
}

function QuickAnnotationPage(): JSX.Element {
    const [step, setStep] = useState(Step.MEDIA);
    const [media, setMedia] = useState<SelectedMedia>(EMPTY_MEDIA);
    const [labels, setLabels] = useState<LabelOptColor[]>([]);
    const {
        progress, cancelling, error, start, cancel,
    } = useDatasetCreation();
    const hasMedia = !!(media.images.length || media.videos.length);

    const onStart = (): void => {
        const name = `Quick annotation ${dayjs().format('YYYY-MM-DD HH:mm')}`;
        start((options) => createDatasetAsync(name, labels, media, options));
    };

    let content = null;
    if (progress) {
        content = <CreationProgressView progress={progress} cancelling={cancelling} onCancel={cancel} />;
    } else if (step === Step.MEDIA) {
        content = (
            <>
                <MediaPicker media={media} onChange={setMedia} />
                <div className='cvat-desktop-wizard-buttons'>
                    <Button type='primary' disabled={!hasMedia} onClick={() => setStep(Step.LABELS)}>Next</Button>
                </div>
            </>
        );
    } else {
        content = (
            <>
                <LabelsEditor labels={labels as SerializedLabel[]} onSubmit={setLabels} />
                <div className='cvat-desktop-wizard-buttons'>
                    <Button onClick={() => setStep(Step.MEDIA)}>Back</Button>
                    <Button type='primary' disabled={!labels.length} onClick={onStart}>Start annotating</Button>
                </div>
            </>
        );
    }

    return (
        <div className='cvat-desktop-page cvat-quick-annotation-page'>
            <Title level={3}>Quick annotation</Title>
            <Steps
                size='small'
                current={progress ? Step.START : step}
                items={[{ title: 'Select media' }, { title: 'Define labels' }, { title: 'Start annotating' }]}
            />
            {error && (
                <Alert
                    type='error'
                    showIcon
                    message='The project was not created. Your selection is kept, so you can change it and try again.'
                    description={error}
                />
            )}
            {content}
        </div>
    );
}

export default React.memo(QuickAnnotationPage);
