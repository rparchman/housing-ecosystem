import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { fetchParcel, Parcel } from '../lib/api';
import { CameraIcon } from '../components/icons/CameraIcon';
import { LoadingState } from '../components/ui/Spinner';
import { OfferForm } from '../components/parcels/OfferForm';

export const PropertyDetail: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [parcel, setParcel] = useState<Parcel | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    setLoading(true);
    setError(null);
    fetchParcel(id)
      .then(setParcel)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) return <div className="p-4"><LoadingState /></div>;
  if (error) return <div className="p-4 text-red-600">Error: {error}</div>;
  if (!parcel) return null;

  return (
    <div className="p-4 max-w-2xl mx-auto">
      <button
        onClick={() => navigate(-1)}
        className="text-sm text-brand-500 underline mb-3 inline-block"
      >
        &larr; Back to results
      </button>
      <h1 className="text-2xl font-bold mb-1">{parcel.address || parcel.parcel_id}</h1>
      <p className="text-ink-muted mb-4">
        Parcel {parcel.parcel_id} &middot; {parcel.county} County
      </p>

      {parcel.landbank?.listing_url && (
        <a
          href={parcel.landbank.listing_url}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center justify-center gap-2 w-full py-6 mb-4 border rounded-xl bg-muted text-brand-500 underline"
        >
          <CameraIcon />
          View photos on the land bank's site
        </a>
      )}

      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 mb-6 text-sm">
        <dt className="text-ink-muted">Owner</dt>
        <dd>{parcel.owner || '—'}</dd>
        <dt className="text-ink-muted">Zoning</dt>
        <dd>{parcel.zoning_code || '—'}</dd>
        <dt className="text-ink-muted">Area (sq ft)</dt>
        <dd>{parcel.area_sqft?.toLocaleString() ?? '—'}</dd>
        <dt className="text-ink-muted">Assessed value</dt>
        <dd>{parcel.assessed_value != null ? `$${parcel.assessed_value.toLocaleString()}` : '—'}</dd>
        {parcel.landbank && (
          <>
            <dt className="text-ink-muted">Land bank program</dt>
            <dd>{parcel.landbank.program} ({parcel.landbank.status})</dd>
          </>
        )}
      </dl>

      <OfferForm parcelId={parcel.parcel_id} />
    </div>
  );
};
