import { createBrowserRouter, RouterProvider } from 'react-router-dom';
import AppShell from '../components/AppShell';
import { ConfirmProvider } from '../components/ConfirmProvider';
import { ActiveRunsProvider } from '../context/ActiveRunsProvider';
import { AnalysisSessionProvider } from '../context/AnalysisSessionProvider';
import AppRouter from './AppRouter';

function Layout() {
  return (
    <ConfirmProvider>
      <AnalysisSessionProvider>
        <ActiveRunsProvider>
          <AppShell>
            <AppRouter />
          </AppShell>
        </ActiveRunsProvider>
      </AnalysisSessionProvider>
    </ConfirmProvider>
  );
}

// A data router (one catch-all route around the existing <Routes>) so the
// curator page can block navigation while it has unsaved edits (useBlocker).
const router = createBrowserRouter([{ path: '*', element: <Layout /> }]);

function App() {
  return <RouterProvider router={router} />;
}

export default App;
