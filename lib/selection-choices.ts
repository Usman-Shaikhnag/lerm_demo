import sampleChoices from '@/constants/sample-choices.json';
import * as SecureStore from 'expo-secure-store';
import { useEffect, useState } from 'react';

export type Choice = { value: string; label: string };
export type ChoiceLists = Record<string, Choice[]>;
/** `fromServer` is false while the built-in lists stand in: only correct values against the lab's. */
export type LabChoices = { lists: ChoiceLists; fromServer: boolean };

// One answer per model for the app's run: a lab's choices change only with its code.
const known = new Map<string, Promise<ChoiceLists>>();

async function loadChoices(model: string): Promise<ChoiceLists> {
    const sessionId = await SecureStore.getItemAsync('session_id');
    const serverUrl = await SecureStore.getItemAsync('server_url');
    const response = await fetch(`${serverUrl}/mobile/model_fields`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Cookie': `session_id=${sessionId}` },
        body: JSON.stringify({ jsonrpc: '2.0', params: { model } }),
    });
    const fields = (await response.json()).result?.fields || {};
    const lists: ChoiceLists = {};
    for (const [name, field] of Object.entries<any>(fields)) {
        if (Array.isArray(field?.selection)) {
            lists[name] = field.selection.map(([value, label]: [string, string]) => ({ value: String(value), label }));
        }
    }
    return lists;
}

/**
 * The lab's own choices for `model`'s selection fields. Labs rename them (one lab's Sample
 * Condition is Acceptable / Non-Acceptable, not Satisfactory / Non-Satisfactory), so the
 * app's built-in lists are only what it shows until the server's answer arrives, or if it fails.
 */
export function useSelectionChoices(model: string, builtIn: ChoiceLists): LabChoices {
    const [answer, setAnswer] = useState<LabChoices>({ lists: builtIn, fromServer: false });
    useEffect(() => {
        let current = true;
        if (!known.has(model)) {
            known.set(model, loadChoices(model).catch((err) => { known.delete(model); throw err; }));
        }
        known.get(model)!
            .then((server) => {
                if (!current) return;
                const merged: ChoiceLists = { ...builtIn };
                for (const name of Object.keys(builtIn)) if (server[name]?.length) merged[name] = server[name];
                setAnswer({ lists: merged, fromServer: true });
            })
            .catch((err) => console.warn('Could not load choices for', model, err));
        return () => { current = false; };
    }, [model]); // eslint-disable-line react-hooks/exhaustive-deps
    return answer;
}

/** `value` if the lab offers it, else the lab's first choice (for defaults the app picked). */
export function validChoice(value: string | undefined, choices: Choice[]): string {
    return value && choices.some((c) => c.value === value) ? value : (choices[0]?.value ?? value ?? '');
}

type ChoiceField = { default: string; choices: string[][] };
const asChoices = (field: ChoiceField) => field.choices.map(([value, label]) => ({ value, label }));

/** The sample choice fields' built-in lists and defaults (constants/sample-choices.json). */
export const SAMPLE_CHOICE_FALLBACKS: ChoiceLists = Object.fromEntries(
    Object.entries(sampleChoices.fields as Record<string, ChoiceField>).map(([name, field]) => [name, asChoices(field)]));
export const SAMPLE_DEFAULTS: Record<string, string> = Object.fromEntries(
    Object.entries(sampleChoices.fields as Record<string, ChoiceField>).map(([name, field]) => [name, field.default]));
