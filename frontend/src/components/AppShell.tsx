import { Link } from 'react-router-dom';
import { useAnalysisSession } from '../context/useAnalysisSession';
import useCuratorStatus from '../hooks/useCuratorStatus';
import { WithChildren } from '../types/react';
import CatalogSwitch from './CatalogSwitch';
import GlobalSearch from './GlobalSearch';
import NavButton from './NavButton';
import RunningIndicator from './curator/RunningIndicator';

function AppShell({ children }: WithChildren) {
  const { selectedFile } = useAnalysisSession();
  // The curator link only appears when the backend mounts the curator routes.
  const { availability: curatorAvailability } = useCuratorStatus();

  return (
    <main className="relative min-h-screen text-content">
      <div aria-hidden="true" className="bg-app-grid" />
      <div className="relative mx-auto flex flex-col min-h-screen w-full max-w-app px-lg py-3xl sm:px-2xl lg:px-4xl">
        <header
          data-tooltip-boundary
          className="mb-xl flex flex-wrap items-center justify-between gap-md border-b border-border pb-lg"
        >
          <div>
            <p className="ui-eyebrow">Genomic trait visualizer</p>
            <Link to="/" className="ui-logo-text flex items-center gap-2xs">
              WHOAMI
              <img src="/favicon.svg" alt="Favicon" className="ui-icon" />
            </Link>
          </div>

          <div className="flex flex-wrap items-center gap-sm">
            <GlobalSearch />
            {selectedFile ? (
              <NavButton to="/analysis" variant="secondary">
                Analysis
              </NavButton>
            ) : null}
            <NavButton to="/traits" variant="secondary">
              Trait catalog
            </NavButton>
            <NavButton to="/rsids" variant="secondary">
              rsID catalog
            </NavButton>
            {curatorAvailability === 'on' ? (
              <NavButton to="/curator" variant="secondary">
                Curator
              </NavButton>
            ) : null}
            <CatalogSwitch />
            <span className="ui-badge hidden sm:inline-flex">
              free and open-source
            </span>
          </div>
        </header>
        {children}
        {curatorAvailability === 'on' ? <RunningIndicator /> : null}
      </div>
    </main>
  );
}

export default AppShell;
