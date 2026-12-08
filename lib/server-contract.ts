// What the lab's server supports: its contract version and feature map.
//
// Fetched once per session (after sign-in, or on start-up when a stored session
// skips sign-in) and kept here and in SecureStore. Screens ask `useFeatures()`
// and hide whatever is off; they update when the answer arrives. Never decides
// anything by which lab it is.
import * as SecureStore from 'expo-secure-store';
import { useEffect, useState } from 'react';

/** The contract version this app speaks (see GLOSSARY.md "Contract version"). */
export const APP_CONTRACT_VERSION = 1;

export type Feature = 'add_edit_sample' | 'sample_allotment' | 'documents' | 'pdf_report' | 'group_tabs' | 'sample_review';
export type Features = Record<Feature, boolean>;

/** Login, menus, lists, view, edit, create, action buttons, related-record search and
 *  field updates are always available; every optional feature starts off. */
export const BASIC_FEATURES: Features = {
  add_edit_sample: false,
  sample_allotment: false,
  documents: false,
  pdf_report: false,
  group_tabs: false,
  sample_review: false,
};

/** `app_outdated`: server speaks a newer contract; `server_outdated`: an older one. */
export type Mismatch = 'app_outdated' | 'server_outdated' | null;

/** The server's side of the mobile contract, as this app will use it. */
export interface ServerContract {
  contractVersion: number;
  features: Features;
  mismatch: Mismatch;
}

export const MISMATCH_MESSAGES: Record<Exclude<Mismatch, null>, string> = {
  app_outdated: "This app is older than your lab's server. Please update the app.",
  server_outdated: "Your lab's server needs updating to work fully with this app. Please tell your administrator.",
};

const STORE_KEY = 'server_contract';
let current: ServerContract | null = null;
const listeners = new Set<(contract: ServerContract) => void>();

/** Not known yet (or the server couldn't be reached): basic features, no message. */
const UNKNOWN: ServerContract = { contractVersion: 0, features: BASIC_FEATURES, mismatch: null };

function setCurrent(contract: ServerContract | null) {
  current = contract;
  listeners.forEach((listener) => listener(contract ?? UNKNOWN));
}

/** Turn the server's answer into what the app will use. Version 0 = a server without
 *  the capabilities request: basic features, and "server needs updating". */
export function interpret(contractVersion: number, serverFeatures: Partial<Record<string, unknown>>): ServerContract {
  if (contractVersion > APP_CONTRACT_VERSION) {
    return { contractVersion, features: BASIC_FEATURES, mismatch: 'app_outdated' };
  }
  if (contractVersion < APP_CONTRACT_VERSION) {
    return { contractVersion, features: BASIC_FEATURES, mismatch: 'server_outdated' };
  }
  const features = { ...BASIC_FEATURES };
  (Object.keys(features) as Feature[]).forEach((k) => {
    features[k] = serverFeatures[k] === true;
  });
  return { contractVersion, features, mismatch: null };
}

/** Ask the server what it supports and keep the answer for this session. */
export async function refreshServerContract(serverUrl: string, sessionId: string): Promise<ServerContract> {
  let contract: ServerContract;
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
    const result = response.ok ? (await response.json())?.result : undefined;
    if (response.status === 404) {
      // An old server without the request: contract version 0.
      contract = interpret(0, {});
    } else if (result?.success && typeof result.contract_version === 'number') {
      contract = interpret(result.contract_version, result.features || {});
    } else {
      // Server error, expired session, unexpected answer: don't conclude anything yet.
      console.warn('Capabilities request gave no answer; using basic features for now.');
      return UNKNOWN;
    }
  } catch (e) {
    // Network trouble: basic features for now, ask again next time.
    console.warn('Capabilities request failed; using basic features:', e);
    return UNKNOWN;
  }
  setCurrent(contract);
  await SecureStore.setItemAsync(STORE_KEY, JSON.stringify(contract));
  return contract;
}

/** This session's answer; asks the server only if this session hasn't yet. */
export async function ensureServerContract(): Promise<ServerContract> {
  if (current) return current;
  const serverUrl = await SecureStore.getItemAsync('server_url');
  const sessionId = await SecureStore.getItemAsync('session_id');
  if (!serverUrl || !sessionId) return UNKNOWN;
  return refreshServerContract(serverUrl, sessionId);
}

/** The kept answer, without asking the server (memory, else SecureStore, else unknown). */
export async function getServerContract(): Promise<ServerContract> {
  if (current) return current;
  try {
    const stored = await SecureStore.getItemAsync(STORE_KEY);
    if (stored) {
      setCurrent(JSON.parse(stored) as ServerContract);
      return current ?? UNKNOWN;
    }
  } catch {
    // fall through to unknown
  }
  return UNKNOWN;
}

export async function clearServerContract(): Promise<void> {
  setCurrent(null);
  await SecureStore.deleteItemAsync(STORE_KEY);
}

/** Feature map for a screen: the kept answer (basic until known), updated when it arrives. */
export function useFeatures(): Features {
  const [features, setFeatures] = useState<Features>(current?.features ?? BASIC_FEATURES);
  useEffect(() => {
    let alive = true;
    const listener = (contract: ServerContract) => setFeatures(contract.features);
    listeners.add(listener);
    getServerContract().then((contract) => {
      if (alive) setFeatures(contract.features);
    });
    return () => {
      alive = false;
      listeners.delete(listener);
    };
  }, []);
  return features;
}
