import { createContext } from 'react';
import type { CatalogName } from '../types/api';

export type AnalysisSession = {
  selectedFile: File | null;
  setSelectedFile: (file: File | null) => void;
  catalog: CatalogName;
  setCatalog: (catalog: CatalogName) => void;
};

export const AnalysisSessionContext = createContext<
  AnalysisSession | undefined
>(undefined);
