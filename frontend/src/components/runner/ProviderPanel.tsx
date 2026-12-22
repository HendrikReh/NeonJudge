import React, { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { ProviderSettings } from '../../types';
import { plural } from '../../utils/labels';
import { Badge, Button, Disclosure, FIELD, Field, cx } from '../ui/primitives';
import { useNotify } from '../ui/toast';

const CLOUD_KEYS = [
  { field: 'openai_api_key', label: 'OpenAI', configured: 'has_openai_key' },
  { field: 'anthropic_api_key', label: 'Anthropic', configured: 'has_anthropic_key' },
  { field: 'gemini_api_key', label: 'Google Gemini', configured: 'has_gemini_key' },
] as const;

/** oMLX address and model discovery, plus API keys. Keys go to the local backend only and are never shown again. */
export const ProviderPanel: React.FC<{
  defaultOmlxUrl: string;
  onAddModel: (provider: string, modelId: string) => void;
}> = ({ defaultOmlxUrl, onAddModel }) => {
  const notify = useNotify();
  const [discovering, setDiscovering] = useState(false);
  const [status, setStatus] = useState<ProviderSettings | null>(null);
  const [chosenUrl, setChosenUrl] = useState<string | null>(null);
  const url = chosenUrl ?? status?.omlx_base_url ?? defaultOmlxUrl;
  const [omlxKey, setOmlxKey] = useState('');
  const [cloudKeys, setCloudKeys] = useState<Partial<Record<(typeof CLOUD_KEYS)[number]['field'], string>>>({});
  const [models, setModels] = useState<string[]>([]);
  const [omlxError, setOmlxError] = useState<string | null>(null);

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
    setDiscovering(true);
    try {
      await save({});
      const res = await api.discoverOmlxModels(url);
      setModels(res.models);
      setOmlxError(res.reachable ? (res.models.length ? '' : 'Connected, but no model is loaded.') : `No answer from ${res.base_url}. Is oMLX running? (${res.error})`);
    } catch (err) {
      notify.error(err, 'Could not look up local models');
    } finally {
      setDiscovering(false);
    }
  };

  const handleSave = async () => {
    try {
      await save(cloudKeys);
      setCloudKeys({});
      notify('API keys saved until the backend restarts.');
    } catch (err) {
      notify.error(err, 'Keys not saved');
    }
  };

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <Field label="Local oMLX server">
          <input value={url} onChange={e => setChosenUrl(e.target.value)} className={cx(FIELD, 'font-mono')} />
        </Field>
        <Button variant="secondary" disabled={discovering} onClick={handleDiscover}>
          {discovering ? 'Looking…' : 'Find local models'}
        </Button>
        {omlxError && <p className="text-warn-ink">{omlxError}</p>}
        {models.length > 0 && (
          <div>
            <p className="mb-1.5 text-muted">{plural(models.length, 'model')} found. Click to add to the run.</p>
            <div className="flex flex-wrap gap-1.5">
              {models.map(mid => (
                <Button key={mid} variant="secondary" size="sm" className="whitespace-normal! break-all text-left" onClick={() => onAddModel('omlx', mid)}>
                  + {mid}
                </Button>
              ))}
            </div>
          </div>
        )}
      </div>

      <ul className="space-y-1.5 pt-3 border-t border-line">
        {CLOUD_KEYS.map(({ field, label, configured }) => (
          <li key={field} className="flex items-center justify-between gap-2">
            {label}
            {status && <Badge tone={status[configured] ? 'pass' : 'neutral'}>{status[configured] ? 'Key set' : 'No key'}</Badge>}
          </li>
        ))}
      </ul>
      <Disclosure summary="Add or change API keys">
        <form
          className="space-y-2.5"
          onSubmit={e => {
            e.preventDefault();
            void handleSave();
          }}
        >
          <p className="text-muted">Keys go to your local backend only and are never shown again.</p>
          <KeyField label="oMLX (optional)" isSet={status?.has_omlx_key} value={omlxKey} onChange={setOmlxKey} />
          {CLOUD_KEYS.map(({ field, label, configured }) => (
            <KeyField
              key={field}
              label={label}
              isSet={status?.[configured]}
              value={cloudKeys[field] ?? ''}
              onChange={key => setCloudKeys({ ...cloudKeys, [field]: key })}
            />
          ))}
          <Button type="submit" variant="secondary">
            Save keys
          </Button>
        </form>
      </Disclosure>
    </div>
  );
};

const KeyField: React.FC<{ label: string; isSet?: boolean; value: string; onChange: (key: string) => void }> = ({ label, isSet, value, onChange }) => (
  <Field label={label}>
    <input
      type="password"
      autoComplete="off"
      value={value}
      onChange={e => onChange(e.target.value)}
      placeholder={isSet ? 'Set. Type to replace it' : 'Paste the key'}
      className={FIELD}
    />
  </Field>
);
