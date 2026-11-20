import React from 'react';
import { createRoot } from 'react-dom/client';
import { flushSync } from 'react-dom';
import SettingsPage from '../../../src/frontend/src/features/settings/SettingsPage.jsx';

const root = createRoot(document.getElementById('root'));
window.showProject = projectId => flushSync(() => root.render(<SettingsPage projectId={projectId} initialSection="connect"/>));
window.unmountPage = () => flushSync(() => root.unmount());
window.showProject('alpha');
