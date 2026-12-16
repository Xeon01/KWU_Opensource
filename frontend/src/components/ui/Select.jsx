import { useId } from 'react';
import './Select.css';

export default function Select({ label, helper, error, options, id, className = '', ...props }) {
  const autoId = useId();
  const selectId = id || autoId;
  const helpId = `${selectId}-help`;
  return (
    <div className={`field ${className}`}>
      <label className="field__label" htmlFor={selectId}>{label}</label>
      <div className={`field__control field__control--select${error ? ' field__control--error' : ''}`}>
        <select id={selectId} aria-invalid={Boolean(error)} aria-describedby={error || helper ? helpId : undefined} {...props}>
          {options.map(({ value, label: optionLabel, disabled }) => (
            <option key={value} value={value} disabled={disabled}>{optionLabel}</option>
          ))}
        </select>
      </div>
      {(error || helper) && <p id={helpId} role={error ? 'alert' : undefined} className={`field__help${error ? ' field__help--error' : ''}`}>{error || helper}</p>}
    </div>
  );
}
