import { describe, it, expect } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router';
import { LandingPage } from './LandingPage';

function renderWithProviders(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('LandingPage', () => {
  it('shows recent sessions from MSW handler', async () => {
    renderWithProviders(<LandingPage />);
    await waitFor(() => expect(screen.getByText(/ses_a5c3/)).toBeInTheDocument());
    expect(screen.getByRole('button', { name: /new session/i })).toBeInTheDocument();
  });
});
