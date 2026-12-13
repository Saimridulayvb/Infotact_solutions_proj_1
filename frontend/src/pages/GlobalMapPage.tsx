import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { DisruptionEvent, GeoExposureItem } from "../types/atmograph";
import { ErrorPanel, LoadingPanel, ProvenanceTag, RiskBadge } from "../components/Badge";

// Documented country centroid coordinates (only plotted when country matches dataset records)
const COUNTRY_CENTROIDS: Record<string, { lat: number; lng: number; label: string }> = {
  USA: { lat: 39.8, lng: -98.6, label: "United States (Country Centroid)" },
  JPN: { lat: 36.2, lng: 138.2, label: "Japan (Country Centroid)" },
  CHN: { lat: 35.8, lng: 104.1, label: "China (Country Centroid)" },
  KOR: { lat: 35.9, lng: 127.7, label: "South Korea (Country Centroid)" },
  TWN: { lat: 23.7, lng: 121.0, label: "Taiwan (Country Centroid)" },
  NLD: { lat: 52.1, lng: 5.3, label: "Netherlands (Country Centroid)" },
  DEU: { lat: 51.1, lng: 10.4, label: "Germany (Country Centroid)" },
  SGP: { lat: 1.35, lng: 103.8, label: "Singapore (Country Centroid)" },
  GBR: { lat: 54.0, lng: -2.5, label: "United Kingdom (Country Centroid)" },
  MYS: { lat: 4.2, lng: 101.9, label: "Malaysia (Country Centroid)" },
  IND: { lat: 20.6, lng: 78.9, label: "India (Country Centroid)" },
  FRA: { lat: 46.2, lng: 2.2, label: "France (Country Centroid)" },
  BEL: { lat: 50.8, lng: 4.4, label: "Belgium (Country Centroid)" },
};

const REFERENCE_PORTS: Record<string, { lat: number; lng: number }> = {
  "Port of Rotterdam": { lat: 51.92, lng: 4.48 },
  Rotterdam: { lat: 51.92, lng: 4.48 },
  "Port of Shanghai": { lat: 31.23, lng: 121.47 },
  Shanghai: { lat: 31.23, lng: 121.47 },
  "Port of Singapore": { lat: 1.26, lng: 103.82 },
  Singapore: { lat: 1.26, lng: 103.82 },
  "Port of Kaohsiung": { lat: 22.61, lng: 120.28 },
  Kaohsiung: { lat: 22.61, lng: 120.28 },
  "Port of Busan": { lat: 35.10, lng: 129.04 },
  Busan: { lat: 35.10, lng: 129.04 },
  "Port of Los Angeles": { lat: 33.74, lng: -118.27 },
  "Suez Canal": { lat: 30.58, lng: 32.27 },
  "Panama Canal": { lat: 9.08, lng: -79.68 },
  "Taiwan Strait": { lat: 24.5, lng: 119.5 },
  "Red Sea": { lat: 20.0, lng: 38.5 },
};

