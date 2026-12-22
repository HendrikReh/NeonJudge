import React from 'react';

const NOTE: Record<string, string> = { omlx: ' (local)', mock: ' (offline demo)' };

/** Options for a provider select, from the list the backend supports (GET /api/meta). */
export const ProviderOptions: React.FC<{ providers: string[] }> = ({ providers }) =>
  providers.map(p => (
    <option key={p} value={p}>
      {p}
      {NOTE[p]}
    </option>
  ));
