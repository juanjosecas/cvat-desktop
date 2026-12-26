// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import './styles.scss';
import React, { useEffect, useState } from 'react';
import { useHistory, useParams } from 'react-router';
import Alert from 'antd/lib/alert';
import Button from 'antd/lib/button';
import Spin from 'antd/lib/spin';
import Title from 'antd/lib/typography/Title';

import { getCore, Project } from 'cvat-core-wrapper';
import CreationProgressView from './creation-progress';
import { addMediaAsync } from './dataset-actions';
import { EMPTY_MEDIA, SelectedMedia } from './media';
import MediaPicker from './media-picker';
import { getProjectPreset } from './presets';
import { useDatasetCreation } from './use-dataset-creation';

const core = getCore();

function AddMediaPage(): JSX.Element {
    const { id } = useParams<{ id: string }>();
    const history = useHistory();
    const [project, setProject] = useState<Project | null>(null);
    const [loadingError, setLoadingError] = useState<string | null>(null);
    const [media, setMedia] = useState<SelectedMedia>(EMPTY_MEDIA);
    const {
        progress, cancelling, error, start, cancel,
    } = useDatasetCreation();

    useEffect(() => {
        core.projects.get({ id: +id })
            .then(([receivedProject]) => {
                if (receivedProject) {
                    setProject(receivedProject);
                } else {
                    setLoadingError('The project does not exist');
                }
            })
            .catch((reason) => setLoadingError(String(reason)));
    }, [id]);

    if (!project) {
        return (
            <div className='cvat-desktop-page'>
                {loadingError ? <Alert type='error' showIcon message={loadingError} /> : <Spin />}
            </div>
        );
    }

    return (
        <div className='cvat-desktop-page cvat-desktop-add-media-page'>
            <Title level={3}>{`Add media to ${project.name}`}</Title>
            {error && (
                <Alert
                    type='error'
                    showIcon
                    message='The media was not added. Your selection is kept, so you can change it and try again.'
                    description={error}
                />
            )}
            {progress ? (
                <CreationProgressView progress={progress} cancelling={cancelling} onCancel={cancel} />
            ) : (
                <>
                    <MediaPicker media={media} onChange={setMedia} />
                    <div className='cvat-desktop-wizard-buttons'>
                        <Button onClick={() => history.goBack()}>Back</Button>
                        <Button
                            type='primary'
                            disabled={!media.images.length && !media.videos.length}
                            onClick={() => start((options) => addMediaAsync(project, media, {
                                ...options, advanced: getProjectPreset(project.id).taskSettings,
                            }))}
                        >
                            Add and annotate
                        </Button>
                    </div>
                </>
            )}
        </div>
    );
}

export default React.memo(AddMediaPage);
