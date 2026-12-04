import { useCallback, useEffect, useState } from 'react';
import { Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { currentSession, signOut } from './auth.js';
import { api } from './api.js';
import { SessionContext } from './session.jsx';
import Layout from './components/Layout.jsx';
import { Loading } from './components/ui.jsx';
import Login from './pages/Login.jsx';
import Dashboard from './pages/Dashboard.jsx';
import Questionnaires from './pages/Questionnaires.jsx';
import NewQuestionnaire from './pages/NewQuestionnaire.jsx';
import QuestionnaireDetail from './pages/QuestionnaireDetail.jsx';
import Tasks from './pages/Tasks.jsx';
import TaskDetail from './pages/TaskDetail.jsx';
import Library from './pages/Library.jsx';
import Documents from './pages/Documents.jsx';
import Users from './pages/Users.jsx';
import Settings from './pages/Settings.jsx';

export default function App() {
  const [me, setMe] = useState(undefined); // undefined = loading, null = signed out
  const navigate = useNavigate();

  const refresh = useCallback(async () => {
    if (!(await currentSession())) return setMe(null);
    try { setMe(await api.me()); } catch { setMe(null); }
  }, []);

  useEffect(() => {
    refresh();
    const out = () => setMe(null);
    window.addEventListener('qp-signed-out', out);
    return () => window.removeEventListener('qp-signed-out', out);
  }, [refresh]);

  const logout = () => { signOut(); setMe(null); navigate('/login'); };

  if (me === undefined) return <Loading />;
  if (me === null) return <Login onSignedIn={async () => { await refresh(); navigate('/'); }} />;

  const admin = (el) => (me.role === 'admin' ? el : <Navigate to="/" replace />);
  return (
    <SessionContext.Provider value={{ me, logout }}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="questionnaires" element={<Questionnaires />} />
          <Route path="questionnaires/new" element={<NewQuestionnaire />} />
          <Route path="questionnaires/:id" element={<QuestionnaireDetail />} />
          <Route path="tasks" element={<Tasks />} />
          <Route path="tasks/:id" element={<TaskDetail />} />
          <Route path="library" element={<Library />} />
          <Route path="documents" element={admin(<Documents />)} />
          <Route path="users" element={admin(<Users />)} />
          <Route path="settings" element={admin(<Settings />)} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </SessionContext.Provider>
  );
}
