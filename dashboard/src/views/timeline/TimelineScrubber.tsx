import { useRef } from 'react';

interface Props {
  value: number;
  min: number;
  max: number;
  onChange: (v: number) => void;
  onCommit: (v: number) => void;
}

export function TimelineScrubber({ value, min, max, onChange, onCommit }: Props) {
  const lastRef = useRef(value);
  return (
    <input
      type="range"
      role="slider"
      aria-label="Tick scrubber"
      min={min}
      max={max}
      value={value}
      onChange={e => {
        const v = Number(e.target.value);
        lastRef.current = v;
        onChange(v);
      }}
      onMouseUp={() => onCommit(lastRef.current)}
      onTouchEnd={() => onCommit(lastRef.current)}
      onKeyUp={() => onCommit(lastRef.current)}
      style={{ width: '100%' }}
    />
  );
}
