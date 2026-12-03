import Upload from './pages/Upload';
import { useEffect, useState } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import Sidebar        from './components/Sidebar';
import Navbar         from './components/Navbar';
import Batches from './pages/Batches';
import Dashboard      from './pages/Dashboard';
import DocumentDetail from './pages/DocumentDetail';
import Chat, { SourcePage } from './pages/Chat';
import Spending from './pages/Spending';
import History        from './pages/History';

const App = () => {
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const [compact, setCompact] = useState(false);
  const [mobile, setMobile] = useState(() => matchMedia('(max-width: 768px)').matches);
  useEffect(() => {
    const media = matchMedia('(max-width: 768px)');
    const resize = () => { setMobile(media.matches); setSidebarOpen(false); };
    const escape = event => { if (event.key === 'Escape') setSidebarOpen(false); };
    media.addEventListener('change', resize);
    window.addEventListener('keydown', escape);
    return () => { media.removeEventListener('change', resize); window.removeEventListener('keydown', escape); };
  }, []);
  const closeSidebar = () => setSidebarOpen(false);
  const toggleSidebar = () => mobile ? setSidebarOpen(o => !o) : setCompact(o => !o);

  return (
    <BrowserRouter>
      <div className={'app-shell '+(!mobile && compact?'compact':'')}>
        {/* Mobile overlay — closes sidebar on tap */}
        {sidebarOpen && (
          <div
            className="sidebar-overlay"
            onClick={closeSidebar}
            aria-hidden="true"
          />
        )}

        {/* Fixed sidebar */}
        <Sidebar isOpen={sidebarOpen} onClose={closeSidebar} />

        {/* Main content area */}
        <div className="app-main">
          {/* Fixed top navbar */}
          <Navbar expanded={mobile ? sidebarOpen : !compact} onMenuToggle={toggleSidebar} />

          {/* Page routes */}
          <Routes>
            <Route path="/"              element={<Dashboard />} />
            <Route path="/batches/:id?" element={<Batches />} />
            <Route path="/upload" element={<Upload/>} />
            <Route path="/chat" element={<Chat />} />
            <Route path="/documents/:id/pages/:page" element={<SourcePage />} />
            <Route path="/analytics" element={<Spending />} />
            <Route path="/history"       element={<History />} />
            <Route path="/documents/:id" element={<DocumentDetail />} />
          </Routes>
        </div>
      </div>
    </BrowserRouter>
  );
};

export default App;
