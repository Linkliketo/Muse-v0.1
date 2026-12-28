import { useEffect } from 'react';
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { SiteHeader } from './components/layout/SiteHeader';
import { SiteFooter } from './components/layout/SiteFooter';
import { ProtectedRoute } from './components/ProtectedRoute';
import { HomePage } from './pages/HomePage';
import { SeriesPage } from './pages/SeriesPage';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { ForgotPasswordPage } from './pages/ForgotPasswordPage';
import { RedeemPage } from './pages/RedeemPage';
import { AccountPage } from './pages/AccountPage';
import { SettingsPage } from './pages/SettingsPage';
import { PersonasPage } from './pages/PersonasPage';
import { VoiceConsentPage } from './pages/VoiceConsentPage';
import { StudioPage } from './pages/StudioPage';
import { AdminModelsPage } from './pages/AdminModelsPage';
import { AdminPassesPage } from './pages/AdminPassesPage';
import { ApplyPassPage } from './pages/ApplyPassPage';
import { AdminPassApplicationsPage } from './pages/AdminPassApplicationsPage';
import { NotFoundPage } from './pages/NotFoundPage';

function ScrollManager() {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    if (hash) {
      const id = decodeURIComponent(hash.slice(1));
      const timer = window.setTimeout(() => {
        document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, 80);
      return () => window.clearTimeout(timer);
    }
    window.scrollTo({ top: 0, left: 0, behavior: 'auto' });
  }, [pathname, hash]);
  return null;
}

function PublicLayout() {
  const location = useLocation();
  // /studio/:series is a full-viewport workbench with its own top bar.
  if (location.pathname.startsWith('/studio/')) {
    return <Outlet />;
  }
  return (
    <div className="app-min-height flex flex-col">
      <SiteHeader />
      <main className="flex-1">
        <Outlet />
      </main>
      <SiteFooter />
    </div>
  );
}

function MuseRedirect() {
  const location = useLocation();
  return <Navigate to={`/studio/muse${location.search}${location.hash}`} replace />;
}

export default function App() {
  return (
    <>
      <ScrollManager />
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<HomePage />} />
          <Route path="/models/:series" element={<SeriesPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/muse" element={<MuseRedirect />} />
          <Route
            path="/studio/:series"
            element={
              <ProtectedRoute>
                <StudioPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/muse/personas"
            element={
              <ProtectedRoute>
                <PersonasPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/muse/personas/:id/consent"
            element={
              <ProtectedRoute>
                <VoiceConsentPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/redeem"
            element={
              <ProtectedRoute>
                <RedeemPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/apply-pass"
            element={
              <ProtectedRoute>
                <ApplyPassPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/account"
            element={
              <ProtectedRoute>
                <AccountPage />
              </ProtectedRoute>
            }
          />
          <Route path="/settings" element={<Navigate to="/settings/appearance" replace />} />
          <Route
            path="/settings/:tab"
            element={
              <ProtectedRoute>
                <SettingsPage />
              </ProtectedRoute>
            }
          />
          <Route path="/admin" element={<Navigate to="/admin/models" replace />} />
          <Route
            path="/admin/models"
            element={
              <ProtectedRoute requireAdmin>
                <AdminModelsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/admin/passes"
            element={
              <ProtectedRoute requireAdmin>
                <AdminPassesPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/admin/pass-applications"
            element={
              <ProtectedRoute requireAdmin>
                <AdminPassApplicationsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/admin/*"
            element={
              <ProtectedRoute requireAdmin>
                <Navigate to="/admin/models" replace />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </>
  );
}
