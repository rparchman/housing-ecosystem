import React from 'react';

export const Input: React.FC<React.InputHTMLAttributes<HTMLInputElement>> = (props) => (
  <input
    className="border border-surface-200 rounded-lg px-2 py-1.5 w-full transition-colors duration-150 focus:border-brand-500"
    {...props}
  />
);
