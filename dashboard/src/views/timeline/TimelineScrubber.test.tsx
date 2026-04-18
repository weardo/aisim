import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { TimelineScrubber } from './TimelineScrubber';

describe('TimelineScrubber', () => {
  it('calls onChange with the dragged value', () => {
    const onChange = vi.fn();
    const onCommit = vi.fn();
    render(<TimelineScrubber value={10} min={0} max={100} onChange={onChange} onCommit={onCommit} />);
    const slider = screen.getByRole('slider');
    fireEvent.change(slider, { target: { value: '55' } });
    expect(onChange).toHaveBeenCalledWith(55);
  });

  it('calls onCommit on mouseup', () => {
    const onChange = vi.fn();
    const onCommit = vi.fn();
    render(<TimelineScrubber value={10} min={0} max={100} onChange={onChange} onCommit={onCommit} />);
    const slider = screen.getByRole('slider');
    fireEvent.change(slider, { target: { value: '55' } });
    fireEvent.mouseUp(slider);
    expect(onCommit).toHaveBeenCalledWith(55);
  });
});
