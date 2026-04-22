import { useEffect, useMemo, useState } from "react";
import { Bot, KeyRound, LogIn, LogOut, RefreshCcw, Save, ShieldCheck, Video } from "lucide-react";

export type ProviderHealth = {
  provider: string;
  ok: boolean;
  available: boolean;
  authenticated: boolean;
  messages: string[];
  metadata?: Record<string, unknown>;
};

export type SecretStatus = {
  env_key: string;
  label: string;
  present: boolean;
  masked_value: string;
};

export type GenerationEngine = "volcengine_api" | "jimeng_web";

export type SettingsSnapshot = {
  config_path: string;
  env_file_path: string;
  live_models_enabled: boolean;
  default_generation_engine: GenerationEngine;
  secrets: SecretStatus[];
  codex: ProviderHealth;
  volcengine: ProviderHealth;
  jimeng_web: ProviderHealth;
};

type JimengWebBootstrapResult = {
  started: boolean;
  authenticated: boolean;
  message: string;
  storage_state_path: string;
  health: ProviderHealth;
};

type ToastKind = "success" | "error" | "info";

type SetupCenterProps = {
  snapshot: SettingsSnapshot | null;
  onSnapshotChange: (snapshot: SettingsSnapshot) => void;
  onRefreshStatus: () => Promise<void>;
  onNotify: (kind: ToastKind, title: string, message: string) => void;
};

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(await response.text());
  }
  return response.json() as Promise<T>;
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(await response.text());
  }
  return response.json() as Promise<T>;
}

function formatError(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }
  return "发生未知错误，请稍后重试。";
}

function healthTone(health: ProviderHealth | undefined): string {
  if (!health) return "text-zinc-500";
  if (health.ok && health.authenticated) return "text-emerald-300";
  if (health.available) return "text-amber-300";
  return "text-rose-300";
}

function healthLabel(health: ProviderHealth | undefined): string {
  if (!health) return "未知";
  if (health.ok && health.authenticated) return "可用";
  if (health.available) return "待配置";
  return "异常";
}

