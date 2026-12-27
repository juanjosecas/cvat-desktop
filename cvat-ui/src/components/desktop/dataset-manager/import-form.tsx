// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React, { useState } from 'react';
import { useHistory } from 'react-router';
import Alert from 'antd/lib/alert';
import Button from 'antd/lib/button';
import Card from 'antd/lib/card';
import Checkbox from 'antd/lib/checkbox';
import Input from 'antd/lib/input';
import Radio from 'antd/lib/radio';

import InstanceSelect from './instance-select';
import {
    FormatInfo, Inspection, OperationReport, PipelineOptions,
} from './interchange';
import OptionsForm from './options-form';
import { IssueList, OperationStatus, SummaryText } from './reports';
import SourceSection from './source-section';
import { useOperation } from './use-operation';

type Target = 'new' | 'project' | 'task';

function getName(path: string): string {
    return (path.split(/[\\/]/).filter(Boolean).pop() ?? '').replace(/\.\w+$/, '');
}

function ImportForm({ formats }: Readonly<{ formats: FormatInfo[] }>): JSX.Element {
    const history = useHistory();
    const inspection = useOperation<Inspection>('inspect');
    const operation = useOperation<OperationReport>('import');
    const [source, setSource] = useState('');
    const [target, setTarget] = useState<Target>('new');
    const [name, setName] = useState('');
    const [instanceId, setInstanceId] = useState<number | null>(null);
    const [append, setAppend] = useState(true);
    const [strict, setStrict] = useState(false);
    const [options, setOptions] = useState<PipelineOptions>({});

    const { result } = operation;
    const format = inspection.result?.format;
    const targetParams = {
        new: { new_project_name: name || getName(source) },
        project: { project_id: instanceId },
        task: { task_id: instanceId, append },
    }[target];

    return (
        <>
            <SourceSection
                formats={formats}
                source={source}
                inspection={inspection}
                onChangeSource={(path) => {
                    setSource(path);
                    setOptions({});
                    inspection.reset();
                    operation.reset();
                }}
            />
            {format && (
                <>
                    <Card size='small' title='Import to'>
                        <Radio.Group
                            value={target}
                            onChange={(event) => {
                                setTarget(event.target.value);
                                setInstanceId(null);
                            }}
                        >
                            <Radio.Button value='new'>New project</Radio.Button>
                            <Radio.Button value='project'>Existing project</Radio.Button>
                            <Radio.Button value='task'>Annotations of a task</Radio.Button>
                        </Radio.Group>
                        {target === 'new' ? (
                            <Input
                                value={name}
                                placeholder={getName(source)}
                                onChange={(event) => setName(event.target.value)}
                            />
                        ) : (
                            <InstanceSelect
                                key={target}
                                type={target}
                                value={instanceId}
                                onChange={setInstanceId}
                            />
                        )}
                        {target === 'task' && (
                            <Checkbox checked={append} onChange={(event) => setAppend(event.target.checked)}>
                                Keep the current annotations of the task
                            </Checkbox>
                        )}
                        {target === 'task' && !append && (
                            <Alert
                                type='warning'
                                showIcon
                                message='The current annotations of the task will be deleted'
                            />
                        )}
                    </Card>
                    <OptionsForm
                        exporting={false}
                        summary={inspection.result?.summary ?? null}
                        value={options}
                        onChange={setOptions}
                    />
                    <div className='cvat-dataset-manager-start'>
                        <Checkbox checked={strict} onChange={(event) => setStrict(event.target.checked)}>
                            Do not import if there are problems in the data
                        </Checkbox>
                        <Button
                            type='primary'
                            disabled={!!operation.progress || (target !== 'new' && instanceId === null)}
                            onClick={() => operation.run({
                                source, format, options, strict, ...targetParams,
                            })}
                        >
                            Import
                        </Button>
                    </div>
                </>
            )}
            <OperationStatus
                progress={operation.progress}
                error={operation.error}
                onCancel={operation.cancel}
            />
            {result && (
                <Card size='small' title='Imported' className='cvat-dataset-manager-result'>
                    <SummaryText summary={result.summary} />
                    {!!result.issues.length && <IssueList issues={result.issues} />}
                    <Button
                        type='primary'
                        onClick={() => history.push(
                            result.project_id ? `/projects/${result.project_id}` : `/tasks/${result.task_id}`,
                        )}
                    >
                        {result.project_id ? 'Open Project' : 'Open Task'}
                    </Button>
                </Card>
            )}
        </>
    );
}

export default React.memo(ImportForm);
