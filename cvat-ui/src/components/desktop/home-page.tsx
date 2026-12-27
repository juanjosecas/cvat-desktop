// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import './styles.scss';
import React from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { useHistory } from 'react-router';
import Button from 'antd/lib/button';
import Text from 'antd/lib/typography/Text';
import Title from 'antd/lib/typography/Title';
import {
    AppstoreOutlined, FolderOpenOutlined, ImportOutlined, PlusOutlined, RobotOutlined, SettingOutlined,
    SwapOutlined, ThunderboltOutlined,
} from '@ant-design/icons';

import { switchSettingsModalVisible } from 'actions/settings-actions';
import { CombinedState } from 'reducers';
import { setAdvancedMode } from './advanced-mode';
import ProjectList from './project-list';

const RECENT_PROJECTS_COUNT = 3;

interface HomeAction {
    title: string;
    description: string;
    icon: JSX.Element;
    onClick: () => void;
}

function HomePage(): JSX.Element {
    const history = useHistory();
    const dispatch = useDispatch();
    const modelsCount = useSelector((state: CombinedState) => state.models.totalCount);

    const actions: HomeAction[] = [{
        title: 'New Project',
        description: 'Choose a template, media and labels',
        icon: <PlusOutlined />,
        onClick: () => history.push('/new-project'),
    }, {
        title: 'Open Project',
        description: 'Continue where you stopped',
        icon: <FolderOpenOutlined />,
        onClick: () => history.push('/open-project'),
    }, {
        title: 'Import Dataset',
        description: 'Open an annotated dataset or a CVAT backup',
        icon: <ImportOutlined />,
        onClick: () => history.push('/import-dataset'),
    }, {
        title: 'Import / Export Manager',
        description: 'Convert between formats, map classes, check for losses',
        icon: <SwapOutlined />,
        onClick: () => history.push('/dataset-manager/import'),
    }, {
        title: 'Models',
        description: modelsCount ? `Available models: ${modelsCount}` : 'No models are installed',
        icon: <RobotOutlined />,
        onClick: () => history.push('/models'),
    }, {
        title: 'Settings',
        description: 'Player, workspace and shortcuts',
        icon: <SettingOutlined />,
        onClick: () => dispatch(switchSettingsModalVisible(true)),
    }, {
        title: 'Advanced CVAT',
        description: 'The complete interface with projects, tasks and jobs',
        icon: <AppstoreOutlined />,
        onClick: () => {
            setAdvancedMode(true);
            history.push('/tasks');
        },
    }];

    return (
        <div className='cvat-desktop-page cvat-desktop-home-page'>
            <div className='cvat-desktop-home-start'>
                <Title level={2}>Annotate images and videos</Title>
                <Button
                    type='primary'
                    size='large'
                    icon={<ThunderboltOutlined />}
                    className='cvat-desktop-start-annotating-button'
                    onClick={() => history.push('/quick-annotation')}
                >
                    Start Annotating
                </Button>
                <Text type='secondary'>Select files, define labels and draw. The project is created for you.</Text>
            </div>
            <div className='cvat-desktop-home-actions'>
                {actions.map(({
                    title, description, icon, onClick,
                }) => (
                    <Button key={title} onClick={onClick} icon={icon}>
                        <span>
                            <Text strong>{title}</Text>
                            <Text type='secondary'>{description}</Text>
                        </span>
                    </Button>
                ))}
            </div>
            <Title level={4}>Recent projects</Title>
            <ProjectList pageSize={RECENT_PROJECTS_COUNT} />
        </div>
    );
}

export default React.memo(HomePage);
