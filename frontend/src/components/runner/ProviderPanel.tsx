import React, { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { ProviderSettings } from '../../types';
import { errorText } from '../../utils/errors';
import { BUTTON_SECONDARY, CARD, FIELD, cx } from '../ui/primitives';

const CLOUD_KEYS = [
  { field: 'openai_api_key', label: 'OpenAI', configured: 'has_openai_key' },
  { field: 'anthropic_api_key', label: 'Anthropic', configured: 'has_anthropic_key' },
  { field: 'gemini_api_key', label: 'Google Gemini', configured: 'has_gemini_key' },
] as const;

/** oMLX address and model discovery, plus API keys. Keys go to the local backend only and are never shown again. */
export const ProviderPanel: React.FC<{
  defaultOmlxUrl: string;
  onAddModel: (provider: string, modelId: string) => void;
  onMessage: (msg: string) => void;
}> = ({ defaultOmlxUrl, onAddModel, onMessage }) => {
  const [status, setStatus] = useState<ProviderSettings | null>(null);
  const [chosenUrl, setChosenUrl] = useState<string | null>(null);
  const url = chosenUrl ?? status?.omlx_base_url ?? defaultOmlxUrl;
  const [omlxKey, setOmlxKey] = useState('');
  const [cloudKeys, setCloudKeys] = useState<Partial<Record<(typeof CLOUD_KEYS)[number]['field'], string>>>({});
  const [models, setModels] = useState<string[]>([]);
  const [reachable, setReachable] = useState<boolean | null>(null);

  useEffect(() => {
    api.getProviderSettings().then(setStatus).catch(() => {});
  }, []);

  const save = async (keys: Record<string, string>) => {
    const filled = Object.entries({ ...keys, omlx_api_key: omlxKey })
      .map(([field, key]) => [field, key.trim()])
      .filter(([, key]) => key);
    setStatus(await api.updateProviderSettings({ omlx_base_url: url, ...Object.fromEntries(filled) }));
    setOmlxKey('');
  };

  const handleDiscover = async () => {
    onMessage('Discovering local oMLX models...');
    try {
      await save({});
      const res = await api.discoverOmlxModels(url);
      setReachable(res.reachable);
      setModels(res.models);
      onMessage(
        res.reachable
          ? `Connected to oMLX (${res.models.length} model(s) discovered).`
          : `oMLX not reachable at ${res.base_url} (${res.error}). Start oMLX locally or use Mock/Hyperscaler models.`
      );
    } catch (err) {
      onMessage(`oMLX discovery error: ${errorText(err)}`);
    }
  };

  const handleSave = async () => {
    try {
      await save(cloudKeys);
      setCloudKeys({});
      onMessage('Provider settings saved for this local session.');
    } catch (err) {
      onMessage(`Provider settings error: ${errorText(err)}`);
    }
  };

  return (
    <div className={cx(CARD, 'p-4 space-y-3')}>
      <h3 className="text-sm font-semibold">Local oMLX (Apple Silicon) &amp; Hyperscaler Keys</h3>
      <div className="space-y-1">
        <label className="text-slate-400">oMLX OpenAI-Compatible Base URL</label>
        <div className="flex gap-2">
          <input value={url} onChange={e => setChosenUrl(e.target.value)} className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono" />
          <button onClick={handleDiscover} className="px-3 py-1.5 rounded-lg bg-sky-700 hover:bg-sky-600 text-white font-medium">
            Discover
          </button>
        </div>
        <input
          type="password"
          value={omlxKey}
          onChange={e => setOmlxKey(e.target.value)}
          placeholder={`oMLX API Key ${status?.has_omlx_key ? '(configured)' : '(optional)'}`}
          className={FIELD}
        />
        {reachable !== null && (
          <div className={reachable ? 'text-emerald-400' : 'text-amber-400'}>
            {reachable ? `Online: ${models.length} model(s) found` : 'Offline (check oMLX port)'}
          </div>
        )}
        {models.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pt-1">
            {models.map(mid => (
              <button key={mid} onClick={() => onAddModel('omlx', mid)} className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 hover:border-sky-500 font-mono">
                + {mid}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-2 pt-2 border-t border-slate-800">
        {CLOUD_KEYS.map(({ field, label, configured }) => (
          <input
            key={field}
            type="password"
            value={cloudKeys[field] ?? ''}
            onChange={e => setCloudKeys({ ...cloudKeys, [field]: e.target.value })}
            placeholder={`${label} API Key ${status?.[configured] ? '(configured)' : ''}`}
            className={FIELD}
          />
        ))}
        <button onClick={handleSave} className={cx(BUTTON_SECONDARY, 'font-medium')}>
          Save Provider Config
        </button>
      </div>
    </div>
  );
};
