import { describe, it, expect } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router';
import { SessionBuilderModal } from './SessionBuilderModal';

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('SessionBuilderModal', () => {
  it('renders the New Session dialog', () => {
    wrap(<SessionBuilderModal onClose={() => {}} />);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('New Session')).toBeInTheDocument();
  });

  it('shows preset scenario buttons from API', async () => {
    wrap(<SessionBuilderModal onClose={() => {}} />);
    await waitFor(() => expect(screen.getByRole('button', { name: 'baseline' })).toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'taiwan-2027' })).toBeInTheDocument();
  });

  it('shows starting world options from base-data API', async () => {
    wrap(<SessionBuilderModal onClose={() => {}} />);
    await waitFor(() => expect(screen.getByDisplayValue(/world_2026/)).toBeInTheDocument());
  });

  it('Run button is enabled with default values', async () => {
    wrap(<SessionBuilderModal onClose={() => {}} />);
    const runBtn = screen.getByRole('button', { name: /run/i });
    expect(runBtn).not.toBeDisabled();
  });

  it('calls create session on Run click with composed input', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    wrap(<SessionBuilderModal onClose={onClose} />);
    await user.click(screen.getByRole('button', { name: /run/i }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('calls create session immediately when a preset is clicked', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    wrap(<SessionBuilderModal onClose={onClose} />);
    await waitFor(() => screen.getByRole('button', { name: 'baseline' }));
    await user.click(screen.getByRole('button', { name: 'baseline' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('shows GDELT date inputs when toggle is checked', async () => {
    const user = userEvent.setup();
    wrap(<SessionBuilderModal onClose={() => {}} />);
    const checkbox = screen.getByRole('checkbox');
    await user.click(checkbox);
    await waitFor(() => expect(screen.getAllByDisplayValue('2020-01-01').length).toBeGreaterThan(0));
  });

  it('adds and removes custom event rows', async () => {
    const user = userEvent.setup();
    wrap(<SessionBuilderModal onClose={() => {}} />);
    // The "+ add" button is nested inside a <label>, so query by its text content
    const addBtn = screen.getByRole('button', { name: /hypothetical events/i });
    await user.click(addBtn);
    await waitFor(() => expect(screen.getAllByTitle('tick').length).toBe(1));
    const removeBtn = screen.getByRole('button', { name: '×' });
    await user.click(removeBtn);
    await waitFor(() => expect(screen.queryAllByTitle('tick').length).toBe(0));
  });

  it('calls onClose when Cancel is clicked', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    wrap(<SessionBuilderModal onClose={onClose} />);
    await user.click(screen.getByRole('button', { name: /cancel/i }));
    expect(onClose).toHaveBeenCalled();
  });
});
