// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import './styles.scss';
import React, { useRef, useState } from 'react';
import { useSelector } from 'react-redux';
import Alert from 'antd/lib/alert';
import Button from 'antd/lib/button';
import Collapse from 'antd/lib/collapse';
import Descriptions from 'antd/lib/descriptions';
import Input from 'antd/lib/input';
import Radio from 'antd/lib/radio';
import Steps from 'antd/lib/steps';
import Text from 'antd/lib/typography/Text';
import Title from 'antd/lib/typography/Title';

import AdvancedConfigurationForm, {
    AdvancedConfiguration, AdvancedConfigurationSection,
} from 'components/create-task-page/advanced-configuration-form';
import { LabelOptColor } from 'components/labels-editor/common';
import LabelsEditor from 'components/labels-editor/labels-editor';
import { StorageLocation } from 'cvat-core-wrapper';
import { CombinedState } from 'reducers';
import CreationProgressView from './creation-progress';
import { createDatasetAsync } from './dataset-actions';
import { describeMedia, EMPTY_MEDIA, SelectedMedia } from './media';
import MediaPicker from './media-picker';
import { isModelCompatible, PresetId, PRESETS } from './presets';
import { useDatasetCreation } from './use-dataset-creation';

enum Step {
    PRESET,
    MEDIA,
    LABELS,
    REVIEW,
}

const STEP_TITLES = ['Name and template', 'Media', 'Labels', 'Review'];

const ADVANCED_SECTIONS = [
    AdvancedConfigurationSection.SORTING,
    AdvancedConfigurationSection.CHUNKING,
    AdvancedConfigurationSection.IMAGE_QUALITY,
    AdvancedConfigurationSection.FRAME_RANGE,
    AdvancedConfigurationSection.CHUNK_SIZE,
] as const;

const noop = (): void => {};

function NewProjectPage(): JSX.Element {
    const [step, setStep] = useState(Step.PRESET);
    const [name, setName] = useState('');
    const [presetId, setPresetId] = useState(PresetId.DETECTION);
    const [media, setMedia] = useState<SelectedMedia>(EMPTY_MEDIA);
    // null until the user edits the labels of the template
    const [editedLabels, setEditedLabels] = useState<LabelOptColor[] | null>(null);
    const advancedForm = useRef<AdvancedConfigurationForm>(null);
    const detectors = useSelector((state: CombinedState) => state.models.detectors);
    const {
        progress, cancelling, error, start, cancel,
    } = useDatasetCreation();

    const preset = PRESETS[presetId];
    const labels = editedLabels ?? preset.labels;
    const mediaDescription = describeMedia(media.images.length, media.videos.length);
    const compatibleModels = detectors.filter((model) => isModelCompatible(preset, model));
    const isStepComplete = {
        [Step.PRESET]: !!name.trim(),
        [Step.MEDIA]: !!(media.images.length || media.videos.length),
        [Step.LABELS]: !!labels.length,
        [Step.REVIEW]: true,
    }[step];

    const create = (advanced: Partial<AdvancedConfiguration>): Promise<void> => (
        start((options) => createDatasetAsync(name.trim(), labels, media, { ...options, advanced, presetId }))
    );

    const onStart = (): void => {
        if (advancedForm.current) {
            // the form highlights invalid fields itself
            advancedForm.current.submit().catch(noop);
        } else {
            create(preset.taskSettings);
        }
    };

    const renderStep = (): JSX.Element => {
        if (step === Step.PRESET) {
            return (
                <>
                    <Input
                        autoFocus
                        className='cvat-desktop-project-name'
                        placeholder='Project name'
                        value={name}
                        onChange={(event) => setName(event.target.value)}
                    />
                    <Radio.Group
                        className='cvat-desktop-presets'
                        value={presetId}
                        onChange={(event) => setPresetId(event.target.value)}
                    >
                        {Object.entries(PRESETS).map(([id, { title, description }]) => (
                            <Radio.Button key={id} value={id}>
                                <Text strong>{title}</Text>
                                <Text type='secondary'>{description}</Text>
                            </Radio.Button>
                        ))}
                    </Radio.Group>
                    <Text type='secondary'>
                        The template chooses defaults. All annotation tools stay available.
                    </Text>
                </>
            );
        }

        if (step === Step.MEDIA) {
            return (
                <>
                    <MediaPicker media={media} onChange={setMedia} />
                    {preset.needsSequence && !media.videos.length && media.images.length === 1 && (
                        <Alert type='warning' showIcon message='Tracking needs a video or a sequence of images' />
                    )}
                </>
            );
        }

        if (step === Step.LABELS) {
            return <LabelsEditor labels={labels} onSubmit={setEditedLabels} />;
        }

        return (
            <>
                <Descriptions
                    bordered
                    size='small'
                    column={1}
                    items={[
                        { key: 'name', label: 'Name', children: name },
                        { key: 'preset', label: 'Template', children: preset.title },
                        { key: 'media', label: 'Media', children: mediaDescription },
                        { key: 'labels', label: 'Labels', children: labels.map((label) => label.name).join(', ') },
                        {
                            key: 'formats',
                            label: 'Recommended export formats',
                            children: preset.exportFormats.join(', ') || 'Any',
                        },
                        {
                            key: 'models',
                            label: 'Compatible models',
                            children: compatibleModels.map((model) => model.name).join(', ') || 'None installed',
                        },
                    ]}
                />
                <Collapse
                    items={[{
                        key: 'advanced',
                        label: 'Advanced configuration',
                        children: (
                            <AdvancedConfigurationForm
                                ref={advancedForm}
                                projectId={null}
                                visibleSections={ADVANCED_SECTIONS}
                                defaultValues={preset.taskSettings}
                                sourceStorageLocation={StorageLocation.LOCAL}
                                targetStorageLocation={StorageLocation.LOCAL}
                                onSubmit={create}
                                onChangeUseProjectSourceStorage={noop}
                                onChangeUseProjectTargetStorage={noop}
                                onChangeSourceStorageLocation={noop}
                                onChangeTargetStorageLocation={noop}
                                onChangeSortingMethod={noop}
                            />
                        ),
                    }]}
                />
            </>
        );
    };

    return (
        <div className='cvat-desktop-page cvat-desktop-new-project-page'>
            <Title level={3}>New project</Title>
            <Steps size='small' current={step} items={STEP_TITLES.map((title) => ({ title }))} />
            {error && (
                <Alert
                    type='error'
                    showIcon
                    message='The project was not created. Your selection is kept, so you can change it and try again.'
                    description={error}
                />
            )}
            {progress ? (
                <CreationProgressView progress={progress} cancelling={cancelling} onCancel={cancel} />
            ) : (
                <>
                    {renderStep()}
                    <div className='cvat-desktop-wizard-buttons'>
                        {step !== Step.PRESET && <Button onClick={() => setStep(step - 1)}>Back</Button>}
                        {step === Step.REVIEW ? (
                            <Button type='primary' onClick={onStart}>Start annotating</Button>
                        ) : (
                            <Button type='primary' disabled={!isStepComplete} onClick={() => setStep(step + 1)}>
                                Next
                            </Button>
                        )}
                    </div>
                </>
            )}
        </div>
    );
}

export default React.memo(NewProjectPage);