export function SetupCenter(props: SetupCenterProps) {
  const [volcengineAccessKey, setVolcengineAccessKey] = useState("");
  const [volcengineSecretKey, setVolcengineSecretKey] = useState("");
  const [dashscopeKey, setDashscopeKey] = useState("");
  const [deepseekKey, setDeepseekKey] = useState("");
  const [liveModelsEnabled, setLiveModelsEnabled] = useState<boolean>(props.snapshot?.live_models_enabled ?? false);
  const [defaultEngine, setDefaultEngine] = useState<GenerationEngine>(
    props.snapshot?.default_generation_engine ?? "volcengine_api",
  );
  const [setupNote, setSetupNote] = useState("");
  const [busy, setBusy] = useState("");

  const secretHints = useMemo(() => {
    return new Map((props.snapshot?.secrets ?? []).map((item) => [item.env_key, item]));
  }, [props.snapshot]);

  useEffect(() => {
    setLiveModelsEnabled(props.snapshot?.live_models_enabled ?? false);
    setDefaultEngine(props.snapshot?.default_generation_engine ?? "volcengine_api");
  }, [props.snapshot?.live_models_enabled, props.snapshot?.default_generation_engine]);

  async function refreshSnapshot() {
    const nextSnapshot = await getJson<SettingsSnapshot>("/api/settings");
    props.onSnapshotChange(nextSnapshot);
    setLiveModelsEnabled(nextSnapshot.live_models_enabled);
    setDefaultEngine(nextSnapshot.default_generation_engine);
    return nextSnapshot;
  }

  async function handleSave() {
    setBusy("save");
    try {
      const snapshot = await postJson<SettingsSnapshot>("/api/settings", {
        volcengine_access_key: volcengineAccessKey || null,
        volcengine_secret_key: volcengineSecretKey || null,
        dashscope_api_key: dashscopeKey || null,
        deepseek_api_key: deepseekKey || null,
        enable_live_models: liveModelsEnabled,
        default_generation_engine: defaultEngine,
      });
      props.onSnapshotChange(snapshot);
      setVolcengineAccessKey("");
      setVolcengineSecretKey("");
      setDashscopeKey("");
      setDeepseekKey("");
      setSetupNote(`已保存到 ${snapshot.env_file_path}`);
      props.onNotify("success", "配置已保存", "本地密钥和默认生成引擎已更新。");
      void props.onRefreshStatus().catch(() => undefined);
    } catch (error) {
      const message = formatError(error);
      setSetupNote(message);
      props.onNotify("error", "保存失败", message);
    } finally {
      setBusy("");
    }
  }

  async function handleVolcengineDoctor() {
    setBusy("volcengine-doctor");
    try {
      const health = await postJson<ProviderHealth>("/api/providers/volcengine/doctor", {});
      const snapshot = await refreshSnapshot();
      props.onSnapshotChange({ ...snapshot, volcengine: health });
      setSetupNote((health.messages || []).join(" ") || "火山引擎状态已刷新。");
      props.onNotify("info", "火山引擎状态已刷新", (health.messages || []).join(" ") || "检测完成。");
    } catch (error) {
      props.onNotify("error", "检测失败", formatError(error));
    } finally {
      setBusy("");
    }
  }

  async function handleJimengDoctor() {
    setBusy("jimeng-doctor");
    try {
      const health = await postJson<ProviderHealth>("/api/providers/jimeng-web/doctor", {});
      const snapshot = await refreshSnapshot();
      props.onSnapshotChange({ ...snapshot, jimeng_web: health });
      setSetupNote((health.messages || []).join(" ") || "即梦 Web 状态已刷新。");
      props.onNotify("info", "即梦 Web 状态已刷新", (health.messages || []).join(" ") || "检测完成。");
    } catch (error) {
      props.onNotify("error", "检测失败", formatError(error));
    } finally {
      setBusy("");
    }
  }

  async function handleBootstrapJimeng() {
    setBusy("jimeng-bootstrap");
    try {
      const result = await postJson<JimengWebBootstrapResult>("/api/providers/jimeng-web/bootstrap", {
        headless: false,
      });
      const snapshot = await refreshSnapshot();
      props.onSnapshotChange({ ...snapshot, jimeng_web: result.health });
      setSetupNote(result.message);
      props.onNotify(
        result.authenticated ? "success" : "info",
        "即梦 Web 引导已启动",
        result.message,
      );
    } catch (error) {
      const message = formatError(error);
      setSetupNote(message);
      props.onNotify("error", "启动失败", message);
    } finally {
      setBusy("");
    }
  }

  async function handleLogoutJimeng() {
    setBusy("jimeng-logout");
    try {
      const health = await postJson<ProviderHealth>("/api/providers/jimeng-web/logout", {});
      const snapshot = await refreshSnapshot();
      props.onSnapshotChange({ ...snapshot, jimeng_web: health });
      setSetupNote("已清理即梦 Web 本地会话。");
      props.onNotify("success", "已退出即梦 Web", "下次使用前需要重新完成网页登录态保存。");
    } catch (error) {
      props.onNotify("error", "退出失败", formatError(error));
    } finally {
      setBusy("");
    }
  }

  async function handleRefresh() {
    setBusy("refresh");
    try {
      await props.onRefreshStatus();
      props.onNotify("info", "状态已刷新", "Provider 状态和本地配置已重新读取。");
    } catch (error) {
      props.onNotify("error", "刷新失败", formatError(error));
    } finally {
      setBusy("");
    }
  }

  const volcengineHost = String(props.snapshot?.volcengine.metadata?.host ?? "visual.volcengineapi.com");
  const volcengineRegion = String(props.snapshot?.volcengine.metadata?.region ?? "cn-beijing");
  const jimengBootstrapAt = String(props.snapshot?.jimeng_web.metadata?.last_bootstrap_at ?? "未完成");
  const jimengStorageState = Boolean(props.snapshot?.jimeng_web.metadata?.browser_state_present);

  return (
    <div className="studio-panel min-h-[420px]" data-tour="setup-center">
      <div className="mb-4 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="rounded-2xl bg-zinc-900 p-2 text-accent-400">
            <KeyRound size={16} />
          </div>
          <div>
            <h3 className="text-lg font-semibold text-white">Setup Center</h3>
            <p className="text-xs uppercase tracking-[0.2em] text-zinc-500">Volcengine API, JiMeng Web, Codex, Secrets</p>
          </div>
        </div>
        <button className="studio-secondary" onClick={handleRefresh} disabled={busy === "refresh"}>
          <RefreshCcw size={14} />
          刷新状态
        </button>
      </div>

      <div className="space-y-4">
        <div className="rounded-3xl border border-zinc-800 bg-zinc-900/70 p-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-white">Live Script Models</p>
              <p className="mt-1 text-sm text-zinc-400">打开后才会启用 Codex GPT-5.4、Qwen 和 DeepSeek 的真实脚本链路。</p>
            </div>
            <label className="inline-flex items-center gap-2 rounded-full border border-zinc-700 px-3 py-2 text-sm text-zinc-200">
              <input
                type="checkbox"
                checked={liveModelsEnabled}
                onChange={(event) => setLiveModelsEnabled(event.target.checked)}
              />
              {liveModelsEnabled ? "已开启" : "已关闭"}
            </label>
          </div>
        </div>

        <div className="rounded-3xl border border-zinc-800 bg-zinc-900/70 p-4">
          <p className="text-sm font-semibold text-white">默认生成引擎</p>
          <p className="mt-1 text-sm text-zinc-400">官方通道默认走火山引擎；数字人口播默认仍会优先走即梦 Web。</p>
          <select className="studio-input mt-3" value={defaultEngine} onChange={(event) => setDefaultEngine(event.target.value as GenerationEngine)}>
            <option value="volcengine_api">火山引擎 API</option>
            <option value="jimeng_web">即梦 Web 自动化</option>
          </select>
        </div>

        <div className="rounded-3xl border border-zinc-800 bg-zinc-900/70 p-4">
          <div className="flex items-center gap-3">
            <Video size={16} className="text-accent-300" />
            <div>
              <p className="text-sm font-semibold text-white">Volcengine API</p>
              <p className={`mt-1 text-sm ${healthTone(props.snapshot?.volcengine)}`}>{healthLabel(props.snapshot?.volcengine)}</p>
            </div>
          </div>
          <div className="mt-4 grid gap-3">
            <div>
              <p className="mb-2 text-xs uppercase tracking-[0.18em] text-zinc-500">Access Key</p>
              <input
                className="studio-input"
                placeholder={secretHints.get("VOLCENGINE_ACCESS_KEY")?.masked_value || "输入火山引擎 Access Key"}
                value={volcengineAccessKey}
                onChange={(event) => setVolcengineAccessKey(event.target.value)}
              />
            </div>
            <div>
              <p className="mb-2 text-xs uppercase tracking-[0.18em] text-zinc-500">Secret Key</p>
              <input
                className="studio-input"
                placeholder={secretHints.get("VOLCENGINE_SECRET_KEY")?.masked_value || "输入火山引擎 Secret Key"}
                value={volcengineSecretKey}
                onChange={(event) => setVolcengineSecretKey(event.target.value)}
              />
            </div>
            <div className="grid gap-2 rounded-2xl border border-zinc-800 bg-zinc-950/70 p-3 text-sm text-zinc-400">
              <div className="flex items-center justify-between gap-3">
                <span>Host</span>
                <span className="font-mono text-zinc-200">{volcengineHost}</span>
              </div>
              <div className="flex items-center justify-between gap-3">
                <span>Region</span>
                <span className="font-mono text-zinc-200">{volcengineRegion}</span>
              </div>
            </div>
            <button className="studio-secondary" onClick={handleVolcengineDoctor} disabled={busy === "volcengine-doctor"}>
              <ShieldCheck size={14} />
              检测火山引擎
            </button>
          </div>
        </div>

        <div className="rounded-3xl border border-zinc-800 bg-zinc-900/70 p-4" data-tour="jimeng-login">
          <div className="flex items-center gap-3">
            <Bot size={16} className="text-accent-300" />
            <div>
              <p className="text-sm font-semibold text-white">JiMeng Web Automation</p>
              <p className={`mt-1 text-sm ${healthTone(props.snapshot?.jimeng_web)}`}>{healthLabel(props.snapshot?.jimeng_web)}</p>
            </div>
          </div>
          <div className="mt-4 grid gap-2 rounded-2xl border border-zinc-800 bg-zinc-950/70 p-3 text-sm text-zinc-400">
            <div className="flex items-center justify-between gap-3">
              <span>Storage State</span>
              <span className="font-mono text-zinc-200">{jimengStorageState ? "已保存" : "未保存"}</span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span>最近 Bootstrap</span>
              <span className="font-mono text-zinc-200">{jimengBootstrapAt}</span>
            </div>
          </div>
          <div className="mt-4 flex flex-wrap gap-3">
            <button className="studio-primary" onClick={handleBootstrapJimeng} disabled={busy === "jimeng-bootstrap"}>
              <LogIn size={14} />
              打开浏览器并保存登录态
            </button>
            <button className="studio-secondary" onClick={handleJimengDoctor} disabled={busy === "jimeng-doctor"}>
              <RefreshCcw size={14} />
              检查状态
            </button>
            <button className="studio-secondary" onClick={handleLogoutJimeng} disabled={busy === "jimeng-logout"}>
              <LogOut size={14} />
              清理会话
            </button>
          </div>
        </div>

        <div className="rounded-3xl border border-zinc-800 bg-zinc-900/70 p-4">
          <p className="text-sm font-semibold text-white">脚本模型密钥</p>
          <p className="mt-1 text-sm text-zinc-400">Codex GPT-5.4 走本机登录态；Qwen 和 DeepSeek 用于中文平台化和批量变体。</p>
          <div className="mt-4 grid gap-3">
            <input
              className="studio-input"
              placeholder={secretHints.get("DASHSCOPE_API_KEY")?.masked_value || "输入 DashScope / Qwen API Key"}
              value={dashscopeKey}
              onChange={(event) => setDashscopeKey(event.target.value)}
            />
            <input
              className="studio-input"
              placeholder={secretHints.get("DEEPSEEK_API_KEY")?.masked_value || "输入 DeepSeek API Key"}
              value={deepseekKey}
              onChange={(event) => setDeepseekKey(event.target.value)}
            />
          </div>
        </div>

        <button className="studio-primary w-full justify-center" onClick={handleSave} disabled={busy === "save"}>
          <Save size={14} />
          保存到 .env.local
        </button>

        {setupNote ? <div className="studio-note">{setupNote}</div> : null}
      </div>
    </div>
  );
}
