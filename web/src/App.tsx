import type { ReactNode } from "react";
import { startTransition, useDeferredValue, useEffect, useState } from "react";
import { Bot, CheckCircle2, Film, Gauge, RefreshCcw, Sparkles, Wand2, Zap } from "lucide-react";
import { SetupCenter, type GenerationEngine, type ProviderHealth, type SettingsSnapshot } from "./components/SetupCenter";
import { ToastViewport, type ToastItem } from "./components/ToastViewport";

type PlatformVariant = {
  platform: "douyin" | "xiaohongshu";
  title: string;
  opening_hook: string;
  angle: string;
  caption_style: string;
  tags: string[];
};

type ScriptDraft = {
  hook: string;
  angle: string;
  outline: string[];
  script_lines: string[];
  call_to_action: string;
  model_logs: string[];
};

type Storyboard = {
  style_direction: string;
  render_notes: string[];
  shots: Array<{
    shot_id: string;
    title: string;
    kind: string;
    prompt: string;
    duration_seconds: number;
    needs_avatar: boolean;
    preferred_engine?: GenerationEngine | null;
    fallback_engine?: GenerationEngine | null;
  }>;
};

type LicenseStatus = {
  edition: "pro" | "lite";
  mode: "licensed" | "trial" | "community";
  active: boolean;
  feature_flags: Record<string, boolean>;
  notes: string[];
};

type JobRun = {
  id: string;
  brief?: {
    topic: string;
    product_name?: string;
    template_pack_id?: string;
    generation_engine?: GenerationEngine;
  };
  status: string;
  current_stage: string;
  approval_state?: "pending" | "approved" | "not_required";
  approval_notes?: string;
  provider_logs: string[];
  last_error?: string | null;
  script_draft?: ScriptDraft | null;
  storyboard?: Storyboard | null;
  export_artifacts?: {
    export_dir?: string | null;
    manifest_path?: string | null;
    mp4_path?: string | null;
  };
  generated_shots: Array<{
    shot_id: string;
    provider: string;
    status: string;
    prompt: string;
    dry_run: boolean;
    engine?: GenerationEngine | null;
    local_path?: string | null;
  }>;
  timeline: Array<{
    clip_id: string;
    source_shot_id: string;
    start_seconds: number;
    duration_seconds: number;
    transition: string;
    effect: string;
    caption: string;
  }>;
  publish_pack?: {
    cover_headline: string;
    cover_subheadline: string;
    douyin_title: string;
    douyin_description: string;
    xiaohongshu_title: string;
    xiaohongshu_body: string;
    tags: string[];
  };
  metrics?: {
    template_pack_id?: string;
    total_runtime_ms?: number | null;
    provider_success_rate?: number | null;
  };
};

type StatusOverview = {
  project_name: string;
  live_models_enabled: boolean;
  ffmpeg_configured: boolean;
  output_dir: string;
  default_generation_engine: GenerationEngine;
  edition?: "pro" | "lite";
  license?: LicenseStatus | null;
  codex: ProviderHealth;
  volcengine: ProviderHealth;
  jimeng_web: ProviderHealth;
  recent_jobs: string[];
};

type JobDetailResponse = {
  job: JobRun;
  events: Array<{
    created_at: string;
    stage: string;
    message: string;
  }>;
};

type BatchJob = {
  id: string;
  name: string;
  stage: string;
  items: Array<{
    item_id: string;
    row_number: number;
    job_id?: string | null;
    status: string;
    last_error?: string | null;
  }>;
  notes: string[];
};

type TemplatePack = {
  id: string;
  name: string;
  summary: string;
};

type MerchantFormState = {
  topic: string;
  product_name: string;
  industry: string;
  requirements: string;
  audience: string;
  target_customer: string;
  tone: string;
  selling_points: string;
  offer: string;
  cta: string;
  duration_seconds: number;
  avatar_name: string;
  brand_words: string;
  asset_urls: string;
  template_pack_id: string;
  generation_engine: GenerationEngine;
};

const READY_TO_EXPORT_STAGES = new Set(["review_ready", "done"]);
const TERMINAL_STAGES = new Set(["review_ready", "done", "failed", "cancelled"]);
const TEMPLATE_PACKS: TemplatePack[] = [
  { id: "merchant-single-product", name: "Single Product Seller", summary: "One-item ecommerce and campaign pushes." },
  { id: "merchant-local-store", name: "Local Store Promo", summary: "Restaurants, salons, gyms, and nearby merchants." },
  { id: "merchant-knowledge-sales", name: "Knowledge Sales", summary: "Courses, SaaS, and trust-first lead generation." },
];

