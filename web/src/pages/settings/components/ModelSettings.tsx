import { useEffect, useState, type FormEvent } from "react";
import { Plus, Trash2 } from "lucide-react";
import {
  errorMessage,
  getAvailableModels,
  getModelConfig,
  saveModelConfig,
  type ModelCatalogEntry,
  type ModelConfig,
  type ModelProtocol,
} from "@/api";
import { Button } from "@/components/ui/button";
import { AppSelect } from "@/components/common/AppSelect";

function legacyCatalog(...models: string[]) {
  return [...new Set(models.filter(Boolean))].map((model) => ({ name: model, model }));
}

const protocols: { value: ModelProtocol; label: string }[] = [
  { value: "openai-chat-completions", label: "OpenAI Chat Completions" },
  { value: "openai-responses", label: "OpenAI Responses" },
  { value: "anthropic-messages", label: "Anthropic Messages" },
  { value: "gemini-api", label: "Gemini API" },
];

export function ModelSettings() {
  const [current, setCurrent] = useState<ModelConfig | null>(null);
  const [loadError, setLoadError] = useState("");
  const [displayName, setDisplayName] = useState("自定义");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiProtocol, setApiProtocol] = useState<ModelProtocol>("openai-responses");
  const [defaultMain, setDefaultMain] = useState("");
  const [defaultFast, setDefaultFast] = useState("");
  const [models, setModels] = useState<ModelCatalogEntry[]>([]);
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [saved, setSaved] = useState(false);
  const [fetchingModels, setFetchingModels] = useState(false);
  const [fetchMessage, setFetchMessage] = useState("");
  const [fetchError, setFetchError] = useState("");

  useEffect(() => {
    let cancelled = false;
    getModelConfig().then(
      (cfg) => {
        if (cancelled) return;
        setCurrent(cfg);
        setDisplayName(cfg.displayName || "自定义");
        setBaseUrl(cfg.baseUrl);
        setApiProtocol(cfg.apiProtocol || "openai-responses");
        setDefaultMain(cfg.modelMain);
        setDefaultFast(cfg.modelFast);
        setModels(cfg.models.length ? cfg.models : legacyCatalog(cfg.modelMain, cfg.modelFast));
      },
      (err: unknown) => {
        if (!cancelled) setLoadError(errorMessage(err));
      },
    );
    return () => { cancelled = true; };
  }, []);

  function updateModel(index: number, field: keyof ModelCatalogEntry, value: string) {
    setModels((existing) => existing.map((entry, row) =>
      row === index ? { ...entry, [field]: value } : entry));
    setSaved(false);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (!baseUrl.trim()) {
      setSaveError("请填写 API 地址");
      return;
    }
    if (models.some((entry) => !entry.name.trim() || !entry.model.trim())) {
      setSaveError("请填写模型显示名称和模型 ID，或删除空白模型行");
      return;
    }
    if (!current?.hasKey && !apiKey.trim()) {
      setSaveError("首次保存请填写 API Key");
      return;
    }
    setBusy(true);
    setSaveError("");
    setSaved(false);
    try {
      const mainModel = models.some((entry) => entry.model.trim() === defaultMain)
        ? defaultMain : models[0]?.model.trim() || "";
      const fastModel = models.some((entry) => entry.model.trim() === defaultFast)
        ? defaultFast : models[1]?.model.trim() || mainModel;
      const next = await saveModelConfig({
        displayName: displayName.trim() || "自定义",
        baseUrl: baseUrl.trim(),
        apiKey: apiKey.trim(),
        apiProtocol,
        modelMain: mainModel,
        modelFast: fastModel,
        models: models.map((entry) => ({ name: entry.name.trim(), model: entry.model.trim() })),
      });
      setCurrent(next);
      setDefaultMain(mainModel);
      setDefaultFast(fastModel);
      setApiKey("");
      setSaved(true);
    } catch (err) {
      setSaveError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  function restoreDefaults() {
    const defaults = legacyCatalog(defaultMain, defaultFast);
    setModels(defaults);
    setSaved(false);
  }

  async function fetchModels() {
    if (!current?.hasKey || apiKey.trim() || baseUrl.trim() !== current.baseUrl || apiProtocol !== current.apiProtocol) return;
    setFetchingModels(true);
    setFetchMessage("");
    setFetchError("");
    try {
      const available = await getAvailableModels();
      setModels((existing) => {
        const known = new Set(existing.map((entry) => entry.model));
        const additions = available.filter((entry) => {
          if (known.has(entry.model)) return false;
          known.add(entry.model);
          return true;
        });
        return [...existing, ...additions].slice(0, 100);
      });
      setFetchMessage(`已同步 ${available.length} 个可用模型，并自动添加未收录项`);
      setSaved(false);
    } catch (err) {
      setFetchError(errorMessage(err));
    } finally {
      setFetchingModels(false);
    }
  }

  return (
    <section className="model-settings" aria-label="模型配置">
      <div className="model-settings-head">
        <h2>模型配置</h2>
        <span className="muted">{loadError || (!current ? "加载中…" : current.hasKey ? `已保存 · Key 末四位 ${current.apiKeyLast4}` : "尚未配置")}</span>
      </div>

      <form className="model-settings-form" onSubmit={(event) => void submit(event)}>
        <div className="model-profile-card">
          <div className="model-profile-head">
            <input aria-label="配置名称" value={displayName}
              onChange={(event) => setDisplayName(event.target.value)} placeholder="配置名称" />
            <span className="model-profile-tag">自定义</span>
            <span className={`model-status-dot${current?.hasKey ? " connected" : ""}`} aria-label={current?.hasKey ? "已配置" : "未配置"} />
          </div>

          <label>
            API 密钥
            <input type="password" value={apiKey} placeholder={current?.hasKey ? `已保存的 API Key ····${current.apiKeyLast4}（留空则保留）` : "请输入 API Key"}
              autoComplete="new-password" onChange={(event) => setApiKey(event.target.value)} />
          </label>
          {current?.hasKey && <p className="model-key-hint">已使用加密保存的 API Key。填写新 Key 可替换。</p>}

          <details className="model-advanced" open>
            <summary>自定义设置</summary>
            <label>
              显示名称
              <input value={displayName} onChange={(event) => setDisplayName(event.target.value)} />
            </label>
            <label>
              API 地址
              <input type="url" value={baseUrl} placeholder="https://api.example.com/v1"
                onChange={(event) => setBaseUrl(event.target.value)} required />
            </label>
            <label>
              API 协议
              <AppSelect value={apiProtocol} onChange={setApiProtocol} options={protocols}
                label="API 协议" variant="field" />
            </label>
          </details>

          <div className="model-catalog-head">
            <div><strong>模型目录</strong><small>已自定义模型目录</small></div>
            <div className="model-catalog-actions">
              <button type="button" className="model-text-action" onClick={restoreDefaults}>恢复默认模型</button>
              <button type="button" className="model-text-action" onClick={() => void fetchModels()}
                disabled={fetchingModels || !current?.hasKey || !!apiKey.trim() || baseUrl.trim() !== current?.baseUrl || apiProtocol !== current?.apiProtocol}>
                {fetchingModels ? "获取中…" : "获取可用模型"}
              </button>
            </div>
          </div>
          {(!current?.hasKey || !!apiKey.trim() || baseUrl.trim() !== current?.baseUrl || apiProtocol !== current?.apiProtocol) &&
            <small className="muted">获取模型前请先保存当前 API 地址、协议和 Key</small>}
          {fetchMessage && <p className="model-key-hint" role="status">{fetchMessage}</p>}
          {fetchError && <p className="error" role="alert">{fetchError}</p>}
          <div className="model-catalog-list">
            {models.map((entry, index) => (
              <div className="model-catalog-row" key={index}>
                <span className="model-row-grip" aria-hidden="true">≡</span>
                <input aria-label={`模型 ${index + 1} 显示名称`} value={entry.name}
                  placeholder="显示名称" onChange={(event) => updateModel(index, "name", event.target.value)} />
                <input aria-label={`模型 ${index + 1} ID`} value={entry.model}
                  placeholder="模型 ID" onChange={(event) => updateModel(index, "model", event.target.value)} />
                <Button type="button" variant="ghost" size="icon-xs" aria-label={`删除模型 ${entry.name || index + 1}`}
                  onClick={() => { setModels((existing) => existing.filter((_, row) => row !== index)); setSaved(false); }}>
                  <Trash2 />
                </Button>
              </div>
            ))}
          </div>
          <Button type="button" variant="outline" size="sm" className="model-add-button"
            onClick={() => setModels((existing) => [...existing, { name: "", model: "" }])}>
            <Plus /> 添加模型
          </Button>
        </div>

        <div className="model-settings-actions">
          <Button type="submit" disabled={busy}>{busy ? "保存中…" : "保存"}</Button>
          {saved && <span role="status" className="muted">已保存</span>}
          {saveError && <span className="error" role="alert">{saveError}</span>}
        </div>
      </form>
    </section>
  );
}
