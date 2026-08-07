import { create } from 'zustand';

interface Property {
  id: string;
  address: string;
}

interface PropertyState {
  properties: Property[];
  setProperties: (props: Property[]) => void;
}

export const usePropertyStore = create<PropertyState>((set) => ({
  properties: [],
  setProperties: (properties) => set({ properties }),
}));