const defaultForm: MerchantFormState = {
  topic: "How to turn one merchant brief into short-form sales videos",
  product_name: "Merchant Video Studio",
  industry: "saas",
  requirements: "Create merchant-ready Douyin and Xiaohongshu promo videos with clear conversion hooks.",
  audience: "small businesses and local operators",
  target_customer: "operators who need repeatable short-form sales content",
  tone: "clear, practical, conversion-oriented",
  selling_points: "batch video generation, review-first workflow, private deployment",
  offer: "Book a private deployment demo this week",
  cta: "Save this workflow and ask for the deployment checklist.",
  duration_seconds: 45,
  avatar_name: "Studio Host",
  brand_words: "private deployment, merchant workflow, repeatable production",
  asset_urls: "",
  template_pack_id: "merchant-single-product",
  generation_engine: "volcengine_api",
};

const defaultBatchCsv = [
  "product_name,topic,industry,selling_points,offer,target_customer,cta,template_pack_id,generation_engine",
  '"Merchant Video Studio","Explain the private deployment workflow","saas","private deployment|review-first export|batch processing","Book a demo this week","small business operators","Save and ask for the deployment checklist.","merchant-knowledge-sales","volcengine_api"',
  '"Local Store Flash Sale","How to promote a weekend deal","local_store","foot traffic|limited offer|same-day execution","Weekend voucher expires Sunday","nearby store visitors","Save and message the store for the voucher.","merchant-local-store","volcengine_api"',
].join("\n");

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

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(await response.text());
  }
  return response.json() as Promise<T>;
}

function formatError(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }
  return "Unknown error";
}

