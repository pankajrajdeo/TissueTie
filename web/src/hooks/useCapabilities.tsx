import { createContext, useContext, type ReactNode } from 'react';

import type { Capabilities } from '../api/types';

const NONE: Capabilities = {};
const Context = createContext<Capabilities>(NONE);

export const CapabilitiesProvider = ({
  value,
  children
}: {
  value: Capabilities | null | undefined;
  children: ReactNode;
}) => <Context.Provider value={value ?? NONE}>{children}</Context.Provider>;

export const useCapabilities = () => useContext(Context);
