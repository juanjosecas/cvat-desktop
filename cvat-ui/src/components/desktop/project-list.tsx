// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React, { useEffect, useState } from 'react';
import Alert from 'antd/lib/alert';
import Empty from 'antd/lib/empty';
import Pagination from 'antd/lib/pagination';
import Spin from 'antd/lib/spin';

import { Project } from 'cvat-core-wrapper';
import { PaginatedResource } from 'cvat-core/src/core-types';
import ProjectCard from './project-card';
import { getRecentProjects } from './project-queries';

interface Props {
    pageSize: number;
    search?: string;
    showPagination?: boolean;
}

function ProjectList({ pageSize, search, showPagination }: Readonly<Props>): JSX.Element {
    const [page, setPage] = useState(1);
    const [projects, setProjects] = useState<PaginatedResource<Project> | null>(null);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => setPage(1), [search]);

    useEffect(() => {
        let relevant = true;
        getRecentProjects(page, pageSize, search).then((result) => {
            if (relevant) {
                setProjects(result);
                setError(null);
            }
        }).catch((reason) => {
            if (relevant) {
                setError(String(reason));
            }
        });
        return () => { relevant = false; };
    }, [page, pageSize, search]);

    if (error) {
        return <Alert type='error' showIcon message='Could not load the projects' description={error} />;
    }

    if (!projects) {
        return <Spin />;
    }

    if (!projects.length) {
        return <Empty description={search ? 'No projects found' : 'No projects yet'} />;
    }

    return (
        <>
            <div className='cvat-desktop-project-list'>
                {projects.map((project) => <ProjectCard key={project.id} project={project} />)}
            </div>
            {showPagination && (
                <Pagination
                    hideOnSinglePage
                    showSizeChanger={false}
                    current={page}
                    pageSize={pageSize}
                    total={projects.count}
                    onChange={setPage}
                />
            )}
        </>
    );
}

export default React.memo(ProjectList);
