import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { OverviewPage } from './pages/OverviewPage';
import { DocumentsPage } from './pages/DocumentsPage';
import { DocumentDetailPage } from './pages/DocumentDetailPage';
import { InvoicesPage } from './pages/InvoicesPage';
import { CrossVerifyPage } from './pages/CrossVerifyPage';
import { SearchPage } from './pages/SearchPage';
import { ValidationCenterPage } from './pages/ValidationCenterPage';
import { ProcessingHistoryPage } from './pages/ProcessingHistoryPage';
import { SettingsPage } from './pages/SettingsPage';

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Layout />}>
          <Route index element={<OverviewPage />} />
          <Route path="documents" element={<DocumentsPage />} />
          <Route path="documents/:id" element={<DocumentDetailPage />} />
          <Route path="invoices" element={<InvoicesPage />} />
          <Route path="compare" element={<CrossVerifyPage />} />
          <Route path="search" element={<SearchPage />} />
          <Route path="validation" element={<ValidationCenterPage />} />
          <Route path="history" element={<ProcessingHistoryPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
