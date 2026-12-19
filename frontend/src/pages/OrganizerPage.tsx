import React, { useEffect, useRef, useState } from 'react';
import {
  Plus,
  Trash2,
  Edit3,
  BarChart3,
  QrCode,
  Camera,
  CameraOff,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Upload,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  PieChart,
  Pie,
  Cell,
} from 'recharts';
import { Html5Qrcode } from 'html5-qrcode';
import { AnalyticsDashboard, EventItem, EventListResponse } from '../types';
import { apiRequest } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { useAuth } from '../lib/auth';
import { useToast } from '../lib/toast';

const PIE_COLORS = ['#0B5F9E', '#85C6E8', '#3E8FC2', '#2E7D32', '#C0392B'];

const emptyForm = {
  title_fr: '',
  title_en: '',
  description_fr: '',
  description_en: '',
  category: 'conference',
  city: 'Casablanca',
  venue: '',
  starts_at: new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 16),
  price_mad: 250,
  total_capacity: 100,
  status: 'PUBLISHED' as 'DRAFT' | 'PUBLISHED' | 'ARCHIVED',
  featured: false,
};

export const OrganizerPage: React.FC = () => {
  const { locale, t, formatMAD, formatDate } = useI18n();
  const { getValidToken } = useAuth();
  const toast = useToast();

  const [tab, setTab] = useState<'events' | 'analytics' | 'scanner'>('analytics');
  const [events, setEvents] = useState<EventItem[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsDashboard | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState(emptyForm);

  // Scanner state
  const [manualCode, setManualCode] = useState('');
  const [scanResult, setScanResult] = useState<{ kind: 'VALID' | 'ALREADY_USED' | 'CANCELLED' | 'INVALID'; message: string } | null>(null);
  const [camActive, setCamActive] = useState(false);
  const scannerRef = useRef<Html5Qrcode | null>(null);

  const loadData = async () => {
    try {
      const token = await getValidToken();
      const [evRes, anRes] = await Promise.all([
        apiRequest<EventListResponse>('/api/v1/events?status=ALL&page_size=100', { token }),
        apiRequest<AnalyticsDashboard>('/api/v1/analytics/dashboard', { token }),
      ]);
      setEvents(evRes.items);
      setAnalytics(anRes);
    } catch (err: any) {
      toast.show(err.message, 'error');
    }
  };

  useEffect(() => {
    loadData();
    return () => {
      if (scannerRef.current) {
        scannerRef.current.stop().catch(() => {});
      }
    };
  }, []);

  const saveEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const token = await getValidToken();
      const body = {
        ...form,
        starts_at: new Date(form.starts_at).toISOString(),
        price_mad: Number(form.price_mad),
        total_capacity: Number(form.total_capacity),
      };
      if (editingId) {
        await apiRequest(`/api/v1/events/${editingId}`, {
          method: 'PUT',
          token,
          body: JSON.stringify(body),
        });
      } else {
        await apiRequest('/api/v1/events', {
          method: 'POST',
          token,
          body: JSON.stringify(body),
        });
      }
      toast.show(locale === 'fr' ? 'Événement enregistré.' : 'Event saved.', 'success');
      setShowForm(false);
      setEditingId(null);
      setForm(emptyForm);
      await loadData();
    } catch (err: any) {
      toast.show(err.message, 'error');
    }
  };

  const deleteEvent = async (id: string) => {
    if (!window.confirm(locale === 'fr' ? 'Supprimer cet événement ?' : 'Delete this event?')) return;
    try {
      const token = await getValidToken();
      await apiRequest(`/api/v1/events/${id}`, { method: 'DELETE', token });
      toast.show(locale === 'fr' ? 'Événement supprimé.' : 'Event deleted.', 'success');
      await loadData();
    } catch (err: any) {
      toast.show(err.message, 'error');
    }
  };

  const uploadImage = async (eventId: string, file: File) => {
    try {
      const token = await getValidToken();
      const fd = new FormData();
      fd.append('file', file);
      await apiRequest(`/api/v1/events/${eventId}/image`, { method: 'POST', token, body: fd });
      toast.show(locale === 'fr' ? 'Image envoyée sur MinIO.' : 'Image uploaded to MinIO.', 'success');
      await loadData();
    } catch (err: any) {
      toast.show(err.message, 'error');
    }
  };

  const validateCode = async (code: string) => {
    if (!code.trim()) return;
    try {
      const token = await getValidToken();
      await apiRequest('/api/v1/tickets/check-in', {
        method: 'POST',
        token,
        body: JSON.stringify({ ticket_code: code.trim() }),
      });
      setScanResult({ kind: 'VALID', message: `${t.organizer.valid} (${code.trim()})` });
      toast.show(t.organizer.valid, 'success');
      loadData();
    } catch (err: any) {
      const kind = (err?.problem?.check_in_result || 'INVALID') as 'ALREADY_USED' | 'CANCELLED' | 'INVALID';
      const msg =
        kind === 'ALREADY_USED'
          ? `${t.organizer.alreadyUsed} — ${err.message}`
          : kind === 'CANCELLED'
            ? t.organizer.cancelled
            : t.organizer.invalid;
      setScanResult({ kind, message: msg });
      toast.show(msg, 'error');
    }
  };

  const toggleCamera = async () => {
    if (camActive && scannerRef.current) {
      await scannerRef.current.stop().catch(() => {});
      setCamActive(false);
      return;
    }
    try {
      const qr = new Html5Qrcode('eventhub-qr-reader');
      scannerRef.current = qr;
      await qr.start(
        { facingMode: 'environment' },
        { fps: 10, qrbox: { width: 220, height: 220 } },
        (decodedText) => {
          setManualCode(decodedText);
          validateCode(decodedText);
          qr.stop().catch(() => {});
          setCamActive(false);
        },
        () => {}
      );
      setCamActive(true);
    } catch {
      toast.show(
        locale === 'fr'
          ? 'Caméra indisponible. Utilisez la saisie manuelle.'
          : 'Camera unavailable. Please use manual code entry.',
        'error'
      );
    }
  };

  const pieData = analytics
    ? Object.entries(analytics.order_statuses).map(([name, value]) => ({
        name: (t.status as Record<string, string>)[name] || name,
        value,
      }))
    : [];

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10 space-y-6">
      <div>
        <h1 className="text-3xl font-extrabold text-[#172A3A]">{t.organizer.title}</h1>
        <p className="text-sm text-[#526879] mt-1">{t.organizer.subtitle}</p>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2">
        {(
          [
            ['analytics', t.organizer.tabAnalytics, BarChart3],
            ['events', t.organizer.tabEvents, Edit3],
            ['scanner', t.organizer.tabScanner, QrCode],
          ] as const
        ).map(([key, label, Icon]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-bold transition ${
              tab === key
                ? 'bg-ocean text-white shadow-sm'
                : 'bg-white border border-bluebadge text-[#3E5363] hover:bg-bluebg'
            }`}
          >
            <Icon className="w-4 h-4" />
            {label}
          </button>
        ))}
      </div>

      {/* ANALYTICS TAB */}
      {tab === 'analytics' && analytics && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
            {[
              [t.organizer.netRevenue, formatMAD(analytics.kpis.net_revenue_mad)],
              [t.organizer.seatsSold, String(analytics.kpis.seats_sold)],
              [t.organizer.activeHolds, String(analytics.kpis.seats_reserved_active)],
              [t.organizer.checkins, `${analytics.kpis.tickets_checked_in} (${analytics.kpis.checkin_rate}%)`],
              [t.organizer.occupancy, `${analytics.kpis.occupancy_rate}%`],
            ].map(([label, val]) => (
              <div key={label} className="bg-white rounded-2xl border border-bluebadge p-5 shadow-card">
                <div className="text-xs font-semibold text-[#526879]">{label}</div>
                <div className="text-xl font-extrabold text-ocean mt-1">{val}</div>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-8 bg-white rounded-2xl border border-bluebadge p-6 shadow-card">
              <h3 className="text-sm font-bold text-[#172A3A] mb-4">{t.organizer.revenueByEvent}</h3>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={analytics.by_event.slice(0, 8)}>
                    <XAxis dataKey={locale === 'fr' ? 'title_fr' : 'title_en'} hide />
                    <YAxis />
                    <Tooltip formatter={(v: any) => formatMAD(Number(v))} />
                    <Bar dataKey="net_revenue_mad" fill="#0B5F9E" radius={[8, 8, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="lg:col-span-4 bg-white rounded-2xl border border-bluebadge p-6 shadow-card">
              <h3 className="text-sm font-bold text-[#172A3A] mb-4">{t.organizer.statusDistribution}</h3>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={pieData} dataKey="value" nameKey="name" outerRadius={88} label>
                      {pieData.map((_, i) => (
                        <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* EVENTS CRUD TAB */}
      {tab === 'events' && (
        <div className="space-y-4">
          <div className="flex justify-end">
            <button
              onClick={() => {
                setEditingId(null);
                setForm(emptyForm);
                setShowForm(true);
              }}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-ocean text-white text-sm font-bold hover:bg-ocean-hover transition"
            >
              <Plus className="w-4 h-4" />
              {t.organizer.newEvent}
            </button>
          </div>

          {showForm && (
            <form onSubmit={saveEvent} className="bg-white rounded-2xl border border-bluebadge p-6 shadow-card grid grid-cols-1 md:grid-cols-2 gap-4">
              <input required placeholder="Titre (FR)" value={form.title_fr} onChange={(e) => setForm({ ...form, title_fr: e.target.value })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm" />
              <input required placeholder="Title (EN)" value={form.title_en} onChange={(e) => setForm({ ...form, title_en: e.target.value })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm" />
              <textarea required placeholder="Description (FR)" value={form.description_fr} onChange={(e) => setForm({ ...form, description_fr: e.target.value })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm" />
              <textarea required placeholder="Description (EN)" value={form.description_en} onChange={(e) => setForm({ ...form, description_en: e.target.value })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm" />
              <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm">
                <option value="concert">Concert</option>
                <option value="tech">Tech</option>
                <option value="conference">Conference</option>
                <option value="atelier">Atelier</option>
                <option value="sport">Sport</option>
              </select>
              <input required placeholder="Ville / City" value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm" />
              <input required placeholder="Lieu / Venue" value={form.venue} onChange={(e) => setForm({ ...form, venue: e.target.value })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm" />
              <input required type="datetime-local" value={form.starts_at} onChange={(e) => setForm({ ...form, starts_at: e.target.value })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm" />
              <input required type="number" min="0" placeholder="Prix MAD" value={form.price_mad} onChange={(e) => setForm({ ...form, price_mad: Number(e.target.value) })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm" />
              <input required type="number" min="1" placeholder="Capacité" value={form.total_capacity} onChange={(e) => setForm({ ...form, total_capacity: Number(e.target.value) })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm" />
              <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value as any })} className="px-3.5 py-2.5 rounded-xl border border-bluebadge text-sm">
                <option value="PUBLISHED">{t.status.PUBLISHED}</option>
                <option value="DRAFT">{t.status.DRAFT}</option>
                <option value="ARCHIVED">{t.status.ARCHIVED}</option>
              </select>
              <div className="flex items-center justify-end gap-3">
                <button type="button" onClick={() => setShowForm(false)} className="px-4 py-2 rounded-xl border border-bluebadge text-sm font-semibold">
                  {t.orders.close}
                </button>
                <button type="submit" className="px-5 py-2 rounded-xl bg-ocean text-white text-sm font-bold hover:bg-ocean-hover">
                  {t.organizer.saveEvent}
                </button>
              </div>
            </form>
          )}

          <div className="bg-white rounded-2xl border border-bluebadge overflow-x-auto shadow-card">
            <table className="w-full text-sm text-left">
              <thead className="bg-bluebg text-xs uppercase text-ocean">
                <tr>
                  <th className="px-4 py-3">Événement</th>
                  <th className="px-4 py-3">Ville</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Prix</th>
                  <th className="px-4 py-3">Stock</th>
                  <th className="px-4 py-3">Statut</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-bluebg">
                {events.map((ev) => (
                  <tr key={ev.id} className="hover:bg-bluebg/40">
                    <td className="px-4 py-3 font-semibold">{locale === 'fr' ? ev.title_fr : ev.title_en}</td>
                    <td className="px-4 py-3">{ev.city}</td>
                    <td className="px-4 py-3 text-xs">{formatDate(ev.starts_at)}</td>
                    <td className="px-4 py-3 font-bold text-ocean">{formatMAD(ev.price_mad)}</td>
                    <td className="px-4 py-3">{ev.available_seats} / {ev.total_capacity}</td>
                    <td className="px-4 py-3">
                      <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-bluebadge text-ocean">
                        {(t.status as Record<string, string>)[ev.status] || ev.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right space-x-2 whitespace-nowrap">
                      <label className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-bluebadge text-xs font-semibold cursor-pointer hover:bg-bluebg">
                        <Upload className="w-3.5 h-3.5" />
                        <input
                          type="file"
                          accept="image/*"
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) uploadImage(ev.id, f);
                          }}
                        />
                      </label>
                      <button
                        onClick={() => {
                          setEditingId(ev.id);
                          setForm({
                            title_fr: ev.title_fr,
                            title_en: ev.title_en,
                            description_fr: ev.description_fr,
                            description_en: ev.description_en,
                            category: ev.category,
                            city: ev.city,
                            venue: ev.venue,
                            starts_at: ev.starts_at.slice(0, 16),
                            price_mad: ev.price_mad,
                            total_capacity: ev.total_capacity,
                            status: ev.status,
                            featured: ev.featured,
                          });
                          setShowForm(true);
                        }}
                        className="p-1.5 rounded-lg border border-bluebadge text-ocean hover:bg-bluebg"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        onClick={() => deleteEvent(ev.id)}
                        className="p-1.5 rounded-lg border border-rose-200 text-rose-700 hover:bg-rose-50"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* QR SCANNER TAB */}
      {tab === 'scanner' && (
        <div className="max-w-xl mx-auto bg-white rounded-3xl border border-bluebadge p-8 shadow-card space-y-6">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-extrabold text-[#172A3A]">{t.organizer.scannerTitle}</h2>
            <button
              onClick={toggleCamera}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl border border-bluebadge bg-bluebg text-xs font-bold text-ocean hover:bg-bluebadge transition"
            >
              {camActive ? <CameraOff className="w-4 h-4" /> : <Camera className="w-4 h-4" />}
              {camActive ? t.organizer.stopCam : t.organizer.startCam}
            </button>
          </div>

          <div id="eventhub-qr-reader" className="rounded-2xl overflow-hidden bg-bluebg" />

          <div className="flex gap-2">
            <input
              type="text"
              value={manualCode}
              onChange={(e) => setManualCode(e.target.value)}
              placeholder={t.organizer.scannerManualPlaceholder}
              className="flex-1 px-4 py-3 rounded-xl border border-bluebadge text-sm font-mono focus:outline-none focus:ring-2 focus:ring-ocean/30"
            />
            <button
              onClick={() => validateCode(manualCode)}
              className="px-5 py-3 rounded-xl bg-ocean text-white text-sm font-bold hover:bg-ocean-hover transition"
            >
              {t.organizer.scannerSubmit}
            </button>
          </div>

          {scanResult && (
            <div
              className={`rounded-2xl p-5 flex items-center gap-3 font-bold text-sm border ${
                scanResult.kind === 'VALID'
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                  : scanResult.kind === 'ALREADY_USED'
                    ? 'bg-amber-50 border-amber-200 text-amber-900'
                    : 'bg-rose-50 border-rose-200 text-ocean'
              }`}
            >
              {scanResult.kind === 'VALID' ? (
                <CheckCircle2 className="w-6 h-6 shrink-0" />
              ) : scanResult.kind === 'ALREADY_USED' ? (
                <AlertTriangle className="w-6 h-6 shrink-0" />
              ) : (
                <XCircle className="w-6 h-6 shrink-0" />
              )}
              <span>{scanResult.message}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
