import { useState } from 'react';
import { DEFAULT_CATALOG } from '../config/env';
import type { CatalogName } from '../types/api';
import { WithChildren } from '../types/react';
import { AnalysisSessionContext } from './AnalysisSessionContext';

const STORAGE_KEY = 'whoami.catalog';

function storedCatalog(): CatalogName {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return stored === 'manual' || stored === 'pipeline'
      ? stored
      : DEFAULT_CATALOG;
  } catch {
    return DEFAULT_CATALOG;
  }
}

export function AnalysisSessionProvider({ children }: WithChildren) {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [catalog, setCatalogState] = useState<CatalogName>(storedCatalog);

  function setCatalog(next: CatalogName) {
    setCatalogState(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Remembering the switch is a convenience only.
    }
  }

  return (
    <AnalysisSessionContext.Provider
      value={{ selectedFile, setSelectedFile, catalog, setCatalog }}
    >
      {children}
    </AnalysisSessionContext.Provider>
  );
}
