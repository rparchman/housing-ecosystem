import { create } from 'zustand';

const STORAGE_KEY = 'housing_ecosystem_selected_county';

interface CountyState {
  // null = nothing chosen yet. Otherwise either a real county name, or the
  // literal string 'All counties' (only meaningful for admin accounts,
  // which see every county) — both "All counties" and null mean "no
  // county filter" wherever this is consumed, but they're kept distinct
  // so the dropdown can tell "never selected" apart from "explicitly
  // chose to see everything."
  selectedCounty: string | null;
  setSelectedCounty: (county: string | null) => void;
}

export const useCountyStore = create<CountyState>((set) => ({
  selectedCounty: typeof window !== 'undefined' ? localStorage.getItem(STORAGE_KEY) : null,

  setSelectedCounty: (county) => {
    if (county) localStorage.setItem(STORAGE_KEY, county);
    else localStorage.removeItem(STORAGE_KEY);
    set({ selectedCounty: county });
  },
}));
