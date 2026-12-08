import { COLORS } from '@/constants/colors';
import * as SecureStore from 'expo-secure-store';
import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Alert, StyleSheet, Switch, Text, TextInput, View } from 'react-native';

const LINE_MODEL = 'eln.parameters.result';

type ResultLine = {
    id: number;
    parameter: string;
    resultType: string;
    resultChar: string;
    calculated: boolean;
    nablStatus: string;
};

async function mobileCall(path: string, params: object) {
    const sessionId = await SecureStore.getItemAsync('session_id');
    const serverUrl = await SecureStore.getItemAsync('server_url');
    const response = await fetch(`${serverUrl}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Cookie': `session_id=${sessionId}` },
        body: JSON.stringify({ jsonrpc: '2.0', params }),
    });
    const data = await response.json();
    return data.result;
}

const name = (value: any) => (Array.isArray(value) ? value[1] : value?.display_name ?? '');

/**
 * The ELN's parameter results, as the web form's table shows them. The lab refuses to
 * confirm an ELN until every row is ticked Calculated; each change saves on that row.
 */
export default function ElnResultsTable({ lines, readonly }: { lines: any[]; readonly: boolean }) {
    const [rows, setRows] = useState<ResultLine[]>([]);
    const [loading, setLoading] = useState(false);
    const [savingId, setSavingId] = useState<number | null>(null);

    const lineIds = (lines || []).map((l: any) => (typeof l === 'object' ? l.id : l)).join(',');

    const load = useCallback(async () => {
        const ids = lineIds ? lineIds.split(',').map(Number) : [];
        if (!ids.length) { setRows([]); return; }
        setLoading(true);
        try {
            const read = await Promise.all(ids.map((id) => mobileCall('/mobile/record_read', { model: LINE_MODEL, id })));
            setRows(read.filter((r) => r?.success).map((r) => {
                const d = r.data;
                return {
                    id: d.id,
                    parameter: name(d.parameter),
                    resultType: d.result_type || '',
                    resultChar: d.result_char || '',
                    calculated: !!d.calculated,
                    nablStatus: d.nabl_status || '',
                };
            }));
        } catch (err) {
            console.error('ELN results load error:', err);
        } finally {
            setLoading(false);
        }
    }, [lineIds]);

    useEffect(() => { load(); }, [load]);

    const save = async (row: ResultLine, values: object) => {
        setSavingId(row.id);
        try {
            const result = await mobileCall('/mobile/record_update', { model: LINE_MODEL, id: row.id, values });
            if (!result?.success) Alert.alert('Error', result?.error || 'Could not save the result.');
        } catch {
            Alert.alert('Error', 'Could not save the result.');
        } finally {
            setSavingId(null);
            load();
        }
    };

    const setRow = (id: number, patch: Partial<ResultLine>) =>
        setRows((current) => current.map((r) => (r.id === id ? { ...r, ...patch } : r)));

    if (loading && !rows.length) return <ActivityIndicator color={COLORS.primary} style={{ marginBottom: 20 }} />;
    if (!rows.length) return null;

    return (
        <View style={styles.group}>
            {rows.map((row, index) => (
                <View key={row.id} style={[styles.row, index > 0 && styles.rowDivider]}>
                    <Text style={styles.parameter}>{row.parameter}</Text>
                    <View style={styles.line}>
                        <Text style={styles.label}>Result</Text>
                        <TextInput
                            style={[styles.input, (readonly || row.resultType === 'number') && styles.readonlyInput]}
                            value={row.resultChar}
                            editable={!readonly && row.resultType !== 'number'}
                            onChangeText={(text) => setRow(row.id, { resultChar: text })}
                            onEndEditing={() => save(row, { result_char: row.resultChar })}
                        />
                    </View>
                    <View style={styles.line}>
                        <Text style={styles.label}>NABL status</Text>
                        <Text style={styles.value}>{row.nablStatus || '-'}</Text>
                    </View>
                    <View style={styles.line}>
                        <Text style={styles.label}>Calculated</Text>
                        {savingId === row.id ? <ActivityIndicator size="small" color={COLORS.primary} /> : (
                            <Switch
                                value={row.calculated}
                                disabled={readonly}
                                onValueChange={(value) => { setRow(row.id, { calculated: value }); save(row, { calculated: value }); }}
                                trackColor={{ true: COLORS.primary }}
                            />
                        )}
                    </View>
                </View>
            ))}
        </View>
    );
}

const styles = StyleSheet.create({
    group: { backgroundColor: COLORS.white, borderRadius: 10, paddingHorizontal: 16, marginBottom: 20, borderWidth: 1, borderColor: COLORS.border },
    row: { paddingVertical: 12 },
    rowDivider: { borderTopWidth: 1, borderTopColor: COLORS.border },
    parameter: { fontSize: 15, fontWeight: '600', color: COLORS.text, marginBottom: 8 },
    line: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', minHeight: 40 },
    label: { fontSize: 14, color: COLORS.textLight, fontWeight: '500' },
    value: { fontSize: 14, color: COLORS.text },
    input: { flex: 1, marginLeft: 16, borderWidth: 1, borderColor: COLORS.border, borderRadius: 8, paddingHorizontal: 10, height: 38, fontSize: 14, color: COLORS.text, textAlign: 'right' },
    readonlyInput: { color: COLORS.textLight, backgroundColor: COLORS.background },
});
