// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import React from 'react';

import AddMediaPage from './add-media-page';
import HomePage from './home-page';
import DatasetManagerPage from './dataset-manager/dataset-manager-page';
import ImportDatasetPage from './import-dataset-page';
import NewProjectPage from './new-project-page';
import OpenProjectPage from './open-project-page';
import QuickAnnotationPage from './quick-annotation-page';

/** Pages of the simplified interface, available only when the server is configured for a single user */
export const desktopRoutes: [string, React.ComponentType][] = [
    ['/home', HomePage],
    ['/quick-annotation', QuickAnnotationPage],
    ['/new-project', NewProjectPage],
    ['/open-project', OpenProjectPage],
    ['/open-project/:id/add-media', AddMediaPage],
    ['/import-dataset', ImportDatasetPage],
    ['/dataset-manager/:mode(import|export|convert)', DatasetManagerPage],
];
