// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import './styles.scss';
import React, { useEffect, useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { useHistory } from 'react-router';
import Button from 'antd/lib/button';
import Input from 'antd/lib/input';
import Spin from 'antd/lib/spin';
import Text from 'antd/lib/typography/Text';
import Title from 'antd/lib/typography/Title';

import { importActions } from 'actions/import-actions';
import { createProjectAsync, deleteProjectAsync } from 'actions/projects-actions';
import { getCore, Project } from 'cvat-core-wrapper';
import { CombinedState } from 'reducers';
import { ThunkDispatch } from 'utils/redux';

const core = getCore();

function ImportDatasetPage(): JSX.Element {
    const dispatch = useDispatch<ThunkDispatch>();
    const history = useHistory();
    const [name, setName] = useState('');
    const [project, setProject] = useState<Project | null>(null);
    const { modalInstance, uploadState } = useSelector((state: CombinedState) => state.import.projects.dataset);
    const importing = project !== null && uploadState.id === project.id;
    const finished = project !== null && modalInstance === null && !importing;

    const onImport = async (): Promise<void> => {
        const createdProject = await dispatch(createProjectAsync({ name: name.trim(), labels: [] }));
        dispatch(importActions.openImportDatasetModal(createdProject));
        setProject(createdProject);
    };

    useEffect(() => {
        if (!finished) {
            return;
        }

        // The dialog was closed without importing, or the import has ended
        (async () => {
            const tasks = await core.tasks.get({ projectId: project.id });
            if (tasks.count) {
                history.push('/open-project');
            } else {
                await dispatch(deleteProjectAsync(project));
                setProject(null);
            }
        })();
    }, [finished]);

    return (
        <div className='cvat-desktop-page cvat-desktop-import-page'>
            <Title level={3}>Import a dataset</Title>
            <div>
                <Title level={5}>Annotated dataset</Title>
                <Text>COCO, YOLO, Pascal VOC, Datumaro and other formats. The archive must include the media.</Text>
                <div className='cvat-desktop-import-dataset-form'>
                    <Input
                        placeholder='Name of the new project'
                        value={name}
                        disabled={project !== null}
                        onChange={(event) => setName(event.target.value)}
                    />
                    <Button type='primary' disabled={!name.trim() || project !== null} onClick={onImport}>
                        Select dataset
                    </Button>
                </div>
                {importing && (
                    <Text>
                        <Spin size='small' />
                        {` ${uploadState.status} ${uploadState.progress ?? 0}%`}
                    </Text>
                )}
            </div>
            <div>
                <Title level={5}>CVAT project backup</Title>
                <Text>Restores a project exported from CVAT with its media, labels and annotations.</Text>
                <div className='cvat-desktop-import-dataset-form'>
                    <Button onClick={() => dispatch(importActions.openImportBackupModal('project'))}>
                        Select backup
                    </Button>
                </div>
            </div>
        </div>
    );
}

export default React.memo(ImportDatasetPage);