export const GlobalMapPage: React.FC = () => {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const [geo, setGeo] = useState<GeoExposureItem[]>([]);
  const [disruptions, setDisruptions] = useState<DisruptionEvent[]>([]);
  const [countryFilter, setCountryFilter] = useState<string>("ALL");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [analytics, disr] = await Promise.all([
        AtmoGraphAPI.getGraphAnalytics(25),
        AtmoGraphAPI.getDisruptions(),
      ]);
      setGeo(analytics.geographic_exposure || []);
      setDisruptions(disr.items || []);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (!mapContainerRef.current || loading) return;
    if (mapRef.current) {
      mapRef.current.remove();
      mapRef.current = null;
    }

    const map = L.map(mapContainerRef.current, { zoomControl: true }).setView([25, 20], 2);
    L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
      attribution: "&copy; OpenStreetMap &copy; CARTO",
    }).addTo(map);

    const disruptedCountries = new Set<string>();
    disruptions.forEach((d) => (d.countries || []).forEach((c) => disruptedCountries.add(c.toUpperCase())));

    geo.forEach((g) => {
      if (countryFilter !== "ALL" && g.country !== countryFilter) return;
      const coord = COUNTRY_CENTROIDS[g.country];
      if (!coord) return;
      const isDisrupted = disruptedCountries.has(g.country);
      const radius = Math.min(24, Math.max(7, Math.sqrt(g.unique_inputs_exposed) * 2.1));
      L.circleMarker([coord.lat, coord.lng], {
        radius,
        color: isDisrupted ? "#ef4444" : "#06b6d4",
        fillColor: isDisrupted ? "#ef4444" : "#06b6d4",
        fillOpacity: 0.45,
        weight: 2,
      })
        .bindPopup(
          `<div style="font-family:monospace;font-size:12px;">
            <b>${g.country}</b> — ${coord.label}<br/>
            Org Suppliers: ${g.organization_supplier_count}<br/>
            Exposed Inputs: ${g.unique_inputs_exposed}<br/>
            Disruption Overlay: ${isDisrupted ? "ACTIVE EVENT" : "Baseline"}
          </div>`
        )
        .addTo(map);
    });

    // Plot disruption-referenced maritime ports
    disruptions.forEach((d) => {
      (d.affected_ports || []).forEach((portName) => {
        const pt = REFERENCE_PORTS[portName];
        if (!pt) return;
        L.circleMarker([pt.lat, pt.lng], {
          radius: 9,
          color: "#f59e0b",
          fillColor: "#f59e0b",
          fillOpacity: 0.75,
          weight: 2,
        })
          .bindPopup(
            `<div style="font-family:monospace;font-size:12px;">
              <b>${portName}</b> (Maritime Port Reference)<br/>
              Event: ${d.title}<br/>
              Severity: ${d.severity.level}
            </div>`
          )
          .addTo(map);
      });
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [geo, disruptions, countryFilter, loading]);

  if (loading) return <LoadingPanel label="Loading geospatial exposure telemetry..." />;
  if (error) return <ErrorPanel message={error} onRetry={load} />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">Global Semiconductor Geographic Exposure Map</h1>
          <p className="text-xs text-slate-400">
            Visualizing country-level supplier concentration and NLP-extracted port disruptions.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <ProvenanceTag label="COORDINATES: COUNTRY CENTROIDS & PORT REFERENCES ONLY" tone="amber" />
          <select
            value={countryFilter}
            onChange={(e) => setCountryFilter(e.target.value)}
            className="bg-panel border border-borderSubtle rounded px-2.5 py-1 text-xs font-mono"
          >
            <option value="ALL">All Countries ({geo.length})</option>
            {geo.map((g) => (
              <option key={g.country} value={g.country}>
                {g.country} ({g.unique_inputs_exposed} inputs)
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="bg-panel border border-borderSubtle rounded-lg overflow-hidden">
        <div ref={mapContainerRef} className="h-[460px] w-full bg-obsidian" />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bg-panel border border-borderSubtle rounded-lg p-4">
          <h3 className="text-sm font-semibold mb-2">Country Concentration Rankings</h3>
          <div className="max-h-56 overflow-y-auto divide-y divide-borderSubtle text-xs font-mono">
            {geo.map((g) => (
              <div key={g.country} className="py-2 flex items-center justify-between">
                <span className="text-cyan-300 font-semibold">{g.country}</span>
                <span>{g.organization_supplier_count} orgs</span>
                <span className="text-slate-300">{g.unique_inputs_exposed} exposed inputs</span>
              </div>
            ))}
          </div>
        </div>
        <div className="bg-panel border border-borderSubtle rounded-lg p-4">
          <h3 className="text-sm font-semibold mb-2">Disruption Location Overlays</h3>
          {disruptions.length === 0 ? (
            <p className="text-xs text-slate-400">No disruption overlays active yet.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {disruptions.map((d) => (
                <div key={d.event_id} className="p-2 rounded bg-obsidian border border-borderSubtle text-xs flex justify-between gap-2">
                  <div>
                    <div className="font-semibold text-slate-200">{d.title}</div>
                    <div className="font-mono text-slate-400 text-[11px]">
                      Locations: {d.affected_locations.join(", ") || "Unspecified"}
                    </div>
                  </div>
                  <RiskBadge level={d.severity.level} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
