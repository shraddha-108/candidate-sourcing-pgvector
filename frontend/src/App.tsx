import { Navigate, Route, Routes } from 'react-router'
import { AppLayout } from './components/AppLayout'
import { EmptyState } from './components/SharedUi'
import { CandidateProfilePage } from './pages/CandidateProfilePage'
import { ImportCandidatesPage } from './pages/ImportCandidatesPage'
import { ImportDetailsPage } from './pages/ImportDetailsPage'
import { SearchPage } from './pages/SearchPage'
import { ShortlistedCandidatesPage } from './pages/ShortlistedCandidatesPage'

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Navigate to="/search" replace />} />
        <Route path="search" element={<SearchPage />} />
        <Route path="shortlisted" element={<ShortlistedCandidatesPage />} />
        <Route path="import" element={<ImportCandidatesPage />} />
        <Route path="import/:id" element={<ImportDetailsPage />} />
        <Route path="candidates/:id" element={<CandidateProfilePage />} />
        <Route path="*" element={<EmptyState title="Page not found" />} />
      </Route>
    </Routes>
  )
}
