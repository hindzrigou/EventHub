import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  Calendar,
  MapPin,
  Users,
  ShieldCheck,
  Minus,
  Plus,
  Clock,
  RefreshCcw,
} from 'lucide-react';
import { EventItem, OrderItem } from '../types';
import { apiRequest, generateId } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { useAuth } from '../lib/auth';
import { useToast } from '../lib/toast';

export const EventDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { locale, t, formatMAD, formatDate } = useI18n();
  const { authenticated, login, getValidToken } = useAuth();
  const toast = useToast();

  const [event, setEvent] = useState<EventItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [qty, setQty] = useState(1);
  const [booking, setBooking] = useState(false);

  useEffect(() => {
    if (!id) return;
    setLoading(true);
    apiRequest<EventItem>(`/api/v1/events/${id}`)
      .then(setEvent)
      .catch(() => setEvent(null))
      .finally(() => setLoading(false));
  }, [id]);

  const handleBook = async () => {
    if (!event) return;
    if (!authenticated) {
      login();
      return;
    }
    setBooking(true);
    try {
      const token = await getValidToken();
      const order = await apiRequest<OrderItem>('/api/v1/orders', {
        method: 'POST',
        token,
        locale,
        idempotencyKey: generateId(),
        body: JSON.stringify({ event_id: event.id, quantity: qty, locale }),
      });
      toast.show(
        locale === 'fr'
          ? 'Places bloquées pendant 10 minutes !'
          : 'Seats held for 10 minutes!',
        'success'
      );
      navigate(`/checkout/${order.order_id}`);
    } catch (err: any) {
      toast.show(err.message || 'Booking error', 'error');
    } finally {
      setBooking(false);
    }
  };

  if (loading) {
    return (
      <div className="max-w-6xl mx-auto px-4 py-12">
        <div className="h-96 rounded-3xl skeleton" />
      </div>
    );
  }

  if (!event) {
    return (
      <div className="max-w-3xl mx-auto px-4 py-20 text-center">
        <p className="text-lg font-bold mb-4">Event not found</p>
        <Link to="/events" className="text-ocean font-semibold hover:underline">
          {t.detail.back}
        </Link>
      </div>
    );
  }

  const title = locale === 'fr' ? event.title_fr : event.title_en;
  const desc = locale === 'fr' ? event.description_fr : event.description_en;
  const occupancyPct = Math.min(
    100,
    Math.round(((event.total_capacity - event.available_seats) / Math.max(1, event.total_capacity)) * 100)
  );

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      <Link
        to="/events"
        className="inline-flex items-center gap-2 text-sm font-semibold text-ocean hover:underline mb-6"
      >
        <ArrowLeft className="w-4 h-4" />
        {t.detail.back}
      </Link>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8">
        {/* Left: Cover + Info */}
        <div className="lg:col-span-8 space-y-6">
          <div className="relative h-72 sm:h-96 rounded-3xl overflow-hidden border border-bluebadge shadow-card">
            <img
              src={
                event.image_url ||
                'https://images.unsplash.com/photo-1511671782779-c97d3d27a1d4?auto=format&fit=crop&w=1200&q=80'
              }
              alt={title}
              className="w-full h-full object-cover"
            />
            <div className="absolute inset-0 bg-gradient-to-t from-black/60 via-transparent to-transparent" />
            <div className="absolute bottom-6 left-6 right-6 text-white">
              <span className="inline-block px-3 py-1 rounded-full bg-bluebadge text-ocean text-xs font-bold uppercase mb-3">
                {(t.categories as Record<string, string>)[event.category] || event.category}
              </span>
              <h1 className="text-2xl sm:text-4xl font-extrabold leading-tight">{title}</h1>
            </div>
          </div>

          <div className="bg-white rounded-2xl border border-bluebadge p-6 shadow-card space-y-5">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pb-5 border-b border-bluebg">
              <div className="flex items-start gap-3">
                <div className="p-2.5 rounded-xl bg-bluebadge text-ocean">
                  <Calendar className="w-5 h-5" />
                </div>
                <div>
                  <div className="text-xs font-semibold text-[#526879]">{t.detail.date}</div>
                  <div className="text-sm font-bold text-[#172A3A]">{formatDate(event.starts_at)}</div>
                </div>
              </div>
              <div className="flex items-start gap-3">
                <div className="p-2.5 rounded-xl bg-bluebadge text-ocean">
                  <MapPin className="w-5 h-5" />
                </div>
                <div>
                  <div className="text-xs font-semibold text-[#526879]">{t.detail.venue}</div>
                  <div className="text-sm font-bold text-[#172A3A]">{event.venue}, {event.city}</div>
                </div>
              </div>
              <div className="flex items-start gap-3">
                <div className="p-2.5 rounded-xl bg-bluebadge text-ocean">
                  <Users className="w-5 h-5" />
                </div>
                <div>
                  <div className="text-xs font-semibold text-[#526879]">{t.detail.organizer}</div>
                  <div className="text-sm font-bold text-[#172A3A]">{event.organizer_name}</div>
                </div>
              </div>
            </div>

            <div>
              <h2 className="text-lg font-bold text-[#172A3A] mb-2">{t.detail.about}</h2>
              <p className="text-sm text-[#3E5363] leading-relaxed">{desc}</p>
            </div>
          </div>

          {/* Cancellation policy card */}
          <div className="bg-white rounded-2xl border border-bluebadge p-6 shadow-card">
            <div className="flex items-center gap-2 text-ocean font-bold mb-4">
              <RefreshCcw className="w-5 h-5" />
              {t.detail.policyTitle}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 font-semibold">
                {t.detail.policy48}
              </div>
              <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 font-semibold">
                {t.detail.policy24}
              </div>
              <div className="p-3.5 rounded-xl bg-bluebg border border-bluebadge text-ocean font-semibold">
                {t.detail.policyLess}
              </div>
            </div>
          </div>
        </div>

        {/* Right: Sticky Booking Box */}
        <div className="lg:col-span-4">
          <div className="sticky top-24 bg-white rounded-3xl border border-bluebadge p-6 shadow-soft space-y-5">
            <div className="flex items-baseline justify-between">
              <span className="text-3xl font-extrabold text-ocean">
                {formatMAD(event.price_mad)}
              </span>
              <span className="text-xs font-semibold text-[#526879]">/ billet</span>
            </div>

            {/* Live stock bar */}
            <div>
              <div className="flex justify-between text-xs font-semibold mb-1.5">
                <span className="text-[#526879]">{t.detail.availability}</span>
                <span className={event.is_limited_stock ? 'text-ocean' : 'text-[#172A3A]'}>
                  {event.available_seats} / {event.total_capacity}
                </span>
              </div>
              <div className="w-full h-2.5 rounded-full bg-bluebg overflow-hidden">
                <div
                  className="h-full rounded-full bg-ocean transition-all duration-500"
                  style={{ width: `${occupancyPct}%` }}
                />
              </div>
            </div>

            {/* Quantity selector */}
            <div className="flex items-center justify-between p-3 rounded-xl bg-bluebg border border-bluebadge">
              <span className="text-sm font-semibold text-[#172A3A]">{t.detail.quantity}</span>
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => setQty((v) => Math.max(1, v - 1))}
                  className="w-8 h-8 rounded-lg bg-white border border-bluebadge flex items-center justify-center text-ocean hover:bg-bluebadge transition"
                >
                  <Minus className="w-4 h-4" />
                </button>
                <span className="w-6 text-center font-extrabold text-ocean">{qty}</span>
                <button
                  type="button"
                  onClick={() => setQty((v) => Math.min(event.available_seats, 10, v + 1))}
                  className="w-8 h-8 rounded-lg bg-white border border-bluebadge flex items-center justify-center text-ocean hover:bg-bluebadge transition"
                >
                  <Plus className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="flex items-center justify-between pt-3 border-t border-bluebg">
              <span className="text-sm font-semibold text-[#526879]">{t.detail.total}</span>
              <span className="text-xl font-extrabold text-[#172A3A]">
                {formatMAD(event.price_mad * qty)}
              </span>
            </div>

            <button
              onClick={handleBook}
              disabled={event.is_sold_out || booking}
              className="w-full py-3.5 rounded-xl bg-ocean text-white font-bold text-sm hover:bg-ocean-hover disabled:opacity-50 disabled:cursor-not-allowed shadow-sm transition"
            >
              {event.is_sold_out
                ? t.catalog.soldOut
                : booking
                  ? '...'
                  : authenticated
                    ? t.detail.reserveBtn
                    : t.detail.loginToBook}
            </button>

            <div className="space-y-2 text-xs text-[#526879]">
              <div className="flex items-center gap-2">
                <Clock className="w-3.5 h-3.5 text-ocean" />
                <span>{t.detail.holdNote}</span>
              </div>
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-3.5 h-3.5 text-ocean" />
                <span>{t.trust.stockDesc}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
