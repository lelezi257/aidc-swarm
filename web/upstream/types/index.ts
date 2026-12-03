export type WebConnectionState='idle'|'connecting'|'ready'|'reconnecting'|'closed';
export type ModelPlan = 'token_plan' | 'coding_plan' | 'custom_api';

export type ModelReasoningCapability = {
  options: string[];
  recommended: string | null;
};

export type ModelReasoningProtocols = {
  openai: ModelReasoningCapability;
  anthropic?: ModelReasoningCapability;
};

export type ModelReasoningRule = {
  patterns: string[];
  capabilities: Required<ModelReasoningProtocols>;
};

export type ModelReasoningCatalog = {
  protocol_defaults: Required<ModelReasoningProtocols>;
  model_fallbacks: ModelReasoningRule[];
};

export interface ModelEntry {
  /** Backend stable model ID. Zen free models may omit this field. */
  model_id?: string;
  model_name: string;
  api_base: string;
  api_key: string;
  /** The backend has a stored credential but intentionally does not return it. */
  has_api_key?: boolean;
  model_provider: string;
  timeout?: number;
  temperature?: number;
  reasoning_level?: string;
  context_window_tokens?: number;
  /** Per-request maximum output tokens; null explicitly clears an existing limit. */
  max_tokens?: number | null;
  /** 同 model_name 组内的默认勾选标识 */
  is_default?: boolean;
  /** 可选别名，用于快捷切换模型（如 "gpt" → "gpt-4o"） */
  alias?: string;
  /** 用于原子性重命名操作，指定原模型名 */
  original_model_name?: string;
  /**
   * 持久化条目在 models.defaults 中的索引；由 models.list 透传。
   * replace_all 据此识别"未编辑字段"并保留 YAML 占位符（如 ${API_KEY}）。
   * 新增条目不带此字段。
   */
  origin_index?: number;
  /** 服务端厂商预设标识；与 plan 共同定位一次加载周期内的预设。 */
  vendor_key?: string;
  /** 服务端返回的套餐分组。前端只透传，不自行推断或持久化生成。 */
  plan?: ModelPlan;
  /** OpenAI 兼容接口的端点方言；Anthropic 协议不携带此字段。 */
  endpoint_profile?: string;
  /** AgentOS 备份模型只读标识；此类条目不参与 models.replace_all。 */
  is_agentos?: boolean;
  /** RSI 模型目录中的免费模型标识；仅用于前端展示分组。 */
  is_free?: boolean;
  /** 模型来源。登录后自动获得的模型为 "huawei-maas-login"；用户自配的不带此字段。 */
  source?: string;
  /** 登录来源的模型是只读的：改了也不会写进 config.yaml（服务端会过滤）。 */
  read_only?: boolean;
}

export interface VendorPreset {
  vendor_key: string;
  display_name: string;
  plan: ModelPlan;
  client_provider: string;
  api_base: string;
  endpoint_profile?: string | null;
  default_model: string;
  model_options: string[];
  icon_key: string;
  models_endpoint: string | null;
  models_needs_key: boolean;
  /** 仅用于图片/视频生成的厂商（如自部署 vLLM-Omni），不出现在对话 / 理解类模型选择中。 */
  generation_only?: boolean;
  supports_anthropic: boolean;
  anthropic_base: string | null;
  anthropic_client_provider: string | null;
  reasoning_capabilities: Record<string, ModelReasoningProtocols>;
  reasoning_rules: ModelReasoningRule[];
}

export type VendorPresetMap = Record<ModelPlan, VendorPreset[]> & {
  /** Null only while the server catalog has not loaded successfully. */
  reasoning: ModelReasoningCatalog | null;
};

export interface VendorFetchModelsResult {
  models: string[];
  source: 'remote' | 'preset' | 'unavailable';
  reason?: string;
}