function splitMultiValue(raw: string): string[] {
  return raw
    .split(/[,\n|;]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function buildBriefPayload(form: MerchantFormState) {
  return {
    topic: form.topic,
    product_name: form.product_name,
    industry: form.industry,
    requirements: form.requirements,
    audience: form.audience,
    target_customer: form.target_customer,
    tone: form.tone,
    selling_points: splitMultiValue(form.selling_points),
    offer: form.offer,
    cta: form.cta,
    duration_seconds: Number(form.duration_seconds),
    avatar_name: form.avatar_name,
    brand_words: splitMultiValue(form.brand_words),
    asset_urls: splitMultiValue(form.asset_urls),
    generation_engine: form.generation_engine,
    template_pack_id: form.template_pack_id,
    platforms: ["douyin", "xiaohongshu"],
  };
}

function stageLabel(stage: string): string {
  const labels: Record<string, string> = {
    queued: "Queued",
    briefing: "Briefing",
    scripting: "Scripting",
    storyboarding: "Storyboarding",
    generating_avatar: "Submitting",
    generating_shots: "Generating",
    assembling: "Assembling",
    packaging: "Packaging",
    review_ready: "Review Ready",
    exporting: "Exporting",
    done: "Done",
    failed: "Failed",
    cancelled: "Cancelled",
  };
  return labels[stage] ?? stage;
}

function progressPercent(stage: string): number {
  const stages = [
    "queued",
    "briefing",
    "scripting",
    "storyboarding",
    "generating_avatar",
    "generating_shots",
    "assembling",
    "packaging",
    "review_ready",
    "exporting",
    "done",
  ];
  const index = stages.indexOf(stage);
  if (index < 0) return 4;
  return Math.max(4, Math.round(((index + 1) / stages.length) * 100));
}

function providerTone(health: ProviderHealth | undefined): string {
  if (!health) return "border-zinc-800 text-zinc-500";
  if (health.ok && health.authenticated) return "border-emerald-500/30 text-emerald-300";
  if (health.available) return "border-amber-500/30 text-amber-300";
  return "border-rose-500/30 text-rose-300";
}

function providerSummary(health: ProviderHealth | undefined): string {
  if (!health) return "Unknown";
  if (health.ok && health.authenticated) return "Ready";
  if (health.available) return "Needs setup";
  return "Unavailable";
}

function FeatureBadge({ active, label }: { active: boolean; label: string }) {
  return (
    <span className={`rounded-full border px-3 py-1 text-xs ${active ? "border-emerald-500/30 text-emerald-300" : "border-zinc-700 text-zinc-400"}`}>
      {label}
    </span>
  );
}

function ProviderCard({ name, icon, health }: { name: string; icon: ReactNode; health: ProviderHealth | undefined }) {
  return (
    <div className={`rounded-3xl border bg-zinc-950/70 p-4 ${providerTone(health)}`}>
      <div className="flex items-center gap-3">
        <div className="rounded-2xl bg-zinc-900 p-2">{icon}</div>
        <div>
          <p className="text-sm font-semibold text-white">{name}</p>
          <p className="text-xs text-current">{providerSummary(health)}</p>
        </div>
      </div>
      {health?.messages?.[0] ? <p className="mt-3 text-xs leading-6 text-zinc-400">{health.messages[0]}</p> : null}
    </div>
  );
}

function Panel({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="studio-panel">
      <div className="mb-4">
        <h3 className="text-xl font-semibold text-white">{title}</h3>
        {subtitle ? <p className="mt-1 text-sm text-zinc-400">{subtitle}</p> : null}
      </div>
      {children}
    </div>
  );
}

function Field({ label, children, className = "" }: { label: string; children: ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <p className="mb-2 text-xs uppercase tracking-[0.18em] text-zinc-500">{label}</p>
      {children}
    </label>
  );
}

function EmptyState({ children }: { children: ReactNode }) {
  return <div className="rounded-3xl border border-dashed border-zinc-800 bg-zinc-950/40 p-5 text-sm leading-6 text-zinc-500">{children}</div>;
}

export default function App() {
  const [overview, setOverview] = useState<StatusOverview | null>(null);
  const [settingsSnapshot, setSettingsSnapshot] = useState<SettingsSnapshot | null>(null);
  const [variants, setVariants] = useState<PlatformVariant[]>([]);
  const [scriptDraft, setScriptDraft] = useState<ScriptDraft | null>(null);
  const [storyboard, setStoryboard] = useState<Storyboard | null>(null);
  const [jobDetail, setJobDetail] = useState<JobDetailResponse | null>(null);
  const [jobs, setJobs] = useState<JobRun[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string>("");
  const [busyKey, setBusyKey] = useState<string>("");
  const [inlineError, setInlineError] = useState("");
  const [exportNote, setExportNote] = useState("");
  const [batchCsv, setBatchCsv] = useState(defaultBatchCsv);
  const [batchResult, setBatchResult] = useState<BatchJob | null>(null);
  const [form, setForm] = useState(defaultForm);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const deferredJobDetail = useDeferredValue(jobDetail);

  function notify(kind: ToastItem["kind"], title: string, message: string) {
    const item = { id: Date.now() + Math.floor(Math.random() * 1000), kind, title, message };
    setToasts((current) => [item, ...current].slice(0, 4));
    window.setTimeout(() => {
      setToasts((current) => current.filter((toast) => toast.id !== item.id));
    }, 5000);
  }

  async function refreshOverview() {
    const nextOverview = await getJson<StatusOverview>("/api/status/overview");
    startTransition(() => setOverview(nextOverview));
    return nextOverview;
  }

  async function refreshSettings() {
    const nextSettings = await getJson<SettingsSnapshot>("/api/settings");
    startTransition(() => setSettingsSnapshot(nextSettings));
    return nextSettings;
  }

  async function refreshJobs() {
    const nextJobs = await getJson<JobRun[]>("/api/jobs");
    startTransition(() => setJobs(nextJobs));
    return nextJobs;
  }

  async function refreshSelectedJob(jobId: string) {
    const detail = await getJson<JobDetailResponse>(`/api/jobs/${jobId}`);
    startTransition(() => {
      setJobDetail(detail);
      setSelectedJobId(jobId);
      setScriptDraft(detail.job.script_draft ?? null);
      setStoryboard(detail.job.storyboard ?? null);
      setExportNote(detail.job.export_artifacts?.mp4_path ?? detail.job.export_artifacts?.export_dir ?? "");
    });
    return detail;
  }

  useEffect(() => {
    async function bootstrap() {
      try {
        const [nextOverview, nextSettings, nextJobs] = await Promise.all([refreshOverview(), refreshSettings(), refreshJobs()]);
        if (nextJobs[0]?.id) {
          await refreshSelectedJob(nextJobs[0].id);
        }
        setForm((current) => ({ ...current, generation_engine: nextOverview.default_generation_engine }));
        setSettingsSnapshot(nextSettings);
      } catch (error) {
        const message = formatError(error);
        setInlineError(message);
        notify("error", "Bootstrap failed", message);
      }
    }
    void bootstrap();
  }, []);

  useEffect(() => {
    if (!selectedJobId) return;
    const currentStage = jobDetail?.job.current_stage;
    if (!currentStage || TERMINAL_STAGES.has(currentStage)) return;
    const timer = window.setInterval(() => {
      void refreshSelectedJob(selectedJobId).catch(() => undefined);
      void refreshJobs().catch(() => undefined);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [selectedJobId, jobDetail?.job.current_stage]);

  const activeJob = deferredJobDetail?.job ?? null;
  const hasBlockingChecklist = Boolean(
    settingsSnapshot &&
      (!settingsSnapshot.volcengine.authenticated || !settingsSnapshot.jimeng_web.authenticated || !settingsSnapshot.codex.authenticated),
  );
  const needsApproval = activeJob?.approval_state === "pending";
  const canExport = Boolean(activeJob && READY_TO_EXPORT_STAGES.has(activeJob.current_stage) && !needsApproval);

  async function handleGenerateVariants() {
    setBusyKey("variants");
    setInlineError("");
    try {
      const nextVariants = await postJson<PlatformVariant[]>("/api/briefs/expand", buildBriefPayload(form));
      setVariants(nextVariants);
      notify("success", "Variants ready", "Platform variants have been generated.");
    } catch (error) {
      const message = formatError(error);
      setInlineError(message);
      notify("error", "Variant generation failed", message);
    } finally {
      setBusyKey("");
    }
  }

  async function handleGenerateScript() {
    setBusyKey("script");
    setInlineError("");
    try {
      const brief = buildBriefPayload(form);
      const nextVariants = variants.length ? variants : await postJson<PlatformVariant[]>("/api/briefs/expand", brief);
      if (!variants.length) {
        setVariants(nextVariants);
      }
      const nextScript = await postJson<ScriptDraft>("/api/scripts/generate", { brief, variants: nextVariants });
      setScriptDraft(nextScript);
      notify("success", "Script ready", "The merchant script is ready for review.");
    } catch (error) {
      const message = formatError(error);
      setInlineError(message);
      notify("error", "Script generation failed", message);
    } finally {
      setBusyKey("");
    }
  }

  async function handleGenerateStoryboard() {
    if (!scriptDraft) {
      notify("info", "Script required", "Generate a script first.");
      return;
    }
    setBusyKey("storyboard");
    setInlineError("");
    try {
      const nextStoryboard = await postJson<Storyboard>("/api/storyboards/generate", {
        brief: buildBriefPayload(form),
        script_draft: scriptDraft,
      });
      setStoryboard(nextStoryboard);
      notify("success", "Storyboard ready", "The shot plan is ready.");
    } catch (error) {
      const message = formatError(error);
      setInlineError(message);
      notify("error", "Storyboard generation failed", message);
    } finally {
      setBusyKey("");
    }
  }

  async function handleRunJob() {
    setBusyKey("run");
    setInlineError("");
    setExportNote("");
    try {
      const created = await postJson<JobRun>("/api/jobs/run", buildBriefPayload(form));
      await Promise.all([refreshSelectedJob(created.id), refreshJobs()]);
      notify("success", "Job queued", "The background job has been created.");
    } catch (error) {
      const message = formatError(error);
      setInlineError(message);
      notify("error", "Job creation failed", message);
    } finally {
      setBusyKey("");
    }
  }

  async function handleRefreshJob() {
    if (!selectedJobId) {
      notify("info", "No job selected", "Create or select a job first.");
      return;
    }
    setBusyKey("refresh-job");
    try {
      const detail = await postJson<JobDetailResponse>(`/api/jobs/${selectedJobId}/refresh`, {});
      setJobDetail(detail);
      setScriptDraft(detail.job.script_draft ?? null);
      setStoryboard(detail.job.storyboard ?? null);
      setExportNote(detail.job.export_artifacts?.mp4_path ?? detail.job.export_artifacts?.export_dir ?? "");
      await refreshJobs();
      notify("info", "Job refreshed", "Latest job state loaded.");
    } catch (error) {
      const message = formatError(error);
      setInlineError(message);
      notify("error", "Refresh failed", message);
    } finally {
      setBusyKey("");
    }
  }

  async function handleApprove() {
    if (!selectedJobId) {
      notify("info", "No job selected", "Select a job first.");
      return;
    }
    setBusyKey("approve");
    try {
      const detail = await postJson<JobDetailResponse>(`/api/jobs/${selectedJobId}/approve`, {
        approval_notes: "Approved from merchant console.",
      });
      setJobDetail(detail);
      await refreshJobs();
      notify("success", "Approved", "The job is approved for export.");
    } catch (error) {
      const message = formatError(error);
      setInlineError(message);
      notify("error", "Approval failed", message);
    } finally {
      setBusyKey("");
    }
  }

  async function handleExport() {
    if (!selectedJobId || !activeJob) {
      notify("info", "No export target", "Create or select a job first.");
      return;
    }
    setBusyKey("export");
    try {
      const result = await postJson<{ export_dir: string; manifest_path: string; mp4_path?: string | null }>("/api/exports", {
        job_id: selectedJobId,
        export_label: "publish",
      });
      setExportNote(result.mp4_path || result.export_dir);
      await Promise.all([refreshSelectedJob(selectedJobId), refreshJobs()]);
      notify("success", "Export complete", result.mp4_path || result.export_dir);
    } catch (error) {
      const message = formatError(error);
      setInlineError(message);
      notify("error", "Export failed", message);
    } finally {
      setBusyKey("");
    }
  }

  async function handleImportBatch() {
    setBusyKey("batch");
    setInlineError("");
    try {
      const batch = await postJson<BatchJob>("/api/batches/import", {
        csv_text: batchCsv,
        name: "merchant-batch",
        template_pack_id: form.template_pack_id,
        generation_engine: form.generation_engine,
        auto_enqueue: true,
      });
      setBatchResult(batch);
      await refreshJobs();
      notify("success", "Batch imported", `${batch.items.length} rows were turned into jobs.`);
    } catch (error) {
      const message = formatError(error);
      setInlineError(message);
      notify("error", "Batch import failed", message);
    } finally {
      setBusyKey("");
    }
  }

  return (
    <div className="min-h-screen px-4 py-5 text-zinc-100 lg:px-6">
      <ToastViewport items={toasts} onDismiss={(id) => setToasts((current) => current.filter((item) => item.id !== id))} />

      <div className="mx-auto grid max-w-[1680px] gap-4 xl:grid-cols-[280px_minmax(0,1fr)_420px]">
        <aside className="space-y-4">
          <div className="studio-panel">
            <div className="mb-6 flex items-center gap-3">
              <div className="rounded-2xl bg-accent-500/15 p-3 text-accent-300">
                <Film size={18} />
              </div>
              <div>
                <p className="text-xs uppercase tracking-[0.22em] text-zinc-500">Merchant Stack</p>
                <h1 className="text-3xl font-semibold leading-none text-white">Short Video Studio</h1>
              </div>
            </div>

            <div className="mb-4 space-y-3">
              <ProviderCard name="Codex GPT-5.4" health={settingsSnapshot?.codex ?? overview?.codex} icon={<Sparkles size={15} />} />
              <ProviderCard name="Volcengine API" health={settingsSnapshot?.volcengine ?? overview?.volcengine} icon={<Zap size={15} />} />
              <ProviderCard name="JiMeng Web" health={settingsSnapshot?.jimeng_web ?? overview?.jimeng_web} icon={<Bot size={15} />} />
              <ProviderCard
                name="FFmpeg"
                health={{
                  provider: "ffmpeg",
                  ok: Boolean(overview?.ffmpeg_configured),
                  available: Boolean(overview?.ffmpeg_configured),
                  authenticated: Boolean(overview?.ffmpeg_configured),
                  messages: [overview?.ffmpeg_configured ? "Local export is configured." : "FFmpeg is not configured."],
                }}
                icon={<Gauge size={15} />}
              />
            </div>

            <div className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4">
              <p className="text-xs uppercase tracking-[0.18em] text-zinc-500">Edition</p>
              <div className="mt-2 flex flex-wrap gap-2">
                <FeatureBadge active={overview?.edition === "pro"} label={overview?.edition === "pro" ? "PRO" : "LITE"} />
                <FeatureBadge active={Boolean(overview?.license?.feature_flags?.real_providers)} label="Real Providers" />
                <FeatureBadge active={Boolean(overview?.license?.feature_flags?.batch_jobs)} label="Batch Jobs" />
                <FeatureBadge active={Boolean(overview?.license?.active)} label={overview?.license?.mode ?? "license"} />
              </div>
              {overview?.license?.notes?.length ? <p className="mt-3 text-xs leading-6 text-zinc-400">{overview.license.notes[0]}</p> : null}
            </div>
          </div>

          <Panel title="Recent Jobs" subtitle="Select a job to inspect its current state.">
            <div className="space-y-3">
              {jobs.length ? (
                jobs.map((job) => (
                  <button
                    key={job.id}
                    className={`w-full rounded-3xl border p-4 text-left transition ${selectedJobId === job.id ? "border-accent-500/40 bg-accent-500/10" : "border-zinc-800 bg-zinc-950/70 hover:border-zinc-700"}`}
                    onClick={() => void refreshSelectedJob(job.id)}
                  >
                    <div className="flex items-center justify-between gap-3">
                      <p className="text-sm font-semibold text-white">{job.brief?.product_name ?? job.brief?.topic ?? job.id}</p>
                      <span className="rounded-full border border-zinc-700 px-3 py-1 text-xs text-zinc-400">{stageLabel(job.current_stage)}</span>
                    </div>
                    <p className="mt-2 text-xs text-zinc-500">{job.brief?.template_pack_id ?? "template-unknown"} · {job.brief?.generation_engine ?? "n/a"}</p>
                  </button>
                ))
              ) : (
                <EmptyState>No jobs yet. Create one from the merchant brief form.</EmptyState>
              )}
            </div>
          </Panel>
        </aside>

        <main className="space-y-4">
          {inlineError ? (
            <div className="studio-panel border-amber-500/20 bg-amber-500/5">
              <div className="flex items-start gap-3 text-amber-200">
                <Zap size={18} />
                <div>
                  <p className="font-semibold">Current Error</p>
                  <p className="mt-2 text-sm leading-6">{inlineError}</p>
                </div>
              </div>
            </div>
          ) : null}

          <Panel title="Merchant Brief Composer" subtitle="Capture the merchant offer once, then reuse it across scripts, batches, approval, and export.">
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Template Pack">
                <select className="studio-input" value={form.template_pack_id} onChange={(event) => setForm({ ...form, template_pack_id: event.target.value })}>
                  {TEMPLATE_PACKS.map((pack) => (
                    <option key={pack.id} value={pack.id}>
                      {pack.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Generation Engine">
                <select
                  className="studio-input"
                  value={form.generation_engine}
                  onChange={(event) => setForm({ ...form, generation_engine: event.target.value as GenerationEngine })}
                >
                  <option value="volcengine_api">Volcengine API</option>
                  <option value="jimeng_web">JiMeng Web</option>
                </select>
              </Field>
              <Field label="Topic">
                <input className="studio-input" value={form.topic} onChange={(event) => setForm({ ...form, topic: event.target.value })} />
              </Field>
              <Field label="Product Name">
                <input className="studio-input" value={form.product_name} onChange={(event) => setForm({ ...form, product_name: event.target.value })} />
              </Field>
              <Field label="Industry">
                <input className="studio-input" value={form.industry} onChange={(event) => setForm({ ...form, industry: event.target.value })} />
              </Field>
              <Field label="Target Customer">
                <input className="studio-input" value={form.target_customer} onChange={(event) => setForm({ ...form, target_customer: event.target.value })} />
              </Field>
              <Field label="Audience">
                <input className="studio-input" value={form.audience} onChange={(event) => setForm({ ...form, audience: event.target.value })} />
              </Field>
              <Field label="Tone">
                <input className="studio-input" value={form.tone} onChange={(event) => setForm({ ...form, tone: event.target.value })} />
              </Field>
              <Field label="Offer">
                <input className="studio-input" value={form.offer} onChange={(event) => setForm({ ...form, offer: event.target.value })} />
              </Field>
              <Field label="CTA">
                <input className="studio-input" value={form.cta} onChange={(event) => setForm({ ...form, cta: event.target.value })} />
              </Field>
              <Field label="Duration (seconds)">
                <input
                  className="studio-input"
                  type="number"
                  value={form.duration_seconds}
                  onChange={(event) => setForm({ ...form, duration_seconds: Number(event.target.value) || 0 })}
                />
              </Field>
              <Field label="Avatar Name">
                <input className="studio-input" value={form.avatar_name} onChange={(event) => setForm({ ...form, avatar_name: event.target.value })} />
              </Field>
              <Field label="Selling Points" className="md:col-span-2">
                <textarea className="studio-textarea min-h-[110px]" value={form.selling_points} onChange={(event) => setForm({ ...form, selling_points: event.target.value })} />
              </Field>
              <Field label="Brand Words" className="md:col-span-2">
                <textarea className="studio-textarea min-h-[90px]" value={form.brand_words} onChange={(event) => setForm({ ...form, brand_words: event.target.value })} />
              </Field>
              <Field label="Asset URLs" className="md:col-span-2">
                <textarea className="studio-textarea min-h-[90px]" value={form.asset_urls} onChange={(event) => setForm({ ...form, asset_urls: event.target.value })} />
              </Field>
              <Field label="Requirements" className="md:col-span-2">
                <textarea className="studio-textarea min-h-[130px]" value={form.requirements} onChange={(event) => setForm({ ...form, requirements: event.target.value })} />
              </Field>
            </div>

            <div className="mt-6 flex flex-wrap gap-3">
              <button className="studio-secondary" onClick={handleGenerateVariants} disabled={busyKey === "variants"}>
                <Sparkles size={14} />
                {busyKey === "variants" ? "Working..." : "Generate Variants"}
              </button>
              <button className="studio-secondary" onClick={handleGenerateScript} disabled={busyKey === "script"}>
                <Wand2 size={14} />
                {busyKey === "script" ? "Working..." : "Generate Script"}
              </button>
              <button className="studio-secondary" onClick={handleGenerateStoryboard} disabled={busyKey === "storyboard"}>
                <Film size={14} />
                {busyKey === "storyboard" ? "Working..." : "Generate Storyboard"}
              </button>
              <button className="studio-secondary" onClick={handleRefreshJob} disabled={busyKey === "refresh-job"}>
                <RefreshCcw size={14} />
                {busyKey === "refresh-job" ? "Refreshing..." : "Refresh Job"}
              </button>
              <button className="studio-primary" onClick={handleRunJob} disabled={busyKey === "run" || hasBlockingChecklist}>
                <Zap size={14} />
                {busyKey === "run" ? "Creating..." : "Queue Job"}
              </button>
              <button className="studio-primary" onClick={handleApprove} disabled={busyKey === "approve" || !needsApproval}>
                <CheckCircle2 size={14} />
                {busyKey === "approve" ? "Approving..." : "Approve Export"}
              </button>
              <button className="studio-primary" onClick={handleExport} disabled={busyKey === "export" || !canExport}>
                <Gauge size={14} />
                {busyKey === "export" ? "Exporting..." : "Export Pack"}
              </button>
            </div>
            {hasBlockingChecklist ? <p className="mt-4 text-sm text-amber-300">Complete Setup Center authentication before running real jobs.</p> : null}
            {activeJob?.approval_state ? <p className="mt-3 text-sm text-zinc-400">Approval state: {activeJob.approval_state}</p> : null}
          </Panel>

          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
            <Panel title="Preview" subtitle="Script, current state, and approval gate.">
              {activeJob ? (
                <div className="mb-4 flex flex-wrap items-center gap-3">
                  <span className="rounded-full border border-zinc-700 px-4 py-2 text-sm text-zinc-300">
                    {stageLabel(activeJob.current_stage)} · {progressPercent(activeJob.current_stage)}%
                  </span>
                  {activeJob.metrics?.provider_success_rate !== undefined ? (
                    <span className="rounded-full border border-zinc-700 px-4 py-2 text-sm text-zinc-300">
                      Provider success {Math.round((activeJob.metrics.provider_success_rate ?? 0) * 100)}%
                    </span>
                  ) : null}
                  {activeJob.metrics?.total_runtime_ms ? (
                    <span className="rounded-full border border-zinc-700 px-4 py-2 text-sm text-zinc-300">
                      Review ready in {(activeJob.metrics.total_runtime_ms / 1000).toFixed(1)}s
                    </span>
                  ) : null}
                </div>
              ) : null}
              {scriptDraft ? (
                <div className="space-y-3">
                  <div className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-5">
                    <p className="text-xs uppercase tracking-[0.22em] text-accent-300">Hook</p>
                    <h4 className="mt-3 text-3xl font-semibold leading-tight text-white">{scriptDraft.hook}</h4>
                    <p className="mt-4 text-sm leading-7 text-zinc-300">{scriptDraft.angle}</p>
                  </div>
                  {scriptDraft.script_lines.map((line, index) => (
                    <div key={`${line}-${index}`} className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4 text-sm leading-7 text-zinc-200">
                      {line}
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyState>Generate a script to preview merchant content.</EmptyState>
              )}
            </Panel>

            <Panel title="Variants" subtitle="Platform framing pulled from the selected template pack.">
              {variants.length ? (
                <div className="space-y-3">
                  {variants.map((variant) => (
                    <div key={variant.platform} className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4">
                      <p className="text-xs uppercase tracking-[0.2em] text-accent-300">{variant.platform}</p>
                      <p className="mt-2 font-semibold text-white">{variant.title}</p>
                      <p className="mt-2 text-sm leading-6 text-zinc-400">{variant.opening_hook}</p>
                      <p className="mt-2 text-xs text-zinc-500">{variant.tags.join(" ")}</p>
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyState>No variants yet.</EmptyState>
              )}
            </Panel>
          </div>

          <Panel title="Storyboard" subtitle="Shot plan and provider routing.">
            {storyboard ? (
              <div className="grid gap-3 lg:grid-cols-2">
                {storyboard.shots.map((shot) => (
                  <div key={shot.shot_id} className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-sm font-semibold text-white">{shot.title}</p>
                        <p className="mt-1 text-xs uppercase tracking-[0.18em] text-zinc-500">{shot.kind}</p>
                      </div>
                      <span className="rounded-full border border-zinc-700 px-3 py-1 text-xs text-zinc-300">{shot.duration_seconds}s</span>
                    </div>
                    <p className="mt-3 text-sm leading-6 text-zinc-300">{shot.prompt}</p>
                    <div className="mt-4 flex flex-wrap gap-2 text-xs">
                      {shot.preferred_engine ? <FeatureBadge active label={`Preferred ${shot.preferred_engine}`} /> : null}
                      {shot.fallback_engine ? <FeatureBadge active={false} label={`Fallback ${shot.fallback_engine}`} /> : null}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState>No storyboard yet.</EmptyState>
            )}
          </Panel>

          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
            <Panel title="Timeline & Logs" subtitle="What the pipeline produced and what the providers reported.">
              {activeJob?.timeline?.length ? (
                <div className="space-y-3">
                  {activeJob.timeline.map((clip) => (
                    <div key={clip.clip_id} className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4">
                      <div className="flex items-center justify-between gap-3">
                        <p className="text-sm font-semibold text-white">{clip.source_shot_id}</p>
                        <span className="text-xs text-zinc-500">{clip.start_seconds}s + {clip.duration_seconds}s</span>
                      </div>
                      <p className="mt-2 text-sm text-zinc-300">{clip.caption}</p>
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyState>No timeline yet.</EmptyState>
              )}
              <div className="mt-4 space-y-2">
                {(activeJob?.provider_logs?.length ? activeJob.provider_logs : scriptDraft?.model_logs ?? []).length ? (
                  (activeJob?.provider_logs?.length ? activeJob.provider_logs : scriptDraft?.model_logs ?? []).map((line, index) => (
                    <div key={`${line}-${index}`} className="rounded-2xl border border-zinc-800 bg-zinc-950/70 px-4 py-3 text-xs leading-6 text-zinc-300">
                      {line}
                    </div>
                  ))
                ) : (
                  <EmptyState>No provider logs yet.</EmptyState>
                )}
              </div>
            </Panel>

            <Panel title="Publish Pack" subtitle="Review-ready copy for export and merchant handoff.">
              {activeJob?.publish_pack ? (
                <div className="space-y-3">
                  <div className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4">
                    <p className="text-xs uppercase tracking-[0.18em] text-zinc-500">Cover</p>
                    <p className="mt-2 font-semibold text-white">{activeJob.publish_pack.cover_headline}</p>
                    <p className="mt-2 text-sm leading-6 text-zinc-400">{activeJob.publish_pack.cover_subheadline}</p>
                  </div>
                  <div className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4">
                    <p className="text-xs uppercase tracking-[0.18em] text-zinc-500">Douyin</p>
                    <p className="mt-2 font-semibold text-white">{activeJob.publish_pack.douyin_title}</p>
                    <p className="mt-2 text-sm leading-6 text-zinc-400">{activeJob.publish_pack.douyin_description}</p>
                  </div>
                  <div className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4">
                    <p className="text-xs uppercase tracking-[0.18em] text-zinc-500">Xiaohongshu</p>
                    <p className="mt-2 font-semibold text-white">{activeJob.publish_pack.xiaohongshu_title}</p>
                    <p className="mt-2 text-sm leading-6 text-zinc-400">{activeJob.publish_pack.xiaohongshu_body}</p>
                    <p className="mt-3 text-xs text-zinc-500">{activeJob.publish_pack.tags.join(" ")}</p>
                  </div>
                </div>
              ) : (
                <EmptyState>No publish pack yet.</EmptyState>
              )}
              {exportNote ? <div className="studio-note mt-4">Latest export: {exportNote}</div> : null}
            </Panel>
          </div>

          <Panel title="Batch Import" subtitle="Use CSV to create multiple merchant jobs at once.">
            <textarea className="studio-textarea min-h-[220px]" value={batchCsv} onChange={(event) => setBatchCsv(event.target.value)} />
            <div className="mt-4 flex flex-wrap gap-3">
              <button className="studio-primary" onClick={handleImportBatch} disabled={busyKey === "batch"}>
                <Sparkles size={14} />
                {busyKey === "batch" ? "Importing..." : "Import CSV Batch"}
              </button>
            </div>
            {batchResult ? (
              <div className="mt-4 space-y-3">
                <div className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4">
                  <p className="text-sm font-semibold text-white">{batchResult.name}</p>
                  <p className="mt-2 text-sm text-zinc-400">Stage: {batchResult.stage}</p>
                  <p className="mt-2 text-sm text-zinc-400">Rows: {batchResult.items.length}</p>
                </div>
                {batchResult.items.slice(0, 5).map((item) => (
                  <div key={item.item_id} className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4 text-sm text-zinc-300">
                    Row {item.row_number} · {stageLabel(item.status)} {item.last_error ? `· ${item.last_error}` : ""}
                  </div>
                ))}
              </div>
            ) : null}
          </Panel>
        </main>

        <aside className="space-y-4">
          <SetupCenter
            snapshot={settingsSnapshot}
            onSnapshotChange={setSettingsSnapshot}
            onRefreshStatus={async () => {
              await Promise.all([refreshOverview(), refreshSettings()]);
            }}
            onNotify={notify}
          />
        </aside>
      </div>
    </div>
  );
}
