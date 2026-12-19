import React, { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Clock, ShieldCheck, CheckCircle2, AlertTriangle, Lock } from 'lucide-react';
import { OrderItem } from '../types';
import { apiRequest, generateId } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { useAuth } from '../lib/auth';
import { useToast } from '../lib/toast';

export const CheckoutPage: React.FC = () => {
  const { orderId } = useParams<{ orderId: string }>();
  const { locale, t, formatMAD, formatDate } = useI18n();
  const { getValidToken } = useAuth();
  const toast = useToast();

  const [order, setOrder] = useState<OrderItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [remainingSec, setRemainingSec] = useState<number>(600);
  const [simMode, setSimMode] = useState<'success' | 'declined' | 'timeout' | 'outage'>('success');
  const [paying, setPaying] = useState(false);
  const [paidSuccess, setPaidSuccess] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const idemKeyRef = useRef<string>(generateId());

  useEffect(() => {
    if (!orderId) return;
    (async () => {
      try {
        const token = await getValidToken();
        const data = await apiRequest<OrderItem>(`/api/v1/orders/${orderId}`, { token, locale });
        setOrder(data);
        if (data.status === 'CONFIRMED') setPaidSuccess(true);
      } catch (err: any) {
        setErrorMsg(err.message);
      } finally {
        setLoading(false);
      }
    })();
  }, [orderId]);

  // Synchronized 10-minute TTL countdown
  useEffect(() => {
    if (!order?.expires_at || order.status !== 'PENDING_PAYMENT') return;
    const tick = () => {
      const diff = Math.floor((new Date(order.expires_at!).getTime() - Date.now()) / 1000);
      setRemainingSec(Math.max(0, diff));
    };
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [order?.expires_at, order?.status]);

  const handlePay = async () => {
    if (!order || paying || remainingSec <= 0) return;
    setPaying(true);
    setErrorMsg(null);
    try {
      const token = await getValidToken();
      const updated = await apiRequest<OrderItem>(`/api/v1/orders/${order.order_id}/pay`, {
        method: 'POST',
        token,
        locale,
        idempotencyKey: idemKeyRef.current,
        body: JSON.stringify({ simulation_mode: simMode }),
      });
      setOrder(updated);
      setPaidSuccess(true);
      toast.show(t.checkout.successTitle, 'success');
    } catch (err: any) {
      setErrorMsg(err.message);
      toast.show(err.message, 'error');
      // Refresh order state to reflect Saga compensation
      try {
        const token = await getValidToken();
        const refreshed = await apiRequest<OrderItem>(`/api/v1/orders/${order.order_id}`, { token });
        setOrder(refreshed);
      } catch {
        // ignore
      }
    } finally {
      setPaying(false);
    }
  };

  if (loading) {
    return (
      <div className="max-w-3xl mx-auto px-4 py-12">
        <div className="h-80 rounded-3xl skeleton" />
      </div>
    );
  }

  if (!order) {
    return (
      <div className="max-w-xl mx-auto px-4 py-20 text-center">
        <p className="text-base font-bold text-ocean mb-4">{errorMsg || 'Order not found'}</p>
        <Link to="/events" className="text-sm font-semibold text-ocean hover:underline">
          {t.checkout.backToCatalog}
        </Link>
      </div>
    );
  }

  const mins = String(Math.floor(remainingSec / 60)).padStart(2, '0');
  const secs = String(remainingSec % 60).padStart(2, '0');
  const isUrgent = remainingSec > 0 && remainingSec < 120;
  const isExpired = order.status === 'EXPIRED' || (order.status === 'PENDING_PAYMENT' && remainingSec <= 0);
  const title = locale === 'fr' ? order.event_title_fr : order.event_title_en;

  if (paidSuccess || order.status === 'CONFIRMED') {
    return (
      <div className="max-w-xl mx-auto px-4 py-20">
        <div className="bg-white rounded-3xl border border-bluebadge p-10 text-center shadow-soft">
          <div className="w-16 h-16 rounded-full bg-emerald-100 text-emerald-700 flex items-center justify-center mx-auto mb-5">
            <CheckCircle2 className="w-9 h-9" />
          </div>
          <h1 className="text-2xl font-extrabold text-[#172A3A] mb-2">{t.checkout.successTitle}</h1>
          <p className="text-sm text-[#526879] mb-2">{t.checkout.successDesc}</p>
          <p className="text-lg font-extrabold text-ocean mb-6">{formatMAD(order.total_mad)}</p>
          <Link
            to="/orders"
            className="inline-flex items-center justify-center px-6 py-3 rounded-xl bg-ocean text-white font-bold text-sm hover:bg-ocean-hover transition"
          >
            {t.checkout.viewTickets}
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 py-10">
      <h1 className="text-3xl font-extrabold text-[#172A3A] mb-6">{t.checkout.title}</h1>

      {/* TTL Countdown Banner */}
      <div
        className={`rounded-2xl border p-4 mb-6 flex items-center justify-between gap-4 ${
          isExpired
            ? 'bg-neutral-100 border-neutral-300 text-neutral-700'
            : isUrgent
              ? 'bg-rose-50 border-rose-300 text-ocean animate-pulse'
              : 'bg-bluebadge/60 border-blueaccent text-ocean-deep'
        }`}
      >
        <div className="flex items-center gap-3">
          <Clock className="w-5 h-5 shrink-0" />
          <div className="text-sm font-semibold">
            {isExpired ? t.checkout.ttlExpired : isUrgent ? t.checkout.ttlWarning : t.checkout.ttlLabel}
          </div>
        </div>
        <div className="text-2xl font-extrabold tabular-nums">
          {mins}:{secs}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-12 gap-6">
        {/* Payment Box */}
        <div className="md:col-span-7 bg-white rounded-2xl border border-bluebadge p-6 shadow-card space-y-5">
          <div>
            <label className="block text-xs font-bold uppercase tracking-wide text-[#526879] mb-2">
              {t.checkout.demoMode}
            </label>
            <div className="grid grid-cols-1 gap-2">
              {(
                [
                  ['success', t.checkout.modeSuccess],
                  ['declined', t.checkout.modeDeclined],
                  ['timeout', t.checkout.modeTimeout],
                  ['outage', t.checkout.modeOutage],
                ] as const
              ).map(([mode, label]) => (
                <label
                  key={mode}
                  className={`flex items-center gap-3 p-3 rounded-xl border text-sm cursor-pointer transition ${
                    simMode === mode
                      ? 'border-ocean bg-bluebg text-ocean font-semibold'
                      : 'border-bluebadge hover:bg-bluebg/50'
                  }`}
                >
                  <input
                    type="radio"
                    name="simMode"
                    value={mode}
                    checked={simMode === mode}
                    onChange={() => setSimMode(mode)}
                    className="text-ocean focus:ring-ocean"
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
          </div>

          {errorMsg && (
            <div className="flex items-start gap-2.5 p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-ocean">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          <button
            onClick={handlePay}
            disabled={paying || isExpired || order.status !== 'PENDING_PAYMENT'}
            className="w-full py-3.5 rounded-xl bg-ocean text-white font-bold text-sm hover:bg-ocean-hover disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 transition"
          >
            <Lock className="w-4 h-4" />
            {paying ? t.checkout.processing : `${t.checkout.payNow} • ${formatMAD(order.total_mad)}`}
          </button>

          <div className="flex items-center gap-2 text-[11px] text-[#526879]">
            <ShieldCheck className="w-3.5 h-3.5 text-ocean shrink-0" />
            <span>{t.checkout.idempotencyHint}</span>
          </div>

          {(isExpired || order.status === 'PAYMENT_FAILED') && (
            <div className="text-center pt-2">
              <Link to="/events" className="text-sm font-bold text-ocean hover:underline">
                {t.checkout.backToCatalog}
              </Link>
            </div>
          )}
        </div>

        {/* Summary */}
        <div className="md:col-span-5 bg-white rounded-2xl border border-bluebadge p-6 shadow-card h-fit space-y-4">
          <h2 className="text-base font-bold text-[#172A3A]">{t.checkout.summary}</h2>
          <div className="pb-4 border-b border-bluebg">
            <div className="font-bold text-sm text-ocean">{title}</div>
            <div className="text-xs text-[#526879] mt-1">{order.event_venue}, {order.event_city}</div>
            <div className="text-xs text-[#526879]">{formatDate(order.event_starts_at)}</div>
          </div>
          <div className="space-y-2 text-sm">
            <div className="flex justify-between">
              <span className="text-[#526879]">{t.checkout.unitPrice}</span>
              <span className="font-semibold">{formatMAD(order.unit_price_mad)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#526879]">{t.checkout.qty}</span>
              <span className="font-semibold">{order.quantity}</span>
            </div>
            <div className="flex justify-between pt-3 border-t border-bluebg text-base font-extrabold">
              <span>{t.checkout.total}</span>
              <span className="text-ocean">{formatMAD(order.total_mad)}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
