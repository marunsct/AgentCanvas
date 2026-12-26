/** Fields of settings that are saved as they are typed. */
import { type InputHTMLAttributes, type TextareaHTMLAttributes, useId, useState } from "react";

/**
 * What a field shows of a setting that is saved as it is typed: it keeps what is typed while that is not a valid value
 * yet ("0.0" on the way to "0.05"), and shows the setting again when it changes elsewhere (undo, redo, the Copilot); an
 * uncontrolled field kept showing the old value.
 */
function useSettingText<T>(value: T, toText: (v: T) => string, fromText: (raw: string) => T | undefined) {
  const [text, setText] = useState(() => toText(value));
  const [shown, setShown] = useState(value);
  if (JSON.stringify(value) !== JSON.stringify(shown)) {
    setShown(value);
    if (JSON.stringify(fromText(text)) !== JSON.stringify(value)) setText(toText(value));
  }
  return [text, setText] as const;
}

export function SettingInput<T>({ value, toText, fromText, onText, ...rest }: {
  value: T; toText: (v: T) => string; fromText: (raw: string) => T | undefined; onText: (raw: string) => void;
} & Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  const [text, setText] = useSettingText(value, toText, fromText);
  return <input {...rest} value={text} onChange={(e) => { setText(e.target.value); onText(e.target.value); }} />;
}

export interface NumberRule {
  min: number;
  above?: boolean; // more than `min`, not `min` itself
  max?: number;
  whole?: boolean;
}

/** Why a number cannot be used, as the end of a sentence that starts with its field's name; null when it can. */
export function numberProblem(n: number, { min, above, max, whole }: NumberRule): string | null {
  if (Number.isFinite(n) && (above ? n > min : n >= min) && (max === undefined || n <= max) && (!whole || Number.isInteger(n))) return null;
  const kind = whole ? "a whole number" : "a number";
  return `must be ${kind} ${max !== undefined ? `from ${min} to ${max}` : above ? `above ${min}` : `of ${min} or more`}`;
}

const numberText = (v: number | null | undefined) => (v == null ? "" : String(v));
const textNumber = (raw: string) => (raw.trim() === "" ? null : Number(raw));

/**
 * A number, saved as it is typed once it can be used; one that cannot be says why under the field and what is still
 * saved (the server used to refuse the whole edit, in its own words). Empty is `null`, "not set"; a setting that
 * always has a value (`required`) can be emptied to type another one, and shows its value again when left empty.
 */
export function NumberSetting({ label, name = label, value, rule, required = false, onNumber, ...rest }: {
  label: string; name?: string; value: number | null | undefined; rule: NumberRule; required?: boolean;
  onNumber: (n: number | null) => void;
} & Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "onBlur" | "type" | "required">) {
  const id = useId();
  const [text, setText] = useSettingText<number | null>(value ?? null, numberText, textNumber);
  const [found, setFound] = useState<{ text: string; problem: string } | null>(null);
  const problem = found?.text === text ? found.problem : null; // it is about what was typed, not what undo put there
  const check = (input: HTMLInputElement, left: boolean) => {
    const n = input.validity?.badInput ? NaN : textNumber(input.value); // "-" and "1e" read as ""
    const said = n === null ? null : numberProblem(n, rule);
    // 0 may be the start of 0.05: nothing is wrong until the field is left
    setFound(said && (left || n !== 0 || rule.whole) ? { text: input.value, problem: said } : null);
    return { n, ok: said === null };
  };
  return (
    <label>
      {label}
      <input {...rest} type="number" min={rule.min} max={rule.max} aria-label={name} value={text}
        aria-invalid={Boolean(problem)} aria-describedby={problem ? id : undefined} className={problem ? "invalid" : undefined}
        onChange={(e) => {
          setText(e.target.value);
          const { n, ok } = check(e.target, false);
          if (ok && !(n === null && required)) onNumber(n);
        }}
        onBlur={(e) => {
          const { n } = check(e.target, true);
          if (n === null && required) setText(numberText(value));
        }} />
      {problem && <span id={id} className="field-error" role="alert">{label} {problem}. {value == null ? "It is still not set." : `It is still ${value}.`}</span>}
    </label>
  );
}

/** A line or more of text, saved as it is typed (on blur, a reload while typing lost it without a word). */
export function TextSetting({ value, onText, multiline, ...rest }: {
  value: string; onText: (raw: string) => void; multiline?: boolean;
} & Omit<InputHTMLAttributes<HTMLInputElement> & TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "onChange">) {
  const [text, setText] = useSettingText(value, (v) => v, (v) => v);
  const change = (raw: string) => { setText(raw); onText(raw); };
  return multiline
    ? <textarea {...rest} value={text} onChange={(e) => change(e.target.value)} />
    : <input {...rest} value={text} onChange={(e) => change(e.target.value)} />;
}
