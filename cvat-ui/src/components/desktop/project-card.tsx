// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React, { useEffect, useState } from 'react';
import { useDispatch } from 'react-redux';
import { useHistory } from 'react-router';
import dayjs from 'dayjs';
import Button from 'antd/lib/button';
import Card from 'antd/lib/card';
import Modal from 'antd/lib/modal';
import notification from 'antd/lib/notification';
import Progress from 'antd/lib/progress';
import Select from 'antd/lib/select';
import Text from 'antd/lib/typography/Text';

import { exportActions } from 'actions/export-actions';
import { updateProjectAsync } from 'actions/projects-actions';
import Preview from 'components/common/preview';
import { LabelOptColor } from 'components/labels-editor/common';
import LabelsEditor from 'components/labels-editor/labels-editor';
import { getCore, Label, Project } from 'cvat-core-wrapper';
import { ThunkDispatch } from 'utils/redux';
import { describeMedia } from './media';
import {
    getProjectPresetId, PresetId, PRESETS, setProjectPreset,
} from './presets';
import { getJobToContinue, getProjectSummary, ProjectSummary } from './project-queries';

const core = getCore();

interface Props {
    project: Project;
}

function ProjectCard({ project }: Readonly<Props>): JSX.Element {
    const dispatch = useDispatch<ThunkDispatch>();
    const history = useHistory();
    const [presetId, setPresetId] = useState(() => getProjectPresetId(project.id));
    const [summary, setSummary] = useState<ProjectSummary | null>(null);
    // the list of projects does not contain labels, so the project is requested again to edit them
    const [projectWithLabels, setProjectWithLabels] = useState<Project | null>(null);

    const showError = (error: unknown): void => notification.error({
        message: `Could not open the project "${project.name}"`,
        description: String(error),
    });

    useEffect(() => {
        let mounted = true;
        getProjectSummary(project.id).then((result) => {
            if (mounted) {
                setSummary(result);
            }
        }).catch(showError);
        return () => { mounted = false; };
    }, [project]);

    const onContinue = async (): Promise<void> => {
        try {
            const job = await getJobToContinue(project.id);
            history.push(job ? `/tasks/${job.taskId}/jobs/${job.id}` : `/open-project/${project.id}/add-media`);
        } catch (error) {
            showError(error);
        }
    };

    const onEditLabels = async (): Promise<void> => {
        try {
            const [receivedProject] = await core.projects.get({ id: project.id });
            setProjectWithLabels(receivedProject);
        } catch (error) {
            showError(error);
        }
    };

    const onSubmitLabels = async (labels: LabelOptColor[]): Promise<void> => {
        if (projectWithLabels) {
            setProjectWithLabels(await dispatch(updateProjectAsync(projectWithLabels, {
                labels: labels.map((label) => new Label(label)),
            })));
        }
    };

    return (
        <Card
            size='small'
            className='cvat-desktop-project-card'
            cover={(
                <Preview
                    project={project}
                    onClick={onContinue}
                    loadingClassName='cvat-desktop-project-preview'
                    emptyPreviewClassName='cvat-desktop-project-preview'
                    previewWrapperClassName='cvat-desktop-project-preview'
                />
            )}
        >
            <Text strong ellipsis={{ tooltip: project.name }}>{project.name}</Text>
            <Select
                size='small'
                variant='borderless'
                popupMatchSelectWidth={false}
                value={presetId}
                options={Object.entries(PRESETS).map(([value, { title }]) => ({ value, label: title }))}
                onChange={(value: PresetId) => {
                    setProjectPreset(project.id, value);
                    setPresetId(value);
                }}
            />
            <Text type='secondary' className='cvat-desktop-project-media'>
                {summary ? describeMedia(summary.imagesCount, summary.videosCount) : 'Loading'}
            </Text>
            <Text type='secondary'>{`Modified ${dayjs(project.updatedDate).fromNow()}`}</Text>
            <Progress
                size='small'
                percent={summary?.totalJobs ? (summary.completedJobs / summary.totalJobs) * 100 : 0}
                showInfo={false}
            />
            <Text type='secondary' className='cvat-desktop-project-progress'>
                {summary ? `${summary.completedJobs} of ${summary.totalJobs} jobs completed` : ''}
            </Text>
            <Button type='primary' block onClick={onContinue}>Continue Annotating</Button>
            <div className='cvat-desktop-project-actions'>
                <Button size='small' onClick={() => history.push(`/open-project/${project.id}/add-media`)}>
                    Add Media
                </Button>
                <Button size='small' onClick={onEditLabels}>Edit Labels</Button>
                <Button size='small' onClick={() => dispatch(exportActions.openExportDatasetModal(project))}>
                    Export Dataset
                </Button>
                <Button
                    size='small'
                    onClick={() => history.push(`/dataset-manager/export?project=${project.id}`)}
                >
                    Export Manager
                </Button>
                <Button size='small' onClick={() => history.push(`/projects/${project.id}`)}>
                    Advanced Settings
                </Button>
            </div>
            {projectWithLabels && (
                <Modal
                    open
                    width={800}
                    title={`Labels of ${project.name}`}
                    footer={null}
                    onCancel={() => setProjectWithLabels(null)}
                >
                    <LabelsEditor
                        labels={projectWithLabels.labels.map((label) => label.toJSON())}
                        onSubmit={onSubmitLabels}
                    />
                </Modal>
            )}
        </Card>
    );
}

export default React.memo(ProjectCard);
