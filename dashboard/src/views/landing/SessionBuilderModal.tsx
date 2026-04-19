import { useState } from 'react';
import { useNavigate } from 'react-router';
import { useScenarios } from '@/api/queries/useScenarios';
import { useBaseData } from '@/api/queries/useBaseData';
import { useCreateSession } from '@/api/queries/mutations/useCreateSession';
import { useSaveScenario } from '@/api/queries/mutations/useSaveScenario';
import type { CustomEvent, ComposedSessionInput } from '@/api/types';

interface Props { onClose: () => void; }

export function SessionBuilderModal({ onClose }: Props) {
  const { data: scenarios } = useScenarios();
  const { data: baseDataSets } = useBaseData();
  const create = useCreateSession();
  const save = useSaveScenario();
  const navigate = useNavigate();

  const [selectedPreset, setSelectedPreset] = useState<string | null>(null);
  const [baseData, setBaseData] = useState<string>('data/world_2026');
  const [duration, setDuration] = useState<number>(100);
  const [name, setName] = useState<string>('');
  const [useGdelt, setUseGdelt] = useState<boolean>(false);
  const [gdeltStart, setGdeltStart] = useState<string>('2020-01-01');
  const [gdeltEnd, setGdeltEnd] = useState<string>('2022-12-31');
  const [events, setEvents] = useState<CustomEvent[]>([]);
  const [saveFilename, setSaveFilename] = useState<string>('');

  const runPreset = async (scenario: string) => {
    setSelectedPreset(scenario);
    const { session_id } = await create.mutateAsync({ scenario_path: `scenarios/${scenario}.yaml` });
    onClose();
    navigate(`/s/${session_id}/t/0`);
  };

  const runComposed = async () => {
    const input: ComposedSessionInput = {
      base_data: baseData,
      duration_ticks: duration,
      name: name || undefined,
      gdelt_range: useGdelt ? { start: gdeltStart, end: gdeltEnd } : null,
      events,
    };
    const { session_id } = await create.mutateAsync(input);
    onClose();
    navigate(`/s/${session_id}/t/0`);
  };

  const doSaveScenario = async () => {
    if (!saveFilename) return;
    await save.mutateAsync({
      filename: saveFilename,
      base_data: baseData,
      duration_ticks: duration,
      name: name || undefined,
      gdelt_range: useGdelt ? { start: gdeltStart, end: gdeltEnd } : null,
      events,
    });
  };

  const addEvent = () => setEvents([...events, { tick: 1, type: 'sanction_imposed' }]);
  const updateEvent = (i: number, patch: Partial<CustomEvent>) =>
    setEvents(events.map((e, idx) => idx === i ? { ...e, ...patch } : e));
  const removeEvent = (i: number) => setEvents(events.filter((_, idx) => idx !== i));

  return (
    <div
      role="dialog" aria-modal aria-labelledby="builder-title"
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100,
      }}
      onClick={onClose}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: 'var(--bg-panel)', border: '1px solid var(--border-subtle)',
          borderRadius: 6, padding: 20, width: 640, maxHeight: '85vh', overflow: 'auto',
        }}
      >
        <h2 id="builder-title" style={{ marginTop: 0, marginBottom: 16 }}>New Session</h2>

        {/* Preset shortcut */}
        <section style={section}>
          <label style={label}>LOAD PRESET (optional)</label>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {scenarios?.map(s => (
              <button
                key={s.name}
                type="button"
                onClick={() => runPreset(s.name)}
                disabled={create.isPending}
                style={{
                  ...pillBtn,
                  borderColor: selectedPreset === s.name ? 'var(--text-accent)' : 'var(--border-subtle)',
                }}
              >{s.name}</button>
            ))}
          </div>
          <div style={{ color: 'var(--text-muted)', fontSize: 11, marginTop: 4 }}>
            Click any preset above to run immediately, or compose your own below.
          </div>
        </section>

        <hr style={{ border: 0, borderTop: '1px solid var(--border-subtle)', margin: '16px 0' }}/>

        {/* Base data */}
        <section style={section}>
          <label style={label}>STARTING WORLD</label>
          <select value={baseData} onChange={e => setBaseData(e.target.value)} style={input}>
            {baseDataSets?.map(b => (
              <option key={b.path} value={b.path}>
                {b.name}{b.entity_count ? ` (${b.entity_count} entities)` : ''}
              </option>
            ))}
          </select>
        </section>

        {/* Duration + name */}
        <section style={section}>
          <div style={{ display: 'flex', gap: 12 }}>
            <div style={{ flex: 1 }}>
              <label style={label}>DURATION (ticks)</label>
              <input
                type="number" min={1} value={duration}
                onChange={e => setDuration(Number(e.target.value))}
                style={input}
              />
            </div>
            <div style={{ flex: 1 }}>
              <label style={label}>NAME (optional)</label>
              <input
                type="text" value={name}
                onChange={e => setName(e.target.value)}
                placeholder="e.g. my_2020_replay"
                style={input}
              />
            </div>
          </div>
        </section>

        {/* GDELT range */}
        <section style={section}>
          <label style={{ ...label, display: 'flex', alignItems: 'center', gap: 8 }}>
            <input type="checkbox" checked={useGdelt} onChange={e => setUseGdelt(e.target.checked)}/>
            INCLUDE GDELT EVENTS (real-world)
          </label>
          {useGdelt && (
            <div style={{ display: 'flex', gap: 8, marginTop: 4 }}>
              <input
                type="date" value={gdeltStart}
                onChange={e => setGdeltStart(e.target.value)}
                style={{ ...input, flex: 1 }}
              />
              <span style={{ color: 'var(--text-muted)', padding: '6px 0' }}>to</span>
              <input
                type="date" value={gdeltEnd}
                onChange={e => setGdeltEnd(e.target.value)}
                style={{ ...input, flex: 1 }}
              />
            </div>
          )}
        </section>

        {/* Custom events */}
        <section style={section}>
          <label style={label}>
            HYPOTHETICAL EVENTS ({events.length})
            <button type="button" onClick={addEvent} style={{
              marginLeft: 8, padding: '2px 8px', fontSize: 11,
              background: 'var(--bg-tile)', border: '1px solid var(--border-subtle)',
              color: 'var(--text-primary)', borderRadius: 3, cursor: 'pointer',
            }}>+ add</button>
          </label>
          {events.map((ev, i) => (
            <div key={i} style={{
              display: 'flex', gap: 4, marginBottom: 4, alignItems: 'center',
              background: 'var(--bg-tile)', padding: 6, borderRadius: 4,
            }}>
              <input type="number" min={0} value={ev.tick}
                onChange={e => updateEvent(i, { tick: Number(e.target.value) })}
                style={{ ...input, width: 60 }} title="tick"/>
              <input type="text" value={ev.type} placeholder="type"
                onChange={e => updateEvent(i, { type: e.target.value })}
                style={{ ...input, flex: 1 }} title="event type"/>
              <input type="text" value={ev.source ?? ''} placeholder="source"
                onChange={e => updateEvent(i, { source: e.target.value })}
                style={{ ...input, flex: 1 }} title="source entity"/>
              <input type="text" value={ev.target ?? ''} placeholder="target"
                onChange={e => updateEvent(i, { target: e.target.value })}
                style={{ ...input, flex: 1 }} title="target entity"/>
              <button type="button" onClick={() => removeEvent(i)} style={{
                background: 'transparent', border: 0, color: 'var(--text-muted)',
                cursor: 'pointer', fontSize: 14, padding: '0 6px',
              }}>×</button>
            </div>
          ))}
        </section>

        {/* Save-as-preset */}
        <section style={section}>
          <label style={label}>SAVE AS PRESET (optional)</label>
          <div style={{ display: 'flex', gap: 8 }}>
            <input
              type="text" value={saveFilename}
              onChange={e => setSaveFilename(e.target.value)}
              placeholder="my_scenario.yaml"
              style={{ ...input, flex: 1 }}
            />
            <button
              type="button"
              onClick={doSaveScenario}
              disabled={!saveFilename || save.isPending}
              style={{ ...btnGhost, padding: '6px 12px' }}
            >{save.isPending ? 'Saving…' : 'Save'}</button>
          </div>
        </section>

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 16 }}>
          <button type="button" onClick={onClose} style={btnGhost}>Cancel</button>
          <button
            type="button" onClick={runComposed}
            disabled={create.isPending || !baseData || duration < 1}
            style={btnPrimary}
          >
            {create.isPending ? 'Starting…' : 'Run'}
          </button>
        </div>
      </div>
    </div>
  );
}

