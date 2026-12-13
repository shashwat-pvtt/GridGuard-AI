import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/AppLayout";
import { LoadingState } from "./components/LoadingAndStates";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { DiscoveryPage } from "./pages/DiscoveryPage";
import { FeedersPage } from "./pages/FeedersPage";
import { InvestigationsPage } from "./pages/InvestigationsPage";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PredictionsPage } from "./pages/PredictionsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TransformersPage } from "./pages/TransformersPage";

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth();
  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#0e1114] p-6">
        <div className="w-full max-w-md">
          <LoadingState message="Verifying GridGuard AI session..." />
        </div>
      </div>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            element={
              <RequireAuth>
                <AppLayout />
              </RequireAuth>
            }
          >
            <Route path="/" element={<OverviewPage />} />
            <Route path="/feeders" element={<FeedersPage />} />
            <Route path="/transformers" element={<TransformersPage />} />
            <Route path="/transformers/:transformerId" element={<TransformersPage />} />
            <Route path="/predictions" element={<PredictionsPage />} />
            <Route path="/investigations" element={<InvestigationsPage />} />
            <Route path="/discovery" element={<DiscoveryPage />} />
            <Route path="/settings" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
