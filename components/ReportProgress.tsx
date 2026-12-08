import { COLORS } from '@/constants/colors';
import React, { useCallback, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';

/**
 * A screen-covering "Preparing report…" while a report is fetched. A plain view rather than
 * a Modal, so the share sheet that follows can open over it. It also blocks taps meanwhile.
 */
export default function ReportProgress({ visible, message = 'Preparing report…' }: { visible: boolean; message?: string }) {
    if (!visible) return null;
    return (
        <View style={styles.overlay} pointerEvents="auto">
            <View style={styles.box}>
                <ActivityIndicator size="large" color={COLORS.primary} />
                <Text style={styles.text}>{message}</Text>
                <Text style={styles.hint}>Large reports can take a minute.</Text>
            </View>
        </View>
    );
}

/** `busy` is true while any function wrapped with `track` runs. */
export function useReportProgress() {
    const [busy, setBusy] = useState(false);
    const track = useCallback(<A extends unknown[]>(fn: (...args: A) => Promise<unknown>) =>
        async (...args: A) => {
            setBusy(true);
            try {
                await fn(...args);
            } finally {
                setBusy(false);
            }
        }, []);
    return { busy, track };
}

const styles = StyleSheet.create({
    overlay: {
        ...StyleSheet.absoluteFillObject,
        backgroundColor: 'rgba(0,0,0,0.35)',
        justifyContent: 'center',
        alignItems: 'center',
        zIndex: 1000,
        elevation: 1000,
    },
    box: { backgroundColor: COLORS.white, borderRadius: 12, paddingVertical: 24, paddingHorizontal: 32, alignItems: 'center', minWidth: 220 },
    text: { marginTop: 14, fontSize: 16, fontWeight: '600', color: COLORS.text },
    hint: { marginTop: 4, fontSize: 13, color: COLORS.textLight },
});
