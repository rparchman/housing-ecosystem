import React, { useState } from 'react';
import { submitOffer, OfferRequest } from '../../lib/api';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';

const PROGRAMS = [
  { value: 'side_lot', label: 'Side Lot' },
  { value: 'standard_sale', label: 'Standard Sale' },
  { value: 'rfp', label: 'Request for Proposal' },
  { value: 'demolition', label: 'Demolition' },
];

/**
 * Extracted from PropertyDetail.tsx so it can be reused as-is inside the
 * Workflow tab of ParcelDetailPanel.tsx (docs/modern-ui-specification.md
 * GROUP 6.3: "Workflow-reusing-OfferForm") without a second copy of the
 * offer-submission form/logic.
 */
export const OfferForm: React.FC<{ parcelId: string }> = ({ parcelId }) => {
  const [program, setProgram] = useState(PROGRAMS[0].value);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [amount, setAmount] = useState('');
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const body: OfferRequest = {
        program,
        applicant_name: name,
        applicant_email: email,
        applicant_phone: phone || undefined,
        offer_amount: amount ? Number(amount) : undefined,
        notes: notes || undefined,
      };
      const offer = await submitOffer(parcelId, body);
      setConfirmation(`Offer #${offer.id} submitted — status: ${offer.status}. We'll email ${offer.applicant_email} with updates.`);
      setName('');
      setEmail('');
      setPhone('');
      setAmount('');
      setNotes('');
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  if (confirmation) {
    return <div className="border rounded p-4 bg-green-50 text-green-800">{confirmation}</div>;
  }

  return (
    <div className="border border-surface-200 rounded-xl bg-card shadow-sm p-4">
      <h2 className="text-lg font-semibold mb-3">Submit an offer</h2>
      <form onSubmit={handleSubmit} className="flex flex-col gap-3">
        <div>
          <label className="block text-sm font-medium mb-1">Program</label>
          <select
            className="border border-surface-200 rounded-lg px-2 py-1.5 w-full transition-colors duration-150 focus:border-brand-500"
            value={program}
            onChange={(e) => setProgram(e.target.value)}
          >
            {PROGRAMS.map((p) => (
              <option key={p.value} value={p.value}>{p.label}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-sm font-medium mb-1">Your name</label>
          <Input value={name} onChange={(e) => setName(e.target.value)} required />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1">Email</label>
          <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1">Phone (optional)</label>
          <Input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1">Offer amount (optional)</label>
          <Input type="number" min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1">Notes (optional)</label>
          <textarea
            className="border border-surface-200 rounded-lg px-2 py-1.5 w-full transition-colors duration-150 focus:border-brand-500"
            rows={3}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        </div>
        {error && <div className="text-red-600 text-sm">{error}</div>}
        <Button type="submit" disabled={submitting}>
          {submitting ? 'Submitting...' : 'Submit offer'}
        </Button>
      </form>
    </div>
  );
};
