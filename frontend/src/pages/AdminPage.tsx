import React, { useEffect, useState } from 'react';
import { RefreshCcw, Activity, ExternalLink, CheckCircle2, XCircle, Server } from 'lucide-react';
import { AnalyticsDashboard, ServiceHealthItem } from '../types';
import { apiRequest } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { useAuth } from '../lib/auth';
import { useToast } from '../lib/toast';

const CONSOLES = [
  { name: 'Keycloak', url: 'http://localhost:8081', desc: 'IAM / Realm eventhub' },
  { name: 'Grafana', url: 'http://localhost:3001', desc: 'RED & SLO Dashboards' },
  { name: 'Prometheus', url: 'http://localhost:9090', desc: 'Metrics & Scrape targets' },
  { name: 'RabbitMQ', url: 'http://localhost:15672', desc: 'Exchanges, Queues & DLQs' },
  { name: 'MinIO Console', url: 'http://localhost:9001', desc: 'Buckets S3 (QR, PDF, Covers)' },
  { name: 'Mailpit', url: 'http://localhost:8025', desc: 'Emails FR/EN capturés' },
  { name: 'Jaeger', url: 'http://localhost:16686', desc: 'Traces OpenTelemetry' },
  { name: 'Gateway OpenAPI', url: 'http://localhost:8080/docs', desc: 'Swagger API Gateway' },
];

export const AdminPage: React.FC = () => {
  const { locale, t, formatMAD } = useI18n();
  const { getValidToken } = useAuth();
  const toast = useToast();

  const [services, setServices] = useState<ServiceHealthItem[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsDashboard | null>(null);
  const [replaying, setReplaying] = useState(false);

  const loadAll = async () => {
    try {
      const token = await getValidToken();
      const [h, a] = await Promise.all([
        apiRequest<{ gateway: string; services: ServiceHealthItem[] }>('/api/v1/health/services', { token }),
        apiRequest<AnalyticsDashboard>('/api/v1/analytics/dashboard', { token }),
      ]);
      setServices(h.services);
      setAnalytics(a);
    } catch (err: any) {
      toast.show(err.message, 'error');
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleReplay = async () => {
    if (!window.confirm(t.admin.replayConfirm)) return;
    setReplaying(true);
    try {
      const token = await getValidToken();
      await apiRequest('/api/v1/analytics/admin/replay', { method: 'POST', token });
      toast.show(locale === 'fr' ? 'Projections CQRS rejouées !' : 'CQRS projections replayed!', 'success');
      await loadAll();
    } catch (err: any) {
      toast.show(err.message, 'error');
    } finally {
      setReplaying(false);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10 space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-extrabold text-[#172A3A]">{t.admin.title}</h1>
          <p className="text-sm text-[#526879] mt-1">{t.admin.subtitle}</p>
        </div>
        <button
          onClick={handleReplay}
          disabled={replaying}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-ocean text-white text-sm font-bold hover:bg-ocean-hover disabled:opacity-50 shadow-sm transition"
        >
          <RefreshCcw className={`w-4 h-4 ${replaying ? 'animate-spin' : ''}`} />
          {t.admin.replayBtn}
        </button>
      </div>

      {/* SLOs */}
      {analytics && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          {analytics.slos.map((slo) => (
            <div key={slo.id} className="bg-white rounded-2xl border border-bluebadge p-5 shadow-card">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-bold uppercase text-[#526879]">
                  {locale === 'fr' ? slo.label_fr : slo.label_en}
                </span>
                {slo.healthy ? (
                  <CheckCircle2 className="w-5 h-5 text-emerald-600" />
                ) : (
                  <XCircle className="w-5 h-5 text-ocean" />
                )}
              </div>
              <div className="text-3xl font-extrabold text-[#172A3A]">
                {slo.value} <span className="text-base font-bold text-[#526879]">{slo.unit}</span>
              </div>
              <div className="text-xs font-semibold text-ocean mt-1">Target: {slo.target}</div>
            </div>
          ))}
        </div>
      )}

      {/* Global CQRS Summary */}
      {analytics && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-white rounded-2xl border border-bluebadge p-4 shadow-card">
            <div className="text-xs text-[#526879] font-semibold">{t.organizer.netRevenue}</div>
            <div className="text-xl font-extrabold text-ocean mt-1">{formatMAD(analytics.kpis.net_revenue_mad)}</div>
          </div>
          <div className="bg-white rounded-2xl border border-bluebadge p-4 shadow-card">
            <div className="text-xs text-[#526879] font-semibold">{t.admin.eventsReplayed}</div>
            <div className="text-xl font-extrabold text-[#172A3A] mt-1">
              {analytics.projection_meta.total_events_replayed}
            </div>
          </div>
          <div className="bg-white rounded-2xl border border-bluebadge p-4 shadow-card">
            <div className="text-xs text-[#526879] font-semibold">DLQ Messages</div>
            <div className="text-xl font-extrabold text-[#172A3A] mt-1">{analytics.red.dlq_messages}</div>
          </div>
          <div className="bg-white rounded-2xl border border-bluebadge p-4 shadow-card">
            <div className="text-xs text-[#526879] font-semibold">Request Rate (req/s)</div>
            <div className="text-xl font-extrabold text-[#172A3A] mt-1">{analytics.red.rate_rps}</div>
          </div>
        </div>
      )}

      {/* Backend Services Health */}
      <div className="bg-white rounded-2xl border border-bluebadge p-6 shadow-card">
        <div className="flex items-center gap-2 font-bold text-[#172A3A] mb-4">
          <Server className="w-5 h-5 text-ocean" />
          {t.admin.servicesHealth}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {services.map((s) => (
            <div key={s.service} className="p-4 rounded-xl bg-bluebg border border-bluebadge">
              <div className="flex items-center justify-between mb-1">
                <span className="text-xs font-bold text-[#172A3A]">{s.service}</span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                    s.status === 'UP' ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-200 text-ocean'
                  }`}
                >
                  {s.status}
                </span>
              </div>
              <div className="text-[11px] text-[#526879]">{s.latency_ms} ms</div>
            </div>
          ))}
        </div>
      </div>

      {/* Local Consoles Quick Access */}
      <div className="bg-white rounded-2xl border border-bluebadge p-6 shadow-card">
        <div className="flex items-center gap-2 font-bold text-[#172A3A] mb-4">
          <Activity className="w-5 h-5 text-ocean" />
          {t.admin.consolesTitle}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {CONSOLES.map((c) => (
            <a
              key={c.name}
              href={c.url}
              target="_blank"
              rel="noreferrer"
              className="group p-4 rounded-xl border border-bluebadge hover:border-ocean hover:bg-bluebg transition flex items-start justify-between gap-2"
            >
              <div>
                <div className="text-sm font-bold text-[#172A3A] group-hover:text-ocean">{c.name}</div>
                <div className="text-xs text-[#526879] mt-0.5">{c.desc}</div>
              </div>
              <ExternalLink className="w-4 h-4 text-[#526879] group-hover:text-ocean shrink-0" />
            </a>
          ))}
        </div>
      </div>
    </div>
  );
};
