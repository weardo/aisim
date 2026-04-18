import { describe, it, expect } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router';
import { ScenarioPickerModal } from './ScenarioPickerModal';

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
}

describe('ScenarioPickerModal', () => {
  it('lists scenarios from API', async () => {
    wrap(<ScenarioPickerModal onClose={() => {}} />);
    await waitFor(() => expect(screen.getByText('baseline')).toBeInTheDocument());
    expect(screen.getByText('taiwan-2027')).toBeInTheDocument();
  });

  it('submits selected scenario on Run click', async () => {
    const user = userEvent.setup();
    wrap(<ScenarioPickerModal onClose={() => {}} />);
    await waitFor(() => screen.getByText('baseline'));
    await user.click(screen.getByText('baseline'));
    await user.click(screen.getByRole('button', { name: /run/i }));
    await waitFor(() => expect(screen.queryByRole('button', { name: /run/i })).not.toBeDisabled());
  });
});
