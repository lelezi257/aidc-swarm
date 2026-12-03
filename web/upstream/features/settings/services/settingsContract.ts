import type {ModelEntry} from '../../../types';
export type SettingsRequest = <T = unknown>(
  method: string,
  params?: Record<string, unknown>,
  options?: { timeoutMs?: number },
) => Promise<T>;
export const OPENAI_ACCOUNT_RPC = {
  status: 'openai_account.auth.status',
  pendingLogin: 'openai_account.auth.pending_login',
  startLogin: 'openai_account.auth.start_login',
  pollLogin: 'openai_account.auth.poll_login',
  logout: 'openai_account.auth.logout',
  listModels: 'openai_account.models.list',
} as const;
export function buildModelValidationPayload(model: ModelEntry): ModelValidationPayload {
  const payload: ModelValidationPayload = {
    api_base: model.api_base,
    api_key: model.api_key,
    model: model.model_name,
    model_provider: model.model_provider,
    reasoning_level: model.reasoning_level,
  };
  if (model.max_tokens !== undefined) payload.max_tokens = model.max_tokens;
  if (model.endpoint_profile) payload.endpoint_profile = model.endpoint_profile;
  if (model.vendor_key) payload.vendor_key = model.vendor_key;
  return payload;
}

export type ModelValidationPayload = {
  api_base: string;
  api_key: string;
  model: string;
  model_provider: string;
  reasoning_level: string | undefined;
  /** Output limit from the unsaved draft; null explicitly tests the unlimited setting. */
  max_tokens?: number | null;
  endpoint_profile?: string;
  /** 供应商预设标识（与模型条目同源，仅透传）。缺失表示自定义供应商；
   *  后端据此判断探测是否应回退持久化 endpoint_profile（与保存合并同口径）。 */
  vendor_key?: string;
};
