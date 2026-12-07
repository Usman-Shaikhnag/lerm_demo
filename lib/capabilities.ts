// What the lab's server supports: its contract version and feature map.
//
// Fetched once per session (after sign-in, or on start-up when a stored session
// skips sign-in) and kept here and in SecureStore. Screens ask `useFeatures()`
// and hide whatever is off. Never decides anything by which lab it is.
import * as SecureStore from 'expo-secure-store';
import { useEffect, useState } from 'react';

/** The contract version this app speaks (see GLOSSARY.md "Contract version"). */
export const APP_CONTRACT_VERSION = 1;

export type Feature = 'add_edit_sample' | 'sample_allotment' | 'documents' | 'pdf_report' | 'group_tabs';
export type Features = Record<Feature, boolean>;

/** Login, menus, lists, view, edit, create, action buttons, related-record search and
 *  field updates are always available; every optional feature starts off. */
export const BASIC_FEATURES: Features = {
  add_edit_sample: false,
  sample_allotment: false,
  documents: false,
  pdf_report: false,
  group_tabs: false,
};

/** `app_outdated`: server speaks a newer contract; `server_outdated`: an older one. */
export type Mismatch = 'app_outdated' | 'server_outdated' | null;

export interface Capabilities {
  contractVersion: number;
  features: Features;
  mismatch: Mismatch;
}

export const MISMATCH_MESSAGES: Record<Exclude<Mismatch, null>, string> = {
  app_outdated: "This app is older than your lab's server. Please update the app.",
  server_outdated: "Your lab's server needs updating to work fully with this app. Please tell your administrator.",
};

const STORE_KEY = 'capabilities';
let current: Capabilities | null = null;

const BASIC: Capabilities = { contractVersion: 0, features: BASIC_FEATURES, mismatch: null };

/** Turn the server's answer into what the app will use. Version 0 = no capabilities request. */
export function interpret(contractVersion: number, serverFeatures: Partial<Record<string, unknown>>): Capabilities {
  if (contractVersion > APP_CONTRACT_VERSION) {
    return { contractVersion, features: BASIC_FEATURES, mismatch: 'app_outdated' };
  }
  if (contractVersion < APP_CONTRACT_VERSION) {
    return { contractVersion, features: BASIC_FEATURES, mismatch: contractVersion > 0 ? 'server_outdated' : null };
  }
  const features = { ...BASIC_FEATURES };
  (Object.keys(features) as Feature[]).forEach((k) => {
    features[k] = serverFeatures[k] === true;
  });
  return { contractVersion, features, mismatch: null };
}

/** Ask the server what it supports and keep the answer for this session. */
export async function refreshCapabilities(serverUrl: string, sessionId: string): Promise<Capabilities> {
  let caps: Capabilities = BASIC;
  try {
    const response = await fetch(`${serverUrl}/mobile/capabilities`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Cookie: `session_id=${sessionId}`,
        'ngrok-skip-browser-warning': 'true',
      },
      body: JSON.stringify({ jsonrpc: '2.0', params: {} }),
    });
    if (response.ok) {
      const data = await response.json();
      const result = data?.result;
      if (result?.success && typeof result.contract_version === 'number') {
        caps = interpret(result.contract_version, result.features || {});
      }
    }
    // 404 (an old server without the request) or anything unexpected: basic features.
  } catch (e) {
    // Network trouble: basic features for now, ask again next time.
    console.warn('Capabilities request failed; using basic features:', e);
    return BASIC;
  }
  current = caps;
  await SecureStore.setItemAsync(STORE_KEY, JSON.stringify(caps));
  return caps;
}

/** This session's capabilities; asks the server only if this session hasn't yet. */
export async function ensureCapabilities(): Promise<Capabilities> {
  if (current) return current;
  const serverUrl = await SecureStore.getItemAsync('server_url');
  const sessionId = await SecureStore.getItemAsync('session_id');
  if (!serverUrl || !sessionId) return BASIC;
  return refreshCapabilities(serverUrl, sessionId);
}

/** The kept answer, without asking the server (memory, else SecureStore, else basic). */
export async function getCapabilities(): Promise<Capabilities> {
  if (current) return current;
  try {
    const stored = await SecureStore.getItemAsync(STORE_KEY);
    if (stored) {
      current = JSON.parse(stored) as Capabilities;
      return current;
    }
  } catch {
    // fall through to basic
  }
  return BASIC;
}

export async function clearCapabilities(): Promise<void> {
  current = null;
  await SecureStore.deleteItemAsync(STORE_KEY);
}

/** Feature map for a screen. Starts from the kept answer (basic until loaded). */
export function useFeatures(): Features {
  const [features, setFeatures] = useState<Features>(current?.features ?? BASIC_FEATURES);
  useEffect(() => {
    let alive = true;
    getCapabilities().then((c) => {
      if (alive) setFeatures(c.features);
    });
    return () => {
      alive = false;
    };
  }, []);
  return features;
}
