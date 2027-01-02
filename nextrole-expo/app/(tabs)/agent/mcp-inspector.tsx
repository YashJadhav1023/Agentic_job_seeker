import { router } from 'expo-router';
import { Send } from 'lucide-react-native';
import React, { useState } from 'react';

import { ActionButton, asHref, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';

import { Chips, Field, MonoBlock, Notice, Screen } from './_layout';

type Method = 'initialize' | 'tools/list' | 'tools/call';

const TEMPLATES: Record<Method, string> = {
  initialize: '{\n  "protocolVersion": "2025-03-26",\n  "capabilities": {}\n}',
  'tools/list': '{}',
  'tools/call': '{\n  "name": "hub_status",\n  "arguments": {}\n}',
};

export default function McpInspectorScreen() {
  const { tools, serverUrl, getToolByName, liveApi } = useStoreSelector(
    (s) => ({
      tools: s.tools,
      serverUrl: s.serverUrl,
      getToolByName: s.getToolByName,
      liveApi: s.liveApi,
    }),
    shallowEqual
  );
  const [method, setMethod] = useState<Method>('tools/list');
  const [params, setParams] = useState(TEMPLATES['tools/list']);
  const [error, setError] = useState<string>();
  const [exchange, setExchange] = useState<{ request: string; response: string } | null>(null);
  const [gated, setGated] = useState<string | null>(null);

  const pick = (next: Method) => {
    setMethod(next);
    setParams(TEMPLATES[next]);
    setExchange(null);
    setError(undefined);
    setGated(null);
  };

  const send = () => {
    setGated(null);
    setExchange(null);
    let parsed: { name?: string; arguments?: Record<string, unknown> };
    try {
      parsed = JSON.parse(params);
    } catch {
      return setError('Params must be valid JSON.');
    }
    setError(undefined);

    const request = JSON.stringify({ jsonrpc: '2.0', id: 1, method, params: parsed }, null, 2);
    if (liveApi) {
      if (method === 'tools/call') {
        const tool = getToolByName(parsed?.name ?? '');
        if (!tool) return setError('Unknown tool name.');
        // The inspector must not be a way around the receipt sheet.
        if (!tool.readOnly && !(tool.acceptsDryRun && parsed.arguments?.dry_run === true)) return setGated(tool.name);
      }
      liveApi
        .mcp({ jsonrpc: '2.0', id: 1, method, params: parsed })
        .then((reply) => setExchange({ request, response: JSON.stringify(reply, null, 2) }))
        .catch((failure) => setError(failure instanceof Error ? failure.message : 'The server did not answer.'));
      return;
    }

    let result: unknown;
    if (method === 'initialize') result = { protocolVersion: '2025-03-26', serverInfo: { name: 'nextrole-hub (mock)' } };
    else if (method === 'tools/list') result = { total: tools.length, tools: tools.map((t) => t.name) };
    else {
      const tool = getToolByName(parsed?.name ?? '');
      if (!tool) return setError('Unknown tool name.');
      // The inspector must not be a way around the receipt sheet.
      const practice = tool.acceptsDryRun && parsed.arguments?.dry_run !== false;
      if (!tool.readOnly && !practice) return setGated(tool.name);
      result = { content: [{ type: 'text', text: `${tool.name}: ok (mock)` }], isError: false };
    }

    setExchange({
      request: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params: parsed }, null, 2),
      response: JSON.stringify({ jsonrpc: '2.0', id: 1, result }, null, 2),
    });
  };

  return (
    <Screen title="MCP inspector" subtitle={`POST ${serverUrl}/mcp`}>
      <Notice
        text={
          liveApi
            ? 'Diagnostic view. Read-only and practice calls go to your server; the access token is never shown.'
            : 'Diagnostic view. Responses are simulated and the access token is never shown.'
        }
      />
      <Chips<Method>
        label="Method"
        options={(Object.keys(TEMPLATES) as Method[]).map((m) => ({ value: m, label: m }))}
        value={method}
        onChange={pick}
      />
      <Field label="Params (JSON)" value={params} onChangeText={setParams} error={error} mono multiline />
      <ActionButton label="Send request" icon={Send} onPress={send} />
      {gated ? (
        <>
          <Notice tone="attention" text={`${gated} changes data. Run it from the tool screen, which asks you to confirm.`} />
          <ActionButton label="Open tool" variant="secondary" onPress={() => router.push(asHref(`/(tabs)/agent/tool/${gated}`))} />
        </>
      ) : null}
      {exchange ? (
        <>
          <ThemedText variant="title">Request</ThemedText>
          <MonoBlock text={exchange.request} />
          <ThemedText variant="title">Response</ThemedText>
          <MonoBlock text={exchange.response} />
        </>
      ) : null}
    </Screen>
  );
}
