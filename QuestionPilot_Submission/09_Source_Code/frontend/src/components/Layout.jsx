import { NavLink, Outlet } from 'react-router-dom';
import { useSession } from '../session.jsx';

export default function Layout() {
  const { me, logout } = useSession();
  const links = [['/', 'Dashboard'], ['/questionnaires', 'Questionnaires'], ['/tasks', 'My tasks'], ['/library', 'Answer library']];
  const admin = [['/documents', 'Documents'], ['/users', 'Users'], ['/settings', 'Settings']];
  return (
    <>
      <header className="topbar">
        <h1>QuestionPilot</h1>
        <div className="who">{me.name} ({me.role}) | <button onClick={logout}>Sign out</button></div>
      </header>
      <div className="shell">
        <nav className="nav" aria-label="Main">
          {links.map(([to, label]) => <NavLink key={to} to={to} end={to === '/'}>{label}</NavLink>)}
          {me.role === 'admin' && admin.map(([to, label]) => <NavLink key={to} to={to}>{label} <small>(admin)</small></NavLink>)}
        </nav>
        <main><Outlet /></main>
      </div>
    </>
  );
}
