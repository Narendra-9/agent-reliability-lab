import { useState } from 'react';
import { put } from './api.js';

const REASONS = { wrong: 'Did the wrong thing', untrue: 'Said something untrue', unhelpful: "Didn't help", slow: 'Too slow' };

// Thumbs under one answer. A click saves at once, and a second click takes it back.
export default function Rating({ path, start }) {
  const [{ thumb, reason }, setSaved] = useState(start);
  const [status, setStatus] = useState('');
  const save = async (next) => {
    setStatus('saving');
    try {
      await put(path, next);
      setSaved(next);
      setStatus('');
    } catch {
      setStatus('failed');
    }
  };
  const note = status === 'failed' ? 'Not saved. Try again.'
    : thumb === 'down' && !reason ? 'What went wrong?' : thumb ? 'Thanks, saved.' : '';
  return (
    <div className="rating">
      {['up', 'down'].map((name) => (
        <button key={name} type="button" className={`thumb ${name}`} aria-label={name === 'up' ? 'Good answer' : 'Bad answer'}
          aria-pressed={thumb === name} disabled={status === 'saving'}
          onClick={() => save({ thumb: thumb === name ? null : name, reason: null })}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 11v9H4v-9h3Zm0 0 4-8a2.5 2.5 0 0 1 2.5 2.9L13 9h5.5a2 2 0 0 1 2 2.3l-1.1 7a2 2 0 0 1-2 1.7H7" /></svg>
        </button>
      ))}
      <span className="said" role="status">{note}</span>
      {thumb === 'down' && (
        <div className="why" role="group" aria-label="What went wrong?">
          {Object.entries(REASONS).map(([key, label]) => (
            <button key={key} type="button" aria-pressed={reason === key} disabled={status === 'saving'}
              onClick={() => save({ thumb: 'down', reason: reason === key ? null : key })}>{label}</button>
          ))}
        </div>
      )}
    </div>
  );
}
