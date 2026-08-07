import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { fetchParcels } from '../lib/api';

// A live "X parcels statewide" figure makes the landing page feel
// connected to real, current data instead of static marketing copy — and
// it's effectively free: one `limit: 1` request just to read `.total`
// off the same endpoint the Parcels page already calls.
const useStatewideParcelCount = () => {
  const [count, setCount] = useState<number | null>(null);

  useEffect(() => {
    let ignore = false;
    fetchParcels({ limit: 1 })
      .then((res) => {
        if (!ignore) setCount(res.total);
      })
      .catch(() => {
        // Silent on failure — this is a "nice to have" stat, not
        // essential to the page, so it just doesn't render rather than
        // showing an error on the landing page.
      });
    return () => {
      ignore = true;
    };
  }, []);

  return count;
};

export const Home: React.FC = () => {
  const parcelCount = useStatewideParcelCount();

  return (
    <div className="bg-gradient-to-b from-brand-50 to-transparent">
      <div className="px-4 py-16 max-w-2xl mx-auto text-center">
        <h1 className="text-4xl font-bold tracking-tight mb-3">Michigan Housing Ecosystem</h1>
        <p className="text-ink-muted text-lg mb-6">
          Browse land bank parcels statewide, submit offers on available properties,
          and track your application.
        </p>

        {parcelCount !== null && (
          <p className="text-sm font-medium text-brand-600 mb-8">
            {parcelCount.toLocaleString()} parcels currently listed statewide
          </p>
        )}

        <div className="flex gap-3 justify-center">
          <Link
            to="/parcels"
            className="px-5 py-2.5 rounded-lg bg-brand-500 text-white font-medium shadow-sm hover:bg-brand-600 hover:shadow"
          >
            Browse Parcels
          </Link>
          <Link
            to="/search"
            className="px-5 py-2.5 rounded-lg border border-line bg-card font-medium hover:bg-muted"
          >
            Search
          </Link>
        </div>
      </div>
    </div>
  );
};
