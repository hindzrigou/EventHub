import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import Keycloak from 'keycloak-js';

export interface AuthUser {
  id: string;
  username: string;
  email: string;
  name: string;
  roles: string[];
}

interface AuthCtx {
  ready: boolean;
  authenticated: boolean;
  user: AuthUser | null;
  token: string | null;
  hasRole: (...roles: string[]) => boolean;
  login: () => void;
  logout: () => void;
  getValidToken: () => Promise<string | null>;
}

const AuthContext = createContext<AuthCtx | null>(null);

const KEYCLOAK_URL = import.meta.env.VITE_KEYCLOAK_URL || 'http://localhost:8081';
const KEYCLOAK_REALM = import.meta.env.VITE_KEYCLOAK_REALM || 'eventhub';
const KEYCLOAK_CLIENT_ID = import.meta.env.VITE_KEYCLOAK_CLIENT_ID || 'eventhub-web';

let keycloakInstance: Keycloak | null = null;

function getKeycloak() {
  if (!keycloakInstance) {
    keycloakInstance = new Keycloak({
      url: KEYCLOAK_URL,
      realm: KEYCLOAK_REALM,
      clientId: KEYCLOAK_CLIENT_ID,
    });
  }
  return keycloakInstance;
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [ready, setReady] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const initStarted = useRef(false);

  const syncUser = (kc: Keycloak) => {
    if (!kc.authenticated || !kc.tokenParsed) {
      setAuthenticated(false);
      setUser(null);
      setToken(null);
      return;
    }
    const parsed = kc.tokenParsed as Record<string, any>;
    const realmRoles: string[] = parsed?.realm_access?.roles || [];
    setAuthenticated(true);
    setToken(kc.token || null);
    setUser({
      id: parsed.sub || '',
      username: parsed.preferred_username || '',
      email: parsed.email || '',
      name: parsed.name || parsed.preferred_username || '',
      roles: realmRoles,
    });
  };

  useEffect(() => {
    if (initStarted.current) return;
    initStarted.current = true;
    const kc = getKeycloak();
    kc.init({
      onLoad: 'check-sso',
      pkceMethod: 'S256',
      checkLoginIframe: false,
    })
      .then(() => {
        syncUser(kc);
        setReady(true);
      })
      .catch(() => {
        setReady(true);
      });

    const interval = setInterval(() => {
      if (kc.authenticated) {
        kc.updateToken(60)
          .then((refreshed) => {
            if (refreshed) syncUser(kc);
          })
          .catch(() => syncUser(kc));
      }
    }, 30000);

    return () => clearInterval(interval);
  }, []);

  const getValidToken = async (): Promise<string | null> => {
    const kc = getKeycloak();
    if (!kc.authenticated) return null;
    try {
      await kc.updateToken(30);
      syncUser(kc);
      return kc.token || null;
    } catch {
      return null;
    }
  };

  const hasRole = (...roles: string[]) => {
    if (!user) return false;
    return roles.some((r) => user.roles.includes(r));
  };

  return (
    <AuthContext.Provider
      value={{
        ready,
        authenticated,
        user,
        token,
        hasRole,
        login: () => getKeycloak().login(),
        logout: () => getKeycloak().logout({ redirectUri: window.location.origin }),
        getValidToken,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
};