const section: React.CSSProperties = { marginBottom: 12 };
const label: React.CSSProperties = {
  display: 'block', marginBottom: 4, fontSize: 11,
  color: 'var(--text-muted)', textTransform: 'uppercase',
  letterSpacing: 0.5,
};
const input: React.CSSProperties = {
  display: 'block', width: '100%', padding: '6px 8px',
  background: 'var(--bg-tile)', border: '1px solid var(--border-subtle)',
  color: 'var(--text-primary)', borderRadius: 4, fontSize: 13,
  fontFamily: 'var(--font-sans)',
};
const btnPrimary: React.CSSProperties = {
  padding: '8px 16px', borderRadius: 4, fontSize: 14,
  background: 'var(--text-accent)', color: 'var(--bg-app)',
  border: 0, cursor: 'pointer', fontWeight: 600,
};
const btnGhost: React.CSSProperties = {
  padding: '8px 16px', borderRadius: 4, fontSize: 14,
  background: 'transparent', color: 'var(--text-primary)',
  border: '1px solid var(--border-subtle)', cursor: 'pointer',
};
const pillBtn: React.CSSProperties = {
  padding: '4px 10px', borderRadius: 3, fontSize: 12,
  background: 'var(--bg-tile)', color: 'var(--text-primary)',
  border: '1px solid var(--border-subtle)',
  cursor: 'pointer',
};
