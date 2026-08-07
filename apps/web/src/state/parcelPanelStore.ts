import { create } from 'zustand';

interface ParcelPanelState {
  selectedParcelId: string | null;
  open: (parcelId: string) => void;
  close: () => void;
}

/**
 * Which parcel (if any) the slide-out detail panel (ParcelDetailPanel,
 * docs/modern-ui-specification.md section 7) is currently showing.
 * Lives outside any one page's component tree because it needs to be
 * opened from multiple entry points that don't share a parent otherwise:
 * a table row click on /parcels, a map marker click, and GlobalSearch in
 * the topbar (which renders above/outside the routed page content).
 */
export const useParcelPanelStore = create<ParcelPanelState>((set) => ({
  selectedParcelId: null,
  open: (parcelId) => set({ selectedParcelId: parcelId }),
  close: () => set({ selectedParcelId: null }),
}));
