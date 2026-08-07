import { create } from 'zustand';
import { getToken, login as apiLogin, logout as apiLogout, fetchMe, User } from '../lib/api';

interface UserState {
  user: User | null;
  loading: boolean;
  error: string | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  hydrate: () => Promise<void>;
}

export const useUserStore = create<UserState>((set) => ({
  user: null,
  loading: false,
  error: null,

  login: async (email, password) => {
    set({ loading: true, error: null });
    try {
      const user = await apiLogin(email, password);
      set({ user, loading: false });
    } catch (err) {
      set({ error: (err as Error).message, loading: false });
      throw err;
    }
  },

  logout: () => {
    apiLogout();
    set({ user: null });
  },

  // Called once on app load: if a token is already stored (from a previous
  // session), fetch the current user so refreshing the page doesn't kick
  // the user back to the login screen.
  hydrate: async () => {
    if (!getToken()) return;
    set({ loading: true });
    try {
      const user = await fetchMe();
      set({ user, loading: false });
    } catch {
      apiLogout();
      set({ user: null, loading: false });
    }
  },
}));
