import React, { useEffect, useState } from 'react';
import { DashboardLayout, NavTab } from './layouts/DashboardLayout';
import { AgentHealth } from './pages/AgentHealth';
import { ConfigurationPage } from './pages/ConfigurationPage';
import { ConversationExplorer } from './pages/ConversationExplorer';
import { ExecutiveDashboard } from './pages/ExecutiveDashboard';
import { IncidentManagement } from './pages/IncidentManagement';
import { InvariantMonitoring } from './pages/InvariantMonitoring';
import { LoginPage } from './pages/LoginPage';
import { SystemPerformance } from './pages/SystemPerformance';
import { ViolationAnalytics } from './pages/ViolationAnalytics';
import { clearAuthSession, getStoredUser, getToken, UserInfo } from './services/api';

export const App: React.FC = () => {
  const [user, setUser] = useState<UserInfo | null>(() => (getToken() ? getStoredUser() : null));
  const [tab, setTab] = useState<NavTab>('executive');
  const [darkMode, setDarkMode] = useState(true);

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) root.classList.add('dark');
    else root.classList.remove('dark');
  }, [darkMode]);

  useEffect(() => {
    const handler = () => setUser(null);
    window.addEventListener('yubi-auth-expired', handler);
    return () => window.removeEventListener('yubi-auth-expired', handler);
  }, []);

  const logout = () => {
    clearAuthSession();
    setUser(null);
  };

  if (!user) {
    return <LoginPage onSuccess={(u) => setUser(u)} />;
  }

  return (
    <DashboardLayout
      activeTab={tab}
      onSelectTab={setTab}
      user={user}
      onLogout={logout}
      darkMode={darkMode}
      onToggleTheme={() => setDarkMode((d) => !d)}
    >
      {tab === 'executive' && <ExecutiveDashboard />}
      {tab === 'explorer' && <ConversationExplorer />}
      {tab === 'violations' && <ViolationAnalytics />}
      {tab === 'invariants' && <InvariantMonitoring />}
      {tab === 'agents' && <AgentHealth />}
      {tab === 'incidents' && <IncidentManagement />}
      {tab === 'performance' && <SystemPerformance />}
      {tab === 'config' && <ConfigurationPage />}
    </DashboardLayout>
  );
};

export default App;
