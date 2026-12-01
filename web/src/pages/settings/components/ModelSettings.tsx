import { useEffect, useState, type FormEvent } from "react";
import {
  errorMessage,
  getModelConfig,
  saveModelConfig,
  type ModelConfig,
} from "@/api";
import { Button } from "@/components/ui/button";

// 保存会整组覆盖配置，所以任何字段变动都需要重新输入 Key。Key 不回填，保存成功后清空输入框。
export function ModelSettings() {
  const [current, setCurrent] = useState<ModelConfig | null>(null);
  const [loadError, setLoadError] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [modelMain, setModelMain] = useState("");
  const [modelFast, setModelFast] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getModelConfig().then(
      (cfg) => {
        if (cancelled) return;
        setCurrent(cfg);
        setBaseUrl(cfg.baseUrl);
        setModelMain(cfg.modelMain);
        setModelFast(cfg.modelFast);
      },
      (err: unknown) => {
        if (!cancelled) setLoadError(errorMessage(err));
      },
    );
    return () => {
      cancelled = true;
    };
  }, []);

  const canSubmit = !busy && baseUrl.trim() !== "" && apiKey.trim() !== "";

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setSaveError("");
    setSaved(false);
    try {
      const next = await saveModelConfig({
        baseUrl: baseUrl.trim(),
        apiKey: apiKey.trim(),
        modelMain: modelMain.trim(),
        modelFast: modelFast.trim(),
      });
      setCurrent(next);
      setApiKey("");
      setSaved(true);
    } catch (err) {
      setSaveError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="model-settings" aria-label="模型配置">
      <div className="model-settings-head">
        <h2>模型配置</h2>
        <span className="muted">
          {loadError
            ? loadError
            : !current
              ? "加载中…"
              : current.hasKey
                ? `已设置 · 末四位 ${current.apiKeyLast4}`
                : "未设置"}
        </span>
      </div>

      <form className="model-settings-form" onSubmit={(e) => void submit(e)}>
        <label>
          接口地址（Base URL）
          <input
            type="url"
            value={baseUrl}
            placeholder="https://api.example.com/v1"
            onChange={(e) => setBaseUrl(e.target.value)}
            required
          />
        </label>

        <label>
          API Key
          <input
            type="password"
            value={apiKey}
            placeholder="保存时必须填写"
            autoComplete="off"
            onChange={(e) => setApiKey(e.target.value)}
            required
          />
        </label>

        <div className="model-settings-pair">
          <label>
            主模型（可选）
            <input
              type="text"
              value={modelMain}
              onChange={(e) => setModelMain(e.target.value)}
            />
          </label>
          <label>
            快速模型（可选）
            <input
              type="text"
              value={modelFast}
              onChange={(e) => setModelFast(e.target.value)}
            />
          </label>
        </div>

        <p className="muted">
          保存后只显示 Key 的末四位。每次保存都需要重新输入 Key。
        </p>

        <div className="model-settings-actions">
          <Button type="submit" disabled={!canSubmit}>
            {busy ? "保存中…" : "保存"}
          </Button>
          {saved && (
            <span role="status" className="muted">
              已保存
            </span>
          )}
          {saveError && <span className="error">{saveError}</span>}
        </div>
      </form>
    </section>
  );
}
