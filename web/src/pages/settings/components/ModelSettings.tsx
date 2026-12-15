import { useEffect, useState, type FormEvent } from "react";
import { Plus, Trash2, RefreshCw, Server, Boxes, Check, Search } from "lucide-react";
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
  const [query, setQuery] = useState("");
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
    if (busy || fetchingModels) return;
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
    if (!models.length) {setSaveError("请先获取或添加至少一个模型"); return;}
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
    if (fetchingModels || !baseUrl.trim() || (!apiKey.trim() && !current?.hasKey)) return;
    setFetchingModels(true);
    setFetchMessage("");
    setFetchError("");
    try {
      const available = await getAvailableModels({baseUrl: baseUrl.trim(), apiKey: apiKey.trim(), apiProtocol});
      if (!available.length) throw new Error("服务商未返回模型，请手动添加模型 ID");
      setDefaultMain(value => value || available[0].model);
      setDefaultFast(value => value || available[0].model);
      setModels((existing) => {
        const usable = existing.filter(entry => entry.model.trim());
        const known = new Set(usable.map((entry) => entry.model));
        const additions = available.filter((entry) => {
          if (known.has(entry.model)) return false;
          known.add(entry.model);
          return true;
        });
        return [...usable, ...additions].slice(0, 100);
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
        <div><h2>模型配置</h2><p>连接你的模型服务，获取目录并设置默认模型。</p></div>
        <span className="muted">{loadError || (!current ? "加载中…" : current.hasKey ? `已保存 · Key 末四位 ${current.apiKeyLast4}` : "尚未配置")}</span>
      </div>

      <form className="model-settings-form" onSubmit={(event) => void submit(event)}>
        <fieldset disabled={busy || fetchingModels} className="model-profile-card">
          <div className="model-section-title"><Server size={16}/><div><h3>服务连接</h3><p>填写服务地址和密钥，无需先保存即可获取模型。</p></div></div>
          <label>配置名称<input aria-label="配置名称" value={displayName} onChange={event => {setDisplayName(event.target.value); setSaved(false);}} placeholder="例如：我的模型服务"/></label>
          <label>API 地址<input type="url" value={baseUrl} placeholder="https://api.example.com/v1" onChange={event => {setBaseUrl(event.target.value); setSaved(false);}} required/></label>
          <label>API 协议<AppSelect value={apiProtocol} onChange={value => {setApiProtocol(value); setSaved(false);}} options={protocols} label="API 协议" variant="field"/></label>
          <label>
            API 密钥
            <input type="password" value={apiKey} placeholder={current?.hasKey ? `已保存的 API Key ····${current.apiKeyLast4}（留空则保留）` : "请输入 API Key"}
              autoComplete="new-password" onChange={(event) => {setApiKey(event.target.value); setSaved(false);}} />
          </label>
          {current?.hasKey && <p className="model-key-hint">已使用加密保存的 API Key。填写新 Key 可替换。</p>}

        </fieldset>
        <div className="model-profile-card model-directory-panel">
          <div className="model-catalog-head">
            <div className="model-section-title"><Boxes size={16}/><div><h3>模型目录 <span>{models.length}</span></h3><p>从服务商自动获取，也可以手动添加。</p></div></div>
            <div className="model-catalog-actions">
              <button type="button" className="model-text-action" onClick={restoreDefaults}>恢复默认模型</button>
              <button type="button" className="model-text-action" onClick={() => void fetchModels()}
                disabled={fetchingModels || busy || !baseUrl.trim() || (!apiKey.trim() && !current?.hasKey)}>
                <RefreshCw size={13} className={fetchingModels ? "animate-spin" : ""}/>{fetchingModels ? "获取中…" : "获取可用模型"}
              </button>
            </div>
          </div>
          <p className="model-discovery-hint">使用当前填写的配置请求模型目录；获取后点击保存生效。</p>
          <label className="model-search"><Search size={14}/><input aria-label="搜索模型" placeholder="搜索模型名称或 ID" value={query} onChange={event => setQuery(event.target.value)}/></label>
          {fetchMessage && <p className="model-key-hint" role="status">{fetchMessage}</p>}
          {fetchError && <p className="error" role="alert">{fetchError}</p>}
          <div className="model-catalog-list">
            {models.map((entry, index) => (
              <div className="model-catalog-row" key={index} hidden={!!query && !`${entry.name} ${entry.model}`.toLowerCase().includes(query.toLowerCase())}>
                <span className="model-row-grip" aria-hidden="true">{String(index + 1).padStart(2, "0")}</span>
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
          {!models.length && <div className="model-directory-empty"><Boxes size={26} strokeWidth={1}/><strong>尚未添加模型</strong><p>填写连接信息后，点击“获取可用模型”。</p></div>}
          <Button type="button" variant="outline" size="sm" className="model-add-button"
            onClick={() => setModels((existing) => [...existing, { name: "", model: "" }])}>
            <Plus /> 添加模型
          </Button>
        </div>

        <div className="model-profile-card model-default-panel"><div className="model-section-title"><Check size={16}/><div><h3>默认模型</h3><p>用于策略研究与快速任务，可选择同一模型。</p></div></div><div className="model-default-fields"><label>主模型<AppSelect label="主模型" variant="field" value={defaultMain} onChange={value => {setDefaultMain(value); setSaved(false);}} options={models.filter(entry => entry.model.trim()).map(entry => ({value: entry.model, label: entry.name || entry.model}))}/></label><label>快速模型<AppSelect label="快速模型" variant="field" value={defaultFast} onChange={value => {setDefaultFast(value); setSaved(false);}} options={models.filter(entry => entry.model.trim()).map(entry => ({value: entry.model, label: entry.name || entry.model}))}/></label></div></div>
        <div className="model-settings-actions">
          <Button type="submit" disabled={busy || fetchingModels || !current || !models.length}>{busy ? "保存中…" : "保存"}</Button>
          {saved && <span role="status" className="muted">已保存</span>}
          {saveError && <span className="error" role="alert">{saveError}</span>}
        </div>
      </form>
    </section>
  );
}
