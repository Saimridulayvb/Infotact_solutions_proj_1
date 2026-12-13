import React, { useEffect, useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { DisruptionEvent } from "../types/atmograph";
import { ErrorPanel, LoadingPanel, ProvenanceTag, RiskBadge } from "../components/Badge";

export const DisruptionIntelligencePage: React.FC<{ onAlertRefresh?: () => void }> = ({ onAlertRefresh }) => {
  const [title, setTitle] = useState(
    "Port congestion and export ban halt ASML EUV lithography shipments at Port of Rotterdam in Netherlands"
  );
  const [description, setDescription] = useState("Logistics disruption impacting optical tools.");
  const [source, setSource] = useState("Operator Intelligence Feed");
  const [rssUrl, setRssUrl] = useState("https://www.supplychaindive.com/feeds/news/");
  const [events, setEvents] = useState<DisruptionEvent[]>([]);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await AtmoGraphAPI.getDisruptions();
      setEvents(res.items || []);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setStatusMsg(null);
    setError(null);
    try {
      const res = await AtmoGraphAPI.analyzeNlp({
        title,
        description,
        source,
        persist_to_graph: true,
      });
      setStatusMsg(
        `Extracted event ${res.event.event_id} (${res.event.event_types.join(", ")}) and linked ${res.event.affected_company_ids.length} providers.`
      );
      await load();
      onAlertRefresh?.();
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleRss = async () => {
    setSubmitting(true);
    setStatusMsg(null);
    setError(null);
    try {
      const res = await AtmoGraphAPI.ingestRss({ feed_url: rssUrl, limit: 5, persist_to_graph: true });
      if (res.status === "feed_unavailable") {
        setStatusMsg(`RSS Feed unreachable cleanly reported: ${res.error}`);
      } else {
        setStatusMsg(`Ingested ${res.deduplicated_count} events from live RSS.`);
        await load();
        onAlertRefresh?.();
      }
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerify = async (eventId: string, status: "VERIFIED" | "REJECTED") => {
    try {
      await AtmoGraphAPI.verifyDisruption(eventId, {
        verification_status: status,
        reviewer_note: `Reviewed in UI (${status})`,
      });
      await load();
    } catch (err) {
      setError(extractErrorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">NLP Disruption Intelligence & Entity Resolution</h1>
          <p className="text-xs text-slate-400">
            Ingest headlines or RSS feeds, classify 20 disruption categories, match entities to GraphStore, and review uncertain matches.
          </p>
        </div>
        <ProvenanceTag label="RULE + GAZETTEER + OPTIONAL SPACY NER" tone="cyan" />
      </div>

      {error && <ErrorPanel message={error} onRetry={load} />}
      {statusMsg && (
        <div className="p-3 rounded border border-cyan-500/30 bg-cyan-500/10 text-xs font-mono text-cyan-200">
          {statusMsg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <form onSubmit={handleAnalyze} className="bg-panel border border-borderSubtle rounded-lg p-4 space-y-3">
          <h2 className="text-sm font-semibold">Analyze Article / Disruption Signal</h2>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Headline..."
            className="w-full bg-obsidian border border-borderSubtle rounded px-3 py-2 text-xs"
            required
          />
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={2}
            placeholder="Optional description or explicit dates (YYYY-MM-DD)..."
            className="w-full bg-obsidian border border-borderSubtle rounded px-3 py-2 text-xs"
          />
          <div className="flex gap-2">
            <input
              value={source}
              onChange={(e) => setSource(e.target.value)}
              placeholder="Source name"
              className="flex-1 bg-obsidian border border-borderSubtle rounded px-3 py-1.5 text-xs"
            />
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold disabled:opacity-50"
            >
              {submitting ? "Processing..." : "Extract & Link to Graph"}
            </button>
          </div>
        </form>

        <div className="bg-panel border border-borderSubtle rounded-lg p-4 space-y-3">
          <h2 className="text-sm font-semibold">Ingest Live RSS Supply Chain Feed</h2>
          <p className="text-xs text-slate-400">
            Executes a live HTTP XML request to fetch and parse supply-chain news items. Reports network failure transparently when offline.
          </p>
          <input
            value={rssUrl}
            onChange={(e) => setRssUrl(e.target.value)}
            className="w-full bg-obsidian border border-borderSubtle rounded px-3 py-2 text-xs font-mono"
          />
          <button
            onClick={handleRss}
            disabled={submitting}
            className="px-4 py-1.5 rounded bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold disabled:opacity-50"
          >
            Fetch & Analyze RSS Feed
          </button>
        </div>
      </div>

      {/* Disruption Feed */}
      <div className="bg-panel border border-borderSubtle rounded-lg p-4">
        <h2 className="text-sm font-semibold mb-3">Ingested Disruption Feed ({events.length})</h2>
        {loading ? (
          <LoadingPanel label="Loading events..." />
        ) : events.length === 0 ? (
          <div className="p-6 text-xs text-slate-400 text-center border border-dashed border-borderSubtle rounded">
            No disruption events currently persisted in GraphStore. Submit a headline above to extract and link entities.
          </div>
        ) : (
          <div className="space-y-3">
            {events.map((ev) => (
              <div key={ev.event_id} className="p-3 rounded bg-obsidian border border-borderSubtle space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-sm text-slate-100">{ev.title}</div>
                  <div className="flex items-center gap-2">
                    <RiskBadge level={ev.severity.level} />
                    <span className="font-mono text-xs px-2 py-0.5 rounded bg-slate-800 border border-slate-700">
                      {ev.verification_status}
                    </span>
                  </div>
                </div>
                <div className="text-xs font-mono text-slate-400 flex flex-wrap gap-4">
                  <span>Types: {ev.event_types.join(", ")}</span>
                  <span>Confidence: {(ev.extraction_confidence * 100).toFixed(0)}%</span>
                  <span>Providers: {ev.affected_company_ids.join(", ") || "None matched"}</span>
                  <span>Locations: {ev.affected_locations.join(", ") || "Unspecified"}</span>
                </div>
                <div className="flex items-center gap-2 pt-1">
                  <button
                    onClick={() => handleVerify(ev.event_id, "VERIFIED")}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-emerald-300 text-[11px] font-mono"
                  >
                    <CheckCircle2 className="w-3 h-3" /> Verify Event
                  </button>
                  <button
                    onClick={() => handleVerify(ev.event_id, "REJECTED")}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-red-500/15 hover:bg-red-500/25 border border-red-500/30 text-red-300 text-[11px] font-mono"
                  >
                    <XCircle className="w-3 h-3" /> Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
