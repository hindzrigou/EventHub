import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Download, QrCode, X, AlertTriangle, Ticket, Receipt } from 'lucide-react';
import { CancellationPreview, OrderItem, TicketItem } from '../types';
import { apiDownloadBlob, apiRequest, generateId } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { useAuth } from '../lib/auth';
import { useToast } from '../lib/toast';

export const OrdersPage: React.FC = () => {
  const { locale, t, formatMAD, formatDate } = useI18n();
  const { getValidToken } = useAuth();
  const toast = useToast();

  const [tab, setTab] = useState<'orders' | 'tickets'>('tickets');
  const [orders, setOrders] = useState<OrderItem[]>([]);
  const [tickets, setTickets] = useState<TicketItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [qrModal, setQrModal] = useState<{ ticket: TicketItem; imgUrl: string } | null>(null);
  const [cancelPreview, setCancelPreview] = useState<CancellationPreview | null>(null);
  const [cancelling, setCancelling] = useState(false);

  const loadData = async () => {
    setLoading(true);
    try {
      const token = await getValidToken();
      const [ord, tkt] = await Promise.all([
        apiRequest<OrderItem[]>('/api/v1/orders', { token, locale }),
        apiRequest<TicketItem[]>('/api/v1/tickets', { token, locale }),
      ]);
      setOrders(ord);
      setTickets(tkt);
    } catch (err: any) {
      toast.show(err.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const openQr = async (ticket: TicketItem) => {
    try {
      const token = await getValidToken();
      const blob = await apiDownloadBlob(`/api/v1/tickets/${ticket.ticket_id}/qr`, token);
      const url = URL.createObjectURL(blob);
      setQrModal({ ticket, imgUrl: url });
    } catch (err: any) {
      toast.show(err.message, 'error');
    }
  };

  const downloadPdf = async (ticket: TicketItem) => {
    try {
      const token = await getValidToken();
      const blob = await apiDownloadBlob(`/api/v1/tickets/${ticket.ticket_id}/pdf`, token);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${ticket.ticket_code}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err: any) {
      toast.show(err.message, 'error');
    }
  };

  const openCancelModal = async (orderId: string) => {
    try {
      const token = await getValidToken();
      const preview = await apiRequest<CancellationPreview>(
        `/api/v1/orders/${orderId}/cancellation-preview`,
        { token }
      );
      setCancelPreview(preview);
    } catch (err: any) {
      toast.show(err.message, 'error');
    }
  };

  const confirmCancel = async () => {
    if (!cancelPreview) return;
    setCancelling(true);
    try {
      const token = await getValidToken();
      await apiRequest(`/api/v1/orders/${cancelPreview.order_id}/cancel`, {
        method: 'POST',
        token,
        idempotencyKey: generateId(),
      });
      toast.show(
        locale === 'fr' ? 'Commande annulée avec succès.' : 'Order cancelled successfully.',
        'success'
      );
      setCancelPreview(null);
      await loadData();
    } catch (err: any) {
      toast.show(err.message, 'error');
    } finally {
      setCancelling(false);
    }
  };

  const badgeClass = (status: string) => {
    if (status === 'CONFIRMED' || status === 'ISSUED') return 'bg-emerald-50 text-emerald-800 border-emerald-200';
    if (status === 'CHECKED_IN') return 'bg-blue-50 text-blue-800 border-blue-200';
    if (status === 'PENDING_PAYMENT') return 'bg-amber-50 text-amber-800 border-amber-200';
    return 'bg-rose-50 text-ocean border-rose-200';
  };

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      <div className="mb-8">
        <h1 className="text-3xl font-extrabold text-[#172A3A]">{t.orders.title}</h1>
        <p className="text-sm text-[#526879] mt-1">{t.orders.subtitle}</p>
      </div>

      <div className="flex gap-2 mb-6">
        <button
          onClick={() => setTab('tickets')}
          className={`inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-bold transition ${
            tab === 'tickets'
              ? 'bg-ocean text-white shadow-sm'
              : 'bg-white border border-bluebadge text-[#3E5363] hover:bg-bluebg'
          }`}
        >
          <Ticket className="w-4 h-4" />
          {t.orders.tabTickets} ({tickets.length})
        </button>
        <button
          onClick={() => setTab('orders')}
          className={`inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-bold transition ${
            tab === 'orders'
              ? 'bg-ocean text-white shadow-sm'
              : 'bg-white border border-bluebadge text-[#3E5363] hover:bg-bluebg'
          }`}
        >
          <Receipt className="w-4 h-4" />
          {t.orders.tabOrders} ({orders.length})
        </button>
      </div>

      {loading ? (
        <div className="space-y-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-28 rounded-2xl skeleton" />
          ))}
        </div>
      ) : tab === 'tickets' ? (
        tickets.length === 0 ? (
          <div className="bg-white rounded-2xl border border-bluebadge p-14 text-center text-[#526879]">
            <Ticket className="w-10 h-10 text-blueaccent mx-auto mb-3" />
            {t.orders.emptyTickets}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {tickets.map((tk) => (
              <div key={tk.ticket_id} className="bg-white rounded-2xl border border-bluebadge overflow-hidden shadow-card">
                <div className="bg-ocean text-white px-5 py-3 flex items-center justify-between">
                  <span className="font-mono text-xs font-bold tracking-wider">{tk.ticket_code}</span>
                  <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${badgeClass(tk.status)}`}>
                    {(t.status as Record<string, string>)[tk.status] || tk.status}
                  </span>
                </div>
                <div className="p-5 space-y-3">
                  <div>
                    <div className="font-bold text-base text-[#172A3A]">
                      {locale === 'fr' ? tk.event_title_fr : tk.event_title_en}
                    </div>
                    <div className="text-xs text-[#526879] mt-1">
                      {tk.event_venue}, {tk.event_city} • {formatDate(tk.event_starts_at)}
                    </div>
                  </div>
                  <div className="flex items-center justify-between pt-3 border-t border-bluebg">
                    <span className="font-extrabold text-ocean">{formatMAD(tk.price_mad)}</span>
                    <div className="flex gap-2">
                      <button
                        onClick={() => openQr(tk)}
                        disabled={!tk.has_qr}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-bluebadge bg-bluebg text-xs font-semibold text-ocean hover:bg-bluebadge disabled:opacity-50 transition"
                      >
                        <QrCode className="w-3.5 h-3.5" />
                        {t.orders.showQr}
                      </button>
                      <button
                        onClick={() => downloadPdf(tk)}
                        disabled={!tk.has_pdf}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-ocean text-white text-xs font-semibold hover:bg-ocean-hover disabled:opacity-50 transition"
                      >
                        <Download className="w-3.5 h-3.5" />
                        {tk.has_pdf ? t.orders.downloadPdf : t.orders.pdfPending}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )
      ) : orders.length === 0 ? (
        <div className="bg-white rounded-2xl border border-bluebadge p-14 text-center text-[#526879]">
          {t.orders.emptyOrders}
        </div>
      ) : (
        <div className="space-y-4">
          {orders.map((ord) => (
            <div
              key={ord.order_id}
              className="bg-white rounded-2xl border border-bluebadge p-5 shadow-card flex flex-col sm:flex-row sm:items-center justify-between gap-4"
            >
              <div>
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  <span className="font-bold text-base text-[#172A3A]">
                    {locale === 'fr' ? ord.event_title_fr : ord.event_title_en}
                  </span>
                  <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${badgeClass(ord.status)}`}>
                    {(t.status as Record<string, string>)[ord.status] || ord.status}
                  </span>
                </div>
                <div className="text-xs text-[#526879]">
                  {ord.quantity} × {formatMAD(ord.unit_price_mad)} • {formatDate(ord.created_at)}
                </div>
                {ord.status === 'CANCELLED' && (
                  <div className="text-xs text-ocean font-semibold mt-1">
                    {t.orders.refundAmount}: {formatMAD(ord.refund_amount_mad)} ({ord.refund_percentage}%)
                  </div>
                )}
              </div>
              <div className="flex items-center gap-3">
                <span className="text-lg font-extrabold text-ocean">{formatMAD(ord.total_mad)}</span>
                {ord.status === 'PENDING_PAYMENT' && (
                  <Link
                    to={`/checkout/${ord.order_id}`}
                    className="px-4 py-2 rounded-xl bg-ocean text-white text-xs font-bold hover:bg-ocean-hover transition"
                  >
                    {t.orders.payResume}
                  </Link>
                )}
                {(ord.status === 'CONFIRMED' || ord.status === 'PENDING_PAYMENT') && (
                  <button
                    onClick={() => openCancelModal(ord.order_id)}
                    className="px-4 py-2 rounded-xl border border-bluebadge text-ocean text-xs font-bold hover:bg-bluebg transition"
                  >
                    {t.orders.cancelBtn}
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Fullscreen QR Modal */}
      {qrModal && (
        <div
          className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => {
            URL.revokeObjectURL(qrModal.imgUrl);
            setQrModal(null);
          }}
        >
          <div
            className="bg-white rounded-3xl p-8 max-w-sm w-full text-center shadow-2xl border border-bluebadge"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex justify-between items-center mb-4">
              <span className="text-sm font-extrabold text-ocean">EventHub QR</span>
              <button
                onClick={() => {
                  URL.revokeObjectURL(qrModal.imgUrl);
                  setQrModal(null);
                }}
                className="text-neutral-400 hover:text-neutral-700"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <img src={qrModal.imgUrl} alt="Ticket QR" className="w-60 h-60 mx-auto rounded-2xl border border-bluebadge p-2" />
            <div className="mt-4 font-mono text-sm font-bold text-ocean">{qrModal.ticket.ticket_code}</div>
            <div className="text-xs text-[#526879] mt-1">
              {locale === 'fr' ? qrModal.ticket.event_title_fr : qrModal.ticket.event_title_en}
            </div>
          </div>
        </div>
      )}

      {/* Cancellation Confirmation Modal with Exact Refund Preview */}
      {cancelPreview && (
        <div className="fixed inset-0 z-50 bg-black/55 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl p-7 max-w-md w-full shadow-2xl border border-bluebadge space-y-5">
            <div className="flex items-start gap-3">
              <div className="p-2.5 rounded-xl bg-bluebadge text-ocean">
                <AlertTriangle className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-lg font-extrabold text-[#172A3A]">{t.orders.cancelModalTitle}</h3>
                <p className="text-xs text-[#526879] mt-1">{t.orders.cancelModalDesc}</p>
              </div>
            </div>

            <div className="rounded-2xl bg-bluebg border border-bluebadge p-4 space-y-2 text-sm">
              <div className="flex justify-between">
                <span className="text-[#526879]">{t.orders.hoursLeft}</span>
                <span className="font-bold">{cancelPreview.hours_remaining} h</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#526879]">{t.orders.refundRate}</span>
                <span className="font-extrabold text-ocean">{cancelPreview.refund_percentage} %</span>
              </div>
              <div className="flex justify-between pt-2 border-t border-bluebadge text-base font-extrabold">
                <span>{t.orders.refundAmount}</span>
                <span className="text-ocean">{formatMAD(cancelPreview.refund_amount_mad)}</span>
              </div>
            </div>

            <div className="flex gap-3">
              <button
                onClick={() => setCancelPreview(null)}
                className="flex-1 py-2.5 rounded-xl border border-bluebadge text-sm font-semibold hover:bg-bluebg transition"
              >
                {t.orders.close}
              </button>
              <button
                onClick={confirmCancel}
                disabled={cancelling}
                className="flex-1 py-2.5 rounded-xl bg-ocean text-white text-sm font-bold hover:bg-ocean-hover disabled:opacity-50 transition"
              >
                {cancelling ? '...' : t.orders.confirmCancel}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
